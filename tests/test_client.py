import anyio
import anyio.from_thread
import anyio.to_thread
import google.auth.exceptions
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from google_tag_manager_mcp import auth, client

LIST = 'accounts.containers.workspaces.tags.list'
UPDATE = 'accounts.containers.workspaces.tags.update'
DELETE = 'accounts.containers.workspaces.tags.delete'
WORKSPACE = 'accounts/1/containers/2/workspaces/3'


def error_body(status, reason, message):
    return {
        'error': {
            'code': 0,
            'message': message,
            'status': status,
            'errors': [{'reason': reason, 'message': message, 'domain': 'global'}],
        }
    }


def list_request():
    return client.request(LIST, parent=WORKSPACE)


def test_success_returns_the_payload(http, clock):
    http.queue({'tag': [{'tagId': '4'}]})
    assert client.execute(list_request(), mutating=False) == {'tag': [{'tagId': '4'}]}
    assert clock.sleeps == []
    assert http.last['uri'].endswith('/workspaces/3/tags?alt=json')


def delete_request():
    # Declares no response, so the discovery client returns the body as bytes.
    return client.request(DELETE, path=f'{WORKSPACE}/tags/4')


@pytest.mark.parametrize('body', [None, b'', b' \n', {}])
def test_empty_response_becomes_an_empty_dict(http, clock, body):
    for request, mutating in [(list_request(), False), (delete_request(), True)]:
        http.queue(body)
        assert client.execute(request, mutating=mutating) == {}


@pytest.mark.parametrize(
    'body', [b'<html>Sign in</html>', '<html>登录</html>'.encode('gbk'), []]
)
def test_an_answer_that_is_not_an_object_is_no_empty_result(http, clock, body):
    http.queue(body)
    with pytest.raises(ToolError, match='not a JSON object') as info:
        client.execute(list_request(), mutating=False)
    assert 'may have been made' not in str(info.value)

    http.queue(body)
    with pytest.raises(ToolError, match='not a JSON object.*may have been made'):
        client.execute(delete_request(), mutating=True)


def test_an_answer_that_is_not_json_is_quoted_in_short(http, clock):
    http.queue(b'<html>Sign in</html>' + b'x' * 5000)
    with pytest.raises(ToolError, match='<html>Sign in</html>') as info:
        client.execute(list_request(), mutating=False)
    assert len(str(info.value)) < 1000


def test_429_is_retried_after_retry_after(http, clock):
    http.queue(
        error_body('RESOURCE_EXHAUSTED', 'rateLimitExceeded', 'slow down'),
        429,
        **{'retry-after': '7'},
    )
    http.queue({'tag': []})
    assert client.execute(list_request(), mutating=False) == {'tag': []}
    assert clock.sleeps[0] == 7.0
    assert len(http.calls) == 2
    assert client.pacer.cool_down is True


def test_403_with_quota_reason_is_retried_with_backoff(http, clock):
    http.queue(error_body('PERMISSION_DENIED', 'userRateLimitExceeded', 'quota'), 403)
    http.queue({'tag': []})
    client.execute(list_request(), mutating=False)
    assert 1.0 <= clock.sleeps[0] <= 2.0
    assert len(http.calls) == 2


def test_403_without_quota_reason_is_not_retried(http, clock):
    http.queue(error_body('PERMISSION_DENIED', 'forbidden', 'no access'), 403)
    with pytest.raises(ToolError, match='Permission denied'):
        client.execute(list_request(), mutating=False)
    assert len(http.calls) == 1


def test_5xx_is_retried_for_reads_only(http, clock):
    http.queue(error_body('UNAVAILABLE', 'backendError', 'try later'), 503)
    http.queue({'tag': []})
    assert client.execute(list_request(), mutating=False) == {'tag': []}
    assert len(http.calls) == 2

    write = client.request(
        UPDATE, path=f'{WORKSPACE}/tags/4', fingerprint='1', body={'name': 'x'}
    )
    http.queue(error_body('UNAVAILABLE', 'backendError', 'try later'), 503)
    with pytest.raises(ToolError, match='HTTP 503.*try later. The change may have'):
        client.execute(write, mutating=True)
    assert len(http.calls) == 3
    assert len(clock.sleeps) == 1


