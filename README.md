# DEV-VERN Showcase

Source project for the **DEV-VERN** organization profile ([github.com/DEV-VERN](https://github.com/DEV-VERN)).
One declarative Catalog v2 source plus public GitHub metadata generates a native GitHub profile README and an
approved, self-contained SVG visual system.

> **Two READMEs, two jobs.** This file documents the showcase project itself. The generated organization profile
> is [`profile/README.md`](profile/README.md) (published as `DEV-VERN/.github/profile/README.md`). Never edit that
> file or the generated assets by hand — edit `catalog/projects.json` and regenerate.

## At a glance

| | |
| --- | --- |
| Catalog format | **Catalog v2** (`version: 2`) with ownership decoupled from editorial tier |
| Catalogued records | 14 — all factual `personal` repositories owned by `NeonMC23` |
| Published projects | **8 ready** — 4 Featured + 4 Community Highlights; **0 Community Projects** |
| Excluded internal records | 6 — retained in the catalog only, never fetched, rendered or published |
| Featured | VΞRN, forgeCORE, RAMforge, Fluent |
| Community Highlights | 0rbis-7B, NeoSense, Flux, LiDAR-HD-Viewer |
| Excluded from showcase | Flow, NeoDesk, Serpantinum-Studio, NeoFetch-Loader, GitMesh, WeBuilder |
| Visual system | **Hero A — Quiet Wordmark** · **Family B** cards (desktop + narrow, light + dark) · **Banner Style B — Typographic Rule** · GitHub Linguist colour dots |
| Runtime dependencies | None — Python 3.10+ standard library only |
| Generated outputs | 60 files: 58 SVGs, `profile/README.md`, deterministic `metadata.json` |
| Publication target | `DEV-VERN/.github` → `profile/README.md`, `profile/assets/**`, maintenance tooling |
| Discord community widget | Frozen, byte-identical component in **Build with VΞRN**: light SHA-256 `ceb1a764…ff1`, dark SHA-256 `aa9f3a9e…167` |
| Publication state | **Published** to `DEV-VERN/.github` on `main`; the scheduled or manual workflow refreshes generated outputs |

## How it works

```
catalog/projects.json ──► scripts/catalog_v2.py (validate)
          │                      │
          │                      ▼
          └─────────► scripts/generate_showcase.py ──► profile/README.md
                         │  ready projects only             profile/assets/branding/hero-*.svg
                         │  GET /repos/{owner}/{repo}       profile/assets/cards/*.svg
                         ▼  (public metadata only)         profile/assets/generated/sections/*.svg
            profile/assets/generated/metadata.json         profile/assets/generated/discord-widget-*.svg
```

- **Editorial data** lives only in the catalog: repository identity and ownership, editorial tier/order,
  credited developers, attribution evidence/consent, descriptions/technical context, optional documentation links
  and publication status (`ready` / `held` / `excluded`). The approved presentation copy, banner choice and frozen
  Discord configuration also live there.
- **Automatic data** comes from the public GitHub API at generation time: primary language, stars, forks, license,
  archive/fork state, parent repository and last push date. It is never stored in the catalog.
- **Linguist colours** come from pinned `scripts/linguist-colors.json` (869 language names, 726 exact colours,
  GitHub Linguist source commit `ebda35ed17a8c60935e25f0a9845507b1417e479`). Unknown languages, languages without a
  colour and missing primary languages render a neutral hollow indicator; the language name is always shown.
- **Ownership is never changed.** All 14 catalogued repositories remain `personal` under `NeonMC23`. Editorial
  tier is independent of repository custody. The generator never transfers, forks, renames, edits or duplicates a
  repository.
- **Excluded records stay internal.** Only `publication.status = ready` projects are fetched, rendered into the
  README/cards/metadata or allowed into `profile/`. Excluded records remain in `catalog/projects.json` for
  catalog integrity but never appear in any generated output.
- **Discord widget is frozen byte-identical.** Online generation preserves the published snapshot counts by
  default, so the widget assets and hashes never change during routine metadata refreshes. The aggregate-only
  invite fetch remains available behind an explicit `--refresh-discord` opt-in; failures fall back to a neutral
  widget without aborting generation.
- **Output is deterministic.** Same catalog + same metadata snapshot ⇒ byte-identical files. Unchanged files are
  not rewritten and stale generated assets are removed.

## Repository layout

```
.
├── README.md                              # this project guide
├── catalog/
│   ├── projects.json                      # Catalog v2 single source of truth (14 records)
│   └── schema.json                        # JSON Schema Draft 2020-12 contract
├── profile/                               # exact publication bundle for DEV-VERN/.github
│   ├── README.md                          # GENERATED organization profile
│   └── assets/
│       ├── branding/                      # GENERATED Hero A: hero-{light,dark}{,-narrow}.svg
│       ├── cards/                         # GENERATED Family B cards: <id>-{light,dark}{,-narrow}.svg
│       └── generated/
│           ├── sections/                  # GENERATED Style B banners (5 sections × 4 variants)
│           ├── discord-widget-{light,dark}.svg   # FROZEN community widget
│           └── metadata.json              # deterministic snapshot v2 (ready repos + Discord)
├── scripts/
│   ├── catalog_v2.py                      # dependency-free Catalog v2 validator + CLI
│   ├── showcase_render.py                 # Hero A, Family B, Style B and README renderers
│   ├── linguist-colors.json               # pinned GitHub Linguist colour table
│   ├── generate_showcase.py               # metadata snapshot, Discord widget, build/apply pipeline
│   └── verify_showcase.py                 # reproducibility, catalog, SVG, responsive, link, exclusion checks
├── tests/
│   ├── test_catalog_v2.py                 # Catalog v2 contract/gate tests (23)
│   └── test_generate_showcase.py          # renderer, pipeline, metadata and verifier tests (26)
├── .github/workflows/update-showcase.yml  # scheduled/manual refresh, tests, verification, bot commit
└── docs/
    ├── maintenance.md                     # operations guide: contract, recipes, automation, validation
    └── catalog-v2-migration-plan.md       # final Catalog v2 migration record
```

## Quick start

Requirements: Python 3.10+ (CI uses 3.12). Optional: GitHub CLI (`gh`) for an authenticated API token, live
`--github` rendering verification and publishing. No packages to install.

```bash
# 1. Validate the catalog contract
python3 -B scripts/catalog_v2.py catalog/projects.json

# 2. Run the complete offline test suite
python3 -B -m unittest discover -s tests -v

# 3. Confirm committed outputs match catalog + snapshot
python3 -B scripts/generate_showcase.py --offline --check

# 4. Refresh public GitHub metadata (frozen Discord counts preserved) and regenerate
GH_TOKEN="$(gh auth token)" python3 -B scripts/generate_showcase.py

# 5. Verify SVG safety, responsive assets, links, exclusions and GitHub GFM rendering
GH_TOKEN="$(gh auth token)" python3 -B scripts/verify_showcase.py --github
```

### Generator modes

| Command | Behaviour |
| --- | --- |
| `python3 scripts/generate_showcase.py` | Fetch metadata for **ready** repositories (preserving frozen Discord counts), validate, render, write changed files, remove stale assets |
| `… --offline` | Reuse `profile/assets/generated/metadata.json`; no network |
| `… --check` | Write nothing; exit 1 if any generated file differs, is missing or stale |
| `… --strict` | Exit 1 without writing if any ready repository is unavailable on GitHub |
| `… --refresh-discord` | Explicit opt-in to refresh aggregate Discord counts (intentionally changes frozen widget bytes/hashes) |
| `… --root PATH` | Operate on another checkout (tests) |

Exit codes: `0` success · `1` invalid catalog, metadata conflict, `--strict` failure or `--check` drift ·
`2` metadata/network failure (nothing written).

## Catalog summary

| Project | Repository (all personal) | Tier | Status |
| --- | --- | --- | --- |
| VΞRN | [NeonMC23/VERN](https://github.com/NeonMC23/VERN) | Featured | Ready |
| forgeCORE | [NeonMC23/forgeCORE](https://github.com/NeonMC23/forgeCORE) | Featured | Ready |
| RAMforge | [NeonMC23/RAMforge](https://github.com/NeonMC23/RAMforge) | Featured | Ready |
| Fluent | [NeonMC23/Fluent](https://github.com/NeonMC23/Fluent) | Featured | Ready |
| 0rbis-7B | [NeonMC23/0rbis-7B](https://github.com/NeonMC23/0rbis-7B) | Community Highlight | Ready |
| NeoSense | [NeonMC23/NeoSense](https://github.com/NeonMC23/NeoSense) | Community Highlight | Ready |
| Flux | [NeonMC23/Flux](https://github.com/NeonMC23/Flux) | Community Highlight | Ready |
| LiDAR-HD-Viewer | [NeonMC23/LiDAR-HD-Viewer](https://github.com/NeonMC23/LiDAR-HD-Viewer) | Community Highlight | Ready |
| Flow, NeoDesk, Serpantinum-Studio, NeoFetch-Loader, GitMesh, WeBuilder | internal catalog records | none | Excluded (never published) |

Attribution: VΞRN credits **NeonMC23** (owner, founder, principal representative) then **OxaC2000**
(co-maintainer, consent confirmed). All other ready projects credit only owner **NeonMC23**; automated/agent and
unconfirmed external commit identities for RAMforge/forgeCORE are documented but not credited. Full evidence is
in each catalog record and [`docs/maintenance.md`](docs/maintenance.md).

## Documentation

- [`docs/maintenance.md`](docs/maintenance.md) — Catalog v2 reference, editorial/attribution rules, recipes,
  automation, validation evidence and troubleshooting.
- [`docs/catalog-v2-migration-plan.md`](docs/catalog-v2-migration-plan.md) — final migration decision and
  verification record.
- [`catalog/schema.json`](catalog/schema.json) — complete catalog field contract.
- [`profile/README.md`](profile/README.md) — generated organization profile.
