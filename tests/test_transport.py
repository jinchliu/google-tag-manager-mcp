"""Dropped connections, with the real HTTP library and a loopback server."""

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import httplib2
import pytest
from google.auth.credentials import AnonymousCredentials, Credentials
from mcp.server.mcpserver.exceptions import ToolError

from google_tag_manager_mcp import auth, client

OK = 'answer and keep the connection'
UNAUTHORIZED = 'answer 401 and keep the connection'
STALE = 'answer, then close without announcing it'
DROP = 'close without an answer'
CUT = 'close in the middle of the answer'

WORKSPACE = 'accounts/1/containers/2/workspaces/3'
READ = f'GET /tagmanager/v2/{WORKSPACE}/tags'
WRITE = f'POST /tagmanager/v2/{WORKSPACE}/tags'
TOKEN = 'POST /token'


class Handler(BaseHTTPRequestHandler):
    """Records each request and follows the next step of the script."""

    protocol_version = 'HTTP/1.1'

    def answer(self):
        # Unread bytes would turn the close into a reset, which is not resent.
        self.rfile.read(int(self.headers.get('content-length', 0)))
        self.server.seen.append(f'{self.command} {urlsplit(self.path).path}')
        step = self.server.script.pop(0)
        self.close_connection = step in {STALE, DROP, CUT}
        if step == DROP:
            return
        self.send_response(401 if step == UNAUTHORIZED else 200)
        self.send_header('Content-Length', '2')
        self.end_headers()
        self.wfile.write(b'{' if step == CUT else b'{}')

    do_GET = do_POST = answer

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch, clock):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.script, server.seen = [], []
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def connect(connection):
        """Reaches only this server, whatever the host, without DNS or TLS."""
        connection.sock = socket.create_connection(server.server_address, timeout=5)

    monkeypatch.setattr(httplib2.HTTPSConnectionWithTimeout, 'connect', connect)
    monkeypatch.setattr(auth, 'credentials', AnonymousCredentials)
    monkeypatch.setattr(client, '_service', None)
    yield server
    client.service().close()
    server.shutdown()
    server.server_close()


def read():
    request = client.request(
        'accounts.containers.workspaces.tags.list', parent=WORKSPACE
    )
    return client.execute(request, mutating=False)


def write():
    request = client.request(
        'accounts.containers.workspaces.tags.create',
        parent=WORKSPACE,
        body={'name': 'x'},
    )
    return client.execute(request, mutating=True)


@pytest.mark.parametrize('failure', [DROP, CUT])
@pytest.mark.parametrize('before', [[], [OK]])
def test_a_write_without_a_full_answer_is_sent_once(server, before, failure):
    server.script = [*before, failure, OK]
    for _ in before:
        read()
    with pytest.raises(ToolError, match='may have been made'):
        write()
    assert server.seen == [READ] * len(before) + [WRITE]


def test_a_write_does_not_use_a_stale_connection(server):
    server.script = [STALE, OK]
    read()
    assert write() == {}
    assert server.seen == [READ, WRITE]


def test_a_read_that_is_cut_off_is_reported_and_the_next_one_works(server):
    server.script = [CUT, OK]
    with pytest.raises(ToolError, match='Network error.*IncompleteRead'):
        read()
    assert read() == {}


def test_a_read_is_sent_again_even_after_a_write(server):
    server.script = [DROP, OK, OK, DROP, OK]
    assert read() == {}
    assert write() == {}
    assert read() == {}
    assert server.seen == [READ, READ, WRITE, READ, READ]


def test_a_rejected_write_still_refreshes_the_token(server, monkeypatch):
    class Login(Credentials):
        def refresh(self, request):
            request('https://oauth2.googleapis.com/token', method='POST')
            self.token = 'fresh'

    login = Login()
    login.token = 'revoked early'
    monkeypatch.setattr(auth, 'credentials', lambda: login)
    # The token request changes nothing in Tag Manager, so it may be sent again.
    server.script = [UNAUTHORIZED, DROP, OK, OK]
    assert write() == {}
    assert server.seen == [WRITE, TOKEN, TOKEN, WRITE]
