# Catalog v2 — Final Production Migration Record

**Completed:** 2026-12-25  
**Baseline repository HEAD:** `7210f128f18ad0b94676d4a82a807ea2396d170f` (local `main` = `origin/main`)  
**Scope:** promote Catalog v2 to the single production source of truth, implement the approved Hero A + Family B +
Linguist colour design with Banner Style B, publish the final editorial selection and exclusions, and verify the
generated public showcase.

## Final state

- `catalog/schema.json` is the production **Catalog v2** JSON Schema (Draft 2020-12). Draft files
  `catalog/schema.v2.json` and `catalog/projects.v2.draft.json` were retired and removed.
- `catalog/projects.json` is the production **Catalog v2** catalog with 14 records:
  - **Featured (ready):** VΞRN (`order 10`), forgeCORE (`20`), RAMforge (`30`), Fluent (`40`).
  - **Community Highlights (ready):** 0rbis-7B (`10`), NeoSense (`20`), Flux (`30`), LiDAR-HD-Viewer (`40`).
  - **Community Projects:** none.
  - **Excluded (internal catalog records only, never generated/published):** Flow, NeoDesk,
    Serpantinum-Studio, NeoFetch-Loader, GitMesh, WeBuilder.
- `scripts/catalog_v2.py` validates the production catalog and is imported by the generator. Publication status
  is `ready` / `held` / `excluded`; excluded records require null tier/order and explicit reasons.
- **Ownership stays factual and independent of editorial tier.** All 14 repositories remain `personal`
  repositories owned by `NeonMC23`; no repository was transferred, renamed or modified. The former DEV-VERN forks
  of VERN/NeoSense/Fluent remain absent; canonical personal repository references and replacement approvals are
  preserved in attribution evidence.
- **Attribution:**
  - VΞRN: `verified / confirmed`; NeonMC23 (owner, founder, principal representative) ordered first, OxaC2000
    (maintainer, consent confirmed) ordered second.
  - RAMforge / forgeCORE: owner-only credit to NeonMC23. Contributor audit found anonymous agent/automation
    signatures and unconfirmed external commit signatures; none are credited as human developers, and the
    evidence is recorded in each catalog record.
  - Fluent, 0rbis-7B, NeoSense, Flux, LiDAR-HD-Viewer: owner-only `verified / not-required`.
  - All ready records have grounded descriptions and technical contexts sourced from audited repository evidence;
    docs links are present only where verified.
- **Presentation:** Hero A Quiet Wordmark (light/dark, desktop/narrow), Family B cards (Masthead, Index Feature,
  Index Row; desktop/narrow, light/dark), **Banner Style B — Typographic Rule** selected and implemented for all
  five README sections, GitHub Linguist colour dots from pinned
  `scripts/linguist-colors.json` (commit `ebda35ed17a8c60935e25f0a9845507b1417e479`; 869 languages/726 colours),
  neutral hollow fallback for unknown/no-colour/missing languages, compact counts, native Markdown `##` headings,
  no HTML tables/dashboard/two-column cards.
- **README order:** Hero → positioning → About VΞRN → Featured Projects → Community Highlights → Community
  Projects → Build with VΞRN (with frozen Discord widget) → Explore VΞRN.
- **Discord widget:** configuration, renderer and published snapshot counts preserved byte-identically; online
  generation retains snapshot counts by default (`--refresh-discord` is explicit opt-in only); light SHA-256
  `ceb1a764bcf1538f2b4bbf3aa191260e27da489ab0b8badaa862d368bed4aff1`, dark SHA-256
  `aa9f3a9e0e02029ec9c165bf21b01391b2f98dfbbb9c497f1de6594a7cc48167`.
- **Generated inventory:** 60 files — 58 SVGs (4 hero, 20 section banners, 32 cards, 2 Discord widgets),
  `profile/README.md`, and snapshot v2 `profile/assets/generated/metadata.json` containing only the 8 ready
  repositories + Discord aggregate counts. Stale v1 overview/banner/excluded-card assets were removed.
