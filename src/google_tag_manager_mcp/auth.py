"""Finds the Google credentials that API calls run with.

No OAuth client ships with this package; every user brings their own. The first
of these that exists wins:

1. ``GOOGLE_APPLICATION_CREDENTIALS``, the standard variable.
2. ``CREDENTIALS_FILE``, written by ``google-tag-manager-mcp login``.
3. gcloud's Application Default Credentials (ADC) file.

``google.auth.default()`` handles 1 and 3, including their quota project.
"""

import os
import subprocess
import threading
from pathlib import Path
from typing import Any
from unittest.mock import patch

import google.auth
import google.auth.exceptions
from google.auth.credentials import Credentials
from google.oauth2.credentials import Credentials as UserCredentials
from mcp.server.mcpserver.exceptions import ToolError

SCOPE_PREFIX = 'https://www.googleapis.com/auth/'
SCOPES = tuple(
    SCOPE_PREFIX + name
    for name in (
        'tagmanager.readonly',
        'tagmanager.edit.containers',
        'tagmanager.delete.containers',
        'tagmanager.edit.containerversions',
        'tagmanager.publish',
        'tagmanager.manage.users',
        'tagmanager.manage.accounts',
    )
)
# expanduser() rather than Path.home(), which raises when there is no home directory.
CREDENTIALS_FILE = Path(
    os.path.expanduser('~/.config/google-tag-manager-mcp/credentials.json')
)

# Google's one-page setup for a client that only its creator can sign in with.
PERSONAL_MODE_URL = 'https://console.cloud.google.com/auth/overview/personal'
ENABLE_API_URL = (
    'https://console.cloud.google.com/flows/enableapi?apiid=tagmanager.googleapis.com'
)
LOGIN_COMMAND = 'google-tag-manager-mcp login'
EVERY_SCOPE = 'all'  # The value of --scopes that asks for all of SCOPES.
# cloud-platform unlocks nothing in GTM, but gcloud rejects a login without it, and
# it is what lets a quota project other than the OAuth client's own be validated.
GCLOUD_LOGIN_COMMAND = (
    'gcloud auth application-default login'
    ' --client-id-file=YOUR_DESKTOP_CLIENT.json'
    f' --scopes={",".join((*SCOPES, SCOPE_PREFIX + "cloud-platform"))}'
)
SETUP_HINT = (
    'The user sets this up once, in a browser and a terminal:\n'
    f'  1. Open {PERSONAL_MODE_URL}\n'
    '     with the Google account that has access to Tag Manager, create a\n'
    '     Desktop app client for an AI-powered agent and download its JSON.\n'
    '  2. Enable the Tag Manager API in the project that step 1 created:\n'
    f'     {ENABLE_API_URL}\n'
    f'  3. Run: {LOGIN_COMMAND} PATH_TO_THAT_JSON\n'
    'Other ways to sign in, such as a service account:\n'
    'https://github.com/jinchliu/google-tag-manager-mcp/blob/main/docs/'
    'authentication.md'
)

_lock = threading.Lock()
_credentials: Credentials | None = None
_ORIGINAL_POPEN = subprocess.Popen


def _safe_popen(*args: Any, **kwargs: Any) -> subprocess.Popen[Any]:
    """``subprocess.Popen`` with stdin defaulting to DEVNULL.

    On Windows, ``google.auth.default()`` may spawn gcloud without redirecting
    stdin; the child then inherits the event loop's stdio handles used by the
    MCP transport and deadlocks. A closed stdin avoids that.
    """
    if kwargs.get('stdin') is None:
        kwargs['stdin'] = subprocess.DEVNULL
    return _ORIGINAL_POPEN(*args, **kwargs)


def _default_credentials() -> tuple[Credentials, str | None]:
    """Runs ``google.auth.default()`` with child processes kept off our stdio."""
    # start() and stop() rather than a with block: Pylance does not narrow a type
    # assigned inside one, because the context manager might swallow exceptions.
    patcher = patch('subprocess.Popen', new=_safe_popen)
    patcher.start()
    try:
        return google.auth.default(scopes=list(SCOPES))
    finally:
        patcher.stop()


def uses_variable() -> bool:
    """True when ``GOOGLE_APPLICATION_CREDENTIALS`` names the credentials to use."""
    return bool(os.environ.get('GOOGLE_APPLICATION_CREDENTIALS'))


def _uses_login_file() -> bool:
    return not uses_variable() and CREDENTIALS_FILE.exists()


def _login_credentials() -> Credentials:
    """Reads the file that the login command wrote.

    ``GOOGLE_CLOUD_QUOTA_PROJECT`` is not applied here: a login asks for no
    cloud-platform scope, so it can only use the quota of the client's own project.
    """
    try:
        saved: Credentials = UserCredentials.from_authorized_user_file(  # type: ignore[no-untyped-call]
            str(CREDENTIALS_FILE)
        )
    except (OSError, ValueError) as error:
        raise ToolError(
            f'Cannot read the saved login in {CREDENTIALS_FILE}: {error}\n{SETUP_HINT}'
        ) from error
    return saved


def credentials() -> Credentials:
    """Loads the credentials once per process, or until ``forget()``; thread-safe."""
    global _credentials
    with _lock:
        if _credentials is None:
            if _uses_login_file():
                _credentials = _login_credentials()
                return _credentials
            try:
                _credentials, _ = _default_credentials()
            except (google.auth.exceptions.DefaultCredentialsError, OSError) as error:
                if uses_variable():
                    raise ToolError(
                        'GOOGLE_APPLICATION_CREDENTIALS is set, but the file it names'
                        f' cannot be used: {error}\nCorrect the path, or unset the'
                        f' variable to use the login of `{LOGIN_COMMAND}`. Then restart'
                        ' the MCP client.'
                    ) from error
                raise ToolError(
                    f'No Google credentials found. {SETUP_HINT}\n'
                    f'What google-auth reported: {error}'
                ) from error
        return _credentials


def forget() -> None:
    """Drops the loaded credentials, so that the next call reads them again."""
    global _credentials
    with _lock:
        _credentials = None


def renew_hint(*, every_scope: bool = False) -> str:
    """Says how to renew the credentials now in use.

    Without ``every_scope``, a saved login keeps the scopes it has, so that renewing
    it does not undo a choice such as read-only access.
    """
    scopes = ' with all scopes' if every_scope else ''
    if uses_variable():
        # The file can be a service account key, which no login renews.
        return (
            'GOOGLE_APPLICATION_CREDENTIALS selects the credentials: renew or replace'
            f' the file it names{scopes}, then retry.'
        )
    command = GCLOUD_LOGIN_COMMAND
    if _uses_login_file():
        command = LOGIN_COMMAND
        if every_scope:
            command += f' --scopes {EVERY_SCOPE}'
    return f'Log in again{scopes}, then retry:\n  {command}'
