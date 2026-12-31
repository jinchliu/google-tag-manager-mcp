"""Protocol-level checks: what an MCP client actually sees."""

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.extensions.skills.client import SkillsClientExtension

from conftest import RecordingHttp
from google_tag_manager_mcp import discovery, package_version
from google_tag_manager_mcp.registry import REGISTRY, read_only_mode
from google_tag_manager_mcp.server import (
    INSTRUCTIONS,
    SERVER_DESCRIPTION,
    SERVER_NAME,
    SERVER_TITLE,
    SKILLS_DIR,
    server,
)

pytestmark = pytest.mark.anyio

# Claude Code truncates tool descriptions and server instructions at 2KB each.
CLAUDE_CODE_TEXT_LIMIT = 2048

WORKSPACE = 'accounts/1/containers/2/workspaces/3'


async def test_initialize_reports_identity() -> None:
    async with Client(server) as client:
        assert client.server_info is not None
        assert client.server_info.name == SERVER_NAME
        assert client.server_info.title == SERVER_TITLE
        assert client.server_info.description == SERVER_DESCRIPTION
        assert client.server_info.version == package_version()


def test_pyproject_summary_matches_the_server_description() -> None:
    # PyPI shows the pyproject summary and MCP clients show SERVER_DESCRIPTION;
    # one wording for both, and this fails when only one of them is edited.
    pyproject = Path(__file__).parent.parent / 'pyproject.toml'
    metadata = tomllib.loads(pyproject.read_text(encoding='utf-8'))
    assert metadata['project']['description'] == SERVER_DESCRIPTION


def test_instructions_fit_the_claude_code_truncation_limit() -> None:
    assert len(INSTRUCTIONS.encode()) <= CLAUDE_CODE_TEXT_LIMIT


def test_instructions_name_a_bundled_skill() -> None:
    names = [p.parent.name for p in SKILLS_DIR.glob('*/SKILL.md')]
    assert any(f'{name} skill' in INSTRUCTIONS for name in names)


async def test_stdio_transport_completes_the_handshake() -> None:
    # A stray write to stdout would corrupt the framing and fail this handshake.
    params = StdioServerParameters(
        command=sys.executable,
        args=['-c', 'from google_tag_manager_mcp import main; main()'],
    )
    async with Client(params) as client:
        assert client.server_info is not None
        assert client.server_info.name == SERVER_NAME


async def test_tools_carry_annotations_and_fit_the_limit() -> None:
    async with Client(server) as client:
        listed = (await client.list_tools()).tools
        names = {tool.name for tool in listed}
        assert 'gtm_describe_schema' in names
        assert len(listed) == 30
        for tool in listed:
            assert tool.name.startswith('gtm_')
            assert tool.description
            assert len(tool.description.encode()) <= CLAUDE_CODE_TEXT_LIMIT
            assert tool.annotations is not None
            wire = tool.annotations.model_dump(by_alias=True, exclude_none=True)
            assert 'readOnlyHint' in wire
        read_only = {
            t.name for t in listed if t.annotations and t.annotations.read_only_hint
        }
        destructive = {
            t.name for t in listed if t.annotations and t.annotations.destructive_hint
        }
        assert len(read_only) == 10
        assert len(destructive) == 11
        for tool in listed:
            needs_confirm = 'confirm' in tool.input_schema.get('properties', {})
            assert needs_confirm == (tool.name in destructive), tool.name


async def test_tools_over_deprecated_methods_say_so() -> None:
    # Fails when an upgraded discovery document deprecates another method.
    deprecated = {
        entry.name
        for entry in REGISTRY
        for method_id in entry.methods.values()
        if discovery.method(method_id).deprecated
    }
    async with Client(server) as client:
        listed = (await client.list_tools()).tools
    descriptions = {tool.name: tool.description or '' for tool in listed}
    silent = {n for n in deprecated if 'deprecated' not in descriptions[n].lower()}
    assert silent == set()


async def test_tool_errors_reach_the_client_as_text() -> None:
    async with Client(server) as client:
        result = await client.call_tool('gtm_describe_schema', {'name': 'Tagg'})
        assert result.is_error is True
        assert 'did you mean Tag' in result.content[0].text


@pytest.mark.parametrize('max_pages', [0, -1])
@pytest.mark.parametrize(
    ('tool', 'arguments'),
    [
        ('gtm_list', {'resource': 'accounts'}),
        ('gtm_list_folder_entities', {'folder': f'{WORKSPACE}/folders/6'}),
    ],
)
async def test_a_list_of_no_pages_is_an_error(
    http: RecordingHttp, tool: str, arguments: dict[str, str], max_pages: int
) -> None:
    async with Client(server) as client:
        result = await client.call_tool(tool, {**arguments, 'max_pages': max_pages})
    assert result.is_error is True
    assert 'greater than or equal to 1' in result.content[0].text
    assert http.calls == []


async def test_the_skill_is_served_and_names_real_tools() -> None:
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        listed = (await skills.list_skills()).skills
        assert [skill.name for skill in listed] == ['gtm-best-practices']
        text = (await skills.read_file(listed[0])).text
        tools = {tool.name for tool in (await client.list_tools()).tools}
    mentioned = set(re.findall(r'gtm_[a-z_]+', text))
    assert mentioned
    assert mentioned <= tools


async def _tool_names_over_stdio(**env: str) -> set[str]:
    params = StdioServerParameters(
        command=sys.executable,
        args=['-c', 'from google_tag_manager_mcp import main; main()'],
        env={**os.environ, **env},
    )
    async with Client(params) as client:
        return {tool.name for tool in (await client.list_tools()).tools}


async def test_read_only_mode_registers_only_read_tools() -> None:
    names = await _tool_names_over_stdio(GTM_MCP_READ_ONLY='1')
    assert len(names) == 10
    assert 'gtm_delete' not in names
    assert 'gtm_list' in names


@pytest.mark.parametrize('value', ['1', 'true', 'YES', 'on', 'Y', ' 1', 'enabled'])
def test_any_value_that_is_not_off_turns_read_only_mode_on(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv('GTM_MCP_READ_ONLY', value)
    assert read_only_mode() is True


@pytest.mark.parametrize('value', [None, '', ' ', '0', 'false', 'False', 'no', 'off '])
def test_read_only_mode_is_off_by_default_and_when_told_so(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    monkeypatch.delenv('GTM_MCP_READ_ONLY', raising=False)
    if value is not None:
        monkeypatch.setenv('GTM_MCP_READ_ONLY', value)
    assert read_only_mode() is False


@pytest.mark.parametrize(
    ('value', 'level'),
    [('debug', 'DEBUG'), ('ERROR', 'ERROR'), ('', 'INFO'), ('verbose', 'INFO')],
)
def test_the_log_level_variable_sets_the_level(value: str, level: str) -> None:
    # A new process, because pytest has set up logging in this one.
    code = """
import logging
from google_tag_manager_mcp import server
server.server.run = lambda transport: None
server.run_server()
log = logging.getLogger('google_tag_manager_mcp.client')
print(logging.getLevelName(log.getEffectiveLevel()))
"""
    done = subprocess.run(
        [sys.executable, '-c', code],
        env={**os.environ, 'GTM_MCP_LOG_LEVEL': value},
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == level
    assert ('is not a log level' in done.stderr) is (value == 'verbose')


async def test_raw_api_tool_is_opt_in() -> None:
    assert 'gtm_call_api' not in await _tool_names_over_stdio(GTM_MCP_ENABLE_RAW_API='')
    assert 'gtm_call_api' in await _tool_names_over_stdio(GTM_MCP_ENABLE_RAW_API='1')
