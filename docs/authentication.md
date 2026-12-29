# Authentication

The [Setup section of the README](https://github.com/jinchliu/google-tag-manager-mcp#-setup) covers the usual case. This page explains how signing in works, and what to do when that case does not fit.

## How the login works

You sign in with an OAuth client of your own, so nothing passes through a third party and the API quota is yours alone. Google's [Personal mode page](https://console.cloud.google.com/auth/overview/personal) creates the client and its Google Cloud project, and the client needs no app verification.

`google-tag-manager-mcp login` saves the login in `~/.config/google-tag-manager-mcp/credentials.json`, readable by you alone. The file includes the client, so you can delete the downloaded JSON.

- **Sign in again:** run `google-tag-manager-mcp login` without a file. It asks for the scopes you granted last time.
- **Switch to another client:** run `login` with its JSON. The client it replaces is kept in the same folder as `client-<id>.json`, and `login` prints the command that switches back to it.
- **Use another browser or profile:** add `--no-browser` and open the link it prints.
- **"The API is not enabled":** enable the [Tag Manager API](https://console.cloud.google.com/flows/enableapi?apiid=tagmanager.googleapis.com) in the project that owns the client. Google may need a few minutes to apply it, and there is no need to sign in again.

## Scopes

With a new client, `login` asks for every Tag Manager scope. To grant less, pass `--scopes` and leave out the ones you do not want. For read-only access, keep only `tagmanager.readonly`. Tools that need another scope then fail with a message that says which.

Signing in again without a file keeps that choice. To change it, pass `--scopes` again; `--scopes all` asks for every scope.

```bash
# Every scope, the same as --scopes all
google-tag-manager-mcp login path/to/client.json \
  --scopes tagmanager.readonly,\
tagmanager.edit.containers,\
tagmanager.delete.containers,\
tagmanager.edit.containerversions,\
tagmanager.publish,\
tagmanager.manage.users,\
tagmanager.manage.accounts
```

| Scope | Unlocks |
|---|---|
| `tagmanager.readonly` | reading accounts, containers, workspaces, versions and the entities in them |
| `tagmanager.edit.containers` | workspace edits, containers, environments, `gtm_set_latest_version` |
| `tagmanager.delete.containers` | deleting workspaces and containers |
| `tagmanager.edit.containerversions` | `gtm_create_version`, `gtm_quick_preview_workspace`, version update / delete / undelete |
| `tagmanager.publish` | `gtm_publish_version`, `gtm_reauthorize_environment` |
| `tagmanager.manage.users` | user permissions |
| `tagmanager.manage.accounts` | updating an account |

## When Personal mode does not fit

A Personal mode client works only for the Google account that created it. Anyone else gets `client_user_mismatch`, and a project that already has a consent screen cannot switch to it.

| Your case | What to do |
|---|---|
| You use several Google accounts | Create one client per account, and run `login` with the JSON of the one you need. To go back to an earlier one, use the command that `login` printed when you switched |
| Your company does not let you create projects | Ask an admin for a project or for a client from the next row |
| Several people share one client | [Create a Desktop app client](https://support.google.com/cloud/answer/15549257) in a normal project with the Tag Manager API enabled, then everyone runs `login` with its JSON. Set the audience to **Internal** within one Google Workspace organization. Otherwise choose **External** and publish it to production, because refresh tokens expire after seven days while it is in testing; people see an "unverified app" page first |
| Nobody is there to sign in | Use a service account: add its email as a user in GTM and point `GOOGLE_APPLICATION_CREDENTIALS` at its key. Version history then shows the service account, not you |
| You already use gcloud credentials | Keep them, see below |

## Using gcloud credentials

Without a saved login, the server uses [Application Default Credentials](https://docs.cloud.google.com/docs/authentication/application-default-credentials) (ADC). They need your own Desktop app client too, because Google blocks gcloud's built-in one for Tag Manager scopes, and gcloud insists on `cloud-platform`:

```bash
gcloud auth application-default login \
  --client-id-file=YOUR_DESKTOP_CLIENT.json \
  --scopes=https://www.googleapis.com/auth/tagmanager.readonly,\
https://www.googleapis.com/auth/tagmanager.edit.containers,\
https://www.googleapis.com/auth/tagmanager.delete.containers,\
https://www.googleapis.com/auth/tagmanager.edit.containerversions,\
https://www.googleapis.com/auth/tagmanager.publish,\
https://www.googleapis.com/auth/tagmanager.manage.users,\
https://www.googleapis.com/auth/tagmanager.manage.accounts,\
https://www.googleapis.com/auth/cloud-platform
```

Already using Google's [analytics-mcp](https://github.com/googleanalytics/google-analytics-mcp)? Reuse its OAuth client and add the `tagmanager` scopes to the `analytics.readonly` scope in one login.

With ADC, the API calls count against the first of these projects:

1. `GOOGLE_CLOUD_QUOTA_PROJECT`, set in the `env` of the client config.
2. `quota_project_id` in your ADC file, written by `gcloud auth application-default set-quota-project`. Any later `application-default login` rewrites that file and drops it.
3. Neither: the project that owns the OAuth client you logged in with.

## Environment variables

Set these in the `env` of your client's MCP configuration.

| Variable | Effect |
|---|---|
| `GOOGLE_APPLICATION_CREDENTIALS` | Path of an authorized_user or service_account JSON file. It is used before a saved login and before the gcloud credentials |
| `GOOGLE_CLOUD_QUOTA_PROJECT` | The project that API calls count against, instead of the one in the ADC file. A saved login ignores it and uses the project of its OAuth client |
