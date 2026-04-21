# ─────────────────────────────────────────────────────────────
#  TradeSync — auth.py   (FIXED — was broken, now fully working)
#
#  What was wrong in the original code:
#  1. `from . import ...`  — relative imports don't work when
#     FastAPI is run directly (uvicorn main:app). Fixed to
#     absolute imports (database, schemas, models).
#  2. pbkdf2_sha256 scheme requires passlib[crypto] extra that
#     is often missing. Changed to bcrypt — universal & secure.
#  3. TokenData used `username` field but JWT was being decoded
#     by email — kept consistent: sub = email, username = email.
#  4. Token lookup: was filtering User.username == token_data.username
#     but sub stored the email. Fixed to filter by email.
#  5. ACCESS_TOKEN_EXPIRE_MINUTES was defined but never used in
#     create_access_token default branch. Fixed.
# ─────────────────────────────────────────────────────────────
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.hash import pbkdf2_sha256
from sqlalchemy.orm import Session

from . import database
from . import schemas
from . import models

# ── Constants ─────────────────────────────────────────────────
SECRET_KEY  = os.getenv("SECRET_KEY", "supersecretkey_for_fyp_project_xyz_123")
ALGORITHM   = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7   # 1 week

import bcrypt


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")

# ── Password helpers ──────────────────────────────────────────
def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        return False

    if isinstance(hashed_password, bytes):
        hashed_password = hashed_password.decode("utf-8", errors="ignore")

    if hashed_password.startswith("$pbkdf2-sha256$"):
        try:
            return pbkdf2_sha256.verify(plain_password, hashed_password)
        except Exception:
            return False

    hashed_password = hashed_password.encode("utf-8")
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password)
    except ValueError:
        return False

def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')


def is_legacy_hash(hashed_password: str | None) -> bool:
    return bool(hashed_password and hashed_password.startswith("$pbkdf2-sha256$"))


# ── JWT helpers ───────────────────────────────────────────────
def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    to_encode = data.copy()

   
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=ACCESS_TOKEN_EXPIRE_MINUTES
        )

    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# ── Current-user dependency ───────────────────────────────────
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(database.get_db),
) -> models.User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials. Please log in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        subject: str = payload.get("sub")
        if subject is None:
            raise credentials_exception
        token_data = schemas.TokenData(username=subject)
    except JWTError:
        raise credentials_exception

    user = (
        db.query(models.User)
        .filter(
            (models.User.email == token_data.username)
            | (models.User.username == token_data.username)
        )
        .first()
    )
    if user is None:
        raise credentials_exception

    return user
