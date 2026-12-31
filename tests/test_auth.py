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
    assert 'google-auth reported: none' in str(info.value)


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
    assert auth.renew_hint().endswith(f'\n  {auth.LOGIN_COMMAND}')
    every_scope = auth.renew_hint(every_scope=True)
    assert every_scope.endswith(f'\n  {auth.LOGIN_COMMAND} --scopes all')


def test_the_standard_variable_wins_over_a_saved_login(adc, login_file, monkeypatch):
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS', '/key.json')
    save(login_file, json.dumps(SAVED))
    auth.credentials()
    assert adc == [list(auth.SCOPES)]
    # The file can be a service account key, which no login renews.
    for hint in (auth.renew_hint(), auth.renew_hint(every_scope=True)):
        assert 'replace the file it names' in hint
        assert 'login' not in hint


def test_without_a_saved_login_gcloud_renews():
    assert auth.renew_hint().endswith(auth.GCLOUD_LOGIN_COMMAND)


@pytest.mark.parametrize('content', [None, '', 'not json', '{}'])
def test_a_bad_file_in_the_variable_is_named(
    login_file, monkeypatch, tmp_path, content
):
    key = tmp_path / 'key.json'
    if content is not None:
        key.write_text(content)
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS', str(key))
    save(login_file, json.dumps(SAVED))
    with pytest.raises(ToolError, match='unset the variable') as info:
        auth.credentials()
    assert str(key) in str(info.value)
    # Following the setup steps would change nothing while the variable is set.
    assert auth.PERSONAL_MODE_URL not in str(info.value)


def test_a_folder_in_the_variable_is_named(monkeypatch, tmp_path):
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS', str(tmp_path))
    with pytest.raises(ToolError, match='unset the variable'):
        auth.credentials()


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