- **Automation:** workflow retained with existing triggers, permissions, pinned actions, deferred pre-tests,
  online regeneration, full tests, offline check, verifier with `--github`, and conditional bot commit.

## Verification evidence

Executed offline against the final working tree before committing:

- `python3 -B scripts/catalog_v2.py catalog/projects.json` → valid, 14 records.
- JSON Schema Draft 2020-12 via ephemeral `jsonschema` → schema valid; catalog 0 errors.
- `python3 -B -m unittest discover -s tests -v` → **49 tests, OK** (23 catalog-v2 + 26 generator/renderer/
  pipeline/verifier tests).
- `python3 -B scripts/generate_showcase.py --offline --strict` → 60 files generated, widget hashes unchanged.
- `python3 -B scripts/generate_showcase.py --offline --check` → all 60 generated files up to date.
- `python3 -B scripts/verify_showcase.py --github` → all checks pass: reproducibility; Catalog v2 and final
  tiers/exclusions; all 14 personal; 58 SVGs valid/safe/accessible; responsive geometry; README native heading
  order and GitHub-safe tags; assets referenced; declared links only; exclusions absent; metadata ready-only;
  frozen Discord hashes; GitHub GFM API preserved 15 pictures, 43 sources, 15 images, 18 links, 43 media queries
  and 15 themed pictures; no committed tokens.
- Visual inspection of rendered light/dark desktop/narrow assets and public README structure.

Post-push checks are recorded in the final delivery summary (remote HEAD, Actions run, public org page and asset
rendering).

---

## Incremental update — Community Expansion & Navigation Polish (2026-12-25)

This refinement preserves the approved Hero A / Family B / Style B / Linguist design and the frozen Discord
widget while expanding Community Projects, introducing the official Discord server icon, and adding reusable
navigation components.

### Editorial and attribution changes

- **NeoDesk** moved from `excluded` to `community` (Community Projects, order 10), `ready`. Repository remains
  `NeonMC23/NeoDesk`, personal ownership, owner-only developer credit. Founder confirmed editorial placement on
  2026-12-25; no custody change. Grounded technical context and verified live project link
  `https://neonmc23.github.io/NeoDesk/` added; docs remain `null` (no docs directory).
- **NullSec Phone** added as a new ready Community Project (order 20, category `mobile`):
  - Repository audit: `W1CHMANOW/NullSec-Phone`, public, non-fork, canonical URL
    `https://github.com/W1CHMANOW/NullSec-Phone`, owner GitHub user `W1CHMANOW` (profile name W1DEV, type User).
  - Contents: `README.md`, `xiaomi 5a ugg.txt` and `OrangeFox-ugglite.zip`; no application source code, no
    detected programming language, no releases, homepage null, wiki enabled but no verified documentation link.
    README is a step-by-step Xiaomi Redmi Note 5A (ugglite) bootloader-unlock/OrangeFox/custom-ROM/privacy setup
    guide; it shows an MIT badge but no LICENSE file was present at audit.
  - Contributors: GitHub API reports W1CHMANOW (5) and NeonMC23 (3). Commit history shows W1CHMANOW authored
    README/initial files as W1DEV; NeonMC23 pushed `OrangeFox-ugglite.zip` and updated README.
  - Attribution: `W1CHMANOW` owner/principal representative, then `NeonMC23` contributor; `verified/confirmed`.
    Evidence/notes state external owner credit is limited to public repository-owner metadata with no separate
    external consent statement claimed; the confirmed consent covers NeonMC23's own contributor credit as
    authorized by the operator on 2026-12-25. `links.docs`/`projectPage` remain `null` (no invented links).
- Existing Featured/Community Highlights/remaining exclusions unchanged. Existing verified project pages added
  for VERN (`https://neonmc23.github.io/VERN/`) and 0rbis-7B (`https://neonmc23.github.io/0rbis-7B/`); no links
  invented.

