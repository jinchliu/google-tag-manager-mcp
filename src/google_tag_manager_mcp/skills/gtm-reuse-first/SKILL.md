---
name: gtm-reuse-first
description: Use before adding or changing tracking in Google Tag Manager (tags, triggers, variables, templates, pixels, conversions, events). Finds the existing configuration, built-in type or installed template that does the job, so that Custom HTML, Custom JavaScript and new templates stay the last resort.
---

# Reuse first in Google Tag Manager

Deliver the smallest change that meets the request. Most requests need one new
tag, or one edit, wired to things the container already has.

## 1. Take inventory

Before the first write, list what the workspace has. This is five requests:

- `gtm_list('tags', workspace, response_format='json_full')`
- `gtm_list('triggers', workspace, response_format='json_full')`
- `gtm_list('variables', workspace, response_format='json_full')`
- `gtm_list('templates', workspace)`
- `gtm_list('built_in_variables', workspace)`

For server containers also list `clients` and `transformations`. One inventory
serves the whole task; do not repeat it before every edit.

Compare by what an entity does, not by its name: the type and parameters of a
tag, the event and filters of a trigger, the key path of a variable. A paused
tag that matches is a question for the user, not a reason to build a second one.

## 2. Take the first option that works

1. **Use it as is.** Reference the existing trigger id or `{{Variable Name}}`.
2. **Extend it.** Add a firing trigger or an event parameter to the existing tag
   with `gtm_update`. Lists are replaced whole, so send the old items as well.
   First check in the inventory what else uses the entity. If the edit would
   change another tag's behaviour, go on to option 3.
3. **Create a built-in type.** See the table below.
4. **Use an installed template.** See "Tags and variables from a template".
5. **Import a Community Template Gallery template.** No tool searches the
   gallery: look at https://tagmanager.google.com/gallery/ or search the web for
   the vendor's template, and take the owner and repository from its GitHub URL.
   Prefer the vendor's own. It is third-party code, so name the template and get
   the user's agreement before passing `acknowledge_permissions=true`.
6. **Write custom code**: an `html` tag, a `jsm` variable, or a new template
   through `gtm_create('templates', ...)`. Tell the user which of the options
   above you ruled out and why, and get their agreement before creating it.

If the user explicitly asked for custom code, do that. Mention a simpler option
in one sentence if there is one.

## Built-in types that replace custom code

| Instead of custom code that... | Use |
|---|---|
| loads gtag.js | tag `googtag` |
| calls `gtag('event', ...)` for GA4 | tag `gaawe` |
| sends a Google Ads conversion / remarketing hit | tag `awct` / `sp` |
| stores ad click ids | tag `gclidw` (Conversion Linker) |
| sends a Floodlight counter / sale | tag `flc` / `fls` |
| requests a plain pixel URL | tag `img` |
| listens for clicks | trigger `click` or `linkClick` |
| reads the clicked element, page URL, referrer or event name | built-in variables, through `gtm_enable_built_in_variables` |
| reads `dataLayer` | variable `v` |
| reads a cookie / a URL part / a DOM element / a global variable | variable `k` / `u` / `d` / `j` |
| maps values with `if` or `switch` | variable `smm` (lookup table) or `remm` (regex table) |
| repeats an id in several tags | variable `c` (constant) |

`gtm_describe_schema('Tag')`, `'Trigger'` and `'Variable'` return example bodies
for the common types. For a type without an example, copy the parameter keys
from an entity of that type in the container. Do not guess keys, and do not fall
back to custom code because a key is unknown: ask the user to create one in the
GTM interface, or to share an export that has one.

## Tags and variables from a template

A template in the container is used through the `type` of a tag, variable or
client:

- If another entity already uses the template, copy its `type` and parameter
  keys.
- If `galleryReference.galleryTemplateId` is set, the type is
  `cvt_<galleryTemplateId>`, for example `cvt_MBTSV`.
- Otherwise it is `cvt_<containerId>_<templateId>`, for example
  `cvt_193949142_8`. Older gallery imports also use this form.

Parameter keys are the `name` values in the `___TEMPLATE_PARAMETERS___` section
of `templateData`, which `gtm_get` on the template returns.

## 3. Keep the change small

- Several tags on the same event share one trigger. Create a trigger or variable
  only when a tag in this task uses it.
- Follow the container's naming and folders. Do not rename, reorganise or clean
  up what the user did not ask about; mention it instead.
- Do not add a dataLayer push, consent settings, sequencing or error handling
  that nobody asked for.

## 4. Report

Say what was reused, what was changed, and what is new. For each new entity give
the reason nothing existing would do.
