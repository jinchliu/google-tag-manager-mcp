"""The drift script must notice changes beyond added and removed methods."""

import copy
import runpy
from pathlib import Path

from google_tag_manager_mcp import discovery

SCRIPT = Path(__file__).parent.parent / 'scripts' / 'check_discovery_drift.py'
differences = runpy.run_path(str(SCRIPT))['differences']


def test_identical_documents_have_no_drift() -> None:
    bundled = discovery.document()
    live = copy.deepcopy(bundled)
    live['revision'] = '99999999'
    assert differences(bundled, live) == []


def test_flags_enums_and_scopes_count_as_drift() -> None:
    bundled = discovery.document()
    live = copy.deepcopy(bundled)
    containers = live['resources']['accounts']['resources']['containers']['methods']
    containers['list']['deprecated'] = True
    containers['combine']['parameters']['settingSource']['enum'].append('new')
    containers['get']['scopes'].append('https://example.com/scope')
    del containers['snippet']
    lines = differences(bundled, live)
    assert len(lines) == 4
    text = '\n'.join(lines)
    assert 'ADDED   methods.tagmanager.accounts.containers.list.deprecated' in text
    assert 'combine.parameters.settingSource.enum' in text
    assert 'containers.get.scopes' in text
    assert 'REMOVED methods.tagmanager.accounts.containers.snippet' in text
