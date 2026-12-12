import math
import pytest
from pydantic import ValidationError
from app.schemas.admin_review import EmptyReview, RestaurantApproval, SubmissionRejection, NoteRejection


@pytest.mark.parametrize('payload',[{}, {'latitude':1}, {'longitude':1}, {'latitude':None,'longitude':1},
    {'latitude':True,'longitude':1},{'latitude':'1','longitude':1},{'latitude':91,'longitude':1},
    {'latitude':1,'longitude':181},{'latitude':1.12345678,'longitude':1},
    {'latitude':math.inf,'longitude':1},{'latitude':math.nan,'longitude':1},
    {'latitude':1,'longitude':1,'location_note':2},{'latitude':1,'longitude':1,'location_note':'x'*501},
    {'latitude':1,'longitude':1,'location_source':'admin_map_poi_search'},
    {'latitude':1,'longitude':1,'location_accuracy_m':None}])
def test_restaurant_approval_strict_coordinates(payload):
    with pytest.raises(ValidationError): RestaurantApproval.model_validate(payload)


@pytest.mark.parametrize('lat,lon',[(-90,-180),(90,180),(22.799534,113.959910)])
def test_approval_coordinate_boundaries(lat,lon):
    result=RestaurantApproval(latitude=lat,longitude=lon)
    assert float(result.latitude)==lat and float(result.longitude)==lon and result.location_note is None


@pytest.mark.parametrize('schema,key',[(SubmissionRejection,'review_note'),(NoteRejection,'review_comment')])
@pytest.mark.parametrize('value',[None,'',' \t\n',123,True,'x'*501])
def test_rejection_reason_invalid(schema,key,value):
    with pytest.raises(ValidationError): schema.model_validate({key:value})


@pytest.mark.parametrize('schema,key',[(SubmissionRejection,'review_note'),(NoteRejection,'review_comment')])
@pytest.mark.parametrize('value',['x','x'*500,'  original reason  '])
def test_rejection_reason_preserved(schema,key,value):
    assert getattr(schema.model_validate({key:value}),key)==value


@pytest.mark.parametrize('payload',[None,[],{'user_id':1},{'status':'approved'},{'reviewer_id':1},{'image_path':'x'}])
def test_empty_review_strict(payload):
    with pytest.raises(ValidationError): EmptyReview.model_validate(payload)
