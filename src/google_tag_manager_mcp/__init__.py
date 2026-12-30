"""MCP server for the Google Tag Manager API v2."""

import argparse
from importlib import metadata
from pathlib import Path

_DISTRIBUTION = 'google-tag-manager-mcp'


def package_version() -> str:
    """Returns the installed distribution version, or 'unknown' from a bare checkout."""
    try:
        return metadata.version(_DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return 'unknown'


def main() -> None:
    """Console-script entry point: serves MCP over stdio, or runs ``login``."""
    parser = argparse.ArgumentParser(
        prog=_DISTRIBUTION,
        description='Serves the Google Tag Manager API over MCP on stdio.',
    )
    login_parser = parser.add_subparsers(dest='command').add_parser(
        'login', help='sign in to Google with your own OAuth client'
    )
    login_parser.add_argument(
        'client_file',
        nargs='?',
        type=Path,
        help='JSON of a Desktop app OAuth client; leave it out to sign in again',
    )
    login_parser.add_argument(
        '--scopes',
        help='comma-separated scopes to ask for, such as tagmanager.readonly, or all'
        ' (default: all with a new client file, else those of the last login)',
    )
    login_parser.add_argument(
        '--no-browser',
        action='store_true',
        help='print the sign-in link instead of opening the default browser',
    )
    args = parser.parse_args()

    if args.command == 'login':
        from google_tag_manager_mcp.login import login

        login(args.client_file, args.scopes, open_browser=not args.no_browser)
        return

    from google_tag_manager_mcp.server import run_server

    run_server()
