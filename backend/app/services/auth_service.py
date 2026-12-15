import bcrypt
import jwt
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from app.config import (
    resolve_access_token_expire_minutes,
    resolve_jwt_algorithm,
    resolve_secret_key,
    validate_runtime_security,
)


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
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=expire_minutes)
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
