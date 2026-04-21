import secrets
import re
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from . import auth, database, models, schemas
from .market_service import (
    get_bulk_market_data,
    get_chart_series,
    get_market_data as fetch_market_data,
    get_symbol_catalog,
)

app = FastAPI(title="AI Trading Assistant Backend")

RESET_TOKEN_EXPIRY_MINUTES = 15
REGISTER_OTP_EXPIRY_MINUTES = 10
register_otp_store: dict[str, dict] = {}


def ensure_schema_updates() -> None:
    models.Base.metadata.create_all(bind=database.engine)
    inspector = inspect(database.engine)
    user_columns = {column["name"] for column in inspector.get_columns("users")}

    statements = []
    if "full_name" not in user_columns:
        statements.append("ALTER TABLE users ADD COLUMN full_name VARCHAR(120)")
    if "email" not in user_columns:
        statements.append("ALTER TABLE users ADD COLUMN email VARCHAR(255)")
    if "phone" not in user_columns:
        statements.append("ALTER TABLE users ADD COLUMN phone VARCHAR(20)")
    if "reset_token" not in user_columns:
        statements.append("ALTER TABLE users ADD COLUMN reset_token VARCHAR(32)")
    if "reset_token_expiry" not in user_columns:
        statements.append("ALTER TABLE users ADD COLUMN reset_token_expiry TIMESTAMP")
    wallet_columns = {column["name"] for column in inspector.get_columns("wallet_transactions")} if "wallet_transactions" in inspector.get_table_names() else set()
    if "provider" not in wallet_columns:
        statements.append("ALTER TABLE wallet_transactions ADD COLUMN provider VARCHAR(30)")

    if not statements:
        models.Base.metadata.create_all(bind=database.engine)
        return

    with database.engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    models.Base.metadata.create_all(bind=database.engine)


ensure_schema_updates()


def get_user_by_username(db: Session, username: str):
    return db.query(models.User).filter(models.User.username == username.strip()).first()


def get_user_by_identifier(db: Session, identifier: str):
    normalized = identifier.strip()
    return (
        db.query(models.User)
        .filter(
            (models.User.username == normalized)
            | (models.User.email == normalized.lower())
            | (models.User.phone == normalized)
        )
        .first()
    )


def generate_unique_username(db: Session, full_name: str, email: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "", email.split("@")[0].lower()) or re.sub(r"[^a-z0-9]+", "", full_name.lower())
    base = (base or "user")[:24]
    candidate = base
    suffix = 1
    while db.query(models.User).filter(models.User.username == candidate).first():
        candidate = f"{base}{suffix}"
        suffix += 1
    return candidate


def get_portfolio_payload(current_user: models.User, db: Session):
    items = db.query(models.Portfolio).filter(models.Portfolio.user_id == current_user.id).all()
    result = []
    for item in items:
        market_data = fetch_market_data(item.symbol)
        current_price = market_data["current_price"]
        pnl = (current_price - item.average_price) * item.quantity
        result.append(
            {
                "symbol": item.symbol,
                "quantity": item.quantity,
                "average_price": item.average_price,
                "current_price": current_price,
                "profit_loss": round(pnl, 2),
            }
        )
    return result


def add_wallet_transaction(
    db: Session,
    user_id: int,
    transaction_type: str,
    amount: float,
    note: str | None = None,
    provider: str | None = None,
):
    db.add(
        models.WalletTransaction(
            user_id=user_id,
            transaction_type=transaction_type,
            provider=provider,
            amount=amount,
            note=note,
        )
    )


def add_notification(db: Session, user_id: int, notification_type: str, title: str, message: str):
    db.add(
        models.Notification(
            user_id=user_id,
            notification_type=notification_type,
            title=title,
            message=message,
        )
    )


@app.post("/register/request-otp", response_model=schemas.OtpResponse)
def request_register_otp(payload: schemas.OtpRequest, db: Session = Depends(database.get_db)):
    email = payload.email.strip().lower()
    phone = payload.phone.strip()
    full_name = payload.full_name.strip()

    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if db.query(models.User).filter(models.User.phone == phone).first():
        raise HTTPException(status_code=400, detail="Phone number already registered")

    otp_code = f"{secrets.randbelow(900000) + 100000}"
    register_otp_store[email] = {
        "phone": phone,
        "full_name": full_name,
        "otp_code": otp_code,
        "expires_at": datetime.utcnow() + timedelta(minutes=REGISTER_OTP_EXPIRY_MINUTES),
    }
    return {
        "message": "Demo OTP generated successfully. Use this code to complete registration.",
        "otp_code": otp_code,
        "expires_in_minutes": REGISTER_OTP_EXPIRY_MINUTES,
    }


