"""Checks on server.json, the entry this project publishes to the MCP Registry."""

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope='module')
def entry() -> dict[str, Any]:
    return json.loads((ROOT / 'server.json').read_text(encoding='utf-8'))


@pytest.fixture(scope='module')
def project() -> dict[str, Any]:
    pyproject = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    return tomllib.loads(pyproject)['project']


def test_versions_match_pyproject(
    entry: dict[str, Any], project: dict[str, Any]
) -> None:
    # The registry never lets a published version change, so a stale number here
    # either fails the release or points the entry at the wrong PyPI version.
    [package] = entry['packages']
    assert entry['version'] == project['version']
    assert package['version'] == project['version']


def test_package_and_description_match_pyproject(
    entry: dict[str, Any], project: dict[str, Any]
) -> None:
    [package] = entry['packages']
    assert package['identifier'] == project['name']
    assert entry['description'] == project['description']
    # The registry rejects a longer one.
    assert len(entry['description']) <= 100


def test_readme_carries_the_ownership_marker(entry: dict[str, Any]) -> None:
    # The registry looks for this text in the README that PyPI shows.
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert f'<!-- mcp-name: {entry["name"]} -->' in readme
