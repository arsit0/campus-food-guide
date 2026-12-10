from dataclasses import dataclass
from hashlib import sha256
import re
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.security import auth_error
from app.db.session import get_db

PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
# Fixed, unassociated PHC hash of discarded random input; never an account or default password.
DUMMY_HASH = '$argon2id$v=19$m=65536,t=3,p=1$gwXq3f0FT4LvSPfo0+ajsQ$ol35zjgV2AapwJtMQjOu0LAYalDLhLLlFichtQOjCZU'
SESSION_SECONDS = 28800


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(phc: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(phc, password)
    except (VerificationError, InvalidHashError):
        return False


def generate_token() -> str:
    return 'adm_' + secrets.token_urlsafe(32)


def token_digest(token: str) -> bytes:
    return sha256(token.encode('utf-8')).digest()


def admin_bearer(request: Request) -> str:
    header = request.headers.get('authorization')
    if header is None:
        raise auth_error('AUTH_REQUIRED')
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        raise auth_error('AUTH_INVALID')
    token = parts[1]
    if not token.startswith('adm_'):
        raise auth_error('FORBIDDEN', 403)
    if re.fullmatch(r'adm_[A-Za-z0-9_-]{43}', token) is None:
        raise auth_error('AUTH_INVALID')
    return token


@dataclass(frozen=True)
class CurrentAdmin:
    user_id: int
    username: str
    session_hash: bytes

    def public_data(self):
        return dict(user_id=self.user_id, username=self.username, role='admin', status='active')


def get_current_admin(request: Request, session: Session = Depends(get_db)):
    """Use with Depends(..., scope='function') so commit precedes the response.

    Holds identity/session locks through the endpoint, serializing logout and revocation.
    Future admin endpoints must share this Session and must not commit early.
    """
    from app.services.admin_auth_service import AdminAuthService
    try:
        admin = AdminAuthService(session).authenticate(admin_bearer(request))
        yield admin
        session.commit()
    except Exception:
        session.rollback()
        raise
