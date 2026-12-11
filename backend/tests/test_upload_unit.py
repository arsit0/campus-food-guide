from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import APIError
from app.services.storage_service import LocalStorageService
from app.services.upload_service import process_image


def image_bytes(fmt='PNG', size=(8,6), orientation=None, animated=False):
    image = Image.new('RGB' if fmt=='JPEG' else 'RGBA',size,(100,50,20) if fmt=='JPEG' else (100,50,20,80))
    options = {}
    if orientation is not None:
        exif = Image.Exif()
        exif[274] = orientation
        exif[315] = 'synthetic author'
        exif[34853] = {1:'N',2:(22.0,1.0,1.0),3:'E',4:(113.0,1.0,1.0)}
        options['exif'] = exif
    if animated:
        options.update(save_all=True,append_images=[Image.new('RGBA',size,(20,100,50,120))],duration=[100,200],loop=2)
    stream = BytesIO()
    image.save(stream,format=fmt,**options)
    return stream.getvalue()


@pytest.fixture
def upload_settings(tmp_path):
    return Settings(_env_file=None,environment='test',upload_root=tmp_path/'images',
                    upload_metadata_root=tmp_path/'private',upload_public_base_url='https://images.example.test')


def changed(settings, **values):
    return Settings(_env_file=None,**(settings.model_dump() | values))


@pytest.mark.parametrize('fmt,ext,mime',[('JPEG','jpg','image/jpeg'),('PNG','png','image/png'),('WEBP','webp','image/webp')])
def test_format_and_below_threshold_bytes(upload_settings,fmt,ext,mime):
    data=image_bytes(fmt)
    assert process_image(BytesIO(data),upload_settings)==(data,ext,mime,[])


@pytest.mark.parametrize('fmt',['JPEG','PNG','WEBP'])
@pytest.mark.parametrize('orientation',[1,6])
def test_orientation_exception_and_metadata(upload_settings,fmt,orientation):
    original=image_bytes(fmt,orientation=orientation)
    data,_,_,reasons=process_image(BytesIO(original),upload_settings)
    if orientation==1:
        assert data==original and reasons==[]
    else:
        assert reasons==['exif_orientation']
        with Image.open(BytesIO(data)) as result:
            assert result.format==fmt and result.size==(6,8)
            assert not result.getexif()
            if fmt!='JPEG':
                assert result.getpixel((0,0))[3] < 255


@pytest.mark.parametrize('fmt',['JPEG','PNG','WEBP'])
def test_compression_threshold_quality_and_alpha(upload_settings,fmt,monkeypatch):
    settings=changed(upload_settings,upload_compress_threshold=1,upload_quality=91)
    data=image_bytes(fmt,orientation=1)
    original=Image.Image.save
    options=[]
    def save(self,fp,format=None,**kwargs):
        options.append(kwargs)
        return original(self,fp,format,**kwargs)
    monkeypatch.setattr(Image.Image,'save',save)
    result,_,_,reasons=process_image(BytesIO(data),settings)
    assert reasons==['compression_threshold']
    with Image.open(BytesIO(result)) as image:
        assert image.format==fmt and image.size==(8,6) and not image.getexif()
        if fmt!='JPEG':
            assert 'A' in image.getbands() and image.getpixel((0,0))[3]<255
    if fmt!='PNG':
        assert options[0]['quality']==91


@pytest.mark.parametrize('fmt',['PNG','WEBP'])
def test_all_animation_frames_decoded_and_preserved(upload_settings,fmt):
    data=image_bytes(fmt,animated=True)
    assert process_image(BytesIO(data),upload_settings)[0]==data
    result=process_image(BytesIO(data),changed(upload_settings,upload_compress_threshold=1))[0]
    with Image.open(BytesIO(result)) as image:
        assert image.n_frames==2 and image.info['loop']==2
        image.seek(1)
        image.load()
    with pytest.raises(APIError) as exc:
        process_image(BytesIO(data),changed(upload_settings,upload_max_pixels=48))
    assert exc.value.status_code==413


@pytest.mark.parametrize('data',[b'',b'not image',b'\x00\x00\x00\x18ftypheic',b'\xff\xd8\xff forged',b'\x89PNG\r\n\x1a\n forged'])
def test_invalid_formats(upload_settings,data):
    with pytest.raises(APIError) as exc:
        process_image(BytesIO(data),upload_settings)
    assert exc.value.status_code==415


@pytest.mark.parametrize('fmt',['JPEG','PNG','WEBP'])
def test_truncated_files(upload_settings,fmt):
    with pytest.raises(APIError) as exc:
        process_image(BytesIO(image_bytes(fmt)[:30]),upload_settings)
    assert exc.value.status_code==415


@pytest.mark.parametrize('limits',[{'upload_max_bytes':10},{'upload_max_pixels':47},{'upload_max_edge':7}])
def test_limits(upload_settings,limits):
    with pytest.raises(APIError) as exc:
        process_image(BytesIO(image_bytes()),changed(upload_settings,**limits))
    assert exc.value.status_code==413


def test_bomb_and_bounded_reads(upload_settings,monkeypatch):
    data=image_bytes()
    monkeypatch.setattr(Image,'MAX_IMAGE_PIXELS',30)
    with pytest.raises(APIError) as exc:
        process_image(BytesIO(data),upload_settings)
    assert exc.value.status_code==413
    stream=Mock()
    stream.read.return_value=b'x'*11
    with pytest.raises(APIError):
        process_image(stream,changed(upload_settings,upload_max_bytes=10))
    stream.read.assert_called_once_with(11)