def test_gives_up_after_max_retries(http, clock):
    for _ in range(client.MAX_RETRIES + 1):
        http.queue(
            error_body('RESOURCE_EXHAUSTED', 'rateLimitExceeded', 'slow down'), 429
        )
    with pytest.raises(ToolError, match='kept failing'):
        client.execute(list_request(), mutating=False)
    assert len(http.calls) == client.MAX_RETRIES + 1


def test_scope_error_names_the_needed_scopes_and_the_login_command(
    http, clock, login_file
):
    error = error_body(
        'PERMISSION_DENIED',
        'insufficientPermissions',
        'Request had insufficient authentication scopes.',
    )
    http.queue(error, 403)
    with pytest.raises(ToolError) as info:
        client.execute(list_request(), mutating=False)
    text = str(info.value)
    assert 'tagmanager.readonly' in text
    assert 'gcloud auth application-default login' in text


def test_scope_error_with_a_saved_login_asks_for_every_scope(http, clock, login_file):
    login_file.parent.mkdir()
    login_file.touch()
    error = error_body(
        'PERMISSION_DENIED',
        'insufficientPermissions',
        'Request had insufficient authentication scopes.',
    )
    http.queue(error, 403)
    # A plain login would ask for the scopes it already has.
    with pytest.raises(ToolError, match=f'{auth.LOGIN_COMMAND} --scopes all'):
        client.execute(list_request(), mutating=False)


def test_api_not_enabled_points_at_the_quota_project(http, clock):
    http.queue(
        error_body(
            'PERMISSION_DENIED', 'accessNotConfigured', 'Access Not Configured.'
        ),
        403,
    )
    with pytest.raises(ToolError, match='not enabled on the quota project'):
        client.execute(list_request(), mutating=False)


def test_fingerprint_mismatch_is_explained(http, clock):
    write = client.request(
        UPDATE, path=f'{WORKSPACE}/tags/4', fingerprint='1', body={'name': 'x'}
    )
    http.queue(
        error_body(
            'INVALID_ARGUMENT',
            'badRequest',
            'The provided entity fingerprint is not valid.',
        ),
        400,
    )
    with pytest.raises(ToolError, match='fingerprint mismatch'):
        client.execute(write, mutating=True)


def test_400_diagnoses_unknown_fields_and_bad_enums(http, clock):
    body = {'name': 'x', 'firingTriggerIds': ['1'], 'tagFiringOption': 'always'}
    write = client.request(
        UPDATE, path=f'{WORKSPACE}/tags/4', fingerprint='1', body=body
    )
    http.queue(error_body('INVALID_ARGUMENT', 'badRequest', 'Bad Request'), 400)
    with pytest.raises(ToolError) as info:
        client.execute(write, mutating=True)
    text = str(info.value)
    assert 'unknown fields for Tag: firingTriggerIds' in text
    assert 'tagFiringOption must be one of' in text
    assert "gtm_describe_schema('Tag')" in text


def test_error_text_is_short_and_loses_no_detail(http, clock):
    first = {'message': 'name: Required.\n', 'reason': 'badRequest'}
    second = {'message': 'type: Unknown.', 'reason': 'badRequest'}
    error = {'code': 400, 'message': 'name: Required.', 'errors': [first, second]}
    http.queue({'error': error}, 400)
    with pytest.raises(ToolError) as info:
        client.execute(list_request(), mutating=False)
    assert str(info.value) == (
        'Invalid request (HTTP 400): name: Required.; type: Unknown'
    )

    rule = {'@type': 'BadRequest', 'fieldViolations': [{'field': 'tag.name'}]}
    http.queue({'error': {'code': 400, 'message': 'Bad', 'details': [rule]}}, 400)
    with pytest.raises(ToolError, match='tag.name'):
        client.execute(list_request(), mutating=False)


def test_404_explains_paths(http, clock):
    http.queue(error_body('NOT_FOUND', 'notFound', 'Not found'), 404)
    with pytest.raises(ToolError, match='Check the path against gtm_list'):
        client.execute(list_request(), mutating=False)


