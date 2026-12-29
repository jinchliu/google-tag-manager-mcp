import json

import google.auth.exceptions
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from google_tag_manager_mcp import auth

pytestmark = pytest.mark.usefixtures('login_file')

SAVED = {
    'type': 'authorized_user',
    'client_id': 'id',
    'client_secret': 'secret',
    'refresh_token': 'refresh',
    'scopes': [auth.SCOPES[0]],
}


@pytest.fixture
def adc(monkeypatch):
    """Replaces ``google.auth.default()`` and records the scopes it is given."""
    calls = []

    def fake_default(scopes):
        calls.append(scopes)
        return object(), None

    monkeypatch.setattr(auth.google.auth, 'default', fake_default)
    return calls


def save(path, content):
    path.parent.mkdir(parents=True)
    path.write_text(content)


def test_missing_credentials_give_the_setup_steps(monkeypatch):
    def missing(scopes):
        raise google.auth.exceptions.DefaultCredentialsError('none')

    monkeypatch.setattr(auth.google.auth, 'default', missing)
    with pytest.raises(ToolError) as info:
        auth.credentials()
    assert auth.PERSONAL_MODE_URL in str(info.value)
    assert auth.ENABLE_API_URL in str(info.value)
    assert auth.LOGIN_COMMAND in str(info.value)


def test_credentials_are_loaded_once_until_forgotten(adc):
    first = auth.credentials()
    assert auth.credentials() is first
    assert adc == [list(auth.SCOPES)]
    auth.forget()
    assert auth.credentials() is not first


def test_a_saved_login_wins_over_gcloud(adc, login_file, monkeypatch):
    # The quota project needs a cloud-platform scope that a login does not have.
    monkeypatch.setenv('GOOGLE_CLOUD_QUOTA_PROJECT', 'other-project')
    save(login_file, json.dumps(SAVED))
    credentials = auth.credentials()
    assert credentials.refresh_token == 'refresh'
    assert credentials.scopes == SAVED['scopes']
    assert credentials.quota_project_id is None
    assert credentials.expired
    assert adc == []
    assert auth.renew_command() == auth.LOGIN_COMMAND
    every_scope = auth.renew_command(every_scope=True)
    assert every_scope == f'{auth.LOGIN_COMMAND} --scopes all'


def test_the_standard_variable_wins_over_a_saved_login(adc, login_file, monkeypatch):
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS', '/key.json')
    save(login_file, json.dumps(SAVED))
    auth.credentials()
    assert adc == [list(auth.SCOPES)]
    assert auth.renew_command() == auth.GCLOUD_LOGIN_COMMAND


@pytest.mark.parametrize('content', ['', '{}', 'not json'])
def test_a_broken_login_file_says_which_file(adc, login_file, content):
    save(login_file, content)
    with pytest.raises(ToolError, match='Cannot read the saved login') as info:
        auth.credentials()
    assert str(login_file) in str(info.value)


def test_gcloud_command_requests_every_scope():
    for scope in auth.SCOPES:
        assert scope in auth.GCLOUD_LOGIN_COMMAND
    assert 'cloud-platform' in auth.GCLOUD_LOGIN_COMMAND
    assert len(auth.SCOPES) == 7
