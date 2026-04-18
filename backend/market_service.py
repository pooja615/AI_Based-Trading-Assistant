import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

import yfinance as yf

try:
    import requests
except Exception:
    requests = None


@dataclass
class CacheEntry:
    data: dict
    fetched_at: float


PROVIDER = os.getenv("MARKET_DATA_PROVIDER", "sharebazaar").strip().lower()
API_KEY = os.getenv("MARKET_DATA_API_KEY", "").strip()
REFRESH_SECONDS = int(os.getenv("MARKET_DATA_REFRESH_SECONDS", "300"))
ALPHA_VANTAGE_BASE_URL = os.getenv("ALPHA_VANTAGE_BASE_URL", "https://www.alphavantage.co/query")
TWELVE_DATA_BASE_URL = os.getenv("TWELVE_DATA_BASE_URL", "https://api.twelvedata.com/quote")
MEROLAGANI_BASE_URL = os.getenv("MEROLAGANI_BASE_URL", "https://merolagani.com/CompanyDetail.aspx")
SHARESANSAR_BASE_URL = os.getenv("SHARESANSAR_BASE_URL", "https://www.sharesansar.com/company")
SHAREBAZAAR_BASE_URL = os.getenv("SHAREBAZAAR_BASE_URL", "https://nepsetty.kokomo.workers.dev/api")
NEPSE_STOCK_BASE_URL = os.getenv("NEPSE_STOCK_BASE_URL", "https://nepsestock.com/nepse-chart")

_cache: dict[str, CacheEntry] = {}
SYMBOL_CATALOG = {
    "Nepal Banks": ["NABIL", "NICA", "GBIME", "ADBL", "SANIMA", "NMB", "SBI", "PRVU"],
    "Nepal Blue Chips": ["NTC", "CIT", "NIFRA", "HIDCL", "UPPER", "CHCL", "NLIC", "EBL"],
    "Nepal Hydro": ["UPPER", "NHPC", "HIDCL", "AKJCL", "API", "BPCL", "UNHPL", "CHCL"],
    "Global Watch": ["AAPL", "MSFT", "NVDA", "TSLA", "GOOGL", "AMZN", "META", "NFLX"],
}


def get_market_data(symbol: str) -> dict:
    normalized_symbol = symbol.strip().upper()
    now = time.time()
    cached = _cache.get(normalized_symbol)
    if cached and now - cached.fetched_at < REFRESH_SECONDS:
        return {**cached.data, "cached": True}

    if PROVIDER == "alphavantage" and API_KEY:
        data = _fetch_alpha_vantage_quote(normalized_symbol)
        if data:
            _cache[normalized_symbol] = CacheEntry(data=data, fetched_at=now)
            return {**data, "cached": False}

    if PROVIDER == "twelvedata" and API_KEY:
        data = _fetch_twelve_data_quote(normalized_symbol)
        if data:
            _cache[normalized_symbol] = CacheEntry(data=data, fetched_at=now)
            return {**data, "cached": False}

    if PROVIDER == "sharebazaar":
        data = _fetch_sharebazaar_quote(normalized_symbol)
        if data:
            _cache[normalized_symbol] = CacheEntry(data=data, fetched_at=now)
            return {**data, "cached": False}

    if _looks_like_nepal_symbol(normalized_symbol):
        for fetcher in (_fetch_sharebazaar_quote, _fetch_nepsestock_quote, _fetch_merolagani_quote, _fetch_sharesansar_quote):
            data = fetcher(normalized_symbol)
            if data:
                _cache[normalized_symbol] = CacheEntry(data=data, fetched_at=now)
                return {**data, "cached": False}

    data = _fetch_yfinance_quote(normalized_symbol)
    if data:
        _cache[normalized_symbol] = CacheEntry(data=data, fetched_at=now)
        return {**data, "cached": False}

    data = {
        "symbol": normalized_symbol,
        "current_price": 500.0,
        "open_price": 495.0,
        "high_price": 505.0,
        "low_price": 490.0,
        "previous_close": 492.0,
        "change_percent": 1.63,
        "volume": None,
        "data_source": "mock",
        "note": "Fallback demo price used because no live provider returned data.",
        "provider": PROVIDER,
    }
    _cache[normalized_symbol] = CacheEntry(data=data, fetched_at=now)
    return {**data, "cached": False}


