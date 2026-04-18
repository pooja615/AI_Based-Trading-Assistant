from pydantic import BaseModel, ConfigDict
from typing import List, Optional
import datetime

# --- User Schemas ---
class UserCreate(BaseModel):
    username: str
    email: Optional[str] = None
    password: str

class UserResponse(BaseModel):
    id: int
    username: str
    email: Optional[str] = None
    balance: float
    
    model_config = ConfigDict(from_attributes=True)

class ForgotPasswordRequest(BaseModel):
    username: str

class ForgotPasswordResponse(BaseModel):
    message: str
    reset_token: str
    expires_in_minutes: int

class ResetPasswordRequest(BaseModel):
    username: str
    reset_token: str
    new_password: str

# --- Token Schemas ---
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None

# --- Trade Schemas ---
class TradeRequest(BaseModel):
    symbol: str
    quantity: float
    # Price is fetched securely on backend, but we could allow a limit price in the future

class PortfolioItem(BaseModel):
    symbol: str
    quantity: float
    average_price: float
    current_price: Optional[float] = None
    profit_loss: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)

class TradeHistoryItem(BaseModel):
    id: int
    symbol: str
    trade_type: str
    quantity: float
    price: float
    timestamp: datetime.datetime
    total_value: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)

class WatchlistRequest(BaseModel):
    symbol: str


class WalletAdjustmentRequest(BaseModel):
    amount: float
    note: Optional[str] = None


class WalletTransactionItem(BaseModel):
    id: int
    transaction_type: str
    amount: float
    note: Optional[str] = None
    timestamp: datetime.datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationItem(BaseModel):
    id: int
    notification_type: str
    title: str
    message: str
    timestamp: datetime.datetime

    model_config = ConfigDict(from_attributes=True)
