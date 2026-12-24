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
