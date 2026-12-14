import json
import os
from unittest.mock import Mock

import pytest

from app.cli import audit_images, cleanup_uploads
from app.core.errors import APIError
from app.services.image_audit import inventory
from app.services.image_identity import binding
from app.services.storage_service import LocalStorageService
from test_upload_unit import stored, upload_settings


def empty_database():
    session = Mock()
    session.execute.return_value.mappings.return_value = []
    session.scalars.return_value = []
    return session


@pytest.mark.parametrize('version', [None, 1, 2])
def test_manifest_read_compatibility(upload_settings, version):
    service, path = stored(upload_settings)
    _, meta, value = service.read_manifest(path)
    if version is not None:
        value.update(manifest_version=version)
    if version == 2:
        value.update(status='attached', binding=binding(23, 41))
    service.write_manifest(meta, value)
    assert service.read_manifest(path)[2] == value


@pytest.mark.parametrize('change', [
    {'manifest_version': True}, {'manifest_version': 3}, {'manifest_version': 1},
    {'binding': None}, {'binding': {}}, {'binding': dict(binding(23, 41), parent_id=False)},
    {'binding': dict(binding(23, 41), resource_id=-1)},
    {'binding': dict(binding(23, 41), resource_type='dish')},
    {'binding': dict(binding(23, 41), extra=1)}, {'status': 'temporary'},
    {'owner_type': 'admin'}, {'owner_id': True}, {'size_bytes': False}, {'sha256': 'bad'},
    {'uploaded_at': 'invalid'}, 'missing_binding', 'duplicate_key'
])
def test_malformed_v2_fails_closed(upload_settings, change):
    service, path = stored(upload_settings)
    _, meta, value = service.read_manifest(path)
    value.update(manifest_version=2, status='attached', binding=binding(23, 41))
    if change == 'missing_binding':
        del value['binding']
    elif isinstance(change, dict):
        value.update(change)
    service.write_manifest(meta, value)
    if change == 'duplicate_key':
        meta.write_text('{"owner_id": 2,' + meta.read_text()[1:])
    with pytest.raises(APIError):
        service.read_manifest(path)


def test_audit_and_dry_run_do_not_bootstrap_storage(upload_settings, monkeypatch, capsys):
    session = empty_database()
    from contextlib import nullcontext
    for cli in (audit_images, cleanup_uploads):
        monkeypatch.setattr(cli, 'get_settings', lambda: upload_settings)
        monkeypatch.setattr(cli, 'get_session_factory', lambda: lambda: nullcontext(session))
        assert cli.main([]) == 0
        assert json.loads(capsys.readouterr().out)['errors'] == 0
        assert list(upload_settings.upload_root.parent.iterdir()) == []
    session.commit.assert_not_called()
    session.flush.assert_not_called()


@pytest.mark.parametrize('cli', [audit_images, cleanup_uploads])
def test_cli_failures_redact_exceptions(upload_settings, monkeypatch, capsys, cli):
    monkeypatch.setattr(cli, 'get_settings', lambda: upload_settings)

    def unavailable():
        raise RuntimeError('secret-token ' + str(upload_settings.upload_root))

    monkeypatch.setattr(cli, 'get_session_factory', unavailable)
    assert cli.main([]) != 0
    out = capsys.readouterr()
    assert json.loads(out.out)['errors'] == 1
    assert out.err == '' and 'secret-token' not in out.out and str(upload_settings.upload_root) not in out.out


def test_audit_orphans_malformed_metadata_and_untrusted_names(upload_settings):
    service, path = stored(upload_settings)
    target, meta = service.paths(path)
    service.mark_upload_attached(path)
    (service.root / 'secret-token').write_bytes(b'unknown')
    (service.meta / 'secret-token.json').write_text('{')
    report = inventory(empty_database(), service)
    assert report['counts'] == dict(invalid_path=1, unreferenced_file=1,
                                    unreferenced_manifest=1, invalid_metadata_file=1)
    assert 'secret-token' not in json.dumps(report)
    assert target.exists() and meta.exists()


@pytest.mark.parametrize('platform', ['posix', 'windows'])
def test_unlink_barriers_and_absent_retry(upload_settings, monkeypatch, platform):
    service, path = stored(upload_settings)
    target, meta = service.paths(path)
    calls = []
    monkeypatch.setattr('app.services.storage_service.DIRECTORY_FSYNC_SUPPORTED', platform == 'posix')
    monkeypatch.setattr(os, 'open', lambda directory, flags: calls.append(directory) or 42)
    monkeypatch.setattr(os, 'fsync', lambda fd: calls.append(fd))
    monkeypatch.setattr(os, 'close', lambda fd: calls.append(-fd))
    service.durable_unlink(target)
    service.durable_unlink(target)
    service.durable_unlink(meta)
    expected = [target.parent, 42, -42] * 2 + [meta.parent, 42, -42]
    assert calls == (expected if platform == 'posix' else [])
    assert not target.exists() and not meta.exists()