def test_final_encoded_size_is_checked(upload_settings,monkeypatch):
    data=image_bytes()
    def oversized(self,fp,**kwargs):
        fp.write(b'x'*1001)
    monkeypatch.setattr(Image.Image,'save',oversized)
    with pytest.raises(APIError) as exc:
        process_image(BytesIO(data),changed(upload_settings,upload_max_bytes=1000,upload_compress_threshold=1))
    assert exc.value.status_code==413


def stored(settings,owner_type='user',owner_id=1,purpose='note_image'):
    service=LocalStorageService(settings)
    data=service.save(image_bytes(),'png','image/png',[],owner_type,owner_id,purpose)
    return service,data['image_path']


def test_manifest_and_reference_boundaries(upload_settings):
    service,path=stored(upload_settings)
    manifest=service.validate_upload_reference(path,'user',1,'note_image')
    assert manifest['status']=='temporary' and manifest['uploaded_at'].endswith('Z')
    for identity in [('user',2,'note_image'),('admin',1,'note_image'),('user',1,'dish_image')]:
        with pytest.raises(APIError) as exc:
            service.validate_upload_reference(path,*identity)
        assert exc.value.status_code==403
    for invalid in ['../secret',path+'/..','/'+path,path.replace('uploads/','uploads/../')]:
        with pytest.raises(APIError):
            service.validate_upload_reference(invalid,'user',1,'note_image')
    target,meta=service.paths(path)
    assert not meta.is_relative_to(service.root)
    target.write_bytes(b'tampered')
    with pytest.raises(APIError):
        service.validate_upload_reference(path,'user',1,'note_image')
    target.unlink()
    with pytest.raises(APIError):
        service.validate_upload_reference(path,'user',1,'note_image')
    before=meta.read_bytes()
    with pytest.raises(APIError):
        service.mark_upload_attached(path)
    assert meta.read_bytes()==before
    target.write_bytes(image_bytes())
    service.mark_upload_attached(path)
    with pytest.raises(APIError):
        service.validate_upload_reference(path,'user',1,'note_image')
    meta.unlink()
    with pytest.raises(APIError):
        service.validate_upload_reference(path,'user',1,'note_image')


def test_reference_lease_commit_and_failure(upload_settings):
    service,path=stored(upload_settings)
    with pytest.raises(RuntimeError):
        with service.reference_lease(path,'user',1,'note_image'):
            raise RuntimeError('DB transaction failed')
    assert service.read_manifest(path)[2]['status']=='temporary'
    with service.reference_lease(path,'user',1,'note_image'):
        pass
    assert service.read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('damage',['missing','sha256','size','limit'])
def test_mark_attached_requires_file_integrity(upload_settings,damage):
    service,path=stored(upload_settings)
    target,meta=service.paths(path)
    before=meta.read_bytes()
    if damage=='missing':
        target.unlink()
    elif damage=='sha256':
        data=target.read_bytes()
        target.write_bytes(bytes([data[0]^1])+data[1:])  # Same length: must check digest.
    elif damage=='size':
        target.write_bytes(target.read_bytes()+b'x')
    else:
        service=LocalStorageService(changed(upload_settings,upload_max_bytes=target.stat().st_size-1))
    with pytest.raises(APIError) as exc:
        service.mark_upload_attached(path)
    assert exc.value.status_code==400 and exc.value.code=='VALIDATION_ERROR'
    assert meta.read_bytes()==before and service.read_manifest(path)[2]['status']=='temporary'


@pytest.mark.parametrize('damage',['missing','sha256'])
def test_reference_lease_rechecks_before_archiving(upload_settings,damage):
    service,path=stored(upload_settings)
    target,meta=service.paths(path)
    before=meta.read_bytes()
    with pytest.raises(APIError):
        with service.reference_lease(path,'user',1,'note_image'):
            if damage=='missing':
                target.unlink()
            else:
                data=target.read_bytes()
                target.write_bytes(bytes([data[0]^1])+data[1:])
    assert meta.read_bytes()==before


@pytest.mark.parametrize('failure',['manifest','image'])
def test_partial_write_rolls_back(upload_settings,monkeypatch,failure):
    service=LocalStorageService(upload_settings)
    original=service.atomic_write
    def write(destination,data,staging):
        if (destination.suffix=='.json')==(failure=='manifest'):
            raise OSError('synthetic disk failure')
        original(destination,data,staging)
    monkeypatch.setattr(service,'atomic_write',write)
    with pytest.raises(OSError):
        service.save(image_bytes(),'png','image/png',[],'user',1,'note_image')
    assert not list(service.root.rglob('*.png')) and not list(service.meta.glob('*.json'))
    assert not list(service.staging.iterdir())


@pytest.mark.parametrize('url',['http://public.example.test','https://u:p@example.test','https://example.test/?x=1','https://example.test/#x'])
def test_untrusted_url_configuration(upload_settings,url):
    with pytest.raises(ValidationError):
        changed(upload_settings,upload_public_base_url=url)


def test_production_fail_closed_and_separate_metadata(upload_settings):
    with pytest.raises(ValidationError):
        Settings(_env_file=None,environment='production')
    for path in [upload_settings.upload_root,upload_settings.upload_root/'private',upload_settings.upload_root.parent]:
        with pytest.raises(ValidationError):
            changed(upload_settings,upload_metadata_root=path)
    assert changed(upload_settings,environment='production').environment=='production'
