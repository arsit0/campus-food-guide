from contextlib import nullcontext
import logging

from app.core.errors import APIError
from app.core.responses import paginated_response
from app.repositories.note_repository import NoteRepository
from app.schemas.notes import CommunityNote, NoteCreated, OwnNote

logger=logging.getLogger('app.notes')


class NoteService:
    def __init__(self,session,user_id=None,storage_factory=None):
        self.session=session; self.user_id=user_id; self.storage_factory=storage_factory
        self.repo=NoteRepository(session)

    @staticmethod
    def created(record):
        return NoteCreated.model_validate(record).model_dump(mode='json')

    def create(self,payload):
        try:
            lease=nullcontext() if not payload.image_paths else self.storage_factory().batch_reference_lease(
                payload.image_paths,'user',self.user_id,'note_image',session=self.session)
            with lease as image_ids:
                try:
                    self.repo.require_user(self.user_id)
                    record, images = self.repo.create(self.user_id, payload)
                    for image in images:
                        image_ids[image.image_path] = (record.note_id, image.image_id)
                    result=self.created(record)
                    self.session.commit()
                except Exception:
                    self.session.rollback(); raise
            return result
        except Exception:
            if self.session.in_transaction():
                self.session.rollback()
            raise

    def page(self,mode,page,page_size):
        rows,total=self.repo.page(mode,self.user_id,page,page_size)
        schema=OwnNote if mode=='mine' else CommunityNote
        values=[schema.model_validate(value).model_dump(mode='json') for value in
                self.repo.hydrate(rows,self.user_id,mine=mode=='mine')]
        return paginated_response(values,page=page,page_size=page_size,total=total)

    def detail(self,note_id):
        value=self.repo.hydrate([self.repo.detail(note_id)],self.user_id)[0]
        return CommunityNote.model_validate(value).model_dump(mode='json')

    def interact(self,note_id,kind,enabled):
        try:
            self.repo.require_user(self.user_id)
            if not self.repo.public(self.repo.locked_note(note_id)):
                raise APIError(status_code=404,code='NOT_FOUND',message='资源不存在')
            result=self.repo.interact(note_id,self.user_id,kind,enabled)
            self.session.commit()
            return result
        except Exception:
            self.session.rollback(); raise

    def finish_deletion(self,storage,task):
        try:
            result=storage.deletions.process(self.session,task,apply=True)
            if result['errors']:
                logger.warning('Note image deletion deferred')
        except Exception as exc:
            # Logical deletion already committed; the durable job remains retryable.
            logger.warning('Note image deletion deferred exception_type=%s',type(exc).__name__)
        finally:
            self.session.rollback()  # End the post-commit current-read transaction.

    def delete(self,note_id):
        try:
            storage=self.storage_factory()
            with storage.locked():
                try:
                    self.repo.require_user(self.user_id)
                    note=self.repo.locked_note(note_id)
                    if note is None or note.user_id!=self.user_id:
                        raise APIError(status_code=404,code='NOT_FOUND',message='资源不存在')
                    task=None
                    if note.deleted_at is None:
                        images = self.repo.locked_images(note_id)
                        for image in images:
                            storage.verify_note_image(self.session, note, image, upgrade=True)
                        task = storage.deletions.create(note_id, self.user_id, images)
                        self.repo.soft_delete(note)
                    self.session.commit()
                except Exception:
                    self.session.rollback(); raise
                if task is not None:
                    self.finish_deletion(storage,task)
            return dict(note_id=note_id,deleted=True)
        except Exception:
            self.session.rollback(); raise
