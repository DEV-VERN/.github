# DEV-VERN Showcase — Maintenance Guide

Everything needed to operate, extend and publish the DEV-VERN organization showcase.
For an overview of the project, see the repository [`README.md`](../README.md).

**Contents**

1. [Mental model and ownership policy](#mental-model-and-ownership-policy)
2. [Catalog reference](#catalog-reference)
3. [Recipes](#recipes)
4. [Regenerating assets locally](#regenerating-assets-locally)
5. [Automated updates (GitHub Actions)](#automated-updates-github-actions)
6. [Publishing to DEV-VERN/.github](#publishing-to-dev-verngithub)
7. [Current selection and exclusions](#current-selection-and-exclusions)
8. [Validation status](#validation-status)
9. [GitHub rendering constraints and design notes](#github-rendering-constraints-and-design-notes)
10. [Troubleshooting](#troubleshooting)

---

## Mental model and ownership policy

There are exactly two kinds of information in the showcase:

| Kind | Source | Where it appears |
| --- | --- | --- |
| **Editorial** | `catalog/projects.json` | Selection, owner/repo identity, description, category, ownership class, featured flag, order, labels, display title, card accent/monogram/motif, optional banner image, section copy, links |
| **Automatic** | Public GitHub REST API (`GET /repos/{owner}/{repo}`, plus `GET …/languages` when `language` is null) | Language, stars, forks, license, archive state, fork/parent lineage, last push date |
| **Automatic (Discord community)** | Public Discord invite endpoint (`GET https://discord.com/api/v10/invites/<code>?with_counts=true`, code derived from `presentation.discord.inviteUrl`) | Approximate community `members` and `online` counts in the generated `discord-widget-{light,dark}.svg`; stored in the snapshot's `discord` section |

Rules enforced by the generator on every run:

- **No ownership changes.** The showcase never forks, transfers, edits or duplicates a repository. It only reads
  public metadata and renders a link to the repository's real URL.
- **Owner and URL must agree.** `url` must equal `https://github.com/<owner>/<name>` exactly, and `owner/name` is
  compared with GitHub's canonical `full_name`; a casing mismatch fails validation.
- **Ownership classification is verified, not assumed.**
  - `organization` → the owner must be `organization.login` (`DEV-VERN`) **and** the API must report owner type
    `Organization`.
  - `personal` → the owner must be `organization.maintainer` (`NeonMC23`) **and** the API must report `User`.
  - `external-user` / `external-org` → the owner must be neither of the above, and the API owner type must match
    (`User` / `Organization`).
- **Forks link upstream.** If `upstream` is declared, GitHub must report `fork: true` and `parent.full_name` must
  match. Cards show `fork of <upstream>`, and the generated profile adds native, clickable Markdown links to the
  original upstream repositories: an **Upstream sources** paragraph before the featured cards, an
  `(upstream: …)` link beside each fork in the Ecosystem table, and fork attribution in each card's alt text.
  Upstream attribution is therefore available without relying on text inside the SVG card images.
- **One repository, one entry.** Duplicate project ids, repositories (case-insensitive), display orders and
  category ids are rejected.
- **Unavailable repositories never crash the run.** A 404/410/451 is recorded in the snapshot as `unavailable`
  and the project gets a placeholder card (`metadata unavailable (HTTP …)`, dashes instead of numbers). Transient
  failures (network, 5xx, rate limits) abort before anything is written, leaving the previous outputs intact.
- **Discord community widget is aggregate-only and best-effort.** The invite code comes only from
  `presentation.discord.inviteUrl`. The generator requests the public invite endpoint
  (`https://discord.com/api/v10/invites/<code>?with_counts=true`) and reads only
  `approximate_member_count` and `approximate_presence_count`, stored as
  `discord: {"status": "ok", "members": <int>, "online": <int>}` in `metadata.json`. It never uses a GitHub
  token for Discord (no `Authorization` header), never calls the official server widget or `widget.json`, and
  never requests or stores channel lists, individual members, usernames, avatars or presence. Timeouts, HTTP
  errors, malformed JSON, or missing/invalid counts are recorded as
  `discord: {"status": "unavailable", "reason": "…"}` (plus `http_status` for HTTP errors); the widget then
  renders an explicit neutral fallback while keeping the invite fully usable. Discord failures never abort
  generation or fail the scheduled workflow, including under `--strict`.
- **Missing values are not zero.** GitHub's `0` stars is rendered as `0`; an unreported value is rendered as `—`.
  An empty license is rendered as `None`; an unavailable repository renders `—` and an unavailable notice.
  Discord counts are displayed naturally (for example `28 online · 118 members`) with one discreet footnote that
  they are approximate and may not be real-time; they are never presented as exact or real-time values, and are
  not repeated with `~` prefixes or `APPROX.` labels.

### Current ownership audit (2026-12-23)

> **Update — 2026-12-24:** the three DEV-VERN fork repositories (`VERN`, `NeoSense`, `Fluent`) no longer exist
> upstream; `DEV-VERN` now has only `.github`. The catalog still references them (unchanged by the Discord widget
> work), so the next online refresh records them as `unavailable` and renders neutral placeholder cards.
> Repointing them to the surviving `NeonMC23` upstream repositories or removing them is a separate editorial
> decision; the Discord widget does not depend on them.

| Fact | Evidence |
| --- | --- |
| `DEV-VERN/.github` did not exist | `GET /repos/DEV-VERN/.github` → HTTP 404 |
| `DEV-VERN` owns 3 public repositories | `VERN`, `Fluent`, `NeoSense` |
| All 3 are forks of NeonMC23 source repositories | API `fork: true`, `parent`: `NeonMC23/VERN`, `NeonMC23/Fluent`, `NeonMC23/NeoSense` |
| All 3 forks were identical to upstream at audit | `compare` API: `ahead_by: 0`, `behind_by: 0`, `status: identical` |
| Fork `language` is null but languages are available | `/languages` returns byte counts; generator picks the largest language and records `language_source: "languages"` |
| `NeonMC23` owns the 11 independent catalogued projects | all `fork: false`, owner type `User` |
| Org role | `NeonMC23` is an active `admin` of `DEV-VERN` |
| Actions | Enabled on DEV-VERN repositories (`allowed_actions: all`) |

Because the DEV-VERN copies are forks, each project is catalogued **once** — under `DEV-VERN` for these three —
with `upstream` pointing at the NeonMC23 source. This avoids presenting the same project twice while keeping
ownership accurate.

---

## Catalog reference

The authoritative field-by-field definition is [`catalog/schema.json`](../catalog/schema.json) (JSON Schema
draft 2020-12). The generator enforces the same rules with a dependency-free validator and adds checks that need
metadata (owner type, canonical name, fork parent).

### Top level

| Field | Purpose |
| --- | --- |
| `version` | Catalog format version; currently `1` |
| `organization` | `login`, `displayName`, `url`, `profileRepository` (`DEV-VERN/.github`), `profilePath` (`profile/README.md`), `maintainer`, `maintainerUrl` |
| `presentation` | `hero` (light/dark banner paths + alt), `tagline`, `intro` paragraphs (Markdown), `sections` (`featured`, `ecosystem`, `additional`, `community` each with `title` + `description`), `discord` (custom Discord community widget config), `links`, `footer` |
| `categories` | Objects: `id`, `title`, `description`, `order` |
| `projects` | Objects described below |

### Project fields

| Field | Required | Notes |
| --- | --- | --- |
| `id` | yes | Lowercase slug `^[a-z0-9]+(?:-[a-z0-9]+)*$`; used for card filenames |
| `name` | yes | Exact GitHub repository name (verified against the API) |
| `owner` | yes | GitHub user or organization login (never rewritten) |
| `url` | yes | Must be exactly `https://github.com/<owner>/<name>` |
| `description` | yes | Editorial plain-text sentence(s), 20–320 chars, single line; wraps to 3 lines (featured) or 2 lines (compact) with an ellipsis |
| `category` | yes | Must match a declared category `id` |
| `ownership` | yes | `organization` · `personal` · `external-user` · `external-org` |
| `featured` | yes | `true` → large card in **Featured Projects**; `false` → compact card in **Additional Projects** |
| `order` | yes | Integer 0–9999, unique across projects; ascending display order |
| `displayName` | no | Editorial title shown on the card instead of `name` (e.g. `VΞRN` for repository `VERN`) |
| `labels` | no | Up to 3 short editorial chips (each ≤ 28 chars, unique) |
| `upstream` | no | `<owner>/<repo>` source repository when this repository is a fork; verified via the API |
| `image` | no | Relative path (from repository root) to a PNG/JPEG/WebP card banner, ≤ 300 KiB; embedded as a data URI |
| `presentation.accent` | no | `pink` (default), `green`, `violet`, `cyan`, `amber`, `orange`, `blue`, `teal`; each maps to contrast-checked dark/light colours |
| `presentation.monogram` | no | 1–3 characters for the card tile; derived from the title when omitted |
| `presentation.motif` | no | `grid` (default), `dots`, `circuit`, `plain` |

**How to read a card.** Pills (`ORG-OWNED`, `PERSONAL`, `EXTERNAL`), the category, the title, labels and the
description are editorial. The strip labelled `AUTO · GITHUB` (language, stars, forks, license, last push date) is
automatic metadata. The README states this split under the featured cards and shows an ownership legend generated
from the classes actually present.

**Last update** is the date portion of GitHub's `pushed_at` (most recent push). Generation timestamps are never
embedded, so unchanged metadata produces byte-identical output.

**Presentation does not affect ownership.** Styling fields only change colours, tile glyphs, background motifs and
optional card banners. They never change the repository URL, owner, or ownership class.

### Discord community widget (`presentation.discord`)

Required object in the catalog; generated into `profile/assets/generated/discord-widget-light.svg` and
`discord-widget-dark.svg` (compact **1000 × 112** each) and placed in the **Community and Links** section, wrapped
in a link to `inviteUrl` (no iframe, script or external widget service).

**Visual language.** A compact, minimal Discord community component in VΞRN's paper/charcoal palette containing
only:

- the **genuine Discord symbol** — the official `Symbol.svg` asset from Discord's Brand Guidelines
  (<https://discord.com/branding>, asset `66e3d7f4ef6498ac018f2c55_Symbol.svg`, retrieved 2026-12-24), embedded
  unmodified as a path in white on a small Blurple `#5865F2` tile (the approved white-on-Blurple usage; no invented
  `ø` or server icon, no distortion, no other recolouring);
- the exact server name **`VΞRN - NullSec Community`** (24 px identity line);
- natural presence counts with one simple green online indicator (`28 online · 118 members`);
- the sentence `Discover, share, learn and build.`;
- a small Blurple **`Join Server →`** action;
- one discreet footnote: `Counts are approximate and may not be real-time.`

There are no gradients, accent strips, `ø` artwork, colophon, multiple accent colours, pills, borders or dashboard
elements. `~` prefixes and `APPROX.` labels are not rendered. Light and dark variants share the same composition;
only the panel/ink/muted/faint values and green indicator (`#1F9D55` light / `#2DC770` dark) differ, while Blurple
identifies the Discord icon tile and Join Server action in both themes.

`serverName` is the single source of truth for the Discord server identity — there are intentionally **no separate
`title`, `eyebrow` or `description` fields**. The exact server name is used in the SVG identity line,
`<title>`/`<desc>` and the README `alt`/section/link copy. Do not present the VΞRN ecosystem label as the server's
name.

| Field | Notes |
| --- | --- |
| `inviteUrl` | Public invite URL (`https://discord.gg/<code>` or `https://discord.com/invite/<code>`). The invite code is derived from it for the public invite endpoint, and the whole README widget links here. |
| `serverName` | Exact Discord server name (`VΞRN - NullSec Community`). Rendered as the component identity line and used in the SVG accessible title/description and README alt text. |
| `message` | Short community sentence shown beside the counts (`Discover, share, learn and build.`). |
| `callToAction` | Label for the small Blurple action shown with an arrow (`Join Server`). Do not put counts in this copy; counts are automatic. |

**Data refresh and fallback.** Online runs fetch the invite endpoint once (8 s timeout, up to 2 attempts for
transient 429/5xx/network errors, 1 s pause; no Authorization header) and store only the aggregate counts in
`metadata.json` under `discord`. Offline runs reuse the snapshot's `discord` section and never touch the network.
When counts are unavailable the component keeps its identity, sentence, Join Server action and invite link,
replaces the green online dot and numbers with a neutral hollow indicator and `Community counts temporarily
unavailable`, and keeps the single discreet approximate-counts note. The README `alt` text switches to a matching
neutral description. `--strict` applies to GitHub repositories only; Discord unavailability still exits `0`.

---

## Recipes

All edits happen in `catalog/projects.json`, followed by a regeneration. After any catalog edit:

```bash
python3 scripts/generate_showcase.py --offline --check   # expects failure until you regenerate
GH_TOKEN="$(gh auth token)" python3 scripts/generate_showcase.py
python3 scripts/verify_showcase.py
```

(Without a token, omit `GH_TOKEN=…`; 14–20 requests per run fit inside the unauthenticated 60/hour limit.)

### Add a new repository

1. **Verify it exists and note its canonical owner/name** (casing matters):
   ```bash
   gh api repos/<owner>/<name> --jq '{full_name, owner: .owner.login, owner_type: .owner.type, fork, parent: .parent.full_name, html_url}'
   ```
2. **Append an entry** to `projects` in `catalog/projects.json` with a fresh `id` and unique `order`:
   ```json
   {
     "id": "my-project",
     "name": "My-Project",
     "owner": "NeonMC23",
     "url": "https://github.com/NeonMC23/My-Project",
     "description": "A one-line factual description of what the project does and for whom.",
     "category": "developer-tools",
     "ownership": "personal",
     "featured": false,
     "order": 150,
     "labels": ["Rust", "CLI"],
     "presentation": { "accent": "teal", "monogram": "MP", "motif": "grid" }
   }
   ```
   - Owned by DEV-VERN → `"ownership": "organization"`, `"owner": "DEV-VERN"`.
   - Owned by NeonMC23 → `"ownership": "personal"`.
   - Owned by anyone else → `"ownership": "external-user"` (a person) or `"external-org"` (an organization). The
     generator checks the API owner type and the README legend gains an `EXTERNAL` line automatically.
   - If the repository is a fork, add `"upstream": "<owner>/<repo>"`; the card then credits the upstream.
3. **Regenerate.** The generator writes `profile/assets/cards/my-project-{light,dark}.svg`, updates
   `metadata.json`, the overview counts, the category table, the README and any new section. Commit the catalog
   edit together with the regenerated files.

### Remove a repository

1. Delete its object from `projects`.
2. Regenerate. Its two card files are deleted automatically; any orphaned `*-light.svg` / `*-dark.svg` in
   `profile/assets/cards/` is removed. Unrelated files are left alone.
3. If a category becomes empty, it disappears from the **Ecosystem** table and from the category count; its
   definition may remain in `categories` for future use.

### Change its category

1. Put the target category `id` in the project's `"category"` field (declare the category first if it is new).
2. Regenerate. The category table, counts and card category label update together. Category display order is
   controlled by each category's `"order"`, not by array position.

**Add a category:** append to `categories`, for example
`{ "id": "geospatial", "title": "Geospatial", "description": "Point clouds, maps and spatial data tooling.", "order": 60 }`.
Empty categories are allowed in the catalog but omitted from the rendered table.

### Feature or unfeature a project

- `"featured": true` → large card in **Featured Projects** (rows of two, in `order`).
- `"featured": false` → compact card in **Additional Projects** (rows of two, in `order`).
- The overview counts do not change; an odd number of cards in a section is padded with an empty cell so the grid
  stays rectangular.
- Featured copy says "Six projects…" — update `presentation.sections.featured.description` if the count changes
  meaningfully.

### Reorder projects

- Within a section, cards follow ascending `order`. `order` values must be unique across **all** projects, so pick
  gaps (10, 20, 30, …) or renumber. Categories are ordered independently by `categories[].order`.

### Customize its presentation

- **Title:** `"displayName"` (e.g. `VΞRN`). The repository path line always shows the real `owner/name`.
- **Colours and background:** `"presentation": { "accent": "violet", "monogram": "FL", "motif": "dots" }`.
  Accents: `pink`, `green`, `violet`, `cyan`, `amber`, `orange`, `blue`, `teal`. Motifs: `grid`, `dots`,
  `circuit`, `plain`.
- **Editorial labels:** `"labels": ["Local translation", "Offline AI"]` — at most three, drawn as chips when they
  fit; extra labels are dropped from the card without failing validation.
- **Banner image:** place a PNG/JPEG/WebP (≤ 300 KiB) anywhere under the repository, e.g.
  `profile/assets/branding/projects/myrepo.png`, and set `"image": "profile/assets/branding/projects/myrepo.png"`
  (relative to the repository root). It is embedded as a data URI in the card — no external requests, no camo
  caching issues. The card grows by a 70 px image strip. `assets/branding` is not rewritten by the generator, so
  manual files placed there survive regeneration (the workflow commits all of `profile/assets/branding`).
- **Links and copy:** `presentation` holds the tagline, intro paragraphs, section titles/descriptions, the
  community links table and the footer. Set `"links": []` to omit the community section entirely; navigation and
  anchors adapt.

### Edit the hero banner, overview strip or card design

All visuals are rendered by `scripts/generate_showcase.py`:

- palettes and accents: `ACCENTS`, `THEMES`, `BANNER_THEMES`
- card geometry: `CARD_SIZES`, `CELL_WEIGHTS`
- text wrapping and width estimation: `estimate_text_width`, `wrap_text`
- banner: `render_banner`; overview strip: `render_overview`; cards: `render_card`; README: `render_readme`

Change the code, regenerate, preview the SVGs (for example `rsvg-convert -w 480 profile/assets/cards/vern-dark.svg -o /tmp/vern.png`),
then run `python3 scripts/verify_showcase.py --github`.

To use a hand-authored hero instead of the generated banner, add it under `profile/assets/branding/` and point
`presentation.hero.{light,dark}` at it (`assets/branding/<file>.svg`). Validation requires the referenced file to
exist. Note that the generator still writes `banner-light.svg` / `banner-dark.svg`; delete those two only if no
longer referenced — otherwise they remain orphan assets and `verify_showcase.py` will report them as unreferenced.

### Repository renamed, transferred, deleted or made private

- **Renamed / transferred:** the old `owner/name` returns 404 or a redirect. The online run records the entry as
  `unavailable` (HTTP 301/404) and generates a placeholder card. Update `owner`, `name`, `url` (and `ownership` /
  `upstream` if ownership changed), regenerate, and confirm the warning disappears.
- **Deleted or private:** every online run keeps producing a placeholder card and prints a warning; the README
  still links to the catalogued URL. Either restore access or remove the project from the catalog. Use
  `--strict` (or inspect workflow warnings) to treat any unavailable repository as a failure.
- **Transient API or network problem:** the generator retries (up to 3 attempts, honouring short `Retry-After` /
  reset windows) and, if still failing, exits `2` **without writing anything**. Previous outputs remain valid.

---

## Regenerating assets locally

```bash
# Refresh from the public GitHub API and write changed files only
GH_TOKEN="$(gh auth token)" python3 scripts/generate_showcase.py

# No network: reuse the committed snapshot (useful on planes, in reviews, in tests)
python3 scripts/generate_showcase.py --offline

# Fail if regeneration would change anything (also detects stale/missing cards)
python3 scripts/generate_showcase.py --offline --check

# Treat unavailable repositories as an error (nothing is written)
python3 scripts/generate_showcase.py --strict
```

- **Token:** the generator reads `GITHUB_TOKEN`, then `GH_TOKEN`, and never accepts a token as a command-line
  argument. The CLI resolves the environment token when it creates the GitHub client in `main()`, so every request
  carries an `Authorization: Bearer …` header when a token is present; tokens are never printed, logged or written
  to generated files. No token is needed for public data, but a token raises the rate limit from 60 to 1,000
  requests/hour per repository (5,000/hour for a classic personal token). A run needs one request per repository
  plus one `/languages` request for each repository whose `language` field is null (currently 17 GitHub requests
  for 14 projects) and one unauthenticated request to the Discord invite endpoint. The GitHub token is never sent
  to Discord.
- **Caching / consolidation:** each unique repository is requested once per run; the committed
  `profile/assets/generated/metadata.json` is the offline cache/snapshot and contains `repos` plus `discord`.
  It stores only stable fields — no fetch timestamps, ETags or rate-limit data. A successful Discord lookup
  stores `{status: "ok", members, online}` (approximate aggregate counts); a failure stores
  `{status: "unavailable", reason, http_status?}`. Offline runs reproduce the widget from the stored snapshot and
  never access the network.
- **Writes:** outputs are built in memory, compared byte-for-byte with disk, and only differing files are written.
  A second run reports `0 written`.
- **Exit codes:** `0` success · `1` catalog/schema error, metadata cross-check mismatch, `--check` drift or
  `--strict` unavailable repository · `2` GitHub metadata/network/rate-limit failure or missing offline snapshot.
  A Discord invite failure never changes the exit code; it is recorded as `unavailable` and rendered as the
  neutral fallback widget.
- **Tests:** `python3 -m unittest discover -s tests -v` (69 tests, stdlib only, fully offline). Set
  `SHOWCASE_DEFER_COMMITTED_CHECKS=1` to skip only the three committed-artifact checks (used before
  regeneration in CI): `SHOWCASE_DEFER_COMMITTED_CHECKS=1 python3 -m unittest discover -s tests -v` → 66 pass,
  3 skipped. All other tests use synthetic fixtures or temporary workspaces and do not depend on the committed
  generated files being current, so catalog-only edits (add, remove, reorder, recategorize, feature) still pass
  the pre-regeneration gate and reach regeneration. Discord tests cover valid responses, retries, HTTP/network
  failures, malformed JSON, missing/invalid counts, offline counts/fallback without network access, widget SVG
  validity in both themes, and online pipeline isolation (GitHub credentials are never sent to Discord).
- **Verification:** `python3 scripts/verify_showcase.py` (local checks) and `… --github` (also calls GitHub's GFM
  Markdown API through `gh`).

---

## Automated updates (GitHub Actions)

Workflow: [`.github/workflows/update-showcase.yml`](../.github/workflows/update-showcase.yml)

| Trigger | When |
| --- | --- |
| `schedule` | Daily at `23 4 * * *` (04:23 UTC) |
| `workflow_dispatch` | Manually from the Actions tab / `gh workflow run "Update showcase"` |
| `push` | Pushes to `main` touching `catalog/**`, `scripts/**`, `tests/**` or the workflow file: tests that do not need current generated files run first, then regeneration, then the full test suite, so catalog or generator edits reach a bot commit even when committed outputs are stale |

Pipeline steps:

1. Checkout (`actions/checkout`, pinned to commit `3d3c42e…`, tag `v7`).
2. Python 3.12 (`actions/setup-python`, pinned to commit `6d4fd22…`, tag `v7`).
3. **Pre-regeneration tests:** run the offline suite with `SHOWCASE_DEFER_COMMITTED_CHECKS=1`, which defers the
   three committed-artifact checks that assert committed generated files and the snapshot are current
   (`CommittedArtifactsTest`). All other tests use synthetic fixtures or temporary workspaces, so catalog-only
   or generator-only pushes reach the regeneration step instead of failing on legitimately stale output.
4. **Regenerate:** `python3 scripts/generate_showcase.py` with `GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}`. The CLI
   resolves that token (or `GH_TOKEN`) and sends it on every GitHub API request, raising the limit from 60 to
   1,000 requests/hour; public metadata only, no custom secrets. The same step fetches the public Discord invite
   endpoint (unauthenticated, aggregate counts only) with a short timeout and bounded retries. If Discord is
   unavailable or returns malformed/missing counts, the run logs a warning, regenerates the neutral fallback
   widget, and still succeeds; GitHub metadata failures keep their existing fail-before-write behavior.
5. **Full test suite:** run the complete offline suite again without deferral, now including committed-output
   freshness, snapshot consistency, Discord community/fallback tests, and the CLI authentication/workflow
   contract tests.
6. **Verify:** `--offline --check` (reproducibility) and `scripts/verify_showcase.py --github` (GitHub rendering
   check via `GH_TOKEN`, native upstream-link verification, and SVG/README asset checks including the Discord
   widget).
7. **Commit:** stage `profile/README.md`, `profile/assets/cards`, `profile/assets/generated` and
   `profile/assets/branding` (the Discord widget lives under `profile/assets/generated`); commit as
   `github-actions[bot]` **only if the staged diff is non-empty**; push to the checked-out branch. Approximate
   Discord counts can change between runs, so the bot may commit updated widget/README assets when they do.

Safeguards:

- **Least privilege:** workflow-level `permissions: contents: write` only; no PAT, no `actions: write`, no
  organization permissions.
- **Concurrency:** one run per ref (`cancel-in-progress: false`); pushes made with `GITHUB_TOKEN` do not re-trigger
  the workflow, so there is no commit loop.
- **Failure safety:** any test failure, GitHub metadata/network error, rate-limit exhaustion, failed verification
  or push failure stops the job. Discord invite failures are deliberately non-fatal: they render the neutral
  fallback widget and are logged as a warning. Generation writes only after validation.
- **No-op runs:** when nothing changed, the job logs "Showcase is already up to date" and exits successfully.
  Discord counts are approximate snapshots; if they changed since the last commit, the generated widget/README
  update is committed like any other generated change.

### Manual configuration required after publication

1. **Workflow permissions.** The workflow requests `contents: write` itself. If the repository or organization
   policy restricts `GITHUB_TOKEN` to read-only, open **Settings → Actions → General → Workflow permissions** and
   allow read/write for this repository (or grant the workflow an equivalent permission). Without it, the
   generation and verification steps still pass, but the final push fails with HTTP 403.
2. **Branch protection.** If `main` is protected against direct pushes, the commit step will be rejected. Either
   allow `github-actions[bot]` to push to `main`, or change the last step to open a pull request (that additionally
   needs `pull-requests: write`).
3. **Actions enabled.** Scheduled workflows require Actions enabled for the repository (they are disabled after
   60 days of repository inactivity — GitHub emails the admin; re-enable from the Actions tab).
4. **Schedule changes.** Edit the `cron` line (UTC). Manual runs are always available via `workflow_dispatch`.
5. **No secrets are required.** Do not add a PAT unless you deliberately want commits to trigger other workflows.

Local simulation of the workflow steps: run the pre-regeneration suite
(`SHOWCASE_DEFER_COMMITTED_CHECKS=1 python3 -m unittest discover -s tests -v`), generate with a token
(`GH_TOKEN="$(gh auth token)" python3 scripts/generate_showcase.py`), run the full suite again without the override,
run `python3 scripts/generate_showcase.py --offline --check` and
`GH_TOKEN="$(gh auth token)" python3 scripts/verify_showcase.py --github`, then `git status` to inspect what the commit
step would stage. To confirm the CLI really sends an environment token, run it once with a deliberately invalid
`GITHUB_TOKEN`: the API returns `401 Bad credentials`, the command exits `2`, and no files are written.

---

## Publishing to DEV-VERN/.github

**Current state: nothing has been pushed and `DEV-VERN/.github` does not exist.** The local project is ready to
become that repository as-is (it is not a nested project; its root is the future `.github` repository root). All
steps below require explicit authorization and are intentionally **not** performed by the generator.

1. **Review and commit locally.**
   ```bash
   cd "/home/neon/Documents/CODE LOCAL/VERN Org."
   git status
   python3 -m unittest discover -s tests -v
   python3 scripts/verify_showcase.py --github
   ```
2. **Create the empty public repository** `DEV-VERN/.github` (public is required for an organization profile
   README; do not initialize it with a README, .gitignore or license):
   ```bash
   gh repo create DEV-VERN/.github --public --description "DEV-VERN organization profile and showcase" 
   ```
3. **Add the remote and push `main`:**
   ```bash
   git remote add origin git@github.com:DEV-VERN/.github.git   # or https://github.com/DEV-VERN/.github.git
   git push -u origin main
   ```
   The published layout is identical to this repository:
   - `profile/README.md` → rendered on <https://github.com/DEV-VERN>
   - `profile/assets/branding/banner-{light,dark}.svg` → hero
   - `profile/assets/generated/overview-{light,dark}.svg` → overview strip
   - `profile/assets/generated/discord-widget-{light,dark}.svg` → custom VΞRN Discord community widget
   - `profile/assets/cards/<id>-{light,dark}.svg` → project cards
   - `profile/assets/generated/metadata.json` → GitHub + Discord metadata snapshot used for offline checks
   - `catalog/`, `scripts/`, `tests/`, `.github/workflows/`, `docs/` → maintenance tooling
4. **Enable automation write access** (if required by policy): Settings → Actions → General → Workflow permissions
   → Read and write permissions, or verify the first run's commit step succeeds. Then run the workflow once
   manually: `gh workflow run "Update showcase" --repo DEV-VERN/.github`.
5. **Verify on GitHub:** open <https://github.com/DEV-VERN> and confirm the profile README, light/dark banners,
   overview strip, cards, ownership legend and links render; open the Actions tab and confirm a green run; test
   light and dark themes and a narrow viewport.
6. **Optional after publication:** set the repository description/topics, pin repositories for the org (pinning is
   an organization setting and is not modified by this project), and protect `main` as desired.

If `DEV-VERN/.github` already exists when you publish, do **not** overwrite it: fetch it, inspect its
`profile/README.md` and assets, and merge these files deliberately. The generator only writes its own known paths
(`profile/README.md`, `profile/assets/branding/banner-*.svg`, `profile/assets/cards/*-{light,dark}.svg`,
`profile/assets/generated/*`).

---

## Current selection and exclusions

Selection was made from verified GitHub data on 2026-12-23:

- **Organization-owned (3):** all public DEV-VERN repositories (`VERN`, `Fluent`, `NeoSense`). They are forks of
  NeonMC23 sources and are catalogued under DEV-VERN with `upstream` set.
- **Personal, featured (3):** `RAMforge`, `Flux`, `LiDAR-HD-Viewer` — core source projects with substantial code
  and descriptions matching the maintainer's pinned repositories / profile selections. (`NeoSense` is also pinned
  and is already represented by its DEV-VERN repository.)
- **Personal, additional (8):** `forgeCORE`, `0rbis-7B`, `Flow`, `NeoDesk`, `Serpantinum-Studio`,
  `NeoFetch-Loader`, `GitMesh`, `WeBuilder`. All are non-fork repositories owned by NeonMC23, with public
  descriptions; `0rbis-7B`, `Flow` and `NeoDesk` are pinned or highlighted on the maintainer's profile.
- **Not catalogued (deliberately, and not presented as confirmed entries):**
  - `RAMforge-Studio` — README states it is an "architectural foundation only" with no product features
    implemented and GitHub reports no code languages; better suited once it ships code.
  - Third-party forks on the personal account (`serpantinum`, `concord`, `segmentations_infrastructure`) — not
    original projects of this ecosystem; cataloguing them would misrepresent authorship.
  - Unrelated personal experiments and repositories without descriptions (`cat-love-mc` has no description;
    `Flip7`, `feels`, `P-rysm`, `Mosslorn`, `Chronos`, `Calc` and similar early web experiments are outside the
    systems / local AI / developer-tooling focus), plus local-only projects that are not public GitHub
    repositories.
  - Any project by another owner: none were identified as ecosystem projects, so no `EXTERNAL` entries exist yet.
    The catalog supports them; ask the owner before adding one as confirmed.

To add an excluded project later, follow [Add a new repository](#add-a-new-repository). No forks, transfers or
content copies are needed.

---

## Validation status

| Area | Status | Evidence |
| --- | --- | --- |
| Catalog schema + integrity rules | **Implemented** | `catalog/schema.json`; `validate_catalog` in the generator; 13 catalog-validation tests (including `presentation.discord`) |
| JSON Schema conformance of `projects.json` | **Locally tested** | Validated with `jsonschema` 4.26 (`Draft202012Validator.check_schema` + `iter_errors`) in an ephemeral environment: schema valid, catalog valid, negative control rejected. Not a runtime dependency |
| Repository ownership + URL correctness | **Implemented and tested** | URL must equal `https://github.com/<owner>/<name>`; owner type, fork and parent cross-checked against metadata; mismatch tests |
| GitHub API integration | **Locally tested (live, read-only)** | 14 repositories fetched with 17 requests on 2026-12-23; language fallback via `/languages`; fake-transport tests cover 404, 5xx retry, network failure, primary and secondary rate limits |
| Discord community data | **Implemented and locally tested; live endpoint verified** | Public invite endpoint (`GET /api/v10/invites/VAK8RP43a9?with_counts=true`) returned aggregate approximate counts for the community (around 118 members and roughly 26–29 online across recent refreshes) and confirmed the guild name `VΞRN - NullSec Community`. `DiscordCommunityTest` covers valid responses, both invite URL forms, transient retry, HTTP/network failures, malformed JSON, missing/invalid counts, and verifies no `Authorization` header is sent to Discord. Official widget/`widget.json` are never used. |
| Discord widget rendering + offline determinism | **Locally tested** | Compact 1000×112 light/dark components validate as XML/SVG with natural counts (`28 online · 118 members`), one discreet approximate-counts footnote, a single green online dot, a small Blurple Join Server action and the official Discord symbol (unmodified path, white on Blurple tile). No gradients/defs, accent strips, `ø` artwork, heritage colophon, `~`/`APPROX.` clutter, scripts, iframes or external URLs. The exact server name is the identity line, SVG `<title>`/`<desc>` and README alt text; the obsolete `VΞRN Community` alias is absent. Offline generation uses snapshot `discord` with network blocked; fallback removes the green indicator/numbers for a neutral hollow mark and `Community counts temporarily unavailable`. |
| Deterministic output | **Locally tested** | `build_outputs` identical across calls; committed files byte-identical to rebuild; second run writes 0 files; `--offline --check` passes |
| Clean-workspace reproducibility | **Locally tested** | A sources-only copy (no `profile/`) regenerated with the live API produced a `profile/` tree byte-identical to this workspace; tests passed in the copy; second offline run wrote 0 files |
| Renamed/deleted/private/unavailable handling | **Locally tested** | 404 snapshot tests produce placeholder cards, dashes, warnings; `--strict` writes nothing; transient failures exit 2 without touching outputs |
| SVG validity | **Locally tested** | 34 SVG files parse with ElementTree and `xmllint --noout` (all pass); consistent `viewBox`; no scripts, event handlers, inline styles, animations, external references or imported fonts |
| SVG visual review | **Locally tested** | Rasterised with `rsvg-convert` and inspected in dark/light themes at display width (480 px cards; 1000 px Discord widget plus a 480 px scaled preview) |
| GitHub Markdown/SVG constraints | **Validated against GitHub's GFM API** | `scripts/verify_showcase.py --github` calls `POST /markdown` (context `DEV-VERN/.github`): 17 `<picture>`, 17 `<source>`, 17 `<img>`, 4 tables preserved; GitHub wraps each in `<themed-picture>` / `<markdown-accessiblity-table>` |
| Relative asset path resolution on an org profile | **Verified live for prior assets** | Live page rewrites relative `profile/` assets to `/DEV-VERN/.github/raw/main/profile/…`; re-confirm the new Discord widget assets on the live org page after pushing this change |
| GitHub Actions workflow | **Implemented; YAML parsed with PyYAML; `actionlint` 1.7.12 passes; ordering covered by `WorkflowContractTest`; executed on GitHub for prior publication** | Pinned action commits verified via `git ls-remote`; pre-regeneration mode (`SHOWCASE_DEFER_COMMITTED_CHECKS=1` → 66 passed, 3 skipped) and all command steps run locally; a new push run validates the Discord widget refresh path on GitHub |
| Automated commit loop protection | **Verified on GitHub for prior publication** | Uses `GITHUB_TOKEN` (pushes do not trigger new workflow runs) + concurrency group + staged-diff check; re-confirm on the widget push run |
| Live org profile rendering | **Verified live for the prior commit; verify the widget after this push** | https://github.com/DEV-VERN serves the generated profile and relative assets; confirm the rendered Discord widget, light/dark sources and invite link on the live org page after pushing |
| Camo image proxy behaviour for `github.com`-served SVGs | **Not validated** | Expected to work as standard repository-relative images; confirm after publishing |
| Mobile layout / narrow viewport appearance | **Not validated** | GitHub renders two-column tables; on narrow screens tables scroll horizontally. Confirm after publishing |

GitHub rendering caveats that cannot be reproduced locally: the org page's surrounding layout, camo caching and
serving of SVGs (GitHub serves repository images through its image proxy), theme switching in the GitHub app, and
font availability for text inside SVGs (design uses attributes, system font stacks and conservative width
estimates; previews here rendered with DejaVu fallback fonts, which are wider than Inter).

---

## GitHub rendering constraints and design notes

- **README is native Markdown** for headings, paragraphs, navigation, the category table and the links table; raw
  HTML is limited to what GitHub sanitises in READMEs and what the Markdown API confirms: `<p align="center">`,
  `<picture>`, `<source media="(prefers-color-scheme: dark)">`, `<img>`, `<a>`, `<table>`, `<tr>`, `<td>`,
  `<strong>`, `<sub>`, `<br>`. No CSS, scripts, iframes or `<style>`.
- **Theme awareness** uses `<picture>` with `prefers-color-scheme: dark` (GitHub wraps it as `<themed-picture>`);
  light and dark assets are separate generated SVGs. There is no client-side theme detection inside SVGs.
- **SVGs are loaded as images** (`<img>` inside `<a>` / `<picture>`): they cannot run scripts or fetch external
  resources, links inside SVG are not clickable, and web fonts are not loaded. All cards and the Discord community
  widget are therefore static, self-contained, attribute-styled SVGs with `<title>`/`<desc>`, system font stacks,
  vector icons (star, fork, dot), and embedded data-URI banners when an `image` is configured. The widget is made
  clickable by wrapping its `<picture>` in a normal `<a href="<inviteUrl>">`; no iframe, script or external widget
  service is involved. GitHub's camo proxy is not relied upon for anything but standard repository-relative images.
- **Clickable cards** come from wrapping each `<picture>` in `<a href="<repository URL>">` in the README; the SVG
  itself has no links.
- **GitHub sanitisation:** the raw HTML tag set is allow-listed in `verify_showcase.py`; anchors are derived with
  the same algorithm as GitHub heading ids and checked against generated headings.
- **Brand system:** derived from the existing DEV-VERN avatar and the VERN site tokens — charcoal `#1C1C1C`
  surfaces, pink `#FF66C4` primary accent, acid green `#A3E635` secondary, warm paper light theme (`#F7F6F3`),
  Inter/system sans and JetBrains Mono/monospace stacks, the `>VΞRN` wordmark and the pink `Ξ`. Each project accent
  has a separate, contrast-checked light-theme value. Pills use dark text on saturated pink/green/amber in both
  themes.
- **Editorial vs automatic** is visible on every card (`AUTO · GITHUB` tag on the metadata strip), explained in the
  README note, and separable in `metadata.json` and the catalog.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Exit `1`, `catalog validation failed` | Typo, wrong URL casing, unknown category, duplicate id/order/repository, missing image file | Read the listed field paths; compare with `catalog/schema.json` |
| Exit `1`, `canonical repository name` / `upstream` / `owner type` | GitHub data disagrees with the editorial entry (renamed repo, transferred ownership, wrong `ownership` class) | Update the catalog entry to match the verified reality; never edit metadata by hand |
| Exit `2`, `rate limit exceeded` | Unauthenticated run over 60 requests/hour or exhausted token quota | Wait for the reset, or set `GH_TOKEN="$(gh auth token)"` / `GITHUB_TOKEN` |
| Exit `2`, `Could not reach the GitHub API` | Network/proxy outage | Retry later; outputs were not modified |
| `warning: <repo>: repository is unavailable` | Deleted, renamed, private or not visible to the token | Fix the catalog entry or remove the project; use `--strict` to make this fatal |
| `Check failed: … generated file(s) differ` | Catalog, scripts or snapshot changed without regenerating, or generated files were hand-edited | Regenerate and commit the results; never hand-edit generated files |
| Offline run says snapshot missing | Fresh clone without `profile/assets/generated/metadata.json` or deleted bundle | Run once online to recreate it |
| Discord widget shows “Community counts temporarily unavailable” | Invite endpoint timed out, returned an HTTP error, or returned malformed/missing counts | Check `discord.reason` (and `http_status`) in `profile/assets/generated/metadata.json`, confirm the invite is still public, then run an online generation. The widget intentionally keeps its Join Server action and invite link with a neutral hollow indicator; no GitHub token or Discord widget setting is required |
| Discord widget shows an old approximate count | Counts are refreshed snapshots, not real-time | Run the generator or wait for the scheduled workflow; counts change only when the generated snapshot changes |
| Action fails at `git push` with 403 | Workflow permissions read-only, branch protection, or org policy | See "Manual configuration required after publication" |
| Action skipped/disabled | Scheduled workflows disabled after 60 days of inactivity, or Actions disabled | Re-enable from the Actions tab; check repository Actions settings |
| Verification fails `unreferenced SVG asset` | A leftover SVG under `profile/assets/` that the README no longer uses | Regenerate (stale cards are removed automatically) or delete the manual asset |
| Org page shows broken images | Profile README or assets not at `profile/README.md` / `profile/assets/**`, or assets referenced with wrong relative path | Keep the `profile/` layout intact and reference `assets/...` from `profile/README.md` |
