# Architecture

How the server works and why it is built this way. The commands and conventions for changing the code are in [AGENTS.md](AGENTS.md), and the ways to sign in are in [docs/authentication.md](docs/authentication.md).

## Overview

One local process speaks MCP over stdio and calls the Tag Manager API v2 with the user's own Google credentials. The server writes nothing to disk; only the `login` command does. Credentials, the API client and the rate limiter live in memory, and credentials load on the first API call, so the server starts without them.

What it knows about the API comes from the discovery document, Google's machine-readable description of the API, which ships inside `google-api-python-client`. Methods, parameters, enum values, scopes and the nesting of paths are read from there, not written by hand.

## File map

```
src/google_tag_manager_mcp/
├── server.py        # MCPServer instance, INSTRUCTIONS, register_tools(), run_server()
├── auth.py          # which credentials to use, and setup hints
├── login.py         # the `login` command: browser sign-in, saves the credentials
├── client.py        # execute(): lock, pacing, retries, HttpError -> ToolError
├── discovery.py     # index over the discovery document
├── paths.py         # API path parsing and validation
├── projection.py    # slim views, merge patch, pagination
├── render.py        # Markdown tables, CallToolResult for response_format
├── registry.py      # @tool(tier=..., methods=...), read-only mode, coverage ledger
├── examples/        # anonymised example bodies served by gtm_describe_schema
├── skills/          # gtm-best-practices, served over MCP (SEP-2640)
└── tools/           # generic.py has the six verbs, meta.py the schema lookup
tests/
├── conftest.py      # RecordingHttp (HTTP fake under the real client), FakeClock, url_parts
├── test_coverage.py # every API method is claimed exactly once
├── test_protocol.py # tool count, annotations, 2 KB limits, served skill
├── test_transport.py # dropped connections, with the real httplib2 and a local server
└── e2e/             # smoke test against the real API
docs/
└── authentication.md # how signing in works, scopes, service accounts, gcloud
server.json          # the entry in the MCP Registry, published by release.yml
```

## What happens on a tool call

1. **Validate.** `paths.py` parses the API path and checks its nesting and its ids. The discovery client puts a path into the URL as it is, so an id with `:` or `?` could turn the call into another method, such as `publish`. A destructive tool stops here unless it got `confirm=true`.
2. **Build the request.** `client.request()` uses the discovery client, which rejects unknown parameters and enum values before anything is sent.
3. **Queue and pace.** `client.execute()` holds one lock for the whole process, so requests run one at a time. A sliding window allows 20 requests per 100 seconds by default. The API allows 25 per project, and the rest is left for other clients on the same project. A call can wait longer than the client does. The SDK cannot stop the thread a tool runs in, so `execute()` checks for a cancellation itself before it sends anything.
4. **Retry what is safe.** Rate-limit rejections are retried up to five times. Server errors (5xx) are retried for reads only: the API has no idempotency key, so a retried write could happen twice. For the same reason a write gets a connection of its own: when a connection closes without an answer, httplib2 sends the request again, whatever its method.
5. **Translate errors.** A failure becomes a `ToolError` that says what to do next, such as log in with a missing scope, enable the API or check the path. The SDK hides the message of any other exception from the model (verified on mcp 2.4.1). A success status without a JSON object is a failure too, because a proxy may have sent it and an empty result would mislead. When a write failed without showing whether it ran, the error tells the model to read the target before it repeats the call.
6. **Shape the result.** `projection.py` keeps the fields needed to choose and reference an entity, and `render.py` turns them into a Markdown table or JSON.

## Design decisions

### 30 tools for 106 methods

The API repeats a few verbs over many resources. One tool per method would fill the model's context with near-identical definitions and make the right one harder to pick.

- **Six verb tools** cover 83 methods: `gtm_list`, `gtm_get`, `gtm_create`, `gtm_update`, `gtm_delete` and `gtm_revert`. They take the resource or its path as an argument.
- **23 dedicated tools** cover the other 23, which fit no plain verb, such as publishing a version.
- **`gtm_describe_schema`** calls no API method. It looks up types and methods offline.

`tests/test_coverage.py` compares the tools with the discovery document. When a library upgrade brings a new method, the test fails until a tool covers it. Until then `gtm_call_api` can reach any method by id; it is off by default.

### API paths as the only locator

Every tool takes the `path` string from an earlier result, for example `accounts/1/containers/2/workspaces/3/tags/4`. One string carries the whole context, so there are no separate ids to mix up, and the last collection in it tells a verb tool which API method to call.

### Three tiers of tools

| Tier | Tools | `confirm=true` |
|---|---|---|
| Read | 10 | no |
| Write | 9 | no |
| Destructive | 11 | required |

The tier sets the MCP annotations that clients can use for approval prompts, and `GTM_MCP_READ_ONLY=1` registers the read tier only. So does any other value except `0`, `false`, `no`, `off` and an empty one, because a typo must not allow writes.

`confirm=true` makes the model stop and ask. It is not a security boundary, because the model sets it itself. For a hard limit, use read-only mode or log in with fewer scopes.

Workspace edits have a second safety net: they stay a draft until a version is published. Containers, environments and user permissions have no draft, so changes to them take effect at once.

### Compact tables first

The full configuration of a large container runs to more than a million characters. Lists therefore default to a Markdown table with the fields needed to choose an entity, always including its full `path`. `json` returns the same fields as structured data, and `json_full` returns everything. A container version embeds every entity, so it is summarised the same way.

