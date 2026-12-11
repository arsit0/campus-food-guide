from contextlib import contextmanager

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException

from app.core.admin_security import get_current_admin
from app.core.config import Settings, get_settings
from app.core.responses import success_response
from app.core.security import get_current_user
from app.db.session import get_db
from app.services.storage_service import LocalStorageService
from app.services.upload_service import PURPOSES, process_image, upload_error

router = APIRouter(prefix='/api/uploads',tags=['uploads'])


def upload_identity(request: Request, session: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    parts = request.headers.get('authorization','').split()
    try:
        if len(parts) == 2 and parts[1].startswith('adm_'):
            with contextmanager(get_current_admin)(request,session) as admin:
                yield ('admin',admin.user_id)
        else:
            user = get_current_user(request,session,settings)
            yield ('user',user.user_id)
    except Exception:
        created = getattr(request.state,'created_upload',None)
        if created:
            created[0].discard(created[1])
        raise


@router.post('/images')
async def upload(request: Request, identity=Depends(upload_identity,scope='function'),
                 settings: Settings = Depends(get_settings)):
    received, exceeded = 0, False
    async def bounded_receive():
        nonlocal received, exceeded
        message = await request.receive()
        received += len(message.get('body',b''))
        if received > settings.upload_max_bytes + 65536:
            exceeded = True
            raise MultiPartException('Upload exceeds configured size')
        return message
    bounded = Request(request.scope,receive=bounded_receive)
    try:
        async with bounded.form(max_files=1,max_fields=1,max_part_size=4096) as form:
            if len(form.multi_items()) != 2 or set(form) != {'file','purpose'}:
                raise upload_error(400)
            file, purpose = form['file'], form['purpose']
            if not isinstance(file,UploadFile) or purpose not in PURPOSES:
                raise upload_error(400)
            if identity[0] == 'admin' and purpose == 'note_image':
                raise upload_error(403)
            data, extension, mime, reasons = await run_in_threadpool(process_image,file.file,settings)
            storage = LocalStorageService(settings)
            result = await run_in_threadpool(storage.save,data,extension,mime,reasons,*identity,purpose)
            request.state.created_upload = (storage,result['image_path'])
            return success_response(result)
    except HTTPException:
        if exceeded:
            raise upload_error(413) from None
        raise
