from contextlib import nullcontext

from app.core.responses import paginated_response
from app.repositories.submission_repository import SubmissionRepository
from app.schemas.submissions import DishSubmission, RestaurantSubmission, SubmissionCreated


class SubmissionService:
    def __init__(self,session,user_id,storage_factory):
        self.session=session
        self.user_id=user_id
        self.repo=SubmissionRepository(session)
        self.storage_factory=storage_factory

    @staticmethod
    def created(record):
        return SubmissionCreated.model_validate(record).model_dump(mode='json')

    def create(self,kind,payload):
        values=payload.model_dump(exclude_unset=True)
        image_field,purpose=(('cover_image_path','restaurant_cover') if kind=='restaurant' else ('image_path','dish_image'))
        path=values.get(image_field)
        try:
            lease=(nullcontext() if path is None else self.storage_factory().reference_lease(
                path,'user',self.user_id,purpose,session=self.session))
            with lease:
                try:
                    # Fixed current-read lock order: user -> restaurant -> category.
                    self.repo.require_user(self.user_id)
                    if kind=='dish':
                        for field in ('restaurant_id','category_id'):
                            self.repo.require_active_reference(field,values[field])
                    record=self.repo.create(kind,self.user_id,values)
                    result=self.created(record)
                    self.session.commit()
                except Exception:
                    # Roll back before releasing a held image lease.
                    self.session.rollback()
                    raise
            return result
        except Exception:
            # Also covers lease entry and post-commit archive failures; a committed
            # submission remains referenced and is repaired by the existing cleanup.
            self.session.rollback()
            raise

    def mine(self,kind,page,page_size):
        rows,total=self.repo.page(self.user_id,kind,page,page_size)
        items=[]
        for name,record in rows:
            schema=RestaurantSubmission if name=='restaurant' else DishSubmission
            data=schema.model_validate(record).model_dump(mode='json')
            items.append(dict(type=name,submission=data,**{key:data[key] for key in
                ('submission_id','status','review_note','created_at','reviewed_at')}))
        return paginated_response(items,page=page,page_size=page_size,total=total)
