"""Compares the live Tag Manager v2 discovery document with the bundled one.

Exit status 1 when methods, schemas or OAuth scopes differ in any way
(parameters, enums, deprecation flags, descriptions, ...), which means
google-api-python-client needs an upgrade and the tests will then tell which
methods lack a tool or a deprecation notice. Methods the live document marks as
deprecated are always listed, but do not count as drift by themselves.

Usage: uv run python scripts/check_discovery_drift.py
"""

import json
import sys
import urllib.request
from typing import Any

from google_tag_manager_mcp import discovery

LIVE_URL = 'https://tagmanager.googleapis.com/$discovery/rest?version=v2'


def method_index(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Flattens a discovery document into method id -> complete method spec."""
    found: dict[str, dict[str, Any]] = {}

    def walk(resources: dict[str, Any]) -> None:
        for resource in resources.values():
            for spec in resource.get('methods', {}).values():
                found[spec['id']] = spec
            walk(resource.get('resources', {}))

    walk(doc['resources'])
    return found


def compare(bundled: Any, live: Any, path: str) -> list[str]:
    """Lists every leaf that differs between two JSON values, one line each."""
    if isinstance(bundled, dict) and isinstance(live, dict):
        lines: list[str] = []
        for key in sorted(bundled.keys() | live.keys()):
            here = f'{path}.{key}'
            if key not in bundled:
                lines.append(f'ADDED   {here}: {json.dumps(live[key])}')
            elif key not in live:
                lines.append(f'REMOVED {here}: {json.dumps(bundled[key])}')
            else:
                lines += compare(bundled[key], live[key], here)
        return lines
    if bundled == live:
        return []
    return [f'CHANGED {path}: {json.dumps(bundled)} -> {json.dumps(live)}']


def differences(bundled: dict[str, Any], live: dict[str, Any]) -> list[str]:
    """Lists the differences in methods, schemas and OAuth scopes."""
    return [
        *compare(method_index(bundled), method_index(live), 'methods'),
        *compare(bundled['schemas'], live['schemas'], 'schemas'),
        *compare(bundled.get('auth'), live.get('auth'), 'auth'),
    ]


def main() -> int:
    """Prints the differences and returns the exit status."""
    with urllib.request.urlopen(LIVE_URL, timeout=30) as response:
        live = json.load(response)
    bundled = discovery.document()
    print(f'bundled revision {bundled.get("revision")}')
    print(f'live revision {live.get("revision")}')
    for method_id, spec in sorted(method_index(live).items()):
        if spec.get('deprecated'):
            print(f'deprecated upstream: {method_id}')
    drift = differences(bundled, live)
    for line in drift:
        print(line)
    print(f'{len(drift)} difference(s)' if drift else 'no drift')
    return 1 if drift else 0


if __name__ == '__main__':
    sys.exit(main())
