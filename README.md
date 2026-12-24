# DEV-VERN Showcase

Source project for the **DEV-VERN** organization profile ([github.com/DEV-VERN](https://github.com/DEV-VERN)).
It turns one declarative catalog and public GitHub metadata into a designed organization page:
a native GitHub README plus custom, theme-aware SVG project cards.

> **Two READMEs, two jobs.**
> This file documents the showcase project itself.
> The generated organization profile — the page shown on the DEV-VERN GitHub organization — is
> [`profile/README.md`](profile/README.md). Never edit that file by hand; edit `catalog/projects.json` and regenerate.

## At a glance

| | |
| --- | --- |
| Catalogued projects | 14 (6 featured, 8 additional) |
| Ownership | 3 organization-owned (`DEV-VERN`) · 11 personal (`NeonMC23`) · 0 external |
| Upstream ownership classes | `organization`, `personal`, `external-user`, `external-org` are all supported and validated |
| Categories | 5 |
| Runtime dependencies | None — Python 3.10+ standard library only |
| Automation | GitHub Actions: daily schedule, manual run, and runs on catalog/script changes |
| Publication target | `DEV-VERN/.github` → `profile/README.md` + `profile/assets/**` |
| Discord community widget | Compact, minimal light/dark Discord component in **Community and Links** for **VΞRN - NullSec Community**; genuine Discord icon on a Blurple tile, natural approximate member/online counts with one green online dot, the sentence “Discover, share, learn and build.”, a small Blurple Join Server action, one discreet footnote, and an explicit neutral fallback when counts cannot be retrieved |
| Publication state | **Not published.** `DEV-VERN/.github` did not exist at discovery and no remote is configured. |

## How it works

```
catalog/projects.json  ──►  scripts/generate_showcase.py  ──►  profile/README.md
  (editorial source of truth)        │                           profile/assets/branding/*.svg
                                    │  GET /repos/{owner}/{repo} profile/assets/cards/*.svg
                                    ▼  (public metadata only)     profile/assets/generated/*.svg
                          profile/assets/generated/metadata.json  (deterministic snapshot)
```

- **Editorial data** lives only in the catalog: selection, owner/repo identity, descriptions, categories,
  ownership classification, featured flag, order, labels, optional banner image, presentation settings,
  section copy and links.
- **Automatic data** is retrieved from the public GitHub API on every online run: language, stars, forks,
  license, archive/fork state, parent repository and last push date. It is never typed into the catalog.
- **Ownership is never changed.** The generator reads and verifies repositories where they live. It never
  forks, transfers, edits or copies repository contents, and every card links to the original repository URL.
- **Discord community counts are best-effort and aggregate-only.** The widget reads the public invite endpoint
  (`https://discord.com/api/v10/invites/<code>?with_counts=true`, code derived from
  `presentation.discord.inviteUrl`) and stores only approximate `members` and `online` counts in the snapshot's
  `discord` section. No bot, token, official widget, channel/member list, username or avatar data is requested.
  Any timeout, HTTP error, malformed response or missing count is recorded as `unavailable` and renders an
  explicit neutral fallback; it never aborts generation or the scheduled workflow.
- **Output is deterministic.** Same catalog + same metadata snapshot ⇒ byte-identical files. Files are
  written only when their bytes change, and stale generated cards are removed.

## Repository layout

```
.
├── README.md                          # this project guide
├── catalog/
│   ├── projects.json                  # single source of truth (organization, presentation, categories, projects)
│   └── schema.json                    # JSON Schema (draft 2020-12) documenting and validating the catalog
├── profile/                           # self-contained publication bundle → copied as-is into DEV-VERN/.github
│   ├── README.md                      # GENERATED organization profile (published at profile/README.md)
│   └── assets/
│       ├── branding/                  # GENERATED hero banners, light + dark
│       ├── cards/                     # GENERATED <project>-light.svg / <project>-dark.svg
│       └── generated/                 # GENERATED overview strips + Discord widget + metadata.json snapshot
├── scripts/
│   ├── generate_showcase.py           # validator, GitHub client, SVG renderer, README renderer, writer
│   └── verify_showcase.py             # reproducibility, SVG safety, README/GitHub compatibility checks
├── tests/
│   └── test_generate_showcase.py      # 69 offline unit/integration tests
├── .github/
│   └── workflows/
│       └── update-showcase.yml        # refresh, verify and commit only when generated output differs
└── docs/
    └── maintenance.md                 # full operations guide: catalog recipes, automation, publication, validation
```

**Local structure = publication structure.** There is no copy step or alternate layout: the project root
mirrors the `DEV-VERN/.github` repository, and `profile/` is the exact bundle GitHub serves. The catalog and
scripts ship alongside the profile so the scheduled workflow can regenerate assets inside `DEV-VERN/.github`.

## Quick start

Requirements: Python 3.10+ (CI pins 3.12). Optional: [GitHub CLI](https://cli.github.com/) (`gh`) for an
authenticated API token and for the GitHub rendering check. No packages to install.

```bash
# 1. Run the offline test suite (no network)
python3 -m unittest discover -s tests -v

# 2. Confirm committed outputs match the catalog + committed metadata snapshot
python3 scripts/generate_showcase.py --offline --check

# 3. Refresh GitHub metadata + Discord invite counts and regenerate everything
#    (public data only; a GitHub token raises the API limit from 60 to 1,000+ requests/hour)
GH_TOKEN="$(gh auth token)" python3 scripts/generate_showcase.py

# 4. Verify SVG safety, README compatibility and GitHub's own GFM rendering
GH_TOKEN="$(gh auth token)" python3 scripts/verify_showcase.py --github
```

### Generator modes

| Command | Behaviour |
| --- | --- |
| `python3 scripts/generate_showcase.py` | Fetch live public GitHub metadata and Discord invite counts, validate, render, write only changed files |
| `… --offline` | Reuse `profile/assets/generated/metadata.json`; no network |
| `… --check` | Write nothing; exit 1 if any generated file would change, is missing or is stale |
| `… --strict` | Exit 1 without writing if any catalogued repository is unavailable on GitHub |
| `… --root PATH` | Operate on another checkout (used by tests) |

Exit codes: `0` success · `1` invalid catalog, ownership/upstream mismatch, `--strict` failure or `--check`
drift · `2` metadata/network failure (nothing is written; previous outputs remain intact).

## Current catalog

| Project | Repository | Ownership | Category | Section |
| --- | --- | --- | --- | --- |
| VΞRN | [DEV-VERN/VERN](https://github.com/DEV-VERN/VERN) | Organization (fork of `NeonMC23/VERN`, identical at audit) | Knowledge & Learning | Featured |
| RAMforge | [NeonMC23/RAMforge](https://github.com/NeonMC23/RAMforge) | Personal | Local AI & Inference | Featured |
| NeoSense | [DEV-VERN/NeoSense](https://github.com/DEV-VERN/NeoSense) | Organization (fork of `NeonMC23/NeoSense`, identical at audit) | Desktop & Systems | Featured |
| Fluent | [DEV-VERN/Fluent](https://github.com/DEV-VERN/Fluent) | Organization (fork of `NeonMC23/Fluent`, identical at audit) | Local AI & Inference | Featured |
| Flux | [NeonMC23/Flux](https://github.com/NeonMC23/Flux) | Personal | Desktop & Systems | Featured |
| LiDAR-HD-Viewer | [NeonMC23/LiDAR-HD-Viewer](https://github.com/NeonMC23/LiDAR-HD-Viewer) | Personal | Desktop & Systems | Featured |
| forgeCORE | [NeonMC23/forgeCORE](https://github.com/NeonMC23/forgeCORE) | Personal | Local AI & Inference | Additional |
| 0rbis-7B | [NeonMC23/0rbis-7B](https://github.com/NeonMC23/0rbis-7B) | Personal | Knowledge & Learning | Additional |
| Flow | [NeonMC23/Flow](https://github.com/NeonMC23/Flow) | Personal | Web & Local-first Apps | Additional |
| NeoDesk | [NeonMC23/NeoDesk](https://github.com/NeonMC23/NeoDesk) | Personal | Web & Local-first Apps | Additional |
| Serpantinum-Studio | [NeonMC23/Serpantinum-Studio](https://github.com/NeonMC23/Serpantinum-Studio) | Personal | Desktop & Systems | Additional |
| NeoFetch-Loader | [NeonMC23/NeoFetch-Loader](https://github.com/NeonMC23/NeoFetch-Loader) | Personal | Developer Tools | Additional |
| GitMesh | [NeonMC23/GitMesh](https://github.com/NeonMC23/GitMesh) | Personal | Developer Tools | Additional |
| WeBuilder | [NeonMC23/WeBuilder](https://github.com/NeonMC23/WeBuilder) | Personal | Developer Tools | Additional |

Selection is documented in [`docs/maintenance.md`](docs/maintenance.md#current-selection-and-exclusions).
The three DEV-VERN repositories are forks of NeonMC23 source repositories; they are catalogued **once**, under
DEV-VERN, with an `upstream` field that is verified against GitHub and shown on the card.

## Documentation

- [`docs/maintenance.md`](docs/maintenance.md) — catalog recipes (add, remove, recategorize, feature, customize),
  local regeneration, automation, publication steps, validation status and limitations.
- [`catalog/schema.json`](catalog/schema.json) — every catalog field, constraint and default.
- `profile/README.md` — the generated organization profile.

## Publication status

This project is complete locally and committed on a local `main` branch with **no remote**. Nothing has been
pushed, and `DEV-VERN/.github` has not been created. See
[`docs/maintenance.md` → Publishing](docs/maintenance.md#publishing-to-dev-verngithub) for the exact steps and
post-publication configuration required.