def get_bulk_market_data(symbols: list[str]) -> dict:
    snapshots = [get_market_data(symbol) for symbol in symbols if symbol.strip()]
    return {
        "snapshots": snapshots,
        "provider": PROVIDER,
        "refresh_seconds": REFRESH_SECONDS,
    }


def get_symbol_catalog() -> dict:
    return SYMBOL_CATALOG


def get_chart_series(symbol: str, points: int = 30) -> dict:
    normalized_symbol = symbol.strip().upper()
    history = _fetch_chart_history(normalized_symbol, points=max(points, 10))
    if history.empty:
        snapshot = get_market_data(normalized_symbol)
        history = _build_flat_history(snapshot["current_price"], points=max(points, 10))

    records = []
    for index, row in history.tail(points).iterrows():
        records.append(
            {
                "time": str(index),
                "open": round(float(row["Open"]), 2),
                "high": round(float(row["High"]), 2),
                "low": round(float(row["Low"]), 2),
                "close": round(float(row["Close"]), 2),
                "volume": _safe_int(row.get("Volume")),
            }
        )

    return {
        "symbol": normalized_symbol,
        "points": records,
        "provider": get_market_data(normalized_symbol).get("provider", PROVIDER),
    }


def _looks_like_nepal_symbol(symbol: str) -> bool:
    return symbol.isalpha() and 2 <= len(symbol) <= 8


def _fetch_chart_history(symbol: str, points: int = 30) -> "pd.DataFrame":
    try:
        history = yf.Ticker(symbol).history(period="3mo", interval="1d")
        if not history.empty:
            return history.tail(points)
    except Exception:
        pass

    snapshot = get_market_data(symbol)
    return _build_synthetic_history_from_snapshot(symbol, snapshot["current_price"], points)


def _build_synthetic_history_from_snapshot(symbol: str, current_price: float, points: int):
    seed = sum(ord(char) for char in symbol)
    rng = __import__("numpy").random.default_rng(seed)
    closes = [current_price]
    for _ in range(points - 1):
        closes.append(max(1.0, closes[-1] * (1 + rng.normal(0, 0.01))))
    closes = list(reversed(closes))
    return _history_frame_from_closes(closes)


def _build_flat_history(current_price: float, points: int):
    closes = [current_price for _ in range(points)]
    return _history_frame_from_closes(closes)


def _history_frame_from_closes(closes: list[float]):
    import pandas as pd

    rows = []
    previous = closes[0]
    for close in closes:
        open_price = previous
        high_price = max(open_price, close) * 1.005
        low_price = min(open_price, close) * 0.995
        rows.append(
            {
                "Open": open_price,
                "High": high_price,
                "Low": low_price,
                "Close": close,
                "Volume": 100000,
            }
        )
        previous = close

    index = pd.date_range(end=pd.Timestamp.today().normalize(), periods=len(rows), freq="B")
    return pd.DataFrame(rows, index=index)


def _fetch_alpha_vantage_quote(symbol: str) -> dict | None:
    params = urllib.parse.urlencode(
        {
            "function": "GLOBAL_QUOTE",
            "symbol": symbol,
            "apikey": API_KEY,
        }
    )
    url = f"{ALPHA_VANTAGE_BASE_URL}?{params}"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None

    quote = payload.get("Global Quote") or {}
    price = _safe_float(quote.get("05. price"))
    if price is None:
        return None

    open_price = _safe_float(quote.get("02. open"))
    high_price = _safe_float(quote.get("03. high"))
    low_price = _safe_float(quote.get("04. low"))
    previous_close = _safe_float(quote.get("08. previous close"))
    change_percent = _safe_percent(quote.get("10. change percent"))
    volume = _safe_int(quote.get("06. volume"))
    return {
        "symbol": symbol,
        "current_price": price,
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "previous_close": previous_close,
        "change_percent": change_percent,
        "volume": volume,
        "data_source": "live" if change_percent is not None else "delayed",
        "provider": "alphavantage",
    }


