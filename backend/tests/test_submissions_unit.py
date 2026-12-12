from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.submissions import DishSubmissionRequest, RestaurantSubmissionRequest, SubmissionCreated


@pytest.mark.parametrize('schema,base,changes',[
    (RestaurantSubmissionRequest,{'name':'n','address':'a'},case) for case in [
        {'name':None},{'name':''},{'name':' \t'},{'name':1},{'name':True},{'name':'x'*101},
        {'address':None},{'address':''},{'address':'  '},{'address':255},{'address':'x'*256},
        {'description':{}},{'description':1},{'description':'中'*21846},
        {'cover_image_path':True},{'cover_image_path':'x'*501},
        {'latitude':22},{'longitude':113},{'location_source':'gps'},{'location_note':'x'},
        {'user_id':1},{'status':'approved'},{'reviewer_id':1},{'approved_restaurant_id':1},{'created_at':'2026-12-12'}
    ]
]+[
    (DishSubmissionRequest,{'restaurant_id':1,'category_id':1,'dish_name':'d'},case) for case in [
        {'restaurant_id':None},{'restaurant_id':0},{'restaurant_id':True},{'restaurant_id':'1'},
        {'restaurant_id':1.0},{'restaurant_id':18446744073709551616},
        {'category_id':None},{'category_id':0},{'category_id':True},{'category_id':'1'},
        {'category_id':1.0},{'category_id':4294967296},
        {'dish_name':None},{'dish_name':''},{'dish_name':'  '},{'dish_name':1},{'dish_name':'x'*101},
        {'price':True},{'price':'1.00'},{'price':-0.01},{'price':1.001},{'price':100000000},
        {'price':float('nan')},{'price':float('inf')},{'image_path':[]},{'image_path':'x'*501},
        {'score':5},{'initial_score':5},{'user_id':2},{'status':'rejected'},
        {'review_note':'fake'},{'reviewed_at':None},{'approved_dish_id':2}
    ]
])
def test_submission_request_rejects_invalid_or_extra_fields(schema,base,changes):
    with pytest.raises(ValidationError):
        schema.model_validate(base|changes)


@pytest.mark.parametrize('schema,body',[(RestaurantSubmissionRequest,{}),
    (RestaurantSubmissionRequest,{'name':'n'}),(RestaurantSubmissionRequest,{'address':'a'}),
    (DishSubmissionRequest,{}),(DishSubmissionRequest,{'restaurant_id':1,'dish_name':'d'}),
    (DishSubmissionRequest,{'category_id':1,'dish_name':'d'}),
    (DishSubmissionRequest,{'category_id':1,'restaurant_id':1})])
def test_submission_required_fields(schema,body):
    with pytest.raises(ValidationError): schema.model_validate(body)


def test_submission_boundary_values_preserve_input_and_null():
    restaurant=RestaurantSubmissionRequest(name='中'*100,address='a'*255,description='中'*21845,cover_image_path=None)
    assert restaurant.name=='中'*100 and restaurant.description=='中'*21845
    assert RestaurantSubmissionRequest(name='  n  ',address=' a ').name=='  n  '
    for price in [None,0,99999999.99]:
        dish=DishSubmissionRequest(restaurant_id=18446744073709551615,category_id=4294967295,
                                   dish_name='d'*100,price=price,image_path=None)
        assert dish.price==(None if price is None else Decimal(str(price)))
    assert RestaurantSubmissionRequest(name='n',address='a').model_dump(exclude_unset=True)=={'name':'n','address':'a'}


def test_created_response_utc_and_pending_shape():
    result=SubmissionCreated(submission_id=1,status='pending',
        created_at=datetime(2026,12,12,8,tzinfo=timezone(timedelta(hours=8)))).model_dump(mode='json')
    assert result==dict(submission_id=1,status='pending',created_at='2026-12-12T00:00:00Z')
