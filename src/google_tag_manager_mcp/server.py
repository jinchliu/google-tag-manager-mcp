"""The single MCPServer instance, its instructions, and the stdio entry point."""

import logging
import os
import sys
from pathlib import Path

from mcp.extensions.skills.server import Skills
from mcp.server.mcpserver import MCPServer

from google_tag_manager_mcp import package_version

log = logging.getLogger(__name__)

SERVER_NAME = 'google-tag-manager-mcp'
SERVER_TITLE = 'Google Tag Manager'
SERVER_DESCRIPTION = 'A stdio MCP server for Google Tag Manager with full API coverage.'

# Claude Code truncates server instructions at 2KB, so the essentials come first
# and tests/test_protocol.py asserts the limit.
INSTRUCTIONS = """\
Google Tag Manager (GTM) API v2. If the gtm-best-practices skill is available,
load it before changing or reviewing a container.

Locators (parent, path, workspace, ...) are API paths from the "path" field of
earlier results, such as accounts/123/containers/456/workspaces/7/tags/8. Take
ids from gtm_list.

Hierarchy: account > container > workspace > (tags, triggers, variables,
folders, templates, built_in_variables, clients, transformations, zones,
gtag_config). Versions and environments belong to a container; user_permissions
belong to an account. Only server containers have clients and transformations.

Typical flow: gtm_list accounts, containers, workspaces >
gtm_get_workspace_status (changes already there) > edit entities >
gtm_get_workspace_status > gtm_create_version (consumes the workspace, may return
newWorkspacePath) > gtm_publish_version. The live site changes only when a
version is published. Rollback = publish an older version;
gtm_set_latest_version is not a rollback.

Reuse before creating: shortlist from gtm_list's compact tables of tags, triggers,
variables and templates, then read candidates with gtm_get. Prefer, in order: an
existing entity, extending one, a built-in type, an installed template, a gallery
template. Custom HTML, Custom JavaScript and new templates are the last resort;
explain why and ask the user first.

Entity bodies are the API's camelCase JSON. gtm_describe_schema('Tag') (or
'Trigger', 'Variable', 'Parameter', a method id, ...) gives fields, enums and
examples. gtm_update sends a shallow merge patch (null deletes a key, lists are
replaced whole). For many edits use gtm_bulk_update_workspace, one request.

json_full returns complete configs, hundreds of KB in a large container. Quota:
25 requests per 100 seconds. Built-in triggers (ids starting 21474795) never
appear in trigger lists.

Destructive tools (delete, revert, publish, create_version, set_latest,
bulk_update, combine, move_tag_id, link_destination, reauthorize) require
confirm=true; ask the user before passing it.
"""

# Served over the MCP Skills extension (SEP-2640); clients without it still get the
# short form of the reuse rule from INSTRUCTIONS and the tool descriptions.
SKILLS_DIR = Path(__file__).parent / 'skills'

server = MCPServer(
    name=SERVER_NAME,
    title=SERVER_TITLE,
    description=SERVER_DESCRIPTION,
    version=package_version(),
    instructions=INSTRUCTIONS,
    extensions=[Skills(SKILLS_DIR)],
    # The SDK would set up logging right here, and run_server() could not change it.
    log_level=None,
)


def register_tools() -> None:
    """Imports the tool modules, which registers every tool on ``server``.

    The import happens here rather than at module top because the tool modules
    import ``server`` themselves.
    """
    import google_tag_manager_mcp.tools  # noqa: F401


def run_server() -> None:
    """Configures logging to stderr and serves MCP over stdio.

    stdout carries the protocol, so every log line must go to stderr.
    """
    level = os.environ.get('GTM_MCP_LOG_LEVEL', '').strip().upper() or 'INFO'
    known = level in logging.getLevelNamesMapping()
    logging.basicConfig(
        level=level if known else 'INFO',
        stream=sys.stderr,
        format='%(levelname)s %(name)s: %(message)s',
    )
    if not known:
        log.warning('GTM_MCP_LOG_LEVEL=%s is not a log level; using INFO', level)
    # googleapiclient logs every 403 it sees; execute() already explains them.
    logging.getLogger('googleapiclient').setLevel(logging.ERROR)
    register_tools()
    server.run(transport='stdio')