def _fetch_yfinance_quote(symbol: str) -> dict | None:
    try:
        ticker = yf.Ticker(symbol)
        history = ticker.history(period="2d", interval="1d")
    except Exception:
        return None

    if history.empty:
        return None

    latest = history.iloc[-1]
    previous_close = float(history["Close"].iloc[-2]) if len(history) > 1 else float(latest["Close"])
    current_price = float(latest["Close"])
    change_percent = ((current_price - previous_close) / previous_close * 100) if previous_close else None
    return {
        "symbol": symbol,
        "current_price": round(current_price, 2),
        "open_price": round(float(latest["Open"]), 2),
        "high_price": round(float(latest["High"]), 2),
        "low_price": round(float(latest["Low"]), 2),
        "previous_close": round(previous_close, 2),
        "change_percent": round(change_percent, 2) if change_percent is not None else None,
        "volume": _safe_int(latest.get("Volume")),
        "data_source": "live",
        "provider": "yfinance",
    }


def _fetch_merolagani_quote(symbol: str) -> dict | None:
    params = urllib.parse.urlencode({"symbol": symbol})
    url = f"{MEROLAGANI_BASE_URL}?{params}"
    html = _fetch_text(url)
    if not html:
        return None

    market_price = _extract_float(html, r"Market Price\s+([0-9,]+\.\d+)")
    if market_price is None:
        return None

    change_percent = _extract_float(html, r"% Change\s+(-?[0-9,]+\.\d+)\s*%")
    previous_close = None
    open_price = None
    high_price = None
    low_price = None
    volume = _extract_float(html, r"30-Day Avg Volume\s+([0-9,]+\.\d+)")
    traded_on = _extract_text(html, r"Last Traded On\s+([0-9/:\s]+)")

    return {
        "symbol": symbol,
        "current_price": market_price,
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "previous_close": previous_close,
        "change_percent": change_percent,
        "volume": int(volume) if volume is not None else None,
        "data_source": "live",
        "provider": "merolagani",
        "last_traded_on": traded_on,
    }


def _fetch_sharesansar_quote(symbol: str) -> dict | None:
    url = f"{SHARESANSAR_BASE_URL}/{symbol}"
    html = _fetch_text(url)
    if not html:
        return None

    current_price = _extract_float(html, r"As on:\s*[0-9\-: ]+\s+([0-9,]+\.\d+)")
    if current_price is None:
        return None

    open_price = _extract_float(html, r"Open:\s*([0-9,]+\.\d+)")
    high_price = _extract_float(html, r"High:\s*([0-9,]+\.\d+)")
    low_price = _extract_float(html, r"Low:\s*([0-9,]+\.\d+)")
    volume = _extract_float(html, r"Volume:\s*([0-9,]+\.\d+)")
    change_percent = _extract_float(html, r"As on:\s*[0-9\-: ]+\s+[0-9,]+\.\d+\s+-?[0-9,]+\.\d+\s+(-?[0-9,]+\.\d+)\s*%")
    last_traded_on = _extract_text(html, r"As on:\s*([0-9\-: ]+)")
    previous_close = None
    if change_percent is not None and change_percent != -100:
        previous_close = round(current_price / (1 + (change_percent / 100)), 2)

    return {
        "symbol": symbol,
        "current_price": current_price,
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "previous_close": previous_close,
        "change_percent": change_percent,
        "volume": int(volume) if volume is not None else None,
        "data_source": "live",
        "provider": "sharesansar",
        "last_traded_on": last_traded_on,
    }


def _fetch_nepsestock_quote(symbol: str) -> dict | None:
    url = f"{NEPSE_STOCK_BASE_URL}/{symbol.lower()}"
    html = _fetch_text(url)
    if not html:
        return None

    current_price = _extract_float(html, r"Last Traded Price[^0-9]*([0-9,]+\.\d+)")
    if current_price is None:
        current_price = _extract_float(html, r"current-price[^>]*>\s*([0-9,]+\.\d+)")
    if current_price is None:
        return None

    open_price = _extract_float(html, r"Open[^0-9]*([0-9,]+\.\d+)")
    high_price = _extract_float(html, r"High[^0-9]*([0-9,]+\.\d+)")
    low_price = _extract_float(html, r"Low[^0-9]*([0-9,]+\.\d+)")
    volume = _extract_float(html, r"Volume[^0-9]*([0-9,]+(?:\.\d+)?)")
    change_percent = _extract_float(html, r"([+-]?[0-9,]+\.\d+)\s*%")
    last_traded_on = _extract_text(html, r"Last update:\s*([^<]+)")
    previous_close = None
    if change_percent is not None and change_percent != -100:
        previous_close = round(current_price / (1 + (change_percent / 100)), 2)

    return {
        "symbol": symbol,
        "current_price": current_price,
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "previous_close": previous_close,
        "change_percent": change_percent,
        "volume": int(volume) if volume is not None else None,
        "data_source": "live",
        "provider": "nepsestock",
        "last_traded_on": last_traded_on,
    }


