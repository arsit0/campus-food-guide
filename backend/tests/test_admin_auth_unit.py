import base64
from hashlib import sha256
import warnings

from argon2 import extract_parameters, Type
import pytest
from pydantic import ValidationError

from app.cli import create_admin
from app.core.admin_security import DUMMY_HASH, generate_token, hash_password, token_digest, verify_password
from app.core.logging_config import redact_sensitive_text
from app.schemas.admin_auth import AdminLoginRequest

PASSWORD = 'Synthetic-test-password-123!'


@pytest.mark.parametrize('username',['admin','admin_01','a.admin','a-b','a'*32,'123'])
def test_username_allowed(username):
    assert AdminLoginRequest(username=username,password=PASSWORD).username == username


@pytest.mark.parametrize('username',['.admin','_admin','-admin','Admin',' admin','admin ','ab','a'*33,'管理员','a\nb','admin\n'])
def test_username_rejected(username):
    with pytest.raises(ValidationError):
        AdminLoginRequest(username=username,password=PASSWORD)


@pytest.mark.parametrize('password',['x'*11,'x'*129,None,123,True])
def test_password_rejected(password):
    with pytest.raises(ValidationError):
        AdminLoginRequest(username='admin',password=password)


@pytest.mark.parametrize('password',['x'*12,'x'*128,'  spaces-stay  '])
def test_password_not_transformed(password):
    payload = AdminLoginRequest(username='admin',password=password)
    assert payload.password.get_secret_value() == password
    assert password not in repr(payload)


def test_password_parameters_dummy_and_random_salt():
    first, second = hash_password(PASSWORD),hash_password(PASSWORD)
    assert first != second
    for phc in [first,second,DUMMY_HASH]:
        params = extract_parameters(phc)
        assert (params.type,params.memory_cost,params.time_cost,params.parallelism)==(Type.ID,65536,3,1)
    assert verify_password(first,PASSWORD)
    assert not verify_password(first,PASSWORD+'wrong')
    assert not verify_password(DUMMY_HASH,PASSWORD)
    assert not verify_password('malformed',PASSWORD)


def test_token_randomness_digest_and_redaction():
    tokens = [generate_token() for _ in range(10)]
    assert len(set(tokens)) == 10
    for token in tokens:
        assert token.startswith('adm_') and len(base64.urlsafe_b64decode(token[4:]+'=')) == 32
        assert token_digest(token) == sha256(token.encode()).digest()
        assert len(token_digest(token)) == 32
        assert token not in redact_sensitive_text('token='+token)
    assert DUMMY_HASH not in redact_sensitive_text('password_hash='+DUMMY_HASH)


@pytest.mark.parametrize('mode',['mismatch','bad_username','args','echo_fallback'])
def test_cli_rejects_without_database(monkeypatch,capsys,mode):
    monkeypatch.setattr('builtins.input',lambda prompt:'.admin' if mode=='bad_username' else 'admin')
    calls = []
    def getpass(prompt):
        calls.append(prompt)
        if mode=='echo_fallback':
            warnings.warn('Cannot disable echo',create_admin.GetPassWarning)
        return PASSWORD+('different' if mode=='mismatch' and len(calls)==2 else '')
    monkeypatch.setattr(create_admin,'getpass',getpass)
    monkeypatch.setattr(create_admin,'get_session_factory',lambda:pytest.fail('must not open database'))
    assert create_admin.main(['--password',PASSWORD] if mode=='args' else []) == 2
    output = capsys.readouterr()
    assert PASSWORD not in output.out+output.err
