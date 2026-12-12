from sqlalchemy import func, select

from app.repositories.submission_repository import SubmissionRepository
from app.repositories.note_repository import NoteRepository


class AdminReviewRepository(SubmissionRepository):
    def __init__(self,session):
        super().__init__(session)
        self.notes=NoteRepository(session)

    def submission(self,kind,resource_id,*,lock=False):
        model=self.submissions[kind]
        query=select(model).where(model.submission_id==resource_id)
        if lock:
            query=query.with_for_update().execution_options(populate_existing=True)
        return self.session.scalar(query)

    def note(self,resource_id,*,lock=False):
        if lock:
            return self.notes.locked_note(resource_id)
        model=self.models['community_note']
        return self.session.scalar(select(model).where(model.note_id==resource_id))

    def page(self,kind,status,page,page_size):
        model=self.models['community_note'] if kind=='note' else self.submissions[kind]
        key=model.note_id if kind=='note' else model.submission_id
        filters=[model.status==status]
        if kind=='note': filters.append(model.deleted_at.is_(None))
        total=self.session.scalar(select(func.count()).select_from(model).where(*filters))
        offset=(page-1)*page_size
        rows=[] if offset>=total else self.session.scalars(select(model).where(*filters)
            .order_by(model.created_at.desc(),key.desc()).offset(offset).limit(page_size)).all()
        return rows,total

    def authors(self,records,*,current=False):
        if not records: return {}
        user=self.models['app_user']
        query=select(user.user_id,user.nickname,user.avatar_url).where(user.user_id.in_({r.user_id for r in records}))
        if current: query=query.with_for_update(read=True)
        return {r.user_id:dict(r._mapping) for r in self.session.execute(query)}

    def note_values(self,records,*,current=False):
        if not records: return []
        authors=self.authors(records,current=current)
        image=self.models['community_note_image']
        images={r.note_id:[] for r in records}
        query=select(image.image_id,image.note_id,image.image_path,image.sort_order).where(image.note_id.in_(images))
        query=query.order_by(image.sort_order.asc())
        if current: query=query.with_for_update(read=True)
        for row in self.session.execute(query):
            images[row.note_id].append(dict(image_id=row.image_id,image_path=row.image_path,sort_order=row.sort_order))
        fields=('note_id','user_id','title','content','status','reviewer_id','review_comment',
                'reviewed_at','created_at','updated_at','deleted_at')
        return [dict(**{key:getattr(r,key) for key in fields},author=authors[r.user_id],images=images[r.note_id]) for r in records]

    def refresh(self,record):
        self.session.flush()
        self.session.refresh(record)

    def review(self,record,admin_id,status,reason_field,reason):
        record.status=status
        record.reviewer_id=admin_id
        setattr(record,reason_field,reason)
        record.reviewed_at=self.session.scalar(select(func.utc_timestamp()))
        self.refresh(record)

    def formal(self,kind,submission,admin_id):
        fields=(('name','address','latitude','longitude','location_source','location_accuracy_m',
                 'location_note','description','cover_image_path') if kind=='restaurant' else
                ('restaurant_id','category_id','dish_name','description','price','image_path'))
        record=self.models[kind](**{key:getattr(submission,key) for key in fields},
            import_code=None,status='active',created_by=admin_id,updated_by=admin_id)
        if kind=='dish': record.initial_score=None
        self.session.add(record)
        self.refresh(record)
        return record
