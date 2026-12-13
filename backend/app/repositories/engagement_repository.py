"""Parameterized writes to existing rating/favorite tables only."""
from sqlalchemy import select, text

from app.core.security import check_user
from app.db.models import get_user_model
from app.services.catalog_service import require_item


class EngagementRepository:
    def __init__(self, session):
        self.session = session

    def require_user(self, user_id):
        # Authentication may have established an older REPEATABLE READ snapshot.
        # Refresh even a cached entity and hold a shared identity lock until commit.
        user = get_user_model(self.session.get_bind().engine)
        current = self.session.scalar(select(user).where(user.user_id == user_id)
                                      .with_for_update(read=True)
                                      .execution_options(populate_existing=True))
        return check_user(current)

    def require_target(self, kind, target_id, *, active):
        if kind == 'dish':
            sql = 'SELECT d.dish_id FROM dish d JOIN restaurant r ON r.restaurant_id=d.restaurant_id WHERE d.dish_id=:target_id'
            if active:
                sql += " AND d.status='active' AND r.status='active'"
        elif kind == 'restaurant':
            sql = 'SELECT r.restaurant_id FROM restaurant r WHERE r.restaurant_id=:target_id'
            if active:
                sql += " AND r.status='active'"
        else:
            raise ValueError('Unsupported engagement target')
        # Hold visibility stable until the write commits, without serializing readers.
        require_item(self.session.execute(text(sql + ' FOR SHARE'), {'target_id':target_id}).all())

    def write_rating(self, user_id, dish_id, score):
        self.session.execute(text('''INSERT INTO dish_rating (user_id,dish_id,score)
            VALUES (:user_id,:dish_id,:score) ON DUPLICATE KEY UPDATE score=:score'''),
            dict(user_id=user_id,dish_id=dish_id,score=score))

    def write_favorite(self, kind, user_id, target_id, enabled):
        table, column = {'restaurant':('favorite','restaurant_id'), 'dish':('dish_favorite','dish_id')}[kind]
        if enabled:
            sql = f'''INSERT INTO {table} (user_id,{column}) VALUES (:user_id,:target_id)
                ON DUPLICATE KEY UPDATE user_id=:user_id'''
        else:
            sql = f'DELETE FROM {table} WHERE user_id=:user_id AND {column}=:target_id'
        self.session.execute(text(sql),dict(user_id=user_id,target_id=target_id))
