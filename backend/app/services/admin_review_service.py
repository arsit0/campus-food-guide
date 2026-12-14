from app.core.errors import APIError
from app.core.responses import paginated_response
from app.repositories.admin_review_repository import AdminReviewRepository
from app.schemas.admin_management import AdminDish, AdminRestaurant
from app.schemas.admin_review import AdminNote
from app.schemas.submissions import DishSubmission, RestaurantSubmission


class AdminReviewService:
    def __init__(self,session,storage_factory):
        self.session=session
        self.repo=AdminReviewRepository(session)
        self.storage_factory=storage_factory

    @staticmethod
    def require(record):
        if record is None:
            raise APIError(status_code=404,code='NOT_FOUND',message='资源不存在')
        return record

    @staticmethod
    def invalid_state():
        raise APIError(status_code=409,code='INVALID_STATE',message='当前状态不允许该操作')

    @staticmethod
    def serialize(record,schema):
        return schema.model_validate(record).model_dump(mode='json')

    def submission_data(self,kind,record):
        return self.serialize(record,RestaurantSubmission if kind=='restaurant' else DishSubmission)

    def submissions(self,kind,status,page,page_size):
        records,total=self.repo.page(kind,status,page,page_size)
        authors=self.repo.authors(records)
        return paginated_response([self.submission_data(kind,r)|{'author':authors[r.user_id]} for r in records],
            page=page,page_size=page_size,total=total)

    def submission(self,kind,resource_id):
        return self.submission_data(kind,self.require(self.repo.submission(kind,resource_id)))

    def pending_submission(self,kind,resource_id):
        record=self.require(self.repo.submission(kind,resource_id,lock=True))
        if record.status!='pending' or getattr(record,'approved_'+kind+'_id') is not None:
            self.invalid_state()
        return record

    def validate_inherited_image(self,storage,kind,record):
        field='cover_image_path' if kind=='restaurant' else 'image_path'
        path=getattr(record,field)
        if path is None: return
        purpose='restaurant_cover' if kind=='restaurant' else 'dish_image'
        try:
            target,_,manifest=storage.read_manifest(path)  # Reuses paths and its containment checks.
            if (manifest['owner_type'],manifest['owner_id'],manifest['purpose'])!=('user',record.user_id,purpose):
                raise ValueError()
            storage._validate_file(target,manifest)
        except (APIError,ValueError):
            raise APIError(status_code=400,code='VALIDATION_ERROR',message='请求参数不合法',details={'field':field}) from None

    def approve_submission(self,kind,resource_id,payload,admin_id):
        # Auth identity locks precede this file lock, which precedes business locks.
        storage=self.storage_factory()
        with storage.locked():
            try:
                record=self.pending_submission(kind,resource_id)
                if kind=='dish':
                    for field in ('restaurant_id','category_id'):
                        self.repo.require_active_reference(field,getattr(record,field))
                self.validate_inherited_image(storage,kind,record)
                if kind=='restaurant':
                    record.latitude=payload.latitude
                    record.longitude=payload.longitude
                    record.location_note=payload.location_note
                    record.location_source='admin_map_poi_search'
                    record.location_accuracy_m=None
                formal=self.repo.formal(kind,record,admin_id)
                setattr(record,'approved_'+kind+'_id',getattr(formal,kind+'_id'))
                self.repo.review(record,admin_id,'approved','review_note',None)
                result=dict(submission=self.submission_data(kind,record),**{
                    kind:self.serialize(formal,AdminRestaurant if kind=='restaurant' else AdminDish)})
                self.session.commit()  # Includes last_used_at, still under file/identity locks.
                return result
            except Exception:
                self.session.rollback()  # Release business locks before releasing file lock.
                raise

    def reject_submission(self,kind,resource_id,payload,admin_id):
        record=self.pending_submission(kind,resource_id)
        self.repo.review(record,admin_id,'rejected','review_note',payload.review_note)
        return self.submission_data(kind,record)  # Function-scoped admin dependency commits.

    def notes(self,status,page,page_size):
        records,total=self.repo.page('note',status,page,page_size)
        return paginated_response([self.serialize(v,AdminNote) for v in self.repo.note_values(records)],
            page=page,page_size=page_size,total=total)

    def note(self,resource_id):
        record=self.require(self.repo.note(resource_id))
        return self.serialize(self.repo.note_values([record])[0],AdminNote)

    def review_note(self,resource_id,action,payload,admin_id):
        if action != 'approve':
            return self._review_note(resource_id, action, payload, admin_id)

        storage = self.storage_factory()
        with storage.locked():
            try:
                result = self._review_note(resource_id, action, payload, admin_id, storage)
                self.session.commit()
                return result
            except Exception:
                self.session.rollback()
                raise

    def _review_note(self, resource_id, action, payload, admin_id, storage=None):
        record=self.require(self.repo.note(resource_id,lock=True))
        expected='approved' if action=='offline' else 'pending'
        if record.deleted_at is not None or record.status!=expected:
            self.invalid_state()
        if storage is not None:
            images = self.repo.notes.locked_images(resource_id)
            try:
                storage.verify_note_set(self.session, record, images)
            except (APIError, OSError, ValueError):
                raise APIError(status_code=400, code='VALIDATION_ERROR', message='请求参数不合法',
                               details={'field': 'image_paths'}) from None
        status={'approve':'approved','reject':'rejected','offline':'offline'}[action]
        reason=payload.review_comment if action=='reject' else None
        self.repo.review(record,admin_id,status,'review_comment',reason)
        return self.serialize(self.repo.note_values([record],current=True)[0],AdminNote)
