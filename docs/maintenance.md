# DEV-VERN Showcase — Maintenance Guide

Operations guide for the production **Catalog v2** showcase. For the project overview see the repository
[`README.md`](../README.md); for migration and change records see
[`docs/catalog-v2-migration-plan.md`](catalog-v2-migration-plan.md).

**Contents**

1. [Mental model](#mental-model)
2. [Catalog v2 reference](#catalog-v2-reference)
3. [Attribution and consent rules](#attribution-and-consent-rules)
4. [Visual system and asset inventory](#visual-system-and-asset-inventory)
5. [Navigation components and community identity](#navigation-components-and-community-identity)
6. [Frozen Discord community widget](#frozen-discord-community-widget)
7. [Recipes](#recipes)
8. [Regenerating and verifying locally](#regenerating-and-verifying-locally)
9. [Automated updates (GitHub Actions)](#automated-updates-github-actions)
10. [Current selection and exclusions](#current-selection-and-exclusions)
11. [Validation status](#validation-status)
12. [Troubleshooting](#troubleshooting)

---

## Mental model

| Kind | Source | Used for |
| --- | --- | --- |
| **Editorial / custody** | `catalog/projects.json` | Repository identity and factual ownership, editorial tier/order, developers, attribution evidence/consent, copy, optional verified links, publication status, approved presentation copy, Discord widget config and official server-icon record |
| **Automatic GitHub metadata** | `GET /repos/{owner}/{repo}` (and `/languages` fallback when `language` is null) | Primary language, stars, forks, license, fork/parent state, last push date, default branch |
| **Pinned Linguist colours** | `scripts/linguist-colors.json` | Language dot colour by exact GitHub Linguist name (869 names, 726 exact colours), source commit `ebda35ed17a8c60935e25f0a9845507b1417e479` |
| **Committed server icon** | `assets/discord-server-icon.png` (official Discord CDN icon, SHA-256 recorded in catalog) | Embedded as data URI in the independent top identity strip and Explore Discord card |
| **Discord counts (frozen snapshot)** | Existing metadata snapshot `discord` state; optional explicit refresh via public invite endpoint `GET https://discord.com/api/v10/invites/<code>?with_counts=true` | Approximate `members` and `online` only, stored in snapshot `discord` |

Core rules enforced on every run:

- **Ownership is factual and independent of editorial tier.** Current records: 14 `personal` repositories owned
  by `NeonMC23`, plus `W1CHMANOW/NullSec-Phone` as `external-user` owned by `W1CHMANOW`. `organization` ↔
  `DEV-VERN`, other external accounts ↔ `external-user`/`external-org`. The generator checks the GitHub owner
  type. Editorial placement never transfers, renames, forks or edits a repository.
- **Only `ready` records are public.** `held` records have explicit blockers; `excluded` records are retained for
  internal catalog integrity only. The generator fetches, renders and writes assets/metadata only for `ready`
  projects. Excluded records never appear in the README, card assets, navigation, metadata snapshot or asset
  filenames.
- **Ready gate.** Non-null tier, unique per-tier `order`, at least one credited developer,
  `attribution.status = verified`, and `attribution.consent` equal to `not-required` (credit limited to public
  repository-owner metadata) or `confirmed` (non-owner contributor/representative credit). Ready records must
  have no hold reasons.
- **Grounded editorial content.** Descriptions and technical context come from audited repository evidence. Only
  verified documentation/website links are rendered; there are no empty placeholders.
- **Automatic data is never typed into the catalog.** Stars, forks, primary language and colours are not catalog
  fields.
- **Unavailable ready repositories do not crash generation.** 404/410/451 is recorded as `unavailable` and
  card/alt text shows neutral placeholders; `--strict` makes unavailability fatal without writing. Transient
  failures exit `2` before writing.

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
| `editorialNotes` | Reviewer/change notes |
| `organization` | `DEV-VERN`, `VΞRN`, `DEV-VERN/.github`, `profile/README.md`, maintainer `NeonMC23` |
| `presentation` | Approved visual/README configuration |
| `categories` | Internal taxonomy: `knowledge`, `local-ai`, `desktop`, `developer-tools`, `web-apps`, `mobile` |
| `projects` | 15 project records |

### `presentation`

- `hero`: `{ "variant": "hero-a", "alt": "..." }` — only Hero A is valid.
- `positioning`: `"An independent, open and community-driven technology ecosystem."`
- `about`: paragraphs under `## About VΞRN`.
- `sectionBannerStyle`: `"banner-b"` selected (**Typographic Rule**); `banner-a` remains valid; `banner-c`,
  `null` and unknown values are rejected.
- `serverIdentity` (required): `{ source, asset, sha256, alt }` for the official Discord server icon. `source`
  must be the official Discord CDN icon URL from the invite endpoint; `asset` is a safe relative path under
  `assets/`; `sha256` is verified during generation; `alt` supplies accessible text. This is independent of the
  frozen `discord` widget configuration.
- `tiers`: `featured`, `communityHighlights`, `communityProjects` titles/descriptions. README headings are exactly
  **Featured Projects**, **Community Highlights**, **Community Projects**.
- `build`: `{ "title": "Build with VΞRN", "body": [...] }`.
- `explore`: `{ "title": "Explore VΞRN", "links": [{label, url, description}] }`. Destinations render as resource
  cards; kind is derived from URL (`website`, `discord`, `github`, `maintainer`).
- `discord`: frozen widget configuration (`inviteUrl`, `serverName`, `message`, `callToAction`).
- `footer`: generated README footer sentence.

README section order is fixed: Hero → positioning → community identity strip → **About VΞRN** → **Featured
Projects** → **Community Highlights** → **Community Projects** → **Build with VΞRN** (incl. frozen Discord
widget) → **Explore VΞRN** (resource cards incl. official server icon) → footer.

### Project record

Required: `id`, `repository`, `tier`, `order`, `developers`, `attribution`, `editorial`, `links`, `publication`.
Optional: `displayName`, `category`.

| Field | Rules |
| --- | --- |
| `id` | Lowercase slug; unique; used for card/navigation filenames |
| `repository` | `owner`, `name`, `url`, `ownership`, `upstream` (nullable). `url` must equal `https://github.com/<owner>/<name>`; unique `owner/name`; ownership/owner consistency enforced |
| `tier` | `featured`, `community-highlight`, `community`, or `null` only for held/excluded records. Independent of ownership |
| `order` | Integer 0–9999, unique per tier; `null` only when `tier` is `null` |
| `developers[]` | Ordered `{login, role: owner\|maintainer\|contributor, representative?}`. `owner` matches repository owner; unique logins; at most one representative |
| `attribution` | `status`: `verified`/`pending`/`unresolved`; `consent`: `not-required`/`confirmed`/`pending`/`not-recorded`; `evidence[]` (1–12 concrete facts); optional `notes[]` |
| `editorial` | `description` (20–900 chars, one line) + `technicalContext` (nullable, up to 900 chars) |
| `links` | `{ "docs": HTTPS or null, "projectPage": HTTPS or null }` |
| `publication` | `{ "status": "ready"\|"held"\|"excluded", "reasons": [...] }`. Ready ⇒ empty reasons; held/excluded ⇒ non-empty; excluded ⇒ tier/order null |

---

## Attribution and consent rules

- **VΞRN** — **NeonMC23** (`owner`, representative; founder, repository owner, principal representative) then
  **OxaC2000** (`maintainer`; co-maintainer, consent confirmed 2026-12-24). Attribution `verified/confirmed`.
- **NullSec Phone** — **W1CHMANOW** (`owner`, representative; GitHub profile name W1DEV, 5 contributions) then
  **NeonMC23** (`contributor`, 3 contributions: pushed `OrangeFox-ugglite.zip` and updated README). Attribution
  `verified/confirmed`. Evidence notes explicitly distinguish public repository-owner metadata (no separate
  external consent statement recorded or claimed) from NeonMC23's own contributor credit, which the operator
  confirmed on 2026-12-25.
- **NeoDesk** — owner-only **NeonMC23** (`verified/not-required`). Founder confirmed Community Projects editorial
  placement on 2026-12-25; placement does not change repository ownership.
- **RAMforge / forgeCORE** — owner-only **NeonMC23**. Agent/automation signatures (`RAMforge Agent`,
  `Forge Engineering`, `ForgeCORE Agent`, `forgecore-agent`) and unconfirmed signatures (`ramforge`,
  `P-SOUCHON`) are documented but not credited as human developers.
- **Fluent, 0rbis-7B, NeoSense, Flux, LiDAR-HD-Viewer** — owner-only **NeonMC23** (`verified/not-required`).
- Former `DEV-VERN` forks of VERN/NeoSense/Fluent remain absent; canonical personal repositories and replacement
  approvals/no-transfer notes are preserved in evidence.
- Excluded records (Flow, Serpantinum-Studio, NeoFetch-Loader, GitMesh, WeBuilder) retain owner-only attribution
  and explicit exclusion reasons for internal integrity only.

---

## Visual system and asset inventory

Preserved approved design: **Hero A — Quiet Wordmark**, **Family B** cards, **Banner Style B — Typographic
Rule**, GitHub Linguist colour dots, compact stats, desktop/narrow and light/dark variants, native Markdown
headings.

| Asset | Path pattern | Variants | Dimensions |
| --- | --- | --- | --- |
| Hero A | `profile/assets/branding/hero-<theme>{,-narrow}.svg` | 4 | 1200×280 / 360×184 |
| Section banner Style B | `profile/assets/generated/sections/<section>-<theme>{,-narrow}.svg` | 20 | 1000×80 / 360×60 |
| Family B cards | `profile/assets/cards/<id>-<theme>{,-narrow}.svg` | 10 projects × 4 = 40 | Featured 1000×252 / 360×212; Highlight 1000×196 / 360×200; Community 1000×150 / 360×190 |
| Community identity (top) | `profile/assets/generated/community-identity-<theme>{,-narrow}.svg` | 4 | 460×76 / 320×88 |
| Project link buttons | `profile/assets/nav/<id>-<slot>-<theme>{,-narrow}.svg` | 18 buttons × 4 = 72 | content-driven width capped 184 / 164; 36 / 32 high |
| Explore resource cards | `profile/assets/nav/explore-<key>-<theme>{,-narrow}.svg` | 4 cards × 4 = 16 | 210×80 / 300×80 |
| Frozen Discord widget | `profile/assets/generated/discord-widget-<theme>.svg` | 2 | 1000×112 |
| Metadata snapshot | `profile/assets/generated/metadata.json` | 1 | version 2, ready repos only |

Generated inventory: **160 files** — 158 SVGs, `profile/README.md`, `metadata.json`.

**Colour system.** Light panel `#F7F6F3`, ink `#1B1B1A`, muted `#55554F`, faint `#6B6B66`, rule `#D8D7D0`,
accent `#B80072`; dark panel `#141414`, ink `#F4F4F2`, muted `#ADADA8`, faint `#85857F`, rule `#2D2D2D`, accent
`#FF66C4`. `Ξ` uses the accent. Hero A includes `ø FORMERLY NULLSEC COMMUNITY` and
`OPEN SOURCE · DIGITAL SOVEREIGNTY · PRIVACY · COMMUNITY`.

**Languages.** Cards show primary language with a GitHub Linguist colour dot and language name, muted
`STARS`/`FORKS` labels and compact counts. Unknown/no-colour/missing languages use a hollow neutral indicator
and explicit alt/desc text.

**README.** Native Markdown `##` headings; no tables/dashboard/two-column cards; responsive `<picture>` blocks
provide dark/light and `max-width: 640px` narrow sources for hero, identity, banners, cards, buttons and Explore
cards; light/dark for the frozen widget. All SVG paths are self-contained, attribute-styled and include
`<title>`/`<desc>`.

---

## Navigation components and community identity

**Project navigation.** `project_link_specs()` in `scripts/showcase_render.py` produces an ordered list:
1. **Repository** — always present, primary style (filled accent pill, git-branch glyph).
2. **Documentation** — secondary outlined pill, only when `links.docs` is a verified HTTPS URL.
3. **Website** — secondary outlined pill with globe glyph, only when `links.projectPage` is verified.

`render_link_button()` generates desktop and narrow, light and dark SVGs with intrinsic content-driven widths
(icon + label + intentional padding), consistent compact heights (**36 desktop / 32 narrow**), and sensible
caps (**184 desktop / 164 narrow**) with readable font fit/ellipsis for very long labels. README places them in
centered inline `<p align="center">` rows of linked `<picture>` elements separated by `&nbsp;&nbsp;`; nav `<img>`
tags deliberately omit `width="100%"` so they never expand to the README container width, wrap naturally on
narrow layouts, and stay on one line when space allows. No unavailable resource gets a placeholder.

**Explore VΞRN.** `explore_link_specs()` derives the four resource cards: Website (primary accent border),
Discord, GitHub and Maintainer. Each uses `render_resource_card()` with a restrained eyebrow/title, icon tile,
arrow and accessible description in alt text. The Discord card embeds the official server icon; other cards use
vector glyphs. Cards wrap naturally on narrow screens via the `max-width: 640px` sources.

**Official Discord server icon.** Source: public invite endpoint for `VAK8RP43a9` returned guild
`1530884809336033290` with icon hash `673e3a96a3305cfe7ffa4f588cb6e90e`; downloaded from
`https://cdn.discordapp.com/icons/1530884809336033290/673e3a96a3305cfe7ffa4f588cb6e90e.png?size=256`
(256×256 PNG, SHA-256 `f20eefd14a7a1a15a8efe05021e4825eaafa74a8b5b7936bcf0693573199431a`) and committed at
`assets/discord-server-icon.png`. It is embedded via data URI in:
1. **Top community identity strip** — compact official-icon lockup with server name, community message and
   `Join →`, placed after positioning and before **About VΞRN**, linked to the invite.
2. **Explore VΞRN Discord card** — independent resource card using the same official icon at 36 px.

The frozen Discord widget assets/renderer/counts are untouched by these placements (verifier checks their
hashes and that the icon is embedded in all 8 identity/Discord-Explore SVGs).

---

## Frozen Discord community widget

Configuration in `catalog/projects.json` → `presentation.discord` remains unchanged:

- `inviteUrl`: `https://discord.gg/VAK8RP43a9`
- `serverName`: `VΞRN - NullSec Community`
- `message`: `Discover, share, learn and build.`
- `callToAction`: `Join Server`

Renderer `render_discord_widget` in `scripts/generate_showcase.py` and published assets are frozen:

- light: `ceb1a764bcf1538f2b4bbf3aa191260e27da489ab0b8badaa862d368bed4aff1`
- dark: `aa9f3a9e0e02029ec9c165bf21b01391b2f98dfbbb9c497f1de6594a7cc48167`

Snapshot counts remain 118 members / 26 online. Online generation preserves the snapshot's aggregate counts by
default so hashes stay byte-identical across routine refreshes. `--refresh-discord` is explicit opt-in only and
would intentionally change widget bytes/hashes (requiring verifier hash updates); routine workflows never use
it. Failures still render a neutral fallback; `--strict` applies to GitHub repositories only.

---

## Recipes

All edits happen in `catalog/projects.json`, then validate and regenerate. Use `--offline` for local deterministic
regeneration; online refresh needs `GH_TOKEN="$(gh auth token)"` or `GITHUB_TOKEN`.

### Add a repository

1. Confirm canonical identity and ownership:
   ```bash
   gh api repos/<owner>/<name> --jq '{full_name, owner: .owner.login, owner_type: .owner.type, fork, parent: .parent.full_name, html_url}'
   ```
2. Audit README/source/releases/activity/contributors; write grounded copy and evidence.
3. Append a Catalog v2 record with unique `id`, per-tier `order`, verified attribution/consent and
   `publication: {"status": "held", "reasons": ["..."]}` until review completes.
4. For non-owner developer credit, record explicit consent (`confirmed`); never present automation/agent
   identities as humans. External-owner credit limited to public owner metadata uses `not-required` unless a
   non-owner is also credited.
5. Change to `{"status": "ready", "reasons": []}` only when all gates pass. Regenerate and verify.
6. For a new category, add it to `categories` with a unique `order`.

### Change editorial tier or order

Set `tier` and a unique `order` within that tier. Ownership is unchanged. `community-highlight`/`community` may
contain founder-owned personal repositories by founder decision; `community` currently has NeoDesk (`10`) and
NullSec Phone (`20`).

### Exclude or hold a record

- `excluded`: `tier: null`, `order: null`, `publication: {"status": "excluded", "reasons": ["..."]}`. Record
  remains internal; no public output is generated.
- `held`: `publication: {"status": "held", "reasons": ["..."]}`; tier may be null or provisional.

### Add or update project/resource links

Edit `links.docs` / `links.projectPage` (HTTPS verified URLs or `null`) or `presentation.explore.links`. The
generator automatically adds/removes the matching nav assets and README buttons/cards; never create empty
placeholders. To add an Explore destination, keep a unique URL/kind; kind derives from URL (Discord invite,
organization URL, maintainer URL, else website).

### Update the official Discord server icon

Re-check the public invite endpoint for the guild icon hash, download the official CDN PNG to
`assets/discord-server-icon.png`, update `presentation.serverIdentity` (`source`, `asset`, `sha256`, `alt`) and
this documentation, then regenerate. Do not modify the frozen widget for icon changes; the icon placements are
independent assets.

### Update Linguist colours

Replace `scripts/linguist-colors.json` only from a reviewed GitHub Linguist commit, update `source_commit` and
documentation, then run tests.

---

## Regenerating and verifying locally

```bash
python3 -B scripts/catalog_v2.py catalog/projects.json              # contract validation
python3 -B -m unittest discover -s tests -v                         # 57 tests
python3 -B scripts/generate_showcase.py --offline --strict          # deterministic rebuild
python3 -B scripts/generate_showcase.py --offline --check           # 160 files up to date
GH_TOKEN="$(gh auth token)" python3 -B scripts/generate_showcase.py # refresh GitHub metadata, frozen Discord counts
GH_TOKEN="$(gh auth token)" python3 -B scripts/verify_showcase.py --github
```

`verify_showcase.py` checks: offline reproducibility; Catalog v2 validity, final tiers/exclusions, ownership and
attribution gates; SVG XML/safety/self-containment/accessibility; responsive geometry for cards/banners/buttons/
Explore cards/identity/widget; README heading order, allowlisted tags, responsive sources, referenced assets,
declared links only; exclusions absent from all published files; metadata ready-only; frozen Discord hashes;
official icon SHA-256/embedding; GitHub GFM render parity; and no committed tokens.

---

## Automated updates (GitHub Actions)

Workflow: [`.github/workflows/update-showcase.yml`](../.github/workflows/update-showcase.yml).

- Triggers: daily `23 4 * * *`, `workflow_dispatch`, pushes to `main` touching `catalog/**`, `assets/**`,
  `scripts/**`, `tests/**` or the workflow.
- Permissions: least privilege `contents: write`; concurrency group per ref.
- Steps: checkout + Python 3.12 (pinned actions) → pre-tests with deferred committed checks → online generator
  (ready-repository metadata; frozen Discord counts preserved; token also used for `gh api markdown`) → full
  tests → `--offline --check` + `verify_showcase.py --github` → conditional bot commit of
  `profile/README.md`, `profile/assets/cards`, `profile/assets/generated`, `profile/assets/branding` and
  `profile/assets/nav`.
- Loop protection: `GITHUB_TOKEN` pushes do not trigger new runs; staged-diff check makes no-op runs safe.

---

## Current selection and exclusions

Final state after the 2026-12-25 community expansion:

- **Featured (4, ready):** VΞRN, forgeCORE, RAMforge, Fluent.
- **Community Highlights (4, ready):** 0rbis-7B, NeoSense, Flux, LiDAR-HD-Viewer.
- **Community Projects (2, ready):** NeoDesk (order 10, personal `NeonMC23`), NullSec Phone (order 20,
  `external-user` `W1CHMANOW/NullSec-Phone`).
- **Excluded (5, internal only, never generated/published):** Flow, Serpantinum-Studio, NeoFetch-Loader, GitMesh,
  WeBuilder.

Ownership: 14 `NeonMC23` personal repositories + `W1CHMANOW/NullSec-Phone` external-user. No repository transfer,
rename or modification was made.

---

## Validation status

| Area | Status | Evidence |
| --- | --- | --- |
| Catalog v2 schema + validator | Implemented | 25 contract tests; JSON Schema Draft 2020-12 valid, catalog 0 errors |
| Attribution/consent + gates | Implemented/tested | VERN confirmed, NullSec Phone contributor confirmed with external-owner transparency notes, NeoDesk placement, excluded gates, owner-only projects |
| Navigation + identity renderers | Implemented/tested | 18 project buttons + 4 Explore cards ×4 variants, official icon embedded, no empty links, intrinsic compact sizing/no `width=100%`, long-label caps, light/dark/narrow assertions |
| Pipeline determinism/stale cleanup | Implemented/tested | 160 generated files; byte equality; stale card/nav/section/identity/overview removal; `--check` no-write; strict/unavailable tests |
| Verifier | Implemented and passing | Offline + `--github` checks pass; GFM preserves 40 pictures, 118 sources, 40 images, 24 links, 118 media queries, 40 themed-pictures; 22 nav images remain intrinsic (no width expansion) and centered |
| Exclusions | Verified | 5 excluded records absent from README, assets, metadata and filenames |
| Frozen Discord widget & identity assets | Verified | SHA-256 exact for widget light/dark, 4 top identity SVGs and 4 Explore Discord cards; renderer/config/counts preserved; online default keeps hashes |
| Official server icon | Verified | SHA-256 matches source asset; embedded in 4 top identity SVGs + 4 Explore Discord card variants |
| Live GitHub profile/assets | Verified after publishing | Check public README, nav/identity assets and Actions run after push |

---

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Catalog v2 validation failed` | Missing/unknown field, ownership/owner mismatch, duplicate id/order/repo, ready gate violation, missing/invalid serverIdentity | Read field paths; compare `catalog/schema.json`; run `scripts/catalog_v2.py` |
| `server icon SHA-256 mismatch` | Local `assets/discord-server-icon.png` differs from catalog record | Restore the official CDN PNG or update `presentation.serverIdentity` with verified new source/hash |
| `catalog/metadata validation failed` | Canonical name/URL/owner type differs or snapshot contains non-ready repo | Fix catalog or regenerate snapshot; never hand-edit metadata |
| Exit `2`, rate limit/network | Unauthenticated limit or outage | Wait or set `GH_TOKEN`; outputs untouched |
| `--strict` failure | Ready repository unavailable (404/410/451) | Verify visibility/name; update catalog |
| `--check` drift | Catalog/scripts/snapshot/icon changed without regeneration, or generated files edited | Regenerate and commit; never hand-edit generated files |
| Verification reports frozen Discord hash mismatch | Widget renderer/config/counts changed or `--refresh-discord` used | Restore frozen widget behavior; hashes must match `ceb1a764…ff1` / `aa9f3a9e…167` |
| Verification reports nav inventory mismatch | Missing/extra nav SVG or stale file | Regenerate; generator removes stale nav files |
| Workflow `git push` 403 | Workflow permissions, branch protection or org policy | Enable Actions read+write or adjust policy |
| Verification reports excluded leak | Excluded name/URL/id in public file | Remove manual reference; regenerate; only `ready` may publish |
