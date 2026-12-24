# DEV-VERN Showcase — Maintenance Guide

Operations guide for the production **Catalog v2** showcase. For the project overview see the repository
[`README.md`](../README.md); for the migration decision record see
[`docs/catalog-v2-migration-plan.md`](catalog-v2-migration-plan.md).

**Contents**

1. [Mental model](#mental-model)
2. [Catalog v2 reference](#catalog-v2-reference)
3. [Attribution and consent rules](#attribution-and-consent-rules)
4. [Presentation system and assets](#presentation-system-and-assets)
5. [Discord community widget](#discord-community-widget)
6. [Recipes](#recipes)
7. [Regenerating and verifying locally](#regenerating-and-verifying-locally)
8. [Automated updates (GitHub Actions)](#automated-updates-github-actions)
9. [Current selection and exclusions](#current-selection-and-exclusions)
10. [Validation status](#validation-status)
11. [Troubleshooting](#troubleshooting)

---

## Mental model

| Kind | Source | Used for |
| --- | --- | --- |
| **Editorial / editorial custody** | `catalog/projects.json` | Repository identity, factual ownership, editorial tier/order, developers, attribution evidence/consent, descriptions, optional links, publication status, presentation copy and Discord configuration |
| **Automatic GitHub metadata** | `GET /repos/{owner}/{repo}` (and `/languages` fallback when `language` is null) | Primary language, stars, forks, license, fork/parent state, last push date, default branch |
| **Pinned Linguist colours** | `scripts/linguist-colors.json` | Language dot colour by exact GitHub Linguist name (869 names, 726 exact colours), source commit `ebda35ed17a8c60935e25f0a9845507b1417e479` |
| **Discord counts (frozen snapshot)** | Existing metadata snapshot `discord` state; optional explicit refresh via public invite endpoint `GET https://discord.com/api/v10/invites/<code>?with_counts=true` | Approximate `members` and `online` only, stored in snapshot `discord` |

Core rules enforced on every run:

- **Ownership is factual and independent of editorial tier.** `repository.ownership` is `personal` for all 14
  current records (`owner: NeonMC23`), `organization` ↔ `DEV-VERN`, and `external-user`/`external-org` for other
  owners. The generator checks the GitHub owner type. Inclusion in Featured or Community Highlights never changes
  ownership, transfers, renames, forks or edits a repository.
- **Repository tiers do not confer ownership.** Featured and Community Highlights may contain founder-owned
  personal repositories selected by the founder. Such tiers are editorial visibility, not a claim of community
  authorship or organization custody.
- **Only `ready` records are public.** `held` records have explicit blockers; `excluded` records are retained for
  internal catalog integrity only. The generator fetches, renders and writes assets/metadata only for `ready`
  projects. Excluded records never appear in the README, card assets, section assets, metadata snapshot or
  generated directory names.
- **Ready gate.** A record can be `ready` only with a non-null tier, unique per-tier `order`, at least one credited
  developer, `attribution.status = verified`, and `attribution.consent` equal to `not-required` (owner-only) or
  `confirmed` (non-owner credit). Ready records must have no hold reasons.
- **Editorial copy must be grounded.** Descriptions and technical context come from audited repository evidence
  (README/source/releases/activity/docs); no invented capabilities or links. `links.docs` / `links.projectPage`
  are optional HTTPS URLs or `null`; the repository link is always derived from `repository.url`.
- **Automatic data is never typed into the catalog.** Stars, forks, primary language and colours are not catalog
  fields.
- **Unavailable ready repositories do not crash generation.** 404/410/451 is recorded as `unavailable` and the
  card/alt text shows neutral placeholders (`—`, "not reported"); `--strict` makes unavailability fatal without
  writing. Transient network/5xx/rate-limit failures abort with exit `2` before writing.

---

## Catalog v2 reference

Authoritative contract: [`catalog/schema.json`](../catalog/schema.json) (JSON Schema Draft 2020-12). The
dependency-free validator in [`scripts/catalog_v2.py`](../scripts/catalog_v2.py) mirrors the schema and cross-field
rules and is imported directly by the generator.

### Top level

| Field | Notes |
| --- | --- |
| `$schema` | `./schema.json` |
| `version` | Must be integer `2` |
| `editorialNotes` | Optional reviewer notes (up to 500 chars each) |
| `organization` | `login: DEV-VERN`, `displayName: VΞRN`, `url`, `profileRepository: DEV-VERN/.github`, `profilePath: profile/README.md`, `maintainer: NeonMC23`, `maintainerUrl` |
| `presentation` | Approved visual/README configuration (below) |
| `categories` | Optional internal taxonomy (`id`, `title`, `description`, `order`); not a README section |
| `projects` | 14 project records |

### `presentation`

- `hero`: `{ "variant": "hero-a", "alt": "..." }` — only Hero A is valid.
- `positioning`: `"An independent, open and community-driven technology ecosystem."`
- `about`: paragraphs rendered under `## About VΞRN`.
- `sectionBannerStyle`: `"banner-b"` selected (**Typographic Rule**); `banner-a` remains valid; `banner-c`/unknown
  values are rejected. Style B uses a restrained pink tick + right-aligned curatorial note and avoids adding a
  second numbering system beside card indices.
- `tiers`: `featured`, `communityHighlights`, `communityProjects` each with `title` + `description`.
  README headings are exactly **Featured Projects**, **Community Highlights**, **Community Projects**.
- `build`: `{ "title": "Build with VΞRN", "body": [...] }`.
- `explore`: `{ "title": "Explore VΞRN", "links": [{label, url, description}] }`.
- `discord`: frozen configuration (`inviteUrl`, `serverName`, `message`, `callToAction`).
- `footer`: generated README footer sentence.

README section order is fixed: Hero → positioning → **About VΞRN** → **Featured Projects** → **Community
Highlights** → **Community Projects** → **Build with VΞRN** (incl. Discord widget) → **Explore VΞRN**.

### Project record

Required: `id`, `repository`, `tier`, `order`, `developers`, `attribution`, `editorial`, `links`, `publication`.
Optional: `displayName`, `category`.

| Field | Rules |
| --- | --- |
| `id` | Lowercase slug; unique; used for card asset names |
| `repository` | `owner`, `name`, `url`, `ownership`, `upstream` (nullable). `url` must equal `https://github.com/<owner>/<name>`; unique `owner/name`; ownership/owner consistency enforced |
| `tier` | `featured`, `community-highlight`, `community`, or `null` only for held/excluded records. **Independent of ownership** |
| `order` | Integer 0–9999, unique per tier; `null` only when `tier` is `null` |
| `developers[]` | Ordered list of `{login, role: owner\|maintainer\|contributor, representative?}`. `owner` must match repository owner; unique logins; at most one representative |
| `attribution` | `status`: `verified`/`pending`/`unresolved`; `consent`: `not-required`/`confirmed`/`pending`/`not-recorded`; `evidence[]` (1–12 concrete facts); optional `notes[]` |
| `editorial` | `description` (20–900 chars, one line) + `technicalContext` (nullable, up to 900 chars) |
| `links` | `{ "docs": HTTPS or null, "projectPage": HTTPS or null }` |
| `publication` | `{ "status": "ready"\|"held"\|"excluded", "reasons": [...] }`. Ready ⇒ empty reasons; held/excluded ⇒ non-empty reasons; excluded ⇒ tier/order null |

---

## Attribution and consent rules

- **VΞRN** — credited developers in order: **NeonMC23** (`owner`, `representative: true`; founder, repository
  owner, principal representative) and **OxaC2000** (`maintainer`, `representative: false`; co-maintainer, consent
  confirmed 2026-12-24). Attribution `verified/confirmed`. Evidence records contributors API counts (NeonMC23 283,
  OxaC2000 72), local Git history, the canonical-repository replacement approval and consent.
- **RAMforge / forgeCORE** — credited developer is only **NeonMC23** (`owner`, representative). Audit of GitHub
  contributors and commit history found anonymous/agent signatures (`RAMforge Agent`, `Forge Engineering`,
  `ForgeCORE Agent`, `forgecore-agent`) with local automation emails and unconfirmed GitHub user signatures
  (`ramforge`, `P-SOUCHON`). None are credited as human developers; the findings remain documented in the
  attribution evidence/notes.
- **Fluent, 0rbis-7B, NeoSense, Flux, LiDAR-HD-Viewer** — owner-only attribution (`NeonMC23`, `verified`,
  `not-required`); contributors API evidence lists only NeonMC23 (Flux's two API entries both resolve to
  NeonMC23).
- All 14 catalogued repositories remain `personal` repositories of `NeonMC23`. The former `DEV-VERN` forks of
  VERN/NeoSense/Fluent no longer exist; canonical personal repositories are used with the replacement approvals
  and no-transfer/no-modification notes preserved in evidence. No repository was transferred or modified.
- Excluded records (Flow, NeoDesk, Serpantinum-Studio, NeoFetch-Loader, GitMesh, WeBuilder) retain owner-only
  attribution and explicit exclusion reasons for internal integrity only.

---

## Presentation system and assets

Approved design implemented by `scripts/showcase_render.py` and generated by `scripts/generate_showcase.py`:

| Asset | Path pattern | Variants | Dimensions |
| --- | --- | --- | --- |
| Hero A Quiet Wordmark | `profile/assets/branding/hero-<theme>{,-narrow}.svg` | light/dark × desktop/narrow | 1200×280 / 360×184 |
| Section banner Style B | `profile/assets/generated/sections/<section>-<theme>{,-narrow}.svg` | 5 sections × 4 | 1000×80 / 360×60 |
| Featured card (Family B, Masthead) | `profile/assets/cards/<id>-<theme>{,-narrow}.svg` | 4 cards × 4 | 1000×252 / 360×212 |
| Community Highlight card (Index Feature) | same | 4 cards × 4 | 1000×196 / 360×200 |
| Community Project card (Index Row) | same | if present | 1000×150 / 360×190 |
| Discord widget | `profile/assets/generated/discord-widget-<theme>.svg` | light/dark | 1000×112 |
| Metadata snapshot | `profile/assets/generated/metadata.json` | one | version 2, ready repos only |

Sections with banners: `featured-projects`, `community-highlights`, `community-projects`, `build-with-vern`,
`explore-vern`.

**Colour system.** Light panel `#F7F6F3`, ink `#1B1B1A`, muted `#55554F`, faint `#6B6B66`, rule `#D8D7D0`,
accent `#B80072`; dark panel `#141414`, ink `#F4F4F2`, muted `#ADADA8`, faint `#85857F`, rule `#2D2D2D`, accent
`#FF66C4`. Wordmark `Ξ` uses the accent; Hero A includes the discreet `ø FORMERLY NULLSEC COMMUNITY` reference and
`OPEN SOURCE · DIGITAL SOVEREIGNTY · PRIVACY · COMMUNITY`.

**Languages.** Family B cards show primary language with a GitHub Linguist colour dot and the language name,
alongside muted `STARS` / `FORKS` labels and compact counts (`1.2K`, `1.4M`). Unknown languages, Linguist
languages without a colour and missing languages use a hollow neutral indicator and explicit alt/desc text.

**README.** Native Markdown `##` headings; no tables/dashboard/two-column cards; responsive `<picture>` blocks
provide dark/light and `max-width: 640px` narrow sources (narrow variants for hero, banners and cards; light/dark
for the Discord widget). Card entries are full-width stacked images followed by grounded description, technical
context and declared links.

---

## Discord community widget

Configuration is frozen in `catalog/projects.json` → `presentation.discord`:

- `inviteUrl`: `https://discord.gg/VAK8RP43a9`
- `serverName`: `VΞRN - NullSec Community`
- `message`: `Discover, share, learn and build.`
- `callToAction`: `Join Server`

Renderer: `render_discord_widget` in `scripts/generate_showcase.py` (preserved byte-for-byte from the published
v1 component). Assets are frozen:

- light: `ceb1a764bcf1538f2b4bbf3aa191260e27da489ab0b8badaa862d368bed4aff1`
- dark: `aa9f3a9e0e02029ec9c165bf21b01391b2f98dfbbb9c497f1de6594a7cc48167`

Data rules: only public aggregate `approximate_member_count` and `approximate_presence_count`; no Authorization
header, no bot/token, no widget.json, no member-level data. Failures render a neutral hollow indicator and
`Community counts temporarily unavailable`; `--strict` applies to GitHub repositories only. The verifier checks
the two hashes. Snapshot values are 118 members / 26 online. Online generation preserves those snapshot counts by
default, so the published widget assets and hashes remain byte-identical across routine metadata refreshes.
`--refresh-discord` is an explicit opt-in for future intentional count updates (and would require updating the
verifier hashes); routine workflows never use it. The current published assets match the frozen hashes exactly.

---

## Recipes

All edits happen in `catalog/projects.json`, then validate and regenerate. For local changes without network use
`--offline`; online refreshes require `GH_TOKEN="$(gh auth token)"` or `GITHUB_TOKEN`. Ready repository fetches
fit within the unauthenticated 60/hour limit.

### Add a repository

1. Confirm canonical repository identity and ownership class:
   ```bash
   gh api repos/<owner>/<name> --jq '{full_name, owner: .owner.login, owner_type: .owner.type, fork, parent: .parent.full_name, html_url}'
   ```
2. Append a Catalog v2 record with unique `id`, per-tier `order`, grounded `editorial` copy, `attribution` evidence
   and `publication: {"status": "held", "reasons": ["..."]}` until review is complete.
3. For external or multi-developer credit, record explicit consent evidence; set `attribution.consent` to
   `confirmed`. Automation/agent identities are never listed as human developers.
4. To publish, change `publication` to `{"status": "ready", "reasons": []}` only after all ready-gate conditions
   are met.
5. Regenerate and verify.

### Change editorial tier or order

Set `tier` (`featured` / `community-highlight` / `community`) and a unique `order` within that tier. Ownership is
not changed. Community Projects currently has no ready records; the section remains present with
`No community projects are currently selected.`

### Exclude or hold a record

- `excluded`: set `tier: null`, `order: null`, `publication: {"status": "excluded", "reasons": ["..."]}`. The
  record remains in the catalog but is never generated/published.
- `held`: set `publication: {"status": "held", "reasons": ["..."]}`; tier may be null or provisional.

### Remove a repository

Remove the record from `projects`, regenerate, and commit the removed card/section assets. `apply_outputs` removes
stale generated SVGs from `cards/`, `generated/sections/`, old `banner-*`/`hero-*` and old
`overview-*`/`discord-widget-*` names. Never delete the frozen Discord widget unless intentionally replacing the
approved component.

### Update presentation copy

Edit `presentation` fields (`positioning`, `about`, `tiers.*`, `build`, `explore`, `footer`) and regenerate. Hero
copy is embedded in `render_hero`; banner notes in `BANNER_NOTES`; colours/tokens in `showcase_render.py`.
`sectionBannerStyle` must remain `banner-b` for the selected Style B; `banner-c` is rejected.

### Update Linguist colours

Replace `scripts/linguist-colors.json` only from a reviewed GitHub Linguist commit, update `source_commit` in that
file and the documented commit in README/docs, then run tests. Colours are used exactly as stored; never
approximate a missing colour.

---

## Regenerating and verifying locally

```bash
# Contract validation
python3 -B scripts/catalog_v2.py catalog/projects.json

# Full tests (49)
python3 -B -m unittest discover -s tests -v

# Deterministic offline check (writes nothing)
python3 -B scripts/generate_showcase.py --offline --check

# Online refresh (ready repos; frozen Discord counts preserved) and regeneration
GH_TOKEN="$(gh auth token)" python3 -B scripts/generate_showcase.py

# Full verifier including GitHub GFM rendering
GH_TOKEN="$(gh auth token)" python3 -B scripts/verify_showcase.py --github
```

`verify_showcase.py` checks: offline reproducibility; Catalog v2 validity, exact tiers/exclusions, ownership;
SVG XML/safety/self-containment/accessibility; responsive asset inventory and dimensions; README heading
order/tag allowlist/responsive sources/assets/links; excluded-name leakage across `profile/README.md`,
`profile/assets/**` and metadata; metadata snapshot v2 ready-only keys; frozen Discord hashes; optional GitHub
Markdown API render parity (pictures/sources/images/links/themed-picture/relative paths/media queries); and no
committed GitHub tokens.

In CI before online regeneration, committed-artifact freshness checks are deferred with
`SHOWCASE_DEFER_COMMITTED_CHECKS=1` (they run again after regeneration).

---

## Automated updates (GitHub Actions)

Workflow: [`.github/workflows/update-showcase.yml`](../.github/workflows/update-showcase.yml).

- Triggers: daily schedule `23 4 * * *`, `workflow_dispatch`, and pushes to `main` touching `catalog/**`,
  `scripts/**`, `tests/**` or the workflow.
- Permissions: least privilege `contents: write`; concurrency group per ref, no cancellation.
- Steps: checkout + Python 3.12 (pinned action commits) → pre-regeneration tests with deferred committed checks →
  online generator using `secrets.GITHUB_TOKEN` (GitHub metadata only; frozen Discord counts preserved; token also
  passed as `GH_TOKEN` for `gh api markdown`) → full tests →
  `--offline --check` + `verify_showcase.py --github` → commit `profile/README.md`, `profile/assets/cards`,
  `profile/assets/generated`, `profile/assets/branding` only when staged diff differs, as `github-actions[bot]`,
  and push `main`.
- Loop protection: pushes made with `GITHUB_TOKEN` do not trigger new workflow runs; the staged-diff check makes
  up-to-date runs no-ops.

---

## Current selection and exclusions

Final founder editorial decisions (2026-12-25):

- **Featured (4, ready):** VΞRN, forgeCORE, RAMforge, Fluent.
- **Community Highlights (4, ready):** 0rbis-7B, NeoSense, Flux, LiDAR-HD-Viewer.
- **Community Projects (0):** none currently selected; section present with empty-state text.
- **Excluded (6, internal catalog records only, never generated/published):** Flow, NeoDesk, Serpantinum-Studio,
  NeoFetch-Loader, GitMesh, WeBuilder.

All 14 are `personal` repositories owned by `NeonMC23`. No repository transfer, rename or modification was made.
Grounded copy and technical context for each ready project were written from audited repository evidence
(README, source tree, manifests, releases and activity).

---

## Validation status

| Area | Status | Evidence |
| --- | --- | --- |
| Catalog v2 schema + validator | Implemented | 23 contract tests in `tests/test_catalog_v2.py`; JSON Schema Draft 2020-12 validation 0 errors |
| Attribution/consent + ready/excluded gates | Implemented/tested | Ready gate, non-owner consent, excluded tier/order null, owner-only/agent exclusions and VERN order tested |
| Renderer Family B/Hero A/Style B | Implemented/tested | Renderer tests cover all ready projects × themes × layouts, dimensions, indices, colours, fallbacks and README structure |
| Pipeline determinism/stale cleanup | Implemented/tested | 60 generated files; byte equality; stale card/banner/overview/section removal; `--check` no-write; invalid catalog + strict failure tests |
| Verifier | Implemented and passing | Offline + `--github` checks all pass; GitHub GFM preserves 15 pictures, 43 sources, 15 images, 18 links, 43 media queries, 15 themed-pictures |
| Exclusions | Verified | Excluded records absent from README, assets, metadata and filenames |
| Discord widget frozen | Verified | SHA-256 hashes exact for light/dark; renderer/config/counts preserved; online default keeps hashes; `--refresh-discord` opt-in only |
| Live GitHub profile/assets | Verified after publishing | Check public README and relative asset URLs on `https://github.com/DEV-VERN` and Actions run after push |

---

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Catalog v2 validation failed` | Missing/unknown field, wrong ownership/owner, duplicate id/order/repo, ready gate violation, excluded tier/order not null | Read field paths; compare `catalog/schema.json`; run `scripts/catalog_v2.py` |
| `catalog/metadata validation failed` | GitHub canonical name/URL/owner type differs from catalog, non-ready repo in snapshot | Update catalog/repository reality; never hand-edit metadata; regenerate |
| Exit `2`, rate limit/network | Unauthenticated limit or outage | Wait or set `GH_TOKEN`; outputs untouched |
| `--strict` failure | Ready repository unavailable (404/410/451) | Verify repository visibility/name; update catalog or remove from ready |
| `--check` drift | Catalog/scripts/snapshot changed without regeneration, or generated files edited | Regenerate and commit outputs; never hand-edit generated files |
| Offline snapshot unsupported | Old v1 snapshot or missing metadata.json | Run online once to regenerate snapshot v2 |
| Verification reports excluded leak | Excluded name/URL/id in public file | Remove any manual reference; regenerate; only `ready` may publish |
| Verification reports frozen Discord hash mismatch | Widget renderer or config changed | Restore frozen config/renderer; hashes must be exactly `ceb1a764…ff1` and `aa9f3a9e…167` |
| Workflow `git push` 403 | Workflow permissions/branch protection/org policy | Enable Actions read+write or adjust policy |
| Scheduled workflow paused | 60 days repository inactivity | Re-enable from Actions tab |
