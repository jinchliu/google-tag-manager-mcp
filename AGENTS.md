# google-tag-manager-mcp

MCP server for the Google Tag Manager API v2. Read `ARCHITECTURE.md` before adding a tool or changing how requests are sent, and update it when a design decision changes.

## Commands

```bash
# Install
uv sync

# Test: everything, or one file
uv run pytest
uv run pytest tests/test_client.py

# Lint, format and types
uv run ruff check && uv run ruff format --check && uv run mypy

# Compare the bundled API document with the live one
uv run python scripts/check_discovery_drift.py

# Call one tool by hand
npx @modelcontextprotocol/inspector --cli .venv/bin/google-tag-manager-mcp \
  --method tools/call --tool-name gtm_describe_schema --tool-arg name=Folder

# Sign in, once, for calls to the real API
uv run google-tag-manager-mcp login path/to/client.json

# Smoke test against the real API, in a throwaway container only
GTM_MCP_E2E_CONTAINER=accounts/A/containers/C uv run pytest -m e2e tests/e2e
```

## Conventions

- Send API calls through `client.execute(request, mutating=...)`.
- Raise `ToolError` for anything the model should read. The SDK hides the message of every other exception.
- Take locators as API path strings, checked with `paths.expect` or `paths.expect_parent`.
- Write tools as plain `def` that return a `dict` or a `CallToolResult`. The SDK wraps a union return type in `{"result": ...}`.
- The order of preference for reuse is in the skill, in `INSTRUCTIONS` and in `gtm_create`. Change all three together.
- In tests, assert on `url_parts(call)`, which ignores the order of query parameters.
- Write comments and docs in English.
- `README.md` is for a wide audience: keep it to benefits and steps, for any MCP client. Technical detail goes in `docs/` or `ARCHITECTURE.md`. It is also the PyPI page, so its links are absolute.
- List a new tool in the table in `README.md`, with a `*` if it is destructive.
- A release needs one version in `pyproject.toml`, `uv.lock` and `server.json` (twice there). Pushing the `v*` tag publishes to PyPI, then to the MCP Registry.

## Gotchas

- MCP clients load tools at startup. Restart the client after a code change.
- `GTM_MCP_E2E_PUBLISH=1` makes the smoke test publish a version. Its cleanup needs the `tagmanager.delete.containers` scope.
- The Inspector's `-e KEY=VALUE` fails in `--cli` mode; pass the environment through `--config`. `mcp dev` shows no tools.
- `cvt_<galleryTemplateId>` is the usual type of a gallery template, with exceptions. Keep the "usually" in texts that say so.
- Tools over methods that Google deprecated stay until the methods stop working (issue #1).
