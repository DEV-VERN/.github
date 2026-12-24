<!-- GENERATED FILE — do not edit directly.
     Source of truth: catalog/projects.json
     Generator: scripts/generate_showcase.py
     Published as: DEV-VERN/.github/profile/README.md
-->

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/branding/hero-dark-narrow.svg">
    <source media="(max-width: 640px)" srcset="assets/branding/hero-light-narrow.svg">
    <source media="(prefers-color-scheme: dark)" srcset="assets/branding/hero-dark.svg">
    <img src="assets/branding/hero-light.svg" alt="VΞRN — an independent, open and community-driven technology ecosystem" width="100%">
  </picture>
</p>

<p align="center">
  <strong>An independent, open and community-driven technology ecosystem.</strong>
</p>

## About VΞRN

VΞRN brings together knowledge platforms, local AI tooling, native desktop applications and developer utilities. Its projects explore open source, digital sovereignty, privacy and independent alternatives, and document their choices rather than advertise them.

The ecosystem grows through people who learn, question, document and build together. Featured work is selected by the founder; Community Highlights bring together further projects from across the ecosystem; inclusion reflects editorial curation, not repository ownership, seniority or status.

## Featured Projects

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/generated/sections/featured-projects-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/generated/sections/featured-projects-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/generated/sections/featured-projects-dark.svg">
  <img src="assets/generated/sections/featured-projects-light.svg" alt="Featured Projects section banner" width="100%">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/vern-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/vern-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/vern-dark.svg">
  <img src="assets/cards/vern-light.svg" alt="VΞRN — Featured card. By NeonMC23 and OxaC2000. 0 stars, 2 forks, primary language JavaScript." width="100%">
</picture>

VΞRN is a static, self-hosted technology knowledge site built to document systems rather than advertise them. It combines guided learning tracks with a JSON-driven reference library, bringing fundamentals and advanced infrastructure topics into one self-hosted place.

Vanilla HTML, CSS and JavaScript with Python build and validation scripts; no backend, database, accounts or telemetry. The Tracks engine supports 17 widget types and five exercise types; 2,744 library entries are organised across P1–P15 topic areas. Five public Tracks are complete; Tools remains planned. Google Fonts is the only external runtime service, with system fallbacks defined.

