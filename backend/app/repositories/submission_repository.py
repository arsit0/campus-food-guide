from sqlalchemy import func, literal, select, union_all

from app.core.errors import APIError
from app.core.security import check_user
from app.db.models import get_existing_models


class SubmissionRepository:
    def __init__(self,session):
        self.session=session
        self.models=get_existing_models(session.get_bind().engine).by_table
        self.submissions={kind:self.models[kind+'_submission'] for kind in ('restaurant','dish')}

    def require_user(self,user_id):
        model=self.models['app_user']
        user=self.session.scalar(select(model).where(model.user_id==user_id).with_for_update(read=True)
                                 .execution_options(populate_existing=True))
        return check_user(user)

    def require_active_reference(self,field,value):
        table={'restaurant_id':'restaurant','category_id':'category'}[field]
        model=self.models[table]
        record=self.session.scalar(select(model).where(getattr(model,field)==value).with_for_update(read=True)
                                   .execution_options(populate_existing=True))
        if record is None or record.status!='active':
            raise APIError(status_code=400,code='VALIDATION_ERROR',message='请求参数不合法',details={'field':field})

    def create(self,kind,user_id,values):
        record=self.submissions[kind](**values,user_id=user_id,status='pending',
            reviewer_id=None,review_note=None,reviewed_at=None,**{'approved_'+kind+'_id':None})
        if kind=='restaurant':
            for field in ('latitude','longitude','location_source','location_accuracy_m','location_note'):
                setattr(record,field,None)
        self.session.add(record)
        self.session.flush()
        self.session.refresh(record)
        return record

    def read_records(self,kind,user_id,ids):
        model=self.submissions[kind]
        return self.session.scalars(select(model).where(model.user_id==user_id,model.submission_id.in_(ids))).all()

    def page(self,user_id,kind,page,page_size):
        # Count, global page keys and both detail batches share the request's RR snapshot.
        queries=[]
        for rank,(name,model) in enumerate(self.submissions.items()):
            if kind is None or kind==name:
                queries.append(select(literal(name).label('type'),literal(rank).label('kind_order'),
                    model.submission_id,model.created_at).where(model.user_id==user_id))
        keys=(union_all(*queries) if len(queries)>1 else queries[0]).subquery()
        total=self.session.scalar(select(func.count()).select_from(keys))
        offset=(page-1)*page_size
        if offset>=total:
            return [],total
        selected=self.session.execute(select(keys).order_by(keys.c.created_at.desc(),keys.c.kind_order.asc(),
            keys.c.submission_id.desc()).limit(page_size).offset(offset)).mappings().all()
        records={}
        for name in self.submissions:
            ids=[key['submission_id'] for key in selected if key['type']==name]
            if ids:
                records.update({(name,row.submission_id):row for row in self.read_records(name,user_id,ids)})
        return [(key['type'],records[(key['type'],key['submission_id'])]) for key in selected],total
