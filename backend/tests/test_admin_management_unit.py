from decimal import Decimal
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.schemas.admin_management import DishPatch, RestaurantPatch
from app.core.errors import APIError
from app.services.admin_management_service import AdminManagementService
from app.services.storage_service import IMAGE_REFERENCES, LocalStorageService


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


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('mode',['omitted','null','same','new','conflict','missing','disappeared'])
def test_image_patch_planning_and_transaction_order(kind,mode):
    field,purpose,schema=('cover_image_path','restaurant_cover',RestaurantPatch) if kind=='restaurant' else ('image_path','dish_image',DishPatch)
    events=[]
    old=SimpleNamespace(**{field:'legacy.jpg'})
    locked=SimpleNamespace(**{field:'third.jpg' if mode=='conflict' else 'legacy.jpg'})
    def get(ident,lock=False):
        events.append('lock' if lock else 'read')
        if mode=='missing' or (mode=='disappeared' and lock): return None
        return locked if lock else old
    repo=SimpleNamespace(session=Mock(),reference_exists=Mock(return_value=True),
        apply_changes=Mock(side_effect=lambda *args:events.append('apply')))
    setattr(repo,kind,get)
    @contextmanager
    def lease(*args,session,current_reference):
        assert args==('new.png','admin',7,purpose)
        assert session is repo.session and current_reference==(kind,1)
        events.append('lease')
        yield
        events.append('attached')
    service=object.__new__(AdminManagementService)
    service.repo=repo
    service.storage_factory=Mock(return_value=SimpleNamespace(reference_lease=lease))
    service.serialize=Mock(side_effect=lambda *args:events.append('serialize') or {'ok':True})
    repo.session.commit.side_effect=lambda:events.append('commit')
    body={'description':'edit'} if mode=='omitted' else {field:None if mode=='null' else 'new.png' if mode in ('new','missing','disappeared') else 'legacy.jpg'}
    patch=getattr(service,'patch_'+kind)
    if mode in ('conflict','missing','disappeared'):
        with pytest.raises(APIError) as exc: patch(1,schema(**body),7)
        assert exc.value.status_code==(409 if mode=='conflict' else 404)
        repo.apply_changes.assert_not_called()
        repo.session.commit.assert_not_called()
    else:
        assert patch(1,schema(**body),7)=={'ok':True}
        if mode=='new':
            assert events==['read','lease','lock','apply','serialize','commit','attached']
        else:
            assert events==(['lock','apply','serialize'] if mode in ('omitted','null') else ['read','lock','apply','serialize'])
            service.storage_factory.assert_not_called()
            repo.session.commit.assert_not_called()


@pytest.mark.parametrize('referenced_index',range(5))
def test_image_reference_scan_uses_current_reads_and_target_scope(referenced_index):
    session=Mock()
    session.scalar.side_effect=[None]*referenced_index+[1]
    service=object.__new__(LocalStorageService)
    assert service.is_referenced(session,'uploads/synthetic.png',('restaurant',7))
    assert len(session.scalar.call_args_list)==referenced_index+1
    for index,call in enumerate(session.scalar.call_args_list):
        query,params=call.args
        table,column,pk=IMAGE_REFERENCES[index]
        assert f'FROM {table} WHERE {column}=:path' in str(query)
        assert str(query).endswith('LIMIT 1 FOR SHARE')
        assert params['path']=='uploads/synthetic.png'
        if table=='restaurant':
            assert f'{pk}<>:current_id' in str(query) and params['current_id']==7
        else:
            assert 'current_id' not in params and 'current_id' not in str(query)