def build_wallet_receipt_pdf(transaction: dict, username: str, balance: float) -> bytes:
    issued_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "NexusTrade Wallet Receipt",
        "",
        f"Receipt ID: WLT-{transaction['id']}",
        f"User: {username}",
        f"Transaction Type: {transaction['transaction_type']}",
        f"Provider: {transaction.get('provider') or 'Wallet'}",
        f"Amount: Rs. {transaction['amount']:,.2f}",
        f"Note: {transaction.get('note') or 'N/A'}",
        f"Transaction Time: {transaction['timestamp']}",
        f"Available Balance: Rs. {balance:,.2f}",
        f"Issued At: {issued_at}",
        "",
        "Educational demo wallet receipt generated by NexusTrade.",
    ]
    text_commands = []
    y_position = 770
    for line in lines:
        safe_line = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_commands.append(f"1 0 0 1 50 {y_position} Tm ({safe_line}) Tj")
        y_position -= 24
    content = "BT /F1 12 Tf " + " ".join(text_commands) + " ET"
    objects = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        "4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(content)} >> stream\n{content}\nendstream endobj\n",
    ]
    pdf_parts = ["%PDF-1.4\n"]
    offsets = [0]
    current_length = len(pdf_parts[0].encode("latin-1"))
    for obj in objects:
        offsets.append(current_length)
        pdf_parts.append(obj)
        current_length += len(obj.encode("latin-1"))
    xref_offset = current_length
    xref = ["xref\n0 6\n", "0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref.append(f"{offset:010d} 00000 n \n")
    trailer = "trailer << /Root 1 0 R /Size 6 >>\n"
    startxref = f"startxref\n{xref_offset}\n%%EOF"
    pdf_parts.extend(xref)
    pdf_parts.append(trailer)
    pdf_parts.append(startxref)
    return "".join(pdf_parts).encode("latin-1", errors="ignore")


@app.post("/register", response_model=schemas.Token)
def register_user(user: schemas.UserCreate, db: Session = Depends(database.get_db)):
    normalized_email = user.email.strip().lower()
    full_name = user.full_name.strip()
    normalized_phone = user.phone.strip() if user.phone else ""

    if not full_name:
        raise HTTPException(status_code=400, detail="Full name is required")
    if not normalized_email or not re.fullmatch(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", normalized_email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address")
    if len(user.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters long")

    if db.query(models.User).filter(models.User.email == normalized_email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if normalized_phone and db.query(models.User).filter(models.User.phone == normalized_phone).first():
        raise HTTPException(status_code=400, detail="Phone number already registered")

    username = generate_unique_username(db, full_name, normalized_email)

    new_user = models.User(
        full_name=full_name,
        username=username,
        email=normalized_email,
        phone=normalized_phone or None,
        hashed_password=auth.get_password_hash(user.password),
        balance=100000.0,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    add_wallet_transaction(db, new_user.id, "INITIAL_BALANCE", 100000.0, "Demo account opened")
    add_notification(
        db,
        new_user.id,
        "System",
        "Account Ready",
        "Your account was created successfully and the demo balance of Rs. 1,00,000 is ready.",
    )
    db.commit()

    access_token_expires = timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = auth.create_access_token(
        data={"sub": new_user.email or new_user.username},
        expires_delta=access_token_expires,
    )
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/login", response_model=schemas.Token)
def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(database.get_db),
):
    user = get_user_by_identifier(db, form_data.username)
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email, phone, username, or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if auth.is_legacy_hash(user.hashed_password):
        user.hashed_password = auth.get_password_hash(form_data.password)
        db.commit()

    access_token_expires = timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = auth.create_access_token(
        data={"sub": user.email or user.username},
        expires_delta=access_token_expires,
    )
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/forgot-password", response_model=schemas.ForgotPasswordResponse)
def forgot_password(
    payload: schemas.ForgotPasswordRequest,
    db: Session = Depends(database.get_db),
):
    user = get_user_by_identifier(db, payload.identifier)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    reset_token = secrets.token_hex(3).upper()
    user.reset_token = reset_token
    user.reset_token_expiry = datetime.utcnow() + timedelta(minutes=RESET_TOKEN_EXPIRY_MINUTES)
    db.commit()

    return {
        "message": "Password reset code generated for demo mode.",
        "reset_token": reset_token,
        "expires_in_minutes": RESET_TOKEN_EXPIRY_MINUTES,
    }


@app.post("/reset-password")
def reset_password(
    payload: schemas.ResetPasswordRequest,
    db: Session = Depends(database.get_db),
):
    user = get_user_by_identifier(db, payload.identifier)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not user.reset_token or not user.reset_token_expiry:
        raise HTTPException(status_code=400, detail="No reset request found for this user")

    if user.reset_token != payload.reset_token.strip().upper():
        raise HTTPException(status_code=400, detail="Invalid reset code")

    if user.reset_token_expiry < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Reset code expired")

    user.hashed_password = auth.get_password_hash(payload.new_password)
    user.reset_token = None
    user.reset_token_expiry = None
    db.commit()
    return {"message": "Password reset successful. Please log in with your new password."}


@app.get("/me", response_model=schemas.UserResponse)
@app.get("/users/me", response_model=schemas.UserResponse)
def read_users_me(current_user: models.User = Depends(auth.get_current_user)):
    return current_user


@app.post("/market/bulk")
def get_bulk_quotes(symbols: list[str]):
    return get_bulk_market_data(symbols)


@app.get("/market/catalog")
@app.get("/market-meta/catalog")
def market_catalog():
    return get_symbol_catalog()


@app.get("/market/chart/{symbol}")
@app.get("/market-meta/chart/{symbol}")
def market_chart(symbol: str, points: int = 30):
    return get_chart_series(symbol, points=points)


@app.get("/market/{symbol}")
def get_market_data(symbol: str):
    return fetch_market_data(symbol)


@app.post("/buy")
@app.post("/trade/buy")
def buy_asset(
    trade: schemas.TradeRequest,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    if trade.quantity < 10:
        raise HTTPException(status_code=400, detail="Minimum buy quantity is 10")

    market_data = fetch_market_data(trade.symbol)
    price = market_data["current_price"]
    total_cost = price * trade.quantity

    if current_user.balance < total_cost:
        raise HTTPException(status_code=400, detail="Insufficient funds")

    current_user.balance -= total_cost

    portfolio_entry = (
        db.query(models.Portfolio)
        .filter(
            models.Portfolio.user_id == current_user.id,
            models.Portfolio.symbol == trade.symbol.strip().upper(),
        )
        .first()
    )

    if portfolio_entry:
        new_qty = portfolio_entry.quantity + trade.quantity
        new_avg = ((portfolio_entry.average_price * portfolio_entry.quantity) + total_cost) / new_qty
        portfolio_entry.quantity = new_qty
        portfolio_entry.average_price = new_avg
    else:
        db.add(
            models.Portfolio(
                user_id=current_user.id,
                symbol=trade.symbol.strip().upper(),
                quantity=trade.quantity,
                average_price=price,
            )
        )

    db.add(
        models.TradeHistory(
            user_id=current_user.id,
            symbol=trade.symbol.strip().upper(),
            trade_type="BUY",
            quantity=trade.quantity,
            price=price,
        )
    )
    add_wallet_transaction(
        db,
        current_user.id,
        "BUY",
        total_cost,
        f"Bought {trade.quantity} of {trade.symbol.strip().upper()}",
    )
    add_notification(
        db,
        current_user.id,
        "Trade",
        "Buy Executed",
        f"Bought {trade.quantity} units of {trade.symbol.strip().upper()} at Rs. {price:,.2f}.",
    )
    db.commit()
    db.refresh(current_user)

    return {"message": "Purchase successful", "balance": current_user.balance}


@app.post("/sell")
@app.post("/trade/sell")
def sell_asset(
    trade: schemas.TradeRequest,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    if trade.quantity < 10:
        raise HTTPException(status_code=400, detail="Minimum sell quantity is 10")

    normalized_symbol = trade.symbol.strip().upper()
    portfolio_entry = (
        db.query(models.Portfolio)
        .filter(
            models.Portfolio.user_id == current_user.id,
            models.Portfolio.symbol == normalized_symbol,
        )
        .first()
    )

    if not portfolio_entry or portfolio_entry.quantity < trade.quantity:
        raise HTTPException(status_code=400, detail="Insufficient quantity to sell")

    market_data = fetch_market_data(normalized_symbol)
    price = market_data["current_price"]
    total_earned = price * trade.quantity

    current_user.balance += total_earned
    portfolio_entry.quantity -= trade.quantity

    if portfolio_entry.quantity == 0:
        db.delete(portfolio_entry)

    db.add(
        models.TradeHistory(
            user_id=current_user.id,
            symbol=normalized_symbol,
            trade_type="SELL",
            quantity=trade.quantity,
            price=price,
        )
    )
    add_wallet_transaction(
        db,
        current_user.id,
        "SELL",
        total_earned,
        f"Sold {trade.quantity} of {normalized_symbol}",
    )
    add_notification(
        db,
        current_user.id,
        "Trade",
        "Sell Executed",
        f"Sold {trade.quantity} units of {normalized_symbol} at Rs. {price:,.2f}.",
    )
    db.commit()
    db.refresh(current_user)

    return {"message": "Sale successful", "balance": current_user.balance}


@app.get("/wallet")
def get_wallet(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    transaction_rows = (
        db.query(models.WalletTransaction)
        .filter(models.WalletTransaction.user_id == current_user.id)
        .order_by(models.WalletTransaction.timestamp.desc())
        .all()
    )
    transactions = [
        {
            "id": item.id,
            "transaction_type": item.transaction_type,
            "provider": item.provider,
            "amount": item.amount,
            "note": item.note,
            "timestamp": item.timestamp,
        }
        for item in transaction_rows
    ]
    return {
        "balance": current_user.balance,
        "transactions": transactions,
    }


@app.post("/wallet/deposit")
def wallet_deposit(
    payload: schemas.WalletAdjustmentRequest,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="Deposit amount must be greater than zero")
    provider = (payload.provider or "Wallet").strip()
    current_user.balance += payload.amount
    add_wallet_transaction(
        db,
        current_user.id,
        "DEPOSIT",
        payload.amount,
        payload.note or f"{provider} wallet top-up",
        provider=provider,
    )
    add_notification(
        db,
        current_user.id,
        "Wallet",
        f"{provider} Deposit Completed",
        f"Rs. {payload.amount:,.2f} was added to your wallet via {provider}.",
    )
    db.commit()
    db.refresh(current_user)
    return {"message": "Deposit completed", "balance": current_user.balance}


@app.post("/wallet/withdraw")
def wallet_withdraw(
    payload: schemas.WalletAdjustmentRequest,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="Withdrawal amount must be greater than zero")
    if current_user.balance < payload.amount:
        raise HTTPException(status_code=400, detail="Insufficient balance")
    provider = (payload.provider or "Wallet").strip()
    current_user.balance -= payload.amount
    add_wallet_transaction(
        db,
        current_user.id,
        "WITHDRAW",
        payload.amount,
        payload.note or f"{provider} wallet withdrawal",
        provider=provider,
    )
    add_notification(
        db,
        current_user.id,
        "Wallet",
        f"{provider} Withdrawal Completed",
        f"Rs. {payload.amount:,.2f} was withdrawn from your wallet via {provider}.",
    )
    db.commit()
    db.refresh(current_user)
    return {"message": "Withdrawal completed", "balance": current_user.balance}


@app.post("/wallet/reset")
def wallet_reset(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    current_user.balance = 100000.0
    add_wallet_transaction(db, current_user.id, "RESET", 100000.0, "Demo balance reset")
    add_notification(
        db,
        current_user.id,
        "Wallet",
        "Wallet Reset",
        "Your demo wallet was reset to Rs. 1,00,000.",
    )
    db.commit()
    db.refresh(current_user)
    return {"message": "Demo wallet reset to Rs. 1,00,000", "balance": current_user.balance}


@app.get("/wallet/receipt/{transaction_id}")
def wallet_receipt(
    transaction_id: int,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    transaction = (
        db.query(models.WalletTransaction)
        .filter(
            models.WalletTransaction.id == transaction_id,
            models.WalletTransaction.user_id == current_user.id,
        )
        .first()
    )
    if not transaction:
        raise HTTPException(status_code=404, detail="Wallet transaction not found")

    pdf_bytes = build_wallet_receipt_pdf(
        {
            "id": transaction.id,
            "transaction_type": transaction.transaction_type,
            "provider": transaction.provider,
            "amount": transaction.amount,
            "note": transaction.note,
            "timestamp": transaction.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        },
        username=current_user.username,
        balance=current_user.balance,
    )
    filename = f"wallet-receipt-{transaction.id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/portfolio")
def get_portfolio(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    return get_portfolio_payload(current_user, db)


@app.get("/history", response_model=list[schemas.TradeHistoryItem])
@app.get("/trade/history", response_model=list[schemas.TradeHistoryItem])
def get_history(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    history = (
        db.query(models.TradeHistory)
        .filter(models.TradeHistory.user_id == current_user.id)
        .order_by(models.TradeHistory.timestamp.desc())
        .all()
    )
    response = []
    for item in history:
        response.append(
            {
                "id": item.id,
                "symbol": item.symbol,
                "trade_type": item.trade_type,
                "quantity": item.quantity,
                "price": item.price,
                "timestamp": item.timestamp,
                "total_value": round(item.quantity * item.price, 2),
            }
        )
    return response


@app.get("/watchlist")
def get_watchlist(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    items = db.query(models.Watchlist).filter(models.Watchlist.user_id == current_user.id).all()
    response = []
    for item in items:
        market_data = fetch_market_data(item.symbol)
        response.append(
            {
                "id": item.id,
                "symbol": item.symbol,
                "current_price": market_data["current_price"],
            }
        )
    return response


@app.post("/watchlist")
def add_watchlist(
    req: schemas.WatchlistRequest,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    normalized_symbol = req.symbol.strip().upper()
    exists = (
        db.query(models.Watchlist)
        .filter(
            models.Watchlist.user_id == current_user.id,
            models.Watchlist.symbol == normalized_symbol,
        )
        .first()
    )
    if exists:
        raise HTTPException(status_code=400, detail="Already in watchlist")

    db.add(models.Watchlist(user_id=current_user.id, symbol=normalized_symbol))
    db.commit()
    return {"message": "Added to watchlist"}


@app.delete("/watchlist/{item_identifier}")
def remove_watchlist(
    item_identifier: str,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    query = db.query(models.Watchlist).filter(models.Watchlist.user_id == current_user.id)
    if item_identifier.isdigit():
        item = query.filter(models.Watchlist.id == int(item_identifier)).first()
    else:
        item = query.filter(models.Watchlist.symbol == item_identifier.strip().upper()).first()

    if not item:
        raise HTTPException(status_code=404, detail="Watchlist item not found")

    db.delete(item)
    db.commit()
    return {"message": "Removed from watchlist"}


@app.get("/notifications")
def get_notifications(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db),
):
    stored = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == current_user.id)
        .order_by(models.Notification.timestamp.desc())
        .limit(20)
        .all()
    )

    symbols = []
    portfolio_symbols = [item.symbol for item in current_user.portfolio]
    watchlist_symbols = [item.symbol for item in current_user.watchlist]
    for symbol in portfolio_symbols + watchlist_symbols + ["NABIL", "NTC", "GBIME"]:
        if symbol not in symbols:
            symbols.append(symbol)
    symbols = symbols[:3]

    signal_notifications = []
    from .ml_service import get_trend_prediction

    for index, symbol in enumerate(symbols, start=1):
        signal = get_trend_prediction(symbol)
        signal_notifications.append(
            {
                "id": 100000 + index,
                "notification_type": "Signal",
                "title": f"{signal['suggestion']} Signal",
                "message": f"{symbol}: {signal['reason']}",
                "timestamp": datetime.utcnow(),
            }
        )

    response = [
        {
            "id": item.id,
            "notification_type": item.notification_type,
            "title": item.title,
            "message": item.message,
            "timestamp": item.timestamp,
        }
        for item in stored
    ]
    response.extend(signal_notifications)
    response.sort(key=lambda item: item["timestamp"], reverse=True)
    return response[:20]


@app.post("/ai/chat")
async def ai_chat(
    message: str = Form(...),
    file: UploadFile | None = File(default=None),
    voice_note: UploadFile | None = File(default=None),
    current_user: models.User = Depends(auth.get_current_user),
):
    from .ml_service import execute_claude_query

    _ = current_user.username
    file_bytes = None
    media_type = None
    if file:
        file_bytes = await file.read()
        media_type = file.content_type

    audio_attached = voice_note is not None

    response = execute_claude_query(message, file_bytes, media_type, audio_attached=audio_attached)
    return {"reply": response}


@app.get("/ai/prediction/{symbol}")
def ai_prediction(symbol: str):
    from .ml_service import get_trend_prediction

    return get_trend_prediction(symbol.strip().upper())


@app.post("/ai/predictions")
def ai_predictions(symbols: list[str]):
    from .ml_service import get_multi_symbol_predictions

    return get_multi_symbol_predictions(symbols)
