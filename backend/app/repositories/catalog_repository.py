"""Read-only, bound-parameter queries against the existing catalog schema."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.geo import LATITUDE, LONGITUDE, EARTH_RADIUS_M

DISTANCE = """2 * :radius * ASIN(SQRT(LEAST(1,
 POWER(SIN(RADIANS(r.latitude - :latitude) / 2), 2)
 + COS(RADIANS(:latitude)) * COS(RADIANS(r.latitude))
 * POWER(SIN(RADIANS(r.longitude - :longitude) / 2), 2))))"""
RESTAURANT_FIELDS = """r.restaurant_id, r.name, r.address, r.latitude,
 r.longitude, r.location_note, r.description, r.cover_image_path"""
SCORE = """CASE WHEN d.initial_score IS NOT NULL THEN
 (5 * d.initial_score + COALESCE(a.score_sum, 0)) * 1e0 / (5 + COALESCE(a.rating_count, 0))
 ELSE a.score_sum * 1e0 / NULLIF(a.rating_count, 0) END"""
DISH_FROM = """FROM dish d JOIN restaurant r ON r.restaurant_id=d.restaurant_id
 JOIN category c ON c.category_id=d.category_id
 LEFT JOIN (SELECT dish_id, SUM(score) score_sum, AVG(score) score_average,
 COUNT(rating_id) rating_count FROM dish_rating GROUP BY dish_id) a
 ON a.dish_id=d.dish_id"""
VISIBLE = "d.status='active' AND r.status='active'"
DISH_FIELDS = """d.dish_id, d.dish_name, d.description, d.price, d.image_path,
 d.initial_score, a.score_average user_score_average,
 COALESCE(a.rating_count, 0) user_rating_count,
 c.category_id, c.category_name, r.restaurant_id, r.name, r.address,
 r.latitude, r.longitude, r.cover_image_path"""


def escape_like(value: str) -> str:
    return '%' + value.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'


class CatalogRepository:
    def __init__(self, session: Session, user_id: int | None = None):
        self.session = session
        self.user_id = user_id

    def rows(self, sql, **params):
        return self.session.execute(text(sql), dict(
            radius=EARTH_RADIUS_M, latitude=LATITUDE, longitude=LONGITUDE,
            **params)).mappings().all()

    def dishes(self, *, channel='latest', page=1, page_size=20,
               category_id=None, dish_id=None, restaurant_id=None, keyword=None,
               all_items=False, favorite_list=False):
        where = [VISIBLE] if not favorite_list else ['df.user_id=:user_id']
        params = {}
        personal_fields = 'NULL my_score, FALSE is_favorited'
        joins = ''
        if self.user_id is not None:
            params['user_id'] = self.user_id
            personal_fields = 'mine.score my_score, (df.user_id IS NOT NULL) is_favorited'
            joins = ''' LEFT JOIN dish_rating mine ON mine.dish_id=d.dish_id AND mine.user_id=:user_id
                LEFT JOIN dish_favorite df ON df.dish_id=d.dish_id AND df.user_id=:user_id'''
        elif favorite_list:
            raise ValueError('Favorite lists require a user')
        for key, value, column in [('category_id', category_id, 'd.category_id'),
                                   ('dish_id', dish_id, 'd.dish_id'),
                                   ('restaurant_id', restaurant_id, 'd.restaurant_id')]:
            if value is not None:
                where.append(f'{column}=:{key}')
                params[key] = value
        if category_id is not None:
            where.append("c.status='active'")
        if keyword is not None:
            where.append("(d.dish_name LIKE :keyword ESCAPE '!' OR "
                         "(c.status='active' AND c.category_name LIKE :keyword ESCAPE '!'))")
            params['keyword'] = escape_like(keyword)
        source = DISH_FROM + joins + ' WHERE ' + ' AND '.join(where)
        fields = f'{DISH_FIELDS}, {SCORE} rating_score, {DISTANCE} distance_m, {personal_fields}'
        if channel == 'recommend':
            sql = (f'SELECT * FROM (SELECT {fields} {source} ORDER BY RAND() LIMIT 30) candidates '
                   'ORDER BY rating_score IS NULL, rating_score DESC, user_rating_count DESC, dish_id ASC')
            return self.rows(sql, **params), None
        orders = {'nearby': 'distance_m ASC, d.dish_id ASC',
                  'latest': 'd.created_at DESC, d.dish_id DESC',
                  'cheap': 'd.price IS NULL, d.price ASC, d.dish_id ASC',
                  'search': 'd.dish_name ASC, d.dish_id ASC',
                  'detail': 'd.dish_id ASC',
                  'favorites': 'df.created_at DESC, d.dish_id DESC'}
        total = self.rows('SELECT COUNT(*) total ' + source, **params)[0]['total']
        sql = f'SELECT {fields} {source} ORDER BY {orders[channel]}'
        if not all_items:
            sql += ' LIMIT :limit OFFSET :offset'
            params.update(limit=page_size, offset=(page-1)*page_size)
        return self.rows(sql, **params), total

    def restaurants(self, *, page=1, page_size=20, restaurant_id=None, keyword=None, favorite_list=False):
        where = "r.status='active'" if not favorite_list else 'f.user_id=:user_id'
        params = {}
        joins = ''
        personal_fields = 'FALSE is_favorited'
        if self.user_id is not None:
            params['user_id'] = self.user_id
            joins = ' LEFT JOIN favorite f ON f.restaurant_id=r.restaurant_id AND f.user_id=:user_id'
            personal_fields = '(f.user_id IS NOT NULL) is_favorited'
        elif favorite_list:
            raise ValueError('Favorite lists require a user')
        if restaurant_id is not None:
            where += ' AND r.restaurant_id=:restaurant_id'
            params['restaurant_id'] = restaurant_id
        if keyword is not None:
            where += " AND r.name LIKE :keyword ESCAPE '!'"
            params['keyword'] = escape_like(keyword)
        source = 'FROM restaurant r' + joins + ' WHERE ' + where
        total = self.rows('SELECT COUNT(*) total ' + source, **params)[0]['total']
        order = 'r.name ASC, r.restaurant_id ASC' if keyword is not None else 'distance_m ASC, r.restaurant_id ASC'
        if favorite_list:
            order = 'f.created_at DESC, r.restaurant_id DESC'
        rows = self.rows(f'SELECT {RESTAURANT_FIELDS}, {DISTANCE} distance_m, {personal_fields} {source} '
                         f'ORDER BY {order} LIMIT :limit OFFSET :offset',
                         **params, limit=page_size, offset=(page-1)*page_size)
        return rows, total

    def categories(self):
        return self.rows("SELECT category_id, category_name, description, sort_order "
                         "FROM category WHERE status='active' ORDER BY sort_order, category_id")
