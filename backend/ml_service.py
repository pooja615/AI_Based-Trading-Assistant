import base64
import os
from datetime import datetime

import anthropic
import numpy as np
import pandas as pd
import yfinance as yf
from sklearn.ensemble import RandomForestClassifier

from .market_service import get_market_data, get_symbol_catalog

CLAUDE_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
client = anthropic.Anthropic(api_key=CLAUDE_API_KEY) if CLAUDE_API_KEY else None

def get_tracked_symbols() -> list[str]:
    catalog = get_symbol_catalog()
    ordered_symbols = []
    for group_symbols in catalog.values():
        for symbol in group_symbols:
            if symbol not in ordered_symbols:
                ordered_symbols.append(symbol)
    return ordered_symbols


DEFAULT_SYMBOLS = get_tracked_symbols()
GLOBAL_SYMBOLS = {"AAPL", "MSFT", "NVDA", "TSLA", "GOOGL", "AMZN", "META", "NFLX"}
NEPAL_MARKET_GUIDE = {
    "demat": "Demat account in Nepal is used to hold shares electronically through a DP participant linked with CDSC.",
    "meroshare": "MeroShare is used for IPO applications, CRN-linked ASBA requests, portfolio tracking, and share transfer visibility in Nepal.",
    "ipo": "For Nepal IPOs, investors usually need a Demat account, CRN number, bank ASBA approval, and then apply through MeroShare or bank channels.",
    "right share": "Right shares let existing shareholders buy additional shares in proportion to their holdings, usually at a discounted issue price.",
    "bonus share": "Bonus shares in Nepal are distributed from company reserves and increase share count without immediate cash payment from investors.",
    "floor sheet": "A floor sheet shows executed trades, including symbol, quantity, price, and buyers or sellers through broker numbers.",
    "broker": "A broker account and TMS login are usually required to place buy and sell orders on NEPSE-listed securities.",
    "circuit": "NEPSE applies price movement controls and trading halts to manage excessive volatility in listed securities.",
    "dividend": "Nepali listed companies may distribute cash dividends, bonus shares, or both after AGM and regulatory approval.",
    "hydro": "Hydropower stocks in Nepal often show sentiment-driven volatility, so investors usually watch project stage, debt burden, and earnings consistency.",
}


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def fetch_history(symbol: str, period: str = "6mo") -> pd.DataFrame:
    try:
        ticker = yf.Ticker(symbol)
        history = ticker.history(period=period)
        return history if not history.empty else pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def create_synthetic_history(symbol: str, periods: int = 120) -> pd.DataFrame:
    seed = sum(ord(char) for char in symbol)
    rng = np.random.default_rng(seed)
    base_price = 250 + (seed % 300)
    changes = rng.normal(loc=0.0015, scale=0.02, size=periods)
    closes = base_price * np.cumprod(1 + changes)
    opens = closes * (1 + rng.normal(0, 0.01, periods))
    highs = np.maximum(opens, closes) * (1 + rng.uniform(0.001, 0.02, periods))
    lows = np.minimum(opens, closes) * (1 - rng.uniform(0.001, 0.02, periods))
    volumes = rng.integers(20000, 250000, periods)
    index = pd.date_range(end=pd.Timestamp.now(), periods=len(closes), freq="D")
    return pd.DataFrame(
        {
            "Open": opens,
            "High": highs,
            "Low": lows,
            "Close": closes,
            "Volume": volumes,
        },
        index=index,
    )


def create_snapshot_based_history(symbol: str, periods: int = 120) -> pd.DataFrame:
    snapshot = get_market_data(symbol)
    current_price = snapshot.get("current_price", 500.0)
    seed = sum(ord(char) for char in symbol)
    rng = np.random.default_rng(seed)
    drift = np.linspace(-0.04, 0.02, periods)
    noise = rng.normal(0, 0.008, periods)
    closes = current_price * (1 + drift + noise)
    closes[-1] = current_price
    opens = closes * (1 + rng.normal(0, 0.004, periods))
    highs = np.maximum(opens, closes) * (1 + rng.uniform(0.001, 0.015, periods))
    lows = np.minimum(opens, closes) * (1 - rng.uniform(0.001, 0.015, periods))
    volumes = rng.integers(20000, 220000, periods)
    index = pd.date_range(end=pd.Timestamp.now(), periods=periods, freq="D")
    return pd.DataFrame(
        {
            "Open": opens,
            "High": highs,
            "Low": lows,
            "Close": closes,
            "Volume": volumes,
        },
        index=index,
    )


def ensure_history(symbol: str, period: str = "6mo"):
    if symbol not in GLOBAL_SYMBOLS:
        return create_snapshot_based_history(symbol), "snapshot-based"
    history = fetch_history(symbol, period=period)
    if not history.empty:
        return history, "live"
    return create_synthetic_history(symbol), "simulated"


