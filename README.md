   # Google Tag Manager MCP

[![PyPI](https://img.shields.io/pypi/v/google-tag-manager-mcp)](https://pypi.org/project/google-tag-manager-mcp/)
[![MCP Registry](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fregistry.modelcontextprotocol.io%2Fv0.1%2Fservers%2Fio.github.jinchliu%252Fgoogle-tag-manager-mcp%2Fversions%2Flatest&query=%24.server.version&prefix=v&label=MCP%20Registry&color=blue)](https://registry.modelcontextprotocol.io/?q=io.github.jinchliu/google-tag-manager-mcp)

🚀🚀🚀 Empower your AI agent with the whole [Google Tag Manager](https://marketingplatform.google.com/about/tag-manager/) workflow: audit, edit, review, publish.

This [MCP](https://modelcontextprotocol.io/) server runs on your computer, connects your AI app to Tag Manager with your own Google account, and covers the full Tag Manager API.

## ✨ Highlights

- **The whole job, in one place.** Everything the Tag Manager API can do, all 106 methods, through 30 tools.
- **Drafts first.** Changes to tags, triggers and variables stay a draft until a version is published, and the agent is told to ask you before it publishes or deletes.
- **Reuse before creating.** A built-in skill teaches the agent to use what your container already has instead of adding more custom code.
- **Ready for large containers.** Compact lists keep the agent focused, and requests are paced to stay within Google's limits.
- **Runs as you.** You sign in with your own Google account, with no third party in between.

## 🔑 Setup

You do this once. It takes four steps.

1. **Create a client in Personal mode.** Open Google's [Personal mode page](https://console.cloud.google.com/auth/overview/personal) with the Google account you use for Tag Manager. Select **Desktop app**, tick **Use this client for an AI-powered agent**, accept the terms and click **Continue**. Then click **Download JSON**. Google offers this download only once.

   [Personal mode](https://support.google.com/cloud/answer/15544987#personal-mode-onboarding) is Google's quick setup for your own use: only your account can use the client, and Google does not have to review it.

2. **Turn on the Tag Manager API.** Open [the API page](https://console.cloud.google.com/flows/enableapi?apiid=tagmanager.googleapis.com), select the project that step 1 created (`personal-mode-app` by default), and enable the API.

3. **Install the server** with [uv](https://docs.astral.sh/uv/getting-started/installation/):

   ```bash
   uv tool install google-tag-manager-mcp
   ```

   If your terminal cannot find the command in step 4, run `uv tool update-shell` and open a new terminal.

4. **Sign in** with the file and the Google account from step 1:

   ```bash
   google-tag-manager-mcp login ~/Downloads/client_secret_XXX.json
   ```

   Your browser opens. Once the terminal shows how many Tag Manager accounts you can reach, you are ready to connect your MCP client.

For read-only access, several Google accounts, a team, a service account or gcloud, see [Authentication](https://github.com/jinchliu/google-tag-manager-mcp/blob/main/docs/authentication.md).

## 🔌 Connect an MCP client

### Claude Code

```bash
claude mcp add --scope user google-tag-manager-mcp -- google-tag-manager-mcp
```

### Claude Desktop

1. Find the full path of the server:

   ```bash
   # macOS and Linux
   which google-tag-manager-mcp

   # Windows
   where.exe google-tag-manager-mcp
   ```

2. Open Settings > Developer > Edit Config and add the server with that path. On Windows, write each `\` in the path as `\\`.

   ```json
   {
     "mcpServers": {
       "google-tag-manager-mcp": {
         "command": "/full/path/to/google-tag-manager-mcp"
       }
     }
   }
   ```

3. Quit Claude Desktop and open it again.

### ChatGPT and Codex

The ChatGPT desktop app, Codex CLI and the Codex IDE extension share one configuration, so a single command covers all three:

```bash
codex mcp add google-tag-manager-mcp -- google-tag-manager-mcp
```

To do the same in the desktop app, open Settings > MCP servers > Add server, choose **STDIO**, enter the command `google-tag-manager-mcp`, save and select Restart. ChatGPT on the web takes remote servers only, so it cannot reach this one.

### Other clients

Add a local (stdio) server with the command `google-tag-manager-mcp` and no arguments. Many clients accept the JSON shown for Claude Desktop. If yours cannot find the command, use the full path.

## 💬 Try it

Ask your agent, for example:

- "List my Tag Manager accounts and containers."
- "Which tags in GTM-XXXXXXX have no trigger?"
- "Track newsletter sign-ups in GA4. Reuse what the container already has."
- "Show me what changed in this workspace, then create a version. I will review it before we publish."

## 🧰 Tools

Tools marked with \* are hard to undo. They run only with `confirm=true`, and the agent is told to ask you first.

| Purpose | Tools |
|---|---|
| **Find and read** anything in your accounts | `gtm_list`, `gtm_get`, `gtm_lookup_container`, `gtm_get_container_snippet`, `gtm_describe_schema` |
| **Edit** tags, triggers, variables and more | `gtm_create`, `gtm_update`, `gtm_delete`\*, `gtm_revert`\*, `gtm_bulk_update_workspace`\* |
| **Review a draft** before it becomes a version | `gtm_get_workspace_status`, `gtm_quick_preview_workspace`, `gtm_sync_workspace`, `gtm_resolve_workspace_conflict` |
| **Version and publish** | `gtm_get_latest_version_header`, `gtm_get_live_version`, `gtm_create_version`\*, `gtm_publish_version`\*, `gtm_set_latest_version`\*, `gtm_undelete_version` |
| **Organize** folders, built-in variables and gallery templates | `gtm_list_folder_entities`, `gtm_move_entities_to_folder`, `gtm_enable_built_in_variables`, `gtm_disable_built_in_variables`, `gtm_revert_built_in_variable`\*, `gtm_import_template_from_gallery` |
| **Manage containers**, for rare cases | `gtm_reauthorize_environment`\*, and three that Google has deprecated: `gtm_combine_containers`\*, `gtm_move_tag_id`\*, `gtm_link_destination`\* |

## 🧭 Skill: best practices

Agents tend to write custom code, such as Custom HTML tags, Custom JavaScript variables and custom templates, where the container already has something for the job. The server ships an [Agent Skill](https://agentskills.io), [`gtm-best-practices`](https://github.com/jinchliu/google-tag-manager-mcp/blob/main/src/google_tag_manager_mcp/skills/gtm-best-practices/SKILL.md), with the principles to work by: look before changing, reuse before creating, keep the change small, verify before publishing, explain the result.

How an agent gets it depends on the client:

- **The client supports skills over MCP** (the [Skills extension](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2640)): the server provides the skill, with nothing to install. The extension is new, so the client may need a recent version or a setting that turns it on.
- **The client supports local skills only**: copy the [`gtm-best-practices` folder](https://github.com/jinchliu/google-tag-manager-mcp/tree/main/src/google_tag_manager_mcp/skills/gtm-best-practices) into its skills folder.
- **The client has no skills**: the main rule, reuse before creating, still reaches the agent through the server instructions and the `gtm_create` description.

## ⚙️ Configuration

The defaults suit most people. To change one, set it as an environment variable in your client's MCP configuration, for example `"env": {"GTM_MCP_READ_ONLY": "1"}` next to `"command"`.

| Variable | Default | Effect |
|---|---|---|
| `GTM_MCP_READ_ONLY` | 0 | `1` offers only the tools that read, so the agent cannot change anything |
| `GTM_MCP_REQUESTS_PER_WINDOW` | 20 | Requests per 100 seconds; Google allows 25 per project |
| `GTM_MCP_ENABLE_RAW_API` | 0 | `1` adds `gtm_call_api`, which calls any API method by id |
| `GTM_MCP_LOG_LEVEL` | INFO | How much the server logs; logs go to stderr |

The variables for Google credentials are in [Authentication](https://github.com/jinchliu/google-tag-manager-mcp/blob/main/docs/authentication.md#environment-variables).

## 🛡️ Safety

- **Drafts and publishing are separate.** Everything in a workspace, such as tags, triggers and variables, stays a draft until `gtm_publish_version`. To roll back, publish an older version.
- **Some changes apply at once.** Containers, environments and user permissions have no draft, so the agent is told to ask you first.
- **Risky actions need a confirmation.** The tools marked with \* run only with `confirm=true`, and the agent is told to ask you first. To rule out changes altogether, set `GTM_MCP_READ_ONLY=1`.
- **Edits by others are kept.** An update changes only the fields the agent sends. When a new value builds on what the agent read, such as a longer list of triggers, it can have the update stop if someone changed the item in the meantime.
- **Your login stays on your computer.** `login` saves it in your home folder, readable by you alone.

## 🔄 Update

```bash
uv tool upgrade google-tag-manager-mcp
```

Restart your MCP client afterwards. Existing gcloud credentials keep working; switching to `login` is optional.

## Development

- [ARCHITECTURE.md](https://github.com/jinchliu/google-tag-manager-mcp/blob/main/ARCHITECTURE.md): how the server works, why it is built this way, and the file map.
- [AGENTS.md](https://github.com/jinchliu/google-tag-manager-mcp/blob/main/AGENTS.md): the commands and conventions for changing the code, for people and coding agents alike.

## License

MIT, see [LICENSE](https://github.com/jinchliu/google-tag-manager-mcp/blob/main/LICENSE).

<!-- The MCP Registry reads this line on PyPI to verify who owns the package. -->
<!-- mcp-name: io.github.jinchliu/google-tag-manager-mcp -->