[Repository](https://github.com/NeonMC23/VERN)

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/forgecore-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/forgecore-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/forgecore-dark.svg">
  <img src="assets/cards/forgecore-light.svg" alt="forgeCORE — Featured card. By NeonMC23. 0 stars, 0 forks, primary language Rust." width="100%">
</picture>

forgeCORE is the independent Rust foundation beneath the RAMforge ecosystem. It provides a thin, safe abstraction over llama.cpp/ggml so higher-level tools can load GGUF models and work with devices, contexts, tensors and inference state without writing native FFI directly.

Rust workspace (forge-sys, forge-core and forge-staging) built over a pinned llama.cpp/ggml revision, with integration tests and frozen scalar reference oracles. It covers backend and device discovery, GGUF model loading, contexts, batches, tokenizers, samplers, GPU-offload options, KV/state snapshots and staged or streaming execution paths, with CPU and CUDA/MoE work validated on targeted hardware. Active engineering project with explicit scope boundaries and no tagged release yet; MIT licensed.

[Repository](https://github.com/NeonMC23/forgeCORE) · [Documentation](https://github.com/NeonMC23/forgeCORE/tree/main/docs)

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/ramforge-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/ramforge-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/ramforge-dark.svg">
  <img src="assets/cards/ramforge-light.svg" alt="RAMforge — Featured card. By NeonMC23. 0 stars, 1 fork, primary language Rust." width="100%">
</picture>

RAMforge is the local inference runtime at the centre of the RAMforge ecosystem. It orchestrates model execution, memory and device residency, and the CLI/TUI workflows needed to run GGUF models that may exceed available RAM or VRAM.

Rust workspace with ramforge-core, ramforge-runtime and ramforge-cli, consuming forgeCORE through a pinned Git revision. It includes GGUF inspection, file-backed tensor access, bounded LRU caching, a managed memory ledger, staged and out-of-core residency, speculative decoding, profiling, a local JSON-lines service and an optional cgroup v2 hard-memory supervisor. GPU/CUDA and MoE residency work is validated on specific hardware; releases so far are alpha pre-releases and the runtime remains under active development. Apache-2.0.

[Repository](https://github.com/NeonMC23/RAMforge) · [Documentation](https://github.com/NeonMC23/RAMforge/tree/main/docs)

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/fluent-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/fluent-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/fluent-dark.svg">
  <img src="assets/cards/fluent-light.svg" alt="Fluent — Featured card. By NeonMC23. 0 stars, 0 forks, primary language Rust." width="100%">
</picture>

Fluent is a local-first desktop application for translation and local AI chat. It runs translation models and small instruction models on the user's machine, without sending text to a cloud translation or chat service.

Rust desktop application using egui/eframe with in-app model management and separate model downloads. Translation supports NLLB-200 1.3B/3.3B, MADLAD-400 3B and SMaLL-100 (up to 202 language variants depending on the model); local chat uses Qwen2.5 0.5B/1.5B Instruct GGUF models. Desktop version v0.2.0 is current; Linux x86-64 is physically validated while Windows/macOS packages are CI-built and not physically runtime-tested. Chat history is session-only. Source is MIT; model licences vary (NLLB-200 is non-commercial).

[Repository](https://github.com/NeonMC23/Fluent) · [Documentation](https://github.com/NeonMC23/Fluent/tree/main/docs)

## Community Highlights

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/generated/sections/community-highlights-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/generated/sections/community-highlights-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/generated/sections/community-highlights-dark.svg">
  <img src="assets/generated/sections/community-highlights-light.svg" alt="Community Highlights section banner" width="100%">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/0rbis-7b-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/0rbis-7b-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/0rbis-7b-dark.svg">
  <img src="assets/cards/0rbis-7b-light.svg" alt="0rbis-7B — Community Highlight card. By NeonMC23. 0 stars, 0 forks, primary language HTML. Editorial index 01." width="100%">
</picture>

0rbis-7B (TerraBox) is an experimental local-first interface for exploring large offline datasets such as Wikipedia dumps, map tiles, documents and local AI models. It aims to keep search, viewers and local inference in one self-hosted workspace that does not depend on internet services.

Plain HTML, CSS and JavaScript front end with a Python FastAPI backend skeleton, SQLite storage and a model-manager abstraction; optional AI dependencies include llama-cpp-python, FAISS, sentence-transformers and Transformers. The repository is an early UI/backend prototype with multiple placeholder or future endpoints, no tagged releases and no license file reported.

[Repository](https://github.com/NeonMC23/0rbis-7B)

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/neosense-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/neosense-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/neosense-dark.svg">
  <img src="assets/cards/neosense-light.svg" alt="NeoSense — Community Highlight card. By NeonMC23. 0 stars, 0 forks, primary language Rust. Editorial index 02." width="100%">
</picture>

NeoSense brings safe, observable fan control to Linux laptops using NBFC as the hardware backend. It wraps NBFC with one supervising daemon, explicit safety policies and recovery behaviour, so manual and profile-based fan changes remain predictable.

Rust application with a root neosensed supervisor, Ratatui terminal UI, scriptable CLI with stable JSON output and a shell installer. Supports auto, silent, balanced, maximum and manual modes, temperature-driven profiles, leased fan targets, diagnostics, and systemd notify/watchdog integration. Requires Linux with systemd/hwmon and NBFC 0.5.4+; v2.4.0 and a CachyOS support build are released, with hardware validation concentrated on the documented x86-64 test machine. MIT licensed.

[Repository](https://github.com/NeonMC23/NeoSense) · [Documentation](https://github.com/NeonMC23/NeoSense/tree/main/docs)

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/flux-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/flux-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/flux-dark.svg">
  <img src="assets/cards/flux-light.svg" alt="Flux — Community Highlight card. By NeonMC23. 0 stars, 0 forks, primary language Rust. Editorial index 03." width="100%">
</picture>

Flux is a native desktop and terminal music player written in Rust. It keeps a self-contained, portable library on disk and exposes the same core catalogue, import pipeline and playback engine through an Iced GUI and a keyboard-first TUI.

Rust workspace split across library, audio, provider, platform, app, GUI and TUI crates, using Iced and Crossterm. Features include copy-only import with metadata review, stable artist/album/track identity, playlists, ratings, artwork and lyrics management, queue persistence, crossfade, visualizers and configurable themes and motion. A v0.0.1 pre-release exists, but public release is currently suspended pending manual native UX validation and signing. MIT licensed.

[Repository](https://github.com/NeonMC23/Flux) · [Documentation](https://github.com/NeonMC23/Flux/tree/main/docs)

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/cards/lidar-hd-viewer-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/cards/lidar-hd-viewer-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/cards/lidar-hd-viewer-dark.svg">
  <img src="assets/cards/lidar-hd-viewer-light.svg" alt="LiDAR-HD-Viewer — Community Highlight card. By NeonMC23. 0 stars, 0 forks, primary language Python. Editorial index 04." width="100%">
</picture>

LiDAR View is a desktop viewer for .las and .laz LiDAR point clouds, built for inspecting individual tiles or larger multi-tile scenes in interactive 3D. It brings elevation, satellite and LAS classification colouring together with terrain-style surface rendering.

Python 3.10+ application using PyQt6, pyqtgraph/PyOpenGL, NumPy, laspy/lazrs and pyproj. Features include asynchronous multi-tile loading with append or replace workflows, per-tile and global point budgets, level-of-detail rendering, classification filters, coordinate scale and offset decoding, caching, and satellite-imagery projection (internet access is required for imagery). Supports Windows, macOS and Linux with OpenGL; v0.1.0 released, with the automated setup script focused on Windows. MIT licensed.

[Repository](https://github.com/NeonMC23/LiDAR-HD-Viewer)

## Community Projects

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/generated/sections/community-projects-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/generated/sections/community-projects-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/generated/sections/community-projects-dark.svg">
  <img src="assets/generated/sections/community-projects-light.svg" alt="Community Projects section banner" width="100%">
</picture>

No community projects are currently selected.

## Build with VΞRN

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/generated/sections/build-with-vern-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/generated/sections/build-with-vern-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/generated/sections/build-with-vern-dark.svg">
  <img src="assets/generated/sections/build-with-vern-light.svg" alt="Build with VΞRN section banner" width="100%">
</picture>

VΞRN is built in the open by people who learn by making. You do not need to be an expert to take part: ask questions, share what you learn, document what you find and contribute to the projects that interest you.

If you are working on an independent tool, a learning resource or an experiment in digital sovereignty and privacy, bring it to the community. Projects are reviewed by the maintainer and attributed to the people who build them.

<p align="center">
  <a href="https://discord.gg/VAK8RP43a9">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="assets/generated/discord-widget-dark.svg">
      <img src="assets/generated/discord-widget-light.svg" alt="VΞRN - NullSec Community on Discord — approximately 118 members and 26 online. Discover, share, learn and build. Join at discord.gg/VAK8RP43a9." width="100%">
    </picture>
  </a>
</p>

## Explore VΞRN

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/generated/sections/explore-vern-dark-narrow.svg">
  <source media="(max-width: 640px)" srcset="assets/generated/sections/explore-vern-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/generated/sections/explore-vern-dark.svg">
  <img src="assets/generated/sections/explore-vern-light.svg" alt="Explore VΞRN section banner" width="100%">
</picture>

- [VΞRN website](https://neonmc23.github.io/VERN/) — The published VΞRN technology knowledge platform.
- [VΞRN - NullSec Community — Discord](https://discord.gg/VAK8RP43a9) — Discord community server for questions, knowledge sharing and projects in progress.
- [DEV-VERN on GitHub](https://github.com/DEV-VERN) — The organization profile, its repositories and public activity.
- [NeonMC23 — maintainer](https://github.com/NeonMC23) — Personal GitHub account of the DEV-VERN maintainer and author of the independent projects.

<p align="center">
  <sub>VΞRN · DEV-VERN — generated from the showcase catalog, public GitHub metadata, Discord invite counts and GitHub Linguist colours.</sub>
</p>