### Plain API JSON for bodies

`body` and `patch` are the API's own camelCase JSON, the same shape `gtm_get` returns, so what was read can be changed and sent back.

There are no hand-written models, because they could check little. The discovery document marks none of its fields as required, and it does not say which parameter keys a tag type such as `gaawe` expects. Two things help instead:

- `gtm_describe_schema` returns the fields of a type with example bodies.
- After a 400, the server compares the body with the schema and names unknown fields and invalid enum values.

### Updates as merge patches

`gtm_update` reads the entity, replaces the top-level keys in the patch and writes it back with the fingerprint it read. If the entity changed in between, the API rejects the write; the tool then reads it again and retries once. Lists are replaced whole, so the caller decides what stays in them.

That retry is right for a new name, but not for a list built on an earlier read: it would undo a change made since. The caller can therefore pass the `fingerprint` it read, as an argument or in the patch. If it is no longer current, the update stops with an error.

### The user's own Google credentials

Every user brings an OAuth client of their own. The package ships none:

- Google's [OAuth policies](https://developers.google.com/identity/protocols/oauth2/policies) forbid committing client credentials to a public repository.
- The API quota counts per project, so by default all users of a shared client would share one quota.

Two things keep that setup short:

- **Personal mode** in the Google Cloud console creates the project and the client on one page, with no consent screen to configure and no verification. Enabling the Tag Manager API stays a step of its own. The client works only for the account that created it, which suits a local server.
- **`google-tag-manager-mcp login`** replaces gcloud. It runs the browser flow for desktop apps (loopback redirect with PKCE) and asks for Tag Manager scopes only, whereas gcloud insists on `cloud-platform`.

Credentials are looked up in this order, so setups from before `login` existed keep working:

1. `GOOGLE_APPLICATION_CREDENTIALS`
2. `~/.config/google-tag-manager-mcp/credentials.json`, written by `login`
3. gcloud's Application Default Credentials file

The saved file holds the client, the refresh token and the scopes that were granted, not the ones asked for, because google-auth logs a warning on every refresh that returns fewer scopes than it requested. The path ignores `XDG_CONFIG_HOME`: desktop apps do not inherit shell variables, so the server could look elsewhere than `login` wrote.

Signing in again does not silently undo the last login:

- Without a client file, `login` asks for the saved scopes. Asking for all of them would turn a read-only login into a full one when it expires and the user runs the command from the error. Only the error for a missing scope names `--scopes all`.
- When another client replaces the saved one, `login` first copies the old client and its scopes to `client-<id>.json` next to it, in the format of Google's JSON. Google offers that JSON only once. The copy has no refresh token, because the token would stay valid in a file nobody looks at.

Only `login` opens a browser. An MCP client may run it unattended or time out while someone signs in, so in the server an expired login becomes an error that names the command to run. After such an error the server drops its credentials and reads them again on the next call, so it needs no restart. When the token request fails for a passing reason, such as no network or a server error at Google, the server keeps them and says that no new login is needed.

### A skill next to the tools

Tool descriptions say how to call a tool, not how to work well in a container. That advice is in the `gtm-best-practices` skill, served over MCP. Not every client loads skills, so its most important rule, reuse before creating, is repeated in the server instructions and in `gtm_create`. The Skills extension is still provisional in the SDK, which is why `pyproject.toml` caps the `mcp` version.

## Measured API behaviour

What Google's documentation leaves out or states differently:

- **Rate limiting** arrives as HTTP 429; the docs say 403. The limits are 25 requests per 100 seconds and 10,000 per day, per project.
- **Quota project.** `GOOGLE_CLOUD_QUOTA_PROJECT` and the ADC file send the `x-goog-user-project` header. With neither, calls count against the project of the OAuth client. Another project than that needs the `cloud-platform` scope, so a saved login never sends the header. An empty variable does not clear the value in the file.
- **Scopes** are frozen at login. The table in `docs/authentication.md` was measured for the delete, publish, version and `set_latest` calls.
- **Template types** are usually `cvt_<galleryTemplateId>` when `galleryReference` has that id, otherwise `cvt_<containerId>_<templateId>`. Of 14 templates with the id, 12 followed the first form and 2 the second (2026-12).
- **Response size.** `json_full` of tags, triggers and variables came to about 1.5 million characters in a container with 309 tags, the compact tables to a tenth of that. Templates carry their source code: 8 to 16 of them came to 340,000 to 650,000 characters.
- **Workspaces.** `create_version` consumes the workspace. The response names a replacement in `newWorkspacePath` after the default workspace, but not after another one (2026-12). Free containers allow at most three workspaces.
- **Merge conflicts.** `create_version` in a conflicted workspace answers 200 with only a `syncStatus` and creates nothing, so the tool turns that into an error. `sync` never lists the workspace's own changes. `quick_preview` compiles such a workspace as usual and does not mention the conflict, and `getStatus` shows none before a sync (2026-12).
- **Compile errors.** `quick_preview` reports a syntax error in a Custom JavaScript variable, but not a reference to a variable that does not exist (2026-12).
- **`set_latest`** on an older version adds a copy named `Restored_<id>` and makes that the latest. On the latest version it changes nothing.

## Known limits

- **stdio only.** Clients that accept only remote servers cannot use it.
- **One process, one rate limiter.** Two clients on the same project do not know about each other and can still hit the quota together.