def calculate_technical_indicators(history: pd.DataFrame) -> pd.DataFrame:
    df = history.copy()
    df["SMA_10"] = df["Close"].rolling(window=10).mean()
    df["SMA_20"] = df["Close"].rolling(window=20).mean()
    df["EMA_12"] = df["Close"].ewm(span=12, adjust=False).mean()
    df["EMA_26"] = df["Close"].ewm(span=26, adjust=False).mean()
    df["Momentum"] = df["Close"].pct_change(periods=5)
    df["Volatility"] = df["Close"].pct_change().rolling(window=10).std()
    df["RSI"] = _compute_rsi(df["Close"])
    df["Trend"] = (df["Close"].shift(-1) > df["Close"]).astype(int)
    return df.dropna().copy()


def _compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)


class PredictionEngine:
    def __init__(self):
        self.model = RandomForestClassifier(n_estimators=120, random_state=42)
        self.is_trained = False
        self.training_summary = {}
        self.feature_columns = ["SMA_10", "SMA_20", "EMA_12", "EMA_26", "Momentum", "Volatility", "RSI"]

    def train_once(self):
        if self.is_trained:
            return self.training_summary

        frames = []
        sources = {}
        for symbol in DEFAULT_SYMBOLS:
            history, source = ensure_history(symbol)
            features = calculate_technical_indicators(history)
            if features.empty:
                continue
            features["Symbol"] = symbol
            frames.append(features)
            sources[symbol] = source

        if not frames:
            fallback = calculate_technical_indicators(create_synthetic_history("NEPSE"))
            fallback["Symbol"] = "NEPSE"
            frames.append(fallback)
            sources["NEPSE"] = "simulated"

        training_data = pd.concat(frames, ignore_index=True)
        X = training_data[self.feature_columns]
        y = training_data["Trend"]
        self.model.fit(X, y)
        self.is_trained = True
        self.training_summary = {
            "trained_at": datetime.utcnow().isoformat(),
            "sample_count": int(len(training_data)),
            "symbols_used": list(sources.keys()),
            "data_sources": sources,
        }
        return self.training_summary

    def predict_symbol(self, symbol: str):
        training_summary = self.train_once()
        normalized_symbol = normalize_symbol(symbol)
        history, source = ensure_history(normalized_symbol)
        features = calculate_technical_indicators(history)
        if features.empty:
            current_price = 500.0
            prediction = 0
            probability = 0.5
        else:
            latest = features[self.feature_columns].iloc[-1:]
            prediction = int(self.model.predict(latest)[0])
            probability = float(self.model.predict_proba(latest).max())
            current_price = float(features["Close"].iloc[-1])

        predicted_price = current_price * (1.02 if prediction == 1 else 0.985)
        suggestion = "BUY" if prediction == 1 else "SELL"
        if abs(predicted_price - current_price) / max(current_price, 1) < 0.01:
            suggestion = "HOLD"

        reason = build_signal_reason(normalized_symbol, suggestion, current_price, predicted_price, source)
        return {
            "symbol": normalized_symbol,
            "suggestion": suggestion,
            "confidence": round(probability * 100, 2),
            "current_price": round(current_price, 2),
            "predicted_price": round(predicted_price, 2),
            "prediction_horizon": "Next 5 trading sessions",
            "reason": reason,
            "data_source": source,
            "model_status": training_summary,
        }

    def predict_many(self, symbols: list[str]):
        return [self.predict_symbol(symbol) for symbol in symbols if symbol.strip()]


prediction_engine = PredictionEngine()


def build_signal_reason(symbol: str, suggestion: str, current_price: float, predicted_price: float, source: str) -> str:
    source_text = "live market candles" if source == "live" else "simulation fallback data"
    return (
        f"{symbol} shows a {suggestion.lower()} bias based on momentum, moving-average trend, and volatility patterns. "
        f"The model used {source_text} and expects price to move from around Rs. {current_price:,.2f} "
        f"towards Rs. {predicted_price:,.2f} over the next few sessions."
    )


def get_trend_prediction(symbol: str):
    return prediction_engine.predict_symbol(symbol)


def get_multi_symbol_predictions(symbols: list[str]):
    return {
        "predictions": prediction_engine.predict_many(symbols),
        "model_status": prediction_engine.train_once(),
        "tracked_symbols": DEFAULT_SYMBOLS,
    }


def find_nepal_topic_answer(prompt: str) -> str | None:
    lowered = prompt.lower()
    matches = [answer for keyword, answer in NEPAL_MARKET_GUIDE.items() if keyword in lowered]
    if not matches:
        return None
    return " ".join(matches[:2])