def test_refresh_error_asks_for_a_new_login(http, clock, login_file, monkeypatch):
    monkeypatch.setattr(auth, '_credentials', object())
    login_file.parent.mkdir()
    login_file.touch()
    error = 'invalid_grant: Token has been expired or revoked.'
    http.queue(google.auth.exceptions.RefreshError(error, {'error': 'invalid_grant'}))
    with pytest.raises(
        ToolError, match=f'invalid_grant.*Log in again.*\\n.*{auth.LOGIN_COMMAND}$'
    ):
        client.execute(list_request(), mutating=False)
    # The next call has to read the new login, without a restart.
    assert auth._credentials is None
    assert client._service is None


def test_a_deleted_client_asks_for_a_new_one(http, clock, login_file):
    login_file.parent.mkdir()
    login_file.touch()
    error = 'deleted_client: The OAuth client was deleted.'
    http.queue(google.auth.exceptions.RefreshError(error, {}))
    # A plain login would use the deleted client again.
    with pytest.raises(ToolError, match='The OAuth client was deleted') as info:
        client.execute(list_request(), mutating=False)
    assert f'{auth.LOGIN_COMMAND} PATH_TO_THAT_JSON' in str(info.value)


def test_a_deleted_client_in_the_variable_points_at_its_file(
    http, clock, login_file, monkeypatch
):
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS', '/key.json')
    error = 'deleted_client: The OAuth client was deleted.'
    http.queue(google.auth.exceptions.RefreshError(error, {}))
    with pytest.raises(ToolError, match='deleted.*replace the file it names'):
        client.execute(list_request(), mutating=False)


@pytest.mark.parametrize(
    ('error', 'text'),
    [
        (
            google.auth.exceptions.RefreshError('backend_error', retryable=True),
            'backend_error. Retry in a minute',
        ),
        (
            google.auth.exceptions.RefreshError('', retryable=False),
            'the answer was empty. Retry in a minute',
        ),
        (
            google.auth.exceptions.RefreshError('<!DOCTYPE html>Error 502'),
            'Error 502. Retry in a minute',
        ),
        (
            google.auth.exceptions.TransportError('no route to oauth2.googleapis.com'),
            'no route to oauth2.googleapis.com. Check connectivity',
        ),
    ],
)
def test_a_passing_token_failure_keeps_the_login(http, clock, monkeypatch, error, text):
    saved = object()
    monkeypatch.setattr(auth, '_credentials', saved)
    http.queue(error)
    with pytest.raises(ToolError, match=text) as info:
        client.execute(delete_request(), mutating=True)
    assert 'no new login is needed' in str(info.value)
    # Without a token nothing was sent.
    assert 'may have been made' not in str(info.value)
    assert auth._credentials is saved


def test_network_error_is_reported(http, clock):
    http.queue(OSError('boom'))
    with pytest.raises(ToolError, match='Network error') as info:
        client.execute(list_request(), mutating=False)
    assert 'may have been made' not in str(info.value)

    http.queue(OSError('boom'))
    with pytest.raises(ToolError, match='may have been made'):
        client.execute(list_request(), mutating=True)


@pytest.mark.anyio
async def test_a_call_cancelled_while_it_waits_is_not_sent(http, clock, monkeypatch):
    monkeypatch.setattr(client, 'pacer', client.Pacer(capacity=1))
    http.queue({})
    client.execute(delete_request(), mutating=True)
    with anyio.CancelScope() as scope:

        def give_up(seconds):
            clock.sleep(seconds)
            anyio.from_thread.run_sync(scope.cancel)

        monkeypatch.setattr(client, 'sleep', give_up)
        # The SDK runs a tool in a thread like this one.
        await anyio.to_thread.run_sync(
            lambda: client.execute(delete_request(), mutating=True)
        )
    assert scope.cancelled_caught
    assert clock.sleeps == [100.0]
    assert len(http.calls) == 1


def test_pacer_waits_when_the_window_is_full(clock):
    pacer = client.Pacer(capacity=2, window=100.0)
    pacer.wait()
    clock.now += 10
    pacer.wait()
    pacer.wait()
    assert clock.sleeps == [90.0]
    assert list(pacer.sent) == [1010.0, 1100.0]


def test_pacer_spaces_requests_after_a_rejection(clock):
    pacer = client.Pacer(capacity=5)
    pacer.wait()
    pacer.rejected()
    pacer.wait()
    assert clock.sleeps == [client.COOL_DOWN_INTERVAL_SECONDS]
