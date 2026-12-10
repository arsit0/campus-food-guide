from sqlalchemy import select, update, func

from app.db.models import get_existing_models


class AdminAuthRepository:
    def __init__(self, session):
        self.session = session
        models = get_existing_models(session.get_bind().engine).by_table
        self.User = models['app_user']
        self.Credential = models['admin_credential']
        self.Session = models['admin_session']

    def now(self):
        # Read after acquiring locks, so lock waits do not shorten expiry/lockout periods.
        return self.session.scalar(select(func.utc_timestamp()))

    def user_id_for_username(self, username):
        return self.session.scalar(select(self.Credential.user_id).where(self.Credential.username == username))

    def lock_identity(self, user_id):
        query = (select(self.Credential, self.User)
                 .join(self.User, self.User.user_id == self.Credential.user_id)
                 .where(self.Credential.user_id == user_id).with_for_update()
                 .execution_options(populate_existing=True))
        return self.session.execute(query).first()

    def session_owner(self, digest):
        return self.session.scalar(select(self.Session.admin_user_id).where(self.Session.token_hash == digest))

    def lock_session(self, digest):
        return self.session.scalar(select(self.Session).where(self.Session.token_hash == digest)
                                   .with_for_update().execution_options(populate_existing=True))

    def revoke_all_admin_sessions(self, user_id, now):
        # Caller holds the identity lock: shared lock order is identity -> sessions.
        self.session.execute(update(self.Session).where(self.Session.admin_user_id == user_id,
                             self.Session.revoked_at.is_(None)).values(revoked_at=now))

    def add_session(self, digest, user_id, now, expires):
        self.session.add(self.Session(token_hash=digest,admin_user_id=user_id,
                                      created_at=now,expires_at=expires))