def summarize_live_market_context(symbol: str) -> str:
    snapshot = get_market_data(symbol)
    change_percent = snapshot.get("change_percent")
    direction = "up" if (change_percent or 0) >= 0 else "down"
    change_text = f"{abs(change_percent):.2f}%" if change_percent is not None else "an unknown amount"
    return (
        f"Latest tracked price for {snapshot['symbol']} is around Rs. {snapshot['current_price']:,.2f}, "
        f"{direction} by {change_text} from the previous close. "
        f"Data source: {snapshot.get('provider', snapshot.get('data_source', 'unknown'))}."
    )


def build_local_advisor_response(prompt: str, image_attached: bool = False, audio_attached: bool = False) -> str:
    topic_hint = find_nepal_topic_answer(prompt)
    lower_prompt = prompt.lower()

    intro = (
        "NexusTrade Global Market Advisor:\n"
        "This workspace supports both Nepal market questions and broader global stock-market questions. "
        "When Nepal context matters, the answer prioritizes NEPSE, MeroShare, TMS, IPOs, and local trading workflow.\n\n"
    )

    attachments = []
    if image_attached:
        attachments.append("I received your chart image and included a visual-analysis style response.")
    if audio_attached:
        attachments.append("I received your voice note. Audio recording is stored and attached, but text prompts still give the most accurate answer in offline demo mode.")

    if any(word in lower_prompt for word in ["buy", "sell", "hold", "trade", "stock", "share", "invest", "entry", "exit", "target", "stop loss"]):
        advice = (
            "Before trading, check company fundamentals, earnings trend, sector sentiment, support-resistance zones, volume behavior, and your risk capacity. "
            "For Nepal, also watch promoter or public share supply events, book closure dates, AGM notices, and SEBON or NEPSE announcements. "
            "A practical trade answer should cover entry zone, stop-loss discipline, possible upside or downside scenarios, and whether the setup looks more like buy, hold, or sell."
        )
    elif any(word in lower_prompt for word in ["portfolio", "diversify", "risk"]):
        advice = (
            "A balanced Nepal portfolio usually spreads risk across banking, hydropower, insurance, finance, and development sectors instead of concentrating in one theme."
        )
    else:
        advice = (
            "Ask me about NEPSE trading, IPO process, MeroShare, Demat, broker workflow, chart reading, risk management, or global stock-specific buy-hold-sell thinking."
        )

    parts = [intro]
    if attachments:
        parts.append(" ".join(attachments))
    if topic_hint:
        parts.append(topic_hint)
    mentioned_symbols = [symbol for symbol in DEFAULT_SYMBOLS if symbol.lower() in lower_prompt]
    if mentioned_symbols:
        parts.append(summarize_live_market_context(mentioned_symbols[0]))
    parts.append(
        "Tracked symbols in this workspace include Nepal banks, blue chips, hydropower names, and major global watchlist stocks."
    )
    parts.append(advice)
    parts.append(
        "You can ask about any trading topic here, including buy-sell-hold decisions, technical indicators, support and resistance, candlestick meaning, portfolio risk, Nepal banking stocks, hydropower stocks, or major global shares."
    )
    parts.append("This is educational guidance only, not personal financial advice.")
    return "\n\n".join(parts)


def execute_claude_query(prompt: str, image_bytes: bytes = None, media_type: str = None, audio_attached: bool = False):
    if not CLAUDE_API_KEY:
        return build_local_advisor_response(
            prompt=prompt,
            image_attached=bool(image_bytes),
            audio_attached=audio_attached,
        )

    messages = []
    if image_bytes and media_type:
        base64_image = base64.b64encode(image_bytes).decode("utf-8")
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": base64_image,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": prompt})

    try:
        response = client.messages.create(
            model="claude-3-haiku-20240307",
            max_tokens=1200,
            system=(
                "You are the NexusTrade Global Market Advisor. Answer in a practical, educational way. "
                "When the question is about Nepal, prioritize NEPSE context, MeroShare, Demat, CDSC, broker/TMS workflows, IPOs, rights shares, dividends, and sector rotation in Nepal. "
                "When the question is about global stocks or markets, answer directly using standard market terminology and risk-aware reasoning. "
                "If an image is provided, analyze the visible chart pattern. Do not give guaranteed return claims or personal financial advice."
            ),
            messages=messages,
        )
        suffix = (
            "\n\nVoice note received in this chat. I have still provided trading guidance and market context. For even more precise analysis, you can also type the key spoken question."
            if audio_attached
            else ""
        )
        return response.content[0].text + suffix
    except Exception as exc:
        return build_local_advisor_response(
            prompt=f"{prompt}\n\nSystem fallback because external AI connection failed: {exc}",
            image_attached=bool(image_bytes),
            audio_attached=audio_attached,
        )
