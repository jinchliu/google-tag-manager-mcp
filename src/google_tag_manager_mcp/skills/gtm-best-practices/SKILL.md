---
name: gtm-best-practices
description: "Best practices for Google Tag Manager (GTM): reuse before creating, built-in types before custom code, verify before publishing. Use when adding, fixing, reviewing or publishing anything in a GTM container, such as event tracking, GA4 tags, ad conversions, pixels or templates."
---

# Google Tag Manager best practices

The aim is the smallest change that meets the request: most requests need one new
tag, or one edit, wired to things the container already has.

For a review, use the principles as a checklist and report what you find.

## Principles

### 1. Look before you change

1. Run `gtm_get_workspace_status` and note the changes already there. They belong
   to other work, and once you start editing you can no longer tell them from your
   own.
2. List what the workspace has. One inventory serves the whole task:
   - `gtm_list('tags', workspace)`
   - `gtm_list('triggers', workspace)`
   - `gtm_list('variables', workspace)`
   - `gtm_list('templates', workspace)`
   - `gtm_list('built_in_variables', workspace)`
   - in a server container also `clients` and `transformations`
3. Shortlist from these compact tables, by type first and then by name, and read
   the candidates with `gtm_get`.

When reading candidates:

- **Judge by what an entity does, not by its name:** the type and parameters of a
  tag, the event and filters of a trigger, the key path of a variable.
- **Paused tags:** if one matches, ask the user about it.
- **Many candidates:** one `json_full` list of the collection saves requests, but
  it runs to hundreds of KB in a large container.
- **Templates:** read them one at a time. Their `json_full` carries the source code
  of every one.

### 2. Reuse before you create

Take the first option that works:

1. **Use it as is.** Reference the existing trigger id or `{{Variable Name}}`.
   All Pages and the other [built-in triggers](#built-in-triggers) never appear in
   the trigger list.
2. **Extend it.** Add a firing trigger or an event parameter to the existing tag
   with `gtm_update`.
   - Lists are replaced whole, so send the old items as well.
   - Check what else uses the entity first. Variable references
     (`{{Variable Name}}`), members of a trigger group, and setup or cleanup tags
     (`setupTag`, `teardownTag`) show only in `json_full`.
   - If the edit would change another tag's behaviour, go on to option 3.
3. **Create a built-in type.** See [Built-in types](#built-in-types).
4. **Use an installed template.** See [Templates](#templates).
5. **Import a Community Template Gallery template.**
   - Find it at https://tagmanager.google.com/gallery/ or by web search, and prefer
     the vendor's own.
   - Take the owner and repository from its GitHub URL.
   - It is third-party code, so name the template and get the user's agreement
     before passing `acknowledge_permissions=true`.
6. **Write custom code:** an `html` tag, a `jsm` variable, or a new template through
   `gtm_create('templates', ...)`.
   - First tell the user why the options above fall short and get their agreement.
   - If the user explicitly asked for custom code, write it, and mention a simpler
     option in one sentence if there is one.

### 3. Keep the change small

- Build only what the request needs. Mention anything else worth fixing and leave
  it as it is.
- Share one trigger between tags on the same event.
- When a new value builds on what you read, such as a trigger list with one more
  id, pass the `fingerprint` from `gtm_get` to `gtm_update`. It then stops if
  someone else changed the entity in the meantime.
- Follow the container's naming and folders.
- Give a new tag the same `consentSettings` and blocking triggers as the
  container's tags of the same kind. Without them it could fire for visitors who
  refused consent. If those tags disagree, or there are none, ask the user.

### 4. Verify before you publish

1. Run `gtm_get_workspace_status` again: compared with the first run, only this
   task's changes should be new. A version takes everything in the workspace, so
   point out the other changes before creating one.
2. Run `gtm_quick_preview_workspace`, which compiles the workspace and reports
   `compilerError`. It accepts references to variables that do not exist, so check
   the names yourself. Whether a tag fires shows only in Preview mode in the GTM
   interface, so ask the user to check there.
3. Create or publish a version only when the user asks for it, and say what will go
   live before passing `confirm=true`.

### 5. Explain the result

Tell the user:

- what was reused, what was changed, and what is new
- for each new entity, why nothing existing would do

## Reference

### Built-in types

These replace custom code in web containers. Server containers have their own
types, such as the tag `sgtmgaaw` for GA4: copy the type from the container's
existing tags, clients and variables.

**Tags**

| Instead of a script that... | Use |
|---|---|
| loads gtag.js | `googtag` |
| calls `gtag('event', ...)` for GA4 | `gaawe` |
| sends a Google Ads conversion | `awct` |
| sends a Google Ads remarketing hit | `sp` |
| stores ad click ids | `gclidw` (Conversion Linker) |
| sends a Floodlight counter | `flc` |
| sends a Floodlight sale | `fls` |
| loads Microsoft Ads UET | `baut` |
| loads LinkedIn Insight | `bzi` |
| loads Criteo | `crto` |
| loads Hotjar | `hjtc` |
| requests a plain pixel URL | `img` |

**Triggers**

| Instead of a script that listens for... | Use |
|---|---|
| clicks on any element | `click` |
| clicks on links | `linkClick` |
| form submits | `formSubmission` |
| scrolling | `scrollDepth` |
| an element coming into view | `elementVisibility` |
| history changes | `historyChange` |
| YouTube playback | `youTubeVideo` |
| JavaScript errors | `jsError` |
| an interval passing | `timer` |

**Variables**

| Instead of code that... | Use |
|---|---|
| reads the clicked element, page URL, referrer or event name | a built-in variable, through `gtm_enable_built_in_variables` |
| reads `dataLayer` | `v` |
| reads a cookie | `k` |
| reads a URL part | `u` |
| reads a DOM element | `d` |
| reads a global variable | `j` |
| maps values with `if` or `switch` | `smm` (lookup table) or `remm` (regex table) |
| repeats an id in several tags | `c` (constant) |
| repeats event parameters in several GA4 tags | `gtes` (event settings) |

To find the parameter keys of a type:

1. `gtm_describe_schema('Tag')`, `'Trigger'` and `'Variable'` return example bodies
   for the common types.
2. For any other type, copy the keys from an entity of that type in the container.
3. If there is none, ask the user to create one in the GTM interface or to share an
   export that has one, rather than guessing the keys.

### Built-in triggers

Every web container has these. Put their ids in `firingTriggerId` instead of
creating a trigger for every page:

| Built-in trigger | Id |
|---|---|
| Consent Initialization - All Pages | `2147479572` |
| Initialization - All Pages | `2147479573` |
| All Pages | `2147479553` |

### Templates

A template in the container is used through the `type` of a tag, variable or client.
Find the type in this order:

1. If another entity already uses the template, copy its `type` and parameter keys.
   This is the only sure way.
2. If `galleryReference.galleryTemplateId` is set, the type is usually
   `cvt_<galleryTemplateId>`, for example `cvt_ABCDE`, but sometimes the form below.
3. Without that id it is `cvt_<containerId>_<templateId>`, for example
   `cvt_1234567_8`.

If you had to derive the type, say so in the report and ask the user to check that
the new entity opens with the template's fields in the GTM interface.

Parameter keys are the `name` values in the `___TEMPLATE_PARAMETERS___` section of
`templateData`, which `gtm_get` on the template returns.