### Discord server identity

- Official guild icon obtained from public invite endpoint for `VAK8RP43a9`: guild id
  `1530884809336033290`, icon hash `673e3a96a3305cfe7ffa4f588cb6e90e`, source
  `https://cdn.discordapp.com/icons/1530884809336033290/673e3a96a3305cfe7ffa4f588cb6e90e.png?size=256`.
  Committed at `assets/discord-server-icon.png` (256×256 PNG, SHA-256
  `f20eefd14a7a1a15a8efe05021e4825eaafa74a8b5b7936bcf0693573199431a`), recorded in
  `presentation.serverIdentity` and verified during generation.
- Embedded as data URI in independent generated assets: top community identity strip
  (`community-identity-{light,dark}{,-narrow}.svg`, placed after positioning before About) and Explore Discord
  resource card (`explore-discord-*`). The frozen widget configuration, renderer, counts and asset hashes remain
  unchanged (`ceb1a764…ff1`, `aa9f3a9e…167`).

### Navigation components

- Reusable renderers in `scripts/showcase_render.py`: `render_link_button` for project resource rows and
  `render_resource_card` for Explore. Project rows always show a filled primary **Repository** button plus
  secondary **Documentation** / **Website** buttons only when verified links exist. Explore shows four resource
  cards (Website primary, Discord official-icon card, GitHub, Maintainer). Each component has light/dark and
  desktop/narrow SVG variants, accessible title/desc + img alt, no external resources, no status badges and no
  empty placeholders.
- Workflow updated to trigger on `assets/**` and stage `profile/assets/nav`.
- Inventory grew from 60 to 160 generated files (40 cards, 20 banners, 4 hero, 4 identity, 88 nav, 2 widget,
  README, metadata). Verifier now checks nav/identity geometry, official icon SHA/embedding, 5 exclusions and
  frozen widget hashes.

### Verification

- `python3 -B scripts/catalog_v2.py catalog/projects.json` → valid, 15 records.
- JSON Schema Draft 2020-12 via ephemeral `jsonschema` → schema valid; catalog 0 errors.
- Full offline suite: **57 tests, OK** (25 catalog-v2 + 32 generator/renderer/pipeline/verifier tests); deferred
  pre-regeneration mode also passed (2 skipped).
- `generate_showcase.py --offline --strict` → 160 files generated, 0 written on repeat; `--offline --check` →
  all 160 files up to date.
- `verify_showcase.py --github` → all checks pass: 158 SVGs valid/safe/accessible; responsive geometry 40 cards,
  4 hero, 20 banners, 18 project buttons, 4 Explore cards, 4 identity, 2 widget; README 40 pictures/118 sources/
  40 images/118 media queries/24 links preserved by GFM (40 themed pictures); 5 exclusions absent; metadata v2
  10 ready repos; frozen Discord hashes exact; official icon SHA verified and embedded in 8/8 identity + Explore
  Discord assets.
- Visual raster review of official-icon identity strip (desktop/narrow light/dark), project link buttons,
  Explore resource cards, and NeoDesk/NullSec Phone Community cards in light/dark desktop/narrow.
- All 21 unique README URLs returned HTTP 200; `W1CHMANOW/NullSec-Phone` confirmed public non-fork owned by
  User W1CHMANOW; workflow YAML valid with `assets/**` trigger and `profile/assets/nav` staging.
- Sizing correction: project/docs/website buttons now use intrinsic content-driven widths (caps 184 desktop /
  164 narrow), heights 36 / 32, and README nav `<img>` tags omit `width="100%"`; top community identity SVGs,
  frozen widget and Explore Discord card assets remain byte-identical. Representative Repository-only,
  Repository+Website, Repository+Documentation, all-three and long-label variants were inspected in light/dark
  desktop/narrow.
- Public post-push verification recorded in the delivery summary.
