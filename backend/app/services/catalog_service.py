from decimal import Decimal

from app.core.errors import APIError


def numeric(value):
    return float(value) if isinstance(value, Decimal) else value


def restaurant(row):
    fields = ('restaurant_id', 'name', 'address', 'latitude', 'longitude',
              'location_note', 'description', 'cover_image_path', 'distance_m')
    return {**{key: numeric(row[key]) for key in fields}, 'is_favorited': bool(row.get('is_favorited', False))}


def dish(row):
    fields = ('dish_id', 'dish_name', 'description', 'price', 'image_path',
              'initial_score', 'user_score_average', 'user_rating_count', 'rating_score')
    summary = ('restaurant_id', 'name', 'address', 'latitude', 'longitude',
               'cover_image_path', 'distance_m')
    return {**{key: numeric(row[key]) for key in fields},
            'my_score': numeric(row.get('my_score')), 'is_favorited': bool(row.get('is_favorited', False)),
            'category': {key: row[key] for key in ('category_id', 'category_name')},
            'restaurant': {key: numeric(row[key]) for key in summary}}


def require_item(rows):
    if not rows:
        raise APIError(status_code=404, code='NOT_FOUND', message='资源不存在')
    return rows[0]
