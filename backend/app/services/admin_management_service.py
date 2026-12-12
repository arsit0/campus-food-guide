from app.core.errors import APIError
from app.core.responses import paginated_response
from app.repositories.admin_management_repository import AdminManagementRepository
from app.schemas.admin_management import AdminDish, AdminRestaurant


class AdminManagementService:
    def __init__(self, session, storage_factory):
        self.repo = AdminManagementRepository(session)
        self.storage_factory = storage_factory

    @staticmethod
    def require(record):
        if record is None:
            raise APIError(status_code=404, code='NOT_FOUND', message='资源不存在')
        return record

    @staticmethod
    def serialize(record, schema):
        return schema.model_validate(record).model_dump(mode='json')

    def restaurants(self, *, status, page, page_size):
        rows, total = self.repo.restaurants(status=status, page=page, page_size=page_size)
        return paginated_response([self.serialize(row, AdminRestaurant) for row in rows],
                                  page=page, page_size=page_size, total=total)

    def dishes(self, *, status, restaurant_id, category_id, page, page_size):
        rows, total = self.repo.dishes(status=status, restaurant_id=restaurant_id, category_id=category_id,
                                       page=page, page_size=page_size)
        return paginated_response([self.serialize(row, AdminDish) for row in rows],
                                  page=page, page_size=page_size, total=total)

    def restaurant(self, restaurant_id):
        return self.serialize(self.require(self.repo.restaurant(restaurant_id)), AdminRestaurant)

    def dish(self, dish_id):
        return self.serialize(self.require(self.repo.dish(dish_id)), AdminDish)

    def patch_restaurant(self, restaurant_id, payload, admin_id):
        return self._patch(self.repo.restaurant, restaurant_id, payload, admin_id,
                           AdminRestaurant, 'cover_image_path', 'restaurant_cover')

    def patch_dish(self, dish_id, payload, admin_id):
        return self._patch(self.repo.dish, dish_id, payload, admin_id,
                           AdminDish, 'image_path', 'dish_image')

    def _patch(self, get_record, resource_id, payload, admin_id, schema, image_field, purpose):
        changes = payload.model_dump(exclude_unset=True)
        target = changes.get(image_field)
        new_image = False
        if target is not None:
            # Ordinary read only: storage's file lock must precede business row locks.
            initial_path = getattr(self.require(get_record(resource_id)), image_field)
            new_image = target != initial_path

        def apply():
            record = self.require(get_record(resource_id, lock=True))
            if schema is AdminRestaurant and changes.keys() & {
                    'latitude','longitude','location_source','location_accuracy_m'}:
                source = changes.get('location_source',record.location_source)
                accuracy = changes.get('location_accuracy_m',record.location_accuracy_m)
                if source == 'admin_map_poi_search' and accuracy is not None:
                    raise APIError(status_code=400,code='VALIDATION_ERROR',message='请求参数不合法',
                                   details={'field':'location_accuracy_m'})
            if target is not None and not new_image and getattr(record,image_field) != target:
                # Never acquire a file lease after a business row lock.
                raise APIError(status_code=409, code='CONFLICT', message='资源已被其他请求修改')
            for key in ('restaurant_id', 'category_id'):
                if key in changes and not self.repo.reference_exists(key, changes[key]):
                    raise APIError(status_code=400, code='VALIDATION_ERROR', message='请求参数不合法',
                                   details={'field': key})
            self.repo.apply_changes(record, changes, admin_id)
            return self.serialize(record, schema)

        if new_image:
            table = 'restaurant' if schema is AdminRestaurant else 'dish'
            with self.storage_factory().reference_lease(target, 'admin', admin_id, purpose,
                    session=self.repo.session,current_reference=(table,resource_id)):
                result = apply()
                # Share the auth Session: commit business changes and last_used together
                # while cleanup is excluded. Auth's later commit has no pending changes.
                self.repo.session.commit()
            return result
        return apply()
