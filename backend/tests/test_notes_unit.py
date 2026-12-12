import pytest
from pydantic import ValidationError

from app.schemas.notes import NoteRequest
from app.services.storage_service import LocalStorageService


@pytest.mark.parametrize('change',[
    {'title':None},{'title':''},{'title':' \t'},{'title':1},{'title':True},{'title':'x'*256},
    {'content':None},{'content':''},{'content':'\n '},{'content':{}},{'content':1},{'content':'中'*21846},
    {'image_paths':None},{'image_paths':'x'},{'image_paths':('a',)}, {'image_paths':[1]},
    {'image_paths':['x'*501]},{'image_paths':['a','a']},{'image_paths':[str(i) for i in range(10)]},
    {'user_id':1},{'status':'approved'},{'topics':[]},{'restaurant_id':1},{'dish_id':1},
    {'reviewer_id':1},{'review_comment':'fake'},{'reviewed_at':None},{'deleted_at':None},{'created_at':None}
])
def test_note_strict_input_schema(change):
    with pytest.raises(ValidationError): NoteRequest.model_validate(dict(title='title',content='content')|change)


@pytest.mark.parametrize('body',[{}, {'title':'t'}, {'content':'c'}])
def test_note_required_fields(body):
    with pytest.raises(ValidationError): NoteRequest.model_validate(body)


def test_note_boundaries_preserve_input_and_zero_nine_images():
    assert NoteRequest(title=' t ',content=' c ').model_dump()==dict(title=' t ',content=' c ',image_paths=[])
    assert NoteRequest(title='中'*255,content='中'*21845,image_paths=[str(i) for i in range(9)]).title=='中'*255


def test_batch_lease_cannot_omit_shared_session():
    storage=object.__new__(LocalStorageService)
    with pytest.raises(TypeError): storage.batch_reference_lease([],'user',1,'note_image')
    with pytest.raises(ValueError):
        with storage.batch_reference_lease([],'user',1,'note_image',session=None): pass
