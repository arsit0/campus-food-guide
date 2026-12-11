from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.admin_management import DishPatch, RestaurantPatch


def test_omitted_fields_and_explicit_null_are_distinct():
    patch = RestaurantPatch(name='  Name stays unchanged  ', description=None)
    assert patch.model_dump(exclude_unset=True) == {'name':'  Name stays unchanged  ', 'description':None}
    assert DishPatch(price=None).model_dump(exclude_unset=True) == {'price':None}
    assert DishPatch(price=0).price == Decimal('0')
    assert RestaurantPatch(latitude=-90, longitude=180, location_accuracy_m=0).longitude == Decimal('180')


@pytest.mark.parametrize('schema,body', [
    (RestaurantPatch,{}), (DishPatch,{}),
    (RestaurantPatch,{'name':None}), (RestaurantPatch,{'name':'   '}),
    (RestaurantPatch,{'address':None}), (RestaurantPatch,{'status':None}),
    (RestaurantPatch,{'latitude':22}), (RestaurantPatch,{'longitude':113}),
    (RestaurantPatch,{'latitude':None,'longitude':None}),
    (RestaurantPatch,{'latitude':91,'longitude':113}),
    (RestaurantPatch,{'latitude':22,'longitude':-181}),
    (RestaurantPatch,{'latitude':'22','longitude':113}),
    (RestaurantPatch,{'latitude':True,'longitude':113}),
    (RestaurantPatch,{'latitude':22.12345678,'longitude':113}),
    (RestaurantPatch,{'location_accuracy_m':-1}),
    (RestaurantPatch,{'location_accuracy_m':1000000}),
    (RestaurantPatch,{'name':'x'*101}), (RestaurantPatch,{'address':'x'*256}),
    (RestaurantPatch,{'location_source':'x'*51}),
    (RestaurantPatch,{'description':'中'*22000}),
    (DishPatch,{'dish_name':None}), (DishPatch,{'restaurant_id':None}),
    (DishPatch,{'category_id':None}), (DishPatch,{'restaurant_id':True}),
    (DishPatch,{'category_id':'1'}), (DishPatch,{'restaurant_id':0}),
    (DishPatch,{'price':-1}), (DishPatch,{'price':100000000}),
    (DishPatch,{'price':1.234}), (DishPatch,{'price':True}),
    (DishPatch,{'price':'1.23'}), (DishPatch,{'price':float('inf')}),
    (DishPatch,{'initial_score':.99}), (DishPatch,{'initial_score':5.01}),
    (DishPatch,{'initial_score':4.001}),
    (RestaurantPatch,{'status':'deleted'}), (DishPatch,{'status':'deleted'}),
    (RestaurantPatch,{'updated_by':1}), (DishPatch,{'created_by':1}),
    (RestaurantPatch,{'import_code':'R0001'}), (DishPatch,{'unknown':1}),
])
def test_invalid_patches(schema,body):
    with pytest.raises(ValidationError):
        schema.model_validate(body)
