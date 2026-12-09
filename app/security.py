import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Optional
from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.config import get_settings
from app.db import get_db, now_utc
from app.models import AuditLog, User, UserBusinessAccess, UserSession

ROLE_LEVELS = {
    "viewer": 1,
    "analyst": 2,
    "manager": 3,
    "owner": 4,
}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_hex, hash_hex = stored_hash.split("$", 2)
        if algo != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, user: User) -> str:
    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    sess = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=now_utc() + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(sess)
    db.commit()
    return raw_token


def write_audit_log(
    db: Session,
    action: str,
    detail: str = "",
    user: Optional[User] = None,
    business_id: Optional[int] = None,
) -> None:
    entry = AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else "system",
        business_id=business_id,
        action=action,
        detail=detail[:2000],
    )
    db.add(entry)
    db.commit()


def get_current_user(
    session_token: Optional[str] = Cookie(default=None, alias="agency_session"),
    db: Session = Depends(get_db),
) -> User:
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

    token_digest = hash_token(session_token)
    sess = db.query(UserSession).filter(UserSession.token_hash == token_digest).first()
    if not sess or sess.expires_at < now_utc():
        if sess:
            db.delete(sess)
            db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid.")

    user = db.query(User).filter(User.id == sess.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive.")
    return user


def require_role(user: User, min_role: str) -> None:
    if ROLE_LEVELS.get(user.role, 0) < ROLE_LEVELS.get(min_role, 99):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient global permissions.")


def get_accessible_business_ids(db: Session, user: User) -> Optional[list[int]]:
    if user.role == "owner":
        return None
    rows = db.query(UserBusinessAccess.business_id).filter(UserBusinessAccess.user_id == user.id).all()
    return [r[0] for r in rows]


def require_business_access(db: Session, user: User, business_id: int, min_role: str = "viewer") -> None:
    if user.role == "owner":
        return
    access = (
        db.query(UserBusinessAccess)
        .filter(UserBusinessAccess.user_id == user.id, UserBusinessAccess.business_id == business_id)
        .first()
    )
    if not access or ROLE_LEVELS.get(access.role, 0) < ROLE_LEVELS.get(min_role, 99):
        write_audit_log(
            db,
            action="unauthorized_business_access",
            detail=f"Blocked {user.username} from business_id={business_id} (required={min_role})",
            user=user,
            business_id=business_id,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied for this business workspace.")
