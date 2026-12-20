import bcrypt
import hashlib
import jwt
import secrets
from datetime import datetime, timedelta, timezone
from app.utils_time import utc_now
from typing import Optional, Dict, Any, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.config import (
    resolve_access_token_expire_minutes,
    resolve_jwt_algorithm,
    resolve_refresh_token_expire_days,
    resolve_secret_key,
    validate_runtime_security,
)
from app.models.user import RefreshToken


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    validate_runtime_security(check_cors=False)
    secret_key = resolve_secret_key()
    algorithm = resolve_jwt_algorithm()
    expire_minutes = resolve_access_token_expire_minutes()

    to_encode = data.copy()
    if expires_delta:
        expire = utc_now() + expires_delta
    else:
        expire = utc_now() + timedelta(minutes=expire_minutes)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, secret_key, algorithm=algorithm)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    validate_runtime_security(check_cors=False)
    secret_key = resolve_secret_key()
    algorithm = resolve_jwt_algorithm()
    try:
        payload = jwt.decode(token, secret_key, algorithms=[algorithm])
        return payload
    except jwt.PyJWTError:
        return None


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def issue_refresh_token(
    db: Session,
    user_id: int,
    user_agent: Optional[str] = None,
) -> Tuple[str, RefreshToken]:
    now = _utc_now_naive()
    days = resolve_refresh_token_expire_days()
    raw_token = secrets.token_urlsafe(48)
    row = RefreshToken(
        user_id=user_id,
        token_hash=hash_refresh_token(raw_token),
        expires_at=now + timedelta(days=days),
        created_at=now,
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(row)
    db.flush()
    return raw_token, row


def revoke_all_user_refresh_tokens(db: Session, user_id: int) -> int:
    now = _utc_now_naive()
    updated = (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": now}, synchronize_session="fetch")
    )
    return int(updated or 0)


def revoke_refresh_token(db: Session, raw_token: Optional[str]) -> bool:
    if not raw_token or not raw_token.strip():
        return False
    token_hash = hash_refresh_token(raw_token)
    row = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == token_hash, RefreshToken.revoked_at.is_(None))
        .first()
    )
    if not row:
        return False
    row.revoked_at = _utc_now_naive()
    db.commit()
    return True


def rotate_refresh_token(
    db: Session,
    raw_token: Optional[str],
    user_agent: Optional[str] = None,
) -> Tuple[int, str, RefreshToken]:
    if not raw_token or not raw_token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token",
        )
    token_hash = hash_refresh_token(raw_token)
    existing = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == token_hash)
        .with_for_update()
        .first()
    )
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )
    now = _utc_now_naive()
    if existing.revoked_at is not None:
        # Refresh token reuse detected -> revoke all active sessions for safety
        revoke_all_user_refresh_tokens(db, existing.user_id)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token revoked or already used",
        )
    if existing.expires_at <= now:
        existing.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    existing.revoked_at = now
    new_raw, new_row = issue_refresh_token(db, existing.user_id, user_agent=user_agent)
    return existing.user_id, new_raw, new_row
