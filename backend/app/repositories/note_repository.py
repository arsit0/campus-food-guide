from sqlalchemy import case, delete, func, select, text
from sqlalchemy.dialects.mysql import insert

from app.core.errors import APIError
from app.core.security import check_user
from app.db.models import get_existing_models


class NoteRepository:
    def __init__(self,session):
        self.session=session
        models=get_existing_models(session.get_bind().engine).by_table
        self.User,self.Note,self.Image,self.Like,self.Favorite=[models[name] for name in
            ('app_user','community_note','community_note_image','note_like','note_favorite')]

    def require_user(self,user_id):
        return check_user(self.session.scalar(select(self.User).where(self.User.user_id==user_id)
            .with_for_update(read=True).execution_options(populate_existing=True)))

    @staticmethod
    def public(record):
        return record is not None and record.status=='approved' and record.deleted_at is None

    def locked_note(self,note_id):
        return self.session.scalar(select(self.Note).where(self.Note.note_id==note_id).with_for_update()
                                   .execution_options(populate_existing=True))

    def create(self,user_id,payload):
        note=self.Note(user_id=user_id,title=payload.title,content=payload.content,status='pending',
                       reviewer_id=None,review_comment=None,reviewed_at=None,deleted_at=None)
        self.session.add(note); self.session.flush()
        images = [self.Image(note_id=note.note_id, image_path=path, sort_order=index)
                  for index, path in enumerate(payload.image_paths, 1)]
        self.session.add_all(images)
        self.session.flush(); self.session.refresh(note)
        return note, images

    def page(self,mode,user_id,page,page_size):
        filters=[self.Note.deleted_at.is_(None)]
        query=select(self.Note)
        count=select(func.count()).select_from(self.Note)
        if mode=='mine':
            filters.append(self.Note.user_id==user_id)
        else:
            filters.append(self.Note.status=='approved')
        order=(self.Note.created_at.desc(),self.Note.note_id.desc())
        if mode=='favorites':
            predicate=(self.Favorite.note_id==self.Note.note_id)&(self.Favorite.user_id==user_id)
            query=query.join(self.Favorite,predicate); count=count.join(self.Favorite,predicate)
            order=(self.Favorite.created_at.desc(),self.Note.note_id.desc())
        total=self.session.scalar(count.where(*filters))
        offset=(page-1)*page_size
        rows=[] if offset>=total else self.session.scalars(query.where(*filters).order_by(*order)
                                                         .offset(offset).limit(page_size)).all()
        return rows,total

    def detail(self,note_id):
        record=self.session.scalar(select(self.Note).where(self.Note.note_id==note_id,
            self.Note.status=='approved',self.Note.deleted_at.is_(None)))
        if record is None:
            raise APIError(status_code=404,code='NOT_FOUND',message='资源不存在')
        return record

    def hydrate(self,notes,user_id,*,mine=False):
        if not notes: return []
        ids=[note.note_id for note in notes]
        authors={row.user_id:dict(row._mapping) for row in self.session.execute(select(
            self.User.user_id,self.User.nickname,self.User.avatar_url).where(self.User.user_id.in_({n.user_id for n in notes})))}
        images={key:[] for key in ids}
        for row in self.session.scalars(select(self.Image).where(self.Image.note_id.in_(ids)).order_by(self.Image.sort_order.asc())):
            images[row.note_id].append(dict(image_id=row.image_id,image_path=row.image_path,sort_order=row.sort_order))
        likes={row.note_id:(int(row._mapping['count']),bool(row._mapping['mine'])) for row in self.session.execute(select(
            self.Like.note_id,func.count().label('count'),func.max(case((self.Like.user_id==user_id,1),else_=0)).label('mine'))
            .where(self.Like.note_id.in_(ids)).group_by(self.Like.note_id))}
        favorites=set() if user_id is None else set(self.session.scalars(select(self.Favorite.note_id).where(
            self.Favorite.user_id==user_id,self.Favorite.note_id.in_(ids))))
        result=[]
        for note in notes:
            count,liked=likes.get(note.note_id,(0,False))
            value=dict(note_id=note.note_id,title=note.title,content=note.content,created_at=note.created_at,
                       author=authors[note.user_id],images=images[note.note_id],like_count=count,
                       is_liked=liked if user_id is not None else False,is_favorited=note.note_id in favorites)
            if mine:
                value.update(status=note.status,review_comment=note.review_comment,
                             reviewed_at=note.reviewed_at,deleted_at=note.deleted_at)
            result.append(value)
        return result

    def interact(self,note_id,user_id,kind,enabled):
        model=self.Like if kind=='like' else self.Favorite
        if enabled:
            statement=insert(model.__table__).values(note_id=note_id,user_id=user_id)
            self.session.execute(statement.on_duplicate_key_update(note_id=statement.inserted.note_id))
        else:
            self.session.execute(delete(model).where(model.note_id==note_id,model.user_id==user_id))
        if kind=='like':
            count=self.session.scalar(text('SELECT COUNT(*) FROM note_like WHERE note_id=:id FOR SHARE'),{'id':note_id})
            return dict(note_id=note_id,is_liked=enabled,like_count=count)
        return dict(is_favorited=enabled)

    def locked_images(self, note_id):
        query = (select(self.Image.image_id, self.Image.image_path)
                 .where(self.Image.note_id == note_id).order_by(self.Image.sort_order).with_for_update())
        return [dict(row) for row in self.session.execute(query).mappings()]

    def soft_delete(self,note):
        note.deleted_at=self.session.scalar(select(func.utc_timestamp()))
        for model in (self.Image,self.Like,self.Favorite):
            self.session.execute(delete(model).where(model.note_id==note.note_id))
        self.session.flush()
