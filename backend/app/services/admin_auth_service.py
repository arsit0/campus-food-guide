from datetime import timedelta, timezone

from sqlalchemy.exc import IntegrityError

from app.core.admin_security import (CurrentAdmin, DUMMY_HASH, SESSION_SECONDS,
                                     generate_token, token_digest, hash_password, verify_password)
from app.core.security import auth_error
from app.repositories.admin_auth_repository import AdminAuthRepository


class AdminAlreadyExists(Exception):
    pass


class AdminNotFound(Exception):
    pass


class AdminAuthService:
    def __init__(self, session):
        self.session = session
        self.repo = AdminAuthRepository(session)

    def login(self, payload):
        password = payload.password.get_secret_value()
        try:
            user_id = self.repo.user_id_for_username(payload.username)
            identity = self.repo.lock_identity(user_id) if user_id is not None else None
            if identity is None:
                verify_password(DUMMY_HASH, password)
                raise auth_error('AUTH_INVALID')
            credential, user = identity
            now = self.repo.now()
            if credential.status != 'active' or user.status != 'active' or user.role != 'admin':
                self.repo.revoke_all_admin_sessions(user_id, now)
                self.session.commit()
                # Revoke durably before dummy verification, even if verification raises.
                verify_password(DUMMY_HASH, password)
                raise auth_error('AUTH_INVALID')
            if credential.locked_until is not None and credential.locked_until > now:
                verify_password(DUMMY_HASH, password)
                raise auth_error('AUTH_INVALID')
            if credential.locked_until is not None:
                credential.failed_login_attempts = 0
                credential.locked_until = None
            if not verify_password(credential.password_hash, password):
                credential.failed_login_attempts = min(5, credential.failed_login_attempts + 1)
                if credential.failed_login_attempts == 5:
                    credential.locked_until = now + timedelta(minutes=15)
                self.session.commit()  # Persist failure count before returning the unified error.
                raise auth_error('AUTH_INVALID')
            credential.failed_login_attempts = 0
            credential.locked_until = None
            credential.last_login_at = now
            token = generate_token()
            expiry = now + timedelta(seconds=SESSION_SECONDS)
            self.repo.add_session(token_digest(token), user_id, now, expiry)
            self.session.commit()
            return dict(access_token=token,token_type='Bearer',expires_in=SESSION_SECONDS,
                        expires_at=expiry.replace(tzinfo=timezone.utc).isoformat().replace('+00:00','Z'),
                        admin=dict(user_id=user_id,username=credential.username,role='admin'))
        except Exception:
            self.session.rollback()
            raise

    def authenticate(self, token):
        digest = token_digest(token)
        owner = self.repo.session_owner(digest)
        if owner is None:
            raise auth_error('AUTH_INVALID')
        identity = self.repo.lock_identity(owner)
        if identity is None:
            raise auth_error('AUTH_INVALID')
        credential, user = identity
        stored = self.repo.lock_session(digest)
        now = self.repo.now()
        if stored is None or stored.revoked_at is not None:
            raise auth_error('AUTH_INVALID')
        if stored.expires_at <= now:
            raise auth_error('AUTH_EXPIRED')
        if credential.status != 'active' or user.status != 'active' or user.role != 'admin':
            self.repo.revoke_all_admin_sessions(owner, now)
            self.session.commit()  # Revocation must survive the rejected request's rollback.
            if user.role != 'admin':
                raise auth_error('FORBIDDEN', 403)
            raise auth_error('ACCOUNT_DISABLED', 403)
        stored.last_used_at = now
        return CurrentAdmin(user_id=owner,username=credential.username,session_hash=digest)

    def logout(self, admin):
        # Already locked by authenticate; do not refresh away pending last_used_at.
        stored = self.session.get(self.repo.Session, admin.session_hash)
        stored.revoked_at = self.repo.now()

    def revoke_all_admin_sessions(self, user_id):
        try:
            if self.repo.lock_identity(user_id) is not None:
                self.repo.revoke_all_admin_sessions(user_id, self.repo.now())
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def set_admin_access(self, user_id: int, scope: str, *, enabled: bool):
        """Operator-only transition for an existing credential-backed identity."""
        if scope not in ('credential', 'account', 'role') or type(enabled) is not bool:
            raise ValueError('Invalid administrator access change')
        try:
            identity = self.repo.lock_identity(user_id)
            if identity is None:
                raise AdminNotFound()
            credential, user = identity
            if scope == 'role':
                user.role = 'admin' if enabled else 'user'
            else:
                target = credential if scope == 'credential' else user
                target.status = 'active' if enabled else 'disabled'
            # The service uses autoflush=False. Persist state before taking session
            # locks, but never commit a state change separately from revocation.
            changed = self.session.is_modified(credential) or self.session.is_modified(user)
            self.session.flush()
            if not enabled or changed:
                # Also invalidate legacy sessions when restoring an inactive identity.
                self.repo.revoke_all_admin_sessions(user_id, self.repo.now())
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def initialize_admin(self, payload):
        phc = hash_password(payload.password.get_secret_value())
        try:
            user = self.repo.User(openid=None,role='admin',status='active')
            self.session.add(user)
            self.session.flush()
            self.session.add(self.repo.Credential(user_id=user.user_id,username=payload.username,
                             password_hash=phc,status='active',failed_login_attempts=0))
            self.session.commit()
            return user.user_id
        except IntegrityError as error:
            self.session.rollback()
            if error.orig.args and error.orig.args[0] == 1062:
                raise AdminAlreadyExists() from None
            raise
        except Exception:
            self.session.rollback()
            raise
