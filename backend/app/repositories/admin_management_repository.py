from sqlalchemy import func, select

from app.db.models import get_existing_models


class AdminManagementRepository:
    def __init__(self, session):
        self.session = session
        models = get_existing_models(session.get_bind().engine).by_table
        self.Restaurant = models['restaurant']
        self.Dish = models['dish']
        self.Category = models['category']

    def _list(self, model, primary_key, filters, page, page_size):
        total = self.session.scalar(select(func.count()).select_from(model).where(*filters))
        rows = self.session.scalars(select(model).where(*filters).order_by(primary_key.asc())
                                    .limit(page_size).offset((page-1)*page_size)).all()
        return rows, total

    def restaurants(self, *, status=None, page=1, page_size=20):
        filters = [] if status is None else [self.Restaurant.status == status]
        return self._list(self.Restaurant, self.Restaurant.restaurant_id, filters, page, page_size)

    def dishes(self, *, status=None, restaurant_id=None, category_id=None, page=1, page_size=20):
        filters = [getattr(self.Dish, key) == value for key, value in
                   [('status', status), ('restaurant_id', restaurant_id), ('category_id', category_id)]
                   if value is not None]
        return self._list(self.Dish, self.Dish.dish_id, filters, page, page_size)

    def restaurant(self, restaurant_id, *, lock=False):
        return self._get(self.Restaurant, self.Restaurant.restaurant_id, restaurant_id, lock)

    def dish(self, dish_id, *, lock=False):
        return self._get(self.Dish, self.Dish.dish_id, dish_id, lock)

    def _get(self, model, primary_key, value, lock):
        query = select(model).where(primary_key == value)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self.session.scalar(query)

    def reference_exists(self, field, value):
        model, key = {'restaurant_id': (self.Restaurant, self.Restaurant.restaurant_id),
                      'category_id': (self.Category, self.Category.category_id)}[field]
        # Lock the referenced row until the shared request transaction commits.
        return self.session.scalar(select(key).where(key == value).with_for_update(read=True)) is not None

    def apply_changes(self, record, changes, admin_id):
        for key, value in changes.items():
            setattr(record, key, value)
        record.updated_by = admin_id
        self.session.flush()
        self.session.refresh(record)  # Include database-maintained updated_at in the response.