def _fetch_twelve_data_quote(symbol: str) -> dict | None:
    params = urllib.parse.urlencode(
        {
            "symbol": symbol,
            "interval": "1day",
            "apikey": API_KEY,
        }
    )
    url = f"{TWELVE_DATA_BASE_URL}?{params}"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None

    if payload.get("code") or payload.get("status") == "error":
        return None

    price = _safe_float(payload.get("close") or payload.get("price"))
    if price is None:
        return None

    previous_close = _safe_float(payload.get("previous_close"))
    change_percent = _safe_percent(payload.get("percent_change"))
    return {
        "symbol": symbol,
        "current_price": price,
        "open_price": _safe_float(payload.get("open")),
        "high_price": _safe_float(payload.get("high")),
        "low_price": _safe_float(payload.get("low")),
        "previous_close": previous_close,
        "change_percent": change_percent,
        "volume": _safe_int(payload.get("volume")),
        "data_source": "live",
        "provider": "twelvedata",
    }


def _fetch_sharebazaar_quote(symbol: str) -> dict | None:
    params = urllib.parse.urlencode({"symbol": symbol})
    url = f"{SHAREBAZAAR_BASE_URL}?{params}"
    payload = _fetch_json(url)
    if not isinstance(payload, dict):
        return None

    price = _pick_numeric(payload, ["current_price", "price", "ltp", "last_price", "lastTradedPrice"])
    if price is None:
        return None

    previous_close = _pick_numeric(payload, ["previous_close", "previousClose", "prev_close", "close"])
    change_percent = _pick_numeric(payload, ["change_percent", "changePercentage", "percentageChange", "percent_change"])
    volume = _pick_numeric(payload, ["volume", "tradeVolume", "totalTradeQuantity"])
    last_updated = _pick_text(payload, ["last_updated", "lastUpdated", "timestamp", "as_of"])
    return {
        "symbol": symbol,
        "current_price": price,
        "open_price": _pick_numeric(payload, ["open", "open_price"]),
        "high_price": _pick_numeric(payload, ["high", "high_price"]),
        "low_price": _pick_numeric(payload, ["low", "low_price"]),
        "previous_close": previous_close,
        "change_percent": change_percent,
        "volume": int(volume) if volume is not None else None,
        "data_source": "live",
        "provider": "sharebazaar",
        "last_traded_on": last_updated,
    }


def _safe_float(value):
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _safe_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _safe_percent(value):
    if value is None:
        return None
    try:
        return round(float(str(value).replace("%", "").strip()), 2)
    except ValueError:
        return None


def _fetch_text(url: str) -> str | None:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if requests is not None:
        try:
            response = requests.get(url, headers=headers, timeout=15)
            if response.ok and response.text:
                return response.text
        except Exception:
            pass

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read().decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError):
        return None


def _fetch_json(url: str) -> dict | None:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
    }
    if requests is not None:
        try:
            response = requests.get(url, headers=headers, timeout=15)
            if response.ok:
                return response.json()
        except Exception:
            pass

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8", errors="ignore"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None


def _extract_float(text: str, pattern: str) -> float | None:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None
    return _safe_float(match.group(1).replace(",", ""))


def _extract_text(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None
    return " ".join(match.group(1).split())


def _pick_numeric(payload: dict, keys: list[str]) -> float | None:
    for key in keys:
        if key in payload:
            value = _safe_float(payload.get(key))
            if value is not None:
                return value
    return None


def _pick_text(payload: dict, keys: list[str]) -> str | None:
    for key in keys:
        value = payload.get(key)
        if value:
            return str(value)
    return None
