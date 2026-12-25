#!/usr/bin/env python3
"""Verify the generated DEV-VERN showcase without modifying it.

Checks, in order:
  1. Reproducibility: `generate_showcase.py --offline --check` passes.
  2. Catalog v2 contract (ready/excluded publication gates, attribution).
  3. SVG safety: every SVG parses, is self-contained and contains no active content.
  4. Responsive assets: Hero A, Family B cards, Style B banners, community
     identity, project navigation buttons and Explore resource cards exist in
     desktop/narrow and light/dark variants with approved dimensions.
  5. README compatibility: GitHub-safe tags, native Markdown heading order,
     responsive <picture> sources, relative existing assets, no tables, all
     generated assets referenced, declared links only.
  6. Exclusions and frozen Discord widget: excluded projects never appear in
     published files; Discord widget SHA-256 hashes stay byte-identical.
  7. Optional (`--github`): render through GitHub's GFM Markdown API.
  8. Repository hygiene: no committed GitHub tokens.

Python standard library only (plus the GitHub CLI for `--github`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from catalog_v2 import validate_catalog_v2  # noqa: E402
from showcase_render import (  # noqa: E402
    COMMUNITY_IDENTITY_DIMENSIONS,
    HERO_DIMENSIONS,
    RESOURCE_CARD_DIMENSIONS,
    TIER_DIMENSIONS,
    explore_link_specs,
    link_button_dimensions,
    project_link_specs,
)

REPO_ROOT = HERE.parent
SVG_NS = "{http://www.w3.org/2000/svg}"

ALLOWED_README_TAGS = {
    "a", "br", "code", "em", "img", "p", "picture", "source", "strong", "sub", "sup",
}
FORBIDDEN_SVG_TAGS = {
    "script", "foreignObject", "iframe", "object", "embed", "style", "form", "input",
    "video", "audio", "animate", "animateMotion", "animateTransform", "set",
}
TEXT_EXTENSIONS = {".md", ".svg", ".json", ".py", ".yml", ".yaml"}
REQUIRED_SECTIONS = [
    "About VΞRN",
    "Featured Projects",
    "Community Highlights",
    "Community Projects",
    "Build with VΞRN",
    "Explore VΞRN",
]
EXPECTED_DISCORD_SHA256 = {
    "profile/assets/generated/discord-widget-light.svg": "ceb1a764bcf1538f2b4bbf3aa191260e27da489ab0b8badaa862d368bed4aff1",
    "profile/assets/generated/discord-widget-dark.svg": "aa9f3a9e0e02029ec9c165bf21b01391b2f98dfbbb9c497f1de6594a7cc48167",
}
EXPECTED_PRESERVED_DISCORD_SHA256 = {
    **EXPECTED_DISCORD_SHA256,
    "profile/assets/generated/community-identity-light.svg": "26ced455c36484a7c180cc064d2d43aeb5b17864fbbe045d6335fafc52b0f5f2",
    "profile/assets/generated/community-identity-dark.svg": "ff09fd74185e66eaeb34133cd1ebc55aa347044900711f828bb46454f807c7c5",
    "profile/assets/generated/community-identity-light-narrow.svg": "ca0f20df0aedf4e8fe2b4756721608da2a8e7b91b7def9b04283540eb8e474ec",
    "profile/assets/generated/community-identity-dark-narrow.svg": "9a02f41181f3f36327a83178a7de21b726250a26f5db5bd6236250081367d19c",
    "profile/assets/nav/explore-discord-light.svg": "9788925c856150dc164ab0b71fc8380b95f5e975a122d56ccf051c71cd2714e4",
    "profile/assets/nav/explore-discord-dark.svg": "b34d7efcdc822173944f4edf03bc7fe2a12ad696e363ff633b63c9ff7a8ce9bd",
    "profile/assets/nav/explore-discord-light-narrow.svg": "d78d8c50390405877ebcabfd31637d444ccb8f67a2f98357c97de0cb8852d20a",
    "profile/assets/nav/explore-discord-dark-narrow.svg": "32cc2548f65a3650c74f678c3b4e4d1406b33f5649009be4e03012e54269d645",
}
SECTION_IDS = (
    "featured-projects", "community-highlights", "community-projects",
    "build-with-vern", "explore-vern",
)
BANNER_DIMENSIONS = {"desktop": (1000, 80), "narrow": (360, 60)}


class Report:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        marker = "PASS" if ok else "FAIL"
        if not ok:
            self.failures += 1
        print(f"[{marker}] {name}" + (f" — {detail}" if detail else ""))


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _resolve_relative(base: Path, reference: str) -> Path | None:
    ref_path = reference.split("?", 1)[0].split("#", 1)[0]
    if not ref_path or "://" in ref_path or ref_path.startswith("/") or "\\" in ref_path:
        return None
    candidate = (base / ref_path).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError:
        return None
    return candidate


def check_reproducible(root: Path, report: Report) -> None:
    generator = root / "scripts" / "generate_showcase.py"
    if not generator.is_file():
        report.check("generator exists", False, f"missing {generator}")
        return
    proc = subprocess.run(
        [sys.executable, str(generator), "--root", str(root), "--offline", "--check"],
        capture_output=True, text=True, timeout=120,
    )
    detail = (proc.stdout + proc.stderr).strip().splitlines()
    report.check(
        "reproducible output (offline --check)",
        proc.returncode == 0,
        detail[-1] if detail else f"exit code {proc.returncode}",
    )
    if proc.returncode != 0:
        for line in (proc.stdout + proc.stderr).strip().splitlines():
            print(f"       {line}")


def check_catalog(root: Path, report: Report) -> dict:
    catalog = json.loads((root / "catalog" / "projects.json").read_text(encoding="utf-8"))
    errors, _warnings = validate_catalog_v2(catalog, root=root)
    report.check("Catalog v2 contract valid", not errors, "; ".join(errors[:3]) or f"{len(catalog['projects'])} records")
    ready = [p for p in catalog["projects"] if p["publication"]["status"] == "ready"]
    excluded = [p for p in catalog["projects"] if p["publication"]["status"] == "excluded"]
    by_tier = {
        tier: sorted((p for p in ready if p["tier"] == tier), key=lambda p: (p["order"], p["id"]))
        for tier in ("featured", "community-highlight", "community")
    }
    report.check(
        "final editorial tiers and exclusions",
        [p["id"] for p in by_tier["featured"]] == ["vern", "forgecore", "ramforge", "fluent"]
        and [p["id"] for p in by_tier["community-highlight"]] == ["0rbis-7b", "neosense", "flux", "lidar-hd-viewer"]
        and [p["id"] for p in by_tier["community"]] == ["neodesk", "nullsec-phone"]
        and sorted(p["id"] for p in excluded) == ["flow", "gitmesh", "neofetch-loader", "serpantinum-studio", "webuilder"]
        and all(p["publication"]["status"] == "ready" for p in ready)
        and all(p["attribution"]["status"] == "verified" for p in ready),
        f"{len(ready)} ready, {len(excluded)} excluded",
    )
    by_id = {p["id"]: p for p in catalog["projects"]}
    ownership_ok = True
    for p in catalog["projects"]:
        repo = p["repository"]
        if repo["owner"] == "NeonMC23":
            ownership_ok &= repo["ownership"] == "personal"
        elif p["id"] == "nullsec-phone":
            ownership_ok &= repo["owner"] == "W1CHMANOW" and repo["ownership"] == "external-user"
        else:
            ownership_ok = False
        ownership_ok &= repo.get("upstream") is None
    report.check(
        "repository ownership is preserved (NeonMC23 personal; NullSec Phone external-user)",
        ownership_ok,
        "14 NeonMC23 personal + W1CHMANOW/NullSec-Phone external-user",
    )
    nd, nsp = by_id["neodesk"], by_id["nullsec-phone"]
    report.check(
        "NeoDesk moved to Community Projects and NullSec Phone attribution gate satisfied",
        nd["tier"] == "community" and nd["order"] == 10 and nd["publication"]["status"] == "ready"
        and nsp["tier"] == "community" and nsp["order"] == 20 and nsp["publication"]["status"] == "ready"
        and [d["login"] for d in nsp["developers"]] == ["W1CHMANOW", "NeonMC23"]
        and [d["role"] for d in nsp["developers"]] == ["owner", "contributor"]
        and nsp["attribution"]["consent"] == "confirmed"
        and nd["attribution"]["consent"] == "not-required",
        "NeoDesk order 10; NullSec Phone order 20 (W1CHMANOW owner, NeonMC23 contributor confirmed)",
    )
    return catalog


def check_svgs(root: Path, report: Report) -> list[Path]:
    assets = root / "profile" / "assets"
    svg_files = sorted(assets.rglob("*.svg"))
    report.check("SVG assets found", bool(svg_files), f"{len(svg_files)} files under profile/assets")

    bad_xml: list[str] = []
    bad_tags: list[str] = []
    bad_attrs: list[str] = []
    bad_refs: list[str] = []
    missing_a11y: list[str] = []
    dimensions: dict[str, tuple[int, int]] = {}
    for path in svg_files:
        rel = path.relative_to(root).as_posix()
        try:
            tree = ET.parse(path)
        except ET.ParseError as exc:
            bad_xml.append(f"{rel}: {exc}")
            continue
        svg = tree.getroot()
        if svg.tag != f"{SVG_NS}svg":
            bad_xml.append(f"{rel}: root is not an SVG element")
            continue
        if not all(svg.attrib.get(a) for a in ("viewBox", "width", "height")):
            bad_xml.append(f"{rel}: missing viewBox/width/height")
        else:
            try:
                w, h = int(float(svg.attrib["width"])), int(float(svg.attrib["height"]))
                vb = [float(v) for v in svg.attrib["viewBox"].split()]
                if len(vb) == 4 and (vb[2], vb[3]) == (w, h):
                    dimensions[rel] = (w, h)
                else:
                    bad_xml.append(f"{rel}: viewBox does not match width/height")
            except ValueError:
                bad_xml.append(f"{rel}: invalid dimensions")
        titles = svg.findall(f".//{SVG_NS}title")
        descs = svg.findall(f".//{SVG_NS}desc")
        if not titles or not descs:
            missing_a11y.append(rel)
        ids: list[str] = []
        for element in svg.iter():
            tag = _strip_ns(element.tag)
            if tag in FORBIDDEN_SVG_TAGS:
                bad_tags.append(f"{rel}: <{tag}>")
            if "id" in element.attrib:
                ids.append(element.attrib["id"])
            for attr, value in element.attrib.items():
                name = _strip_ns(attr)
                low = value.strip().lower()
                if name.startswith("on"):
                    bad_attrs.append(f"{rel}: event handler {name}")
                if name == "style":
                    bad_attrs.append(f"{rel}: inline style attribute")
                if name == "href" and tag in ("image", "use") and not low.startswith("data:"):
                    bad_refs.append(f"{rel}: <{tag}> href is not a data URI")
                if name == "href" and tag == "a" and not (low.startswith("#") or low.startswith("https://")):
                    bad_refs.append(f"{rel}: <a> href must be #fragment or https://")
                if name not in ("href",) and ("url(http" in low or "javascript:" in low):
                    bad_refs.append(f"{rel}: external or script URL in {name}")
                if name in ("src", "srcset") and "http" in low:
                    bad_refs.append(f"{rel}: external {name}")
        if len(ids) != len(set(ids)):
            bad_xml.append(f"{rel}: duplicate id attribute")
        raw = path.read_text(encoding="utf-8").lower()
        if "@import" in raw or "@font-face" in raw:
            bad_attrs.append(f"{rel}: CSS import or embedded font")
        if "http://" in raw.replace('xmlns="http://www.w3.org/2000/svg"', "") or "https://" in raw:
            bad_refs.append(f"{rel}: absolute URL embedded in SVG")

    report.check("all SVGs are well-formed XML with matching viewBox", not bad_xml, "; ".join(bad_xml[:3]) or f"{len(svg_files)} parsed")
    report.check("SVGs contain no active content", not bad_tags, "; ".join(bad_tags[:3]) or "no script/foreignObject/style/animation")
    report.check("SVGs are self-contained (no external resources)", not bad_refs, "; ".join(bad_refs[:3]) or "only inline paint and data URIs")
    report.check("SVG presentation uses attributes only", not bad_attrs, "; ".join(bad_attrs[:3]) or "no inline styles, event handlers or web fonts")
    report.check("every SVG has title + desc accessibility text", not missing_a11y, ", ".join(missing_a11y[:3]) or f"{len(svg_files)} accessible")
    return svg_files, dimensions


def check_responsive_assets(root: Path, catalog: dict, dimensions: dict[str, tuple[int, int]], report: Report) -> None:
    problems: list[str] = []
    # Discord widget (frozen)
    for theme in ("light", "dark"):
        rel = f"profile/assets/generated/discord-widget-{theme}.svg"
        if dimensions.get(rel) != (1000, 112):
            problems.append(f"{rel}: {dimensions.get(rel)} != (1000, 112)")
    # Community identity (official server icon) — independent of frozen widget
    for theme in ("light", "dark"):
        for layout, narrow in (("desktop", False), ("narrow", True)):
            suffix = "-narrow" if narrow else ""
            rel = f"profile/assets/generated/community-identity-{theme}{suffix}.svg"
            if dimensions.get(rel) != COMMUNITY_IDENTITY_DIMENSIONS[layout]:
                problems.append(f"{rel}: {dimensions.get(rel)} != {COMMUNITY_IDENTITY_DIMENSIONS[layout]}")
    # Hero
    for theme in ("light", "dark"):
        for layout, narrow in (("desktop", False), ("narrow", True)):
            suffix = "-narrow" if narrow else ""
            rel = f"profile/assets/branding/hero-{theme}{suffix}.svg"
            if dimensions.get(rel) != HERO_DIMENSIONS[layout]:
                problems.append(f"{rel}: {dimensions.get(rel)} != {HERO_DIMENSIONS[layout]}")
    # Banners (Style B only)
    for section in SECTION_IDS:
        for theme in ("light", "dark"):
            for layout, narrow in (("desktop", False), ("narrow", True)):
                suffix = "-narrow" if narrow else ""
                rel = f"profile/assets/generated/sections/{section}-{theme}{suffix}.svg"
                if dimensions.get(rel) != BANNER_DIMENSIONS[layout]:
                    problems.append(f"{rel}: {dimensions.get(rel)} != {BANNER_DIMENSIONS[layout]}")
    # Ready cards
    ready = [p for p in catalog["projects"] if p["publication"]["status"] == "ready"]
    expected_card_files: set[str] = set()
    for p in ready:
        tier = p["tier"]
        for theme in ("light", "dark"):
            for layout, narrow in (("desktop", False), ("narrow", True)):
                suffix = "-narrow" if narrow else ""
                rel = f"profile/assets/cards/{p['id']}-{theme}{suffix}.svg"
                expected_card_files.add(rel)
                if dimensions.get(rel) != TIER_DIMENSIONS[tier][layout]:
                    problems.append(f"{rel}: {dimensions.get(rel)} != {TIER_DIMENSIONS[tier][layout]}")
    actual_cards = {p.relative_to(root).as_posix() for p in (root / "profile/assets/cards").glob("*.svg")}
    extra_cards = sorted(actual_cards - expected_card_files)
    if extra_cards:
        problems.append("unexpected card files: " + ", ".join(extra_cards))
    # Project navigation buttons and Explore resource cards
    expected_nav_files: set[str] = set()
    nav_buttons = 0
    for p in ready:
        for spec in project_link_specs(p):
            nav_buttons += 1
            for theme in ("light", "dark"):
                for layout, narrow in (("desktop", False), ("narrow", True)):
                    suffix = "-narrow" if narrow else ""
                    rel = f"profile/assets/nav/{p['id']}-{spec['slot']}-{theme}{suffix}.svg"
                    expected_nav_files.add(rel)
                    expected_dims = link_button_dimensions(spec["label"], spec["kind"], narrow)
                    if dimensions.get(rel) != expected_dims:
                        problems.append(f"{rel}: {dimensions.get(rel)} != {expected_dims}")
    explore_specs = explore_link_specs(catalog)
    for spec in explore_specs:
        for theme in ("light", "dark"):
            for layout, narrow in (("desktop", False), ("narrow", True)):
                suffix = "-narrow" if narrow else ""
                rel = f"profile/assets/nav/explore-{spec['key']}-{theme}{suffix}.svg"
                expected_nav_files.add(rel)
                if dimensions.get(rel) != RESOURCE_CARD_DIMENSIONS[layout]:
                    problems.append(f"{rel}: {dimensions.get(rel)} != {RESOURCE_CARD_DIMENSIONS[layout]}")
    actual_nav = {p.relative_to(root).as_posix() for p in (root / "profile/assets/nav").glob("*.svg")}
    extra_nav = sorted(actual_nav - expected_nav_files)
    missing_nav = sorted(expected_nav_files - actual_nav)
    if extra_nav or missing_nav:
        problems.append("nav inventory mismatch: " + ", ".join((extra_nav + missing_nav)[:4]))
    report.check(
        "responsive Hero A / Family B / Style B / nav / identity assets match approved geometry",
        not problems,
        "; ".join(problems[:3]) or f"{len(expected_card_files)} cards, 4 hero, 20 banners, {nav_buttons} project buttons, {len(explore_specs)} Explore cards, 4 identity, 2 widget",
    )


def _readme_headings(markdown: str) -> set[str]:
    headings = set()
    for line in markdown.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            title = match.group(1).strip().lower()
            title = re.sub(r"[^\w\- ]", "", title, flags=re.UNICODE).replace(" ", "-")
            headings.add(title)
    return headings


def check_readme(root: Path, catalog: dict, report: Report) -> str:
    readme_path = root / "profile" / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    base = readme_path.parent
    headings = _readme_headings(readme)

    h2 = re.findall(r"^##\s+(.+?)\s*$", readme, flags=re.MULTILINE)
    report.check(
        "README uses the required native Markdown section order",
        h2 == REQUIRED_SECTIONS,
        " → ".join(h2),
    )

    tags = re.findall(r"</?([A-Za-z][A-Za-z0-9-]*)\b[^>]*>", readme)
    unknown = sorted({t for t in tags if t.lower() not in ALLOWED_README_TAGS})
    report.check("README raw HTML uses only GitHub-safe tags", not unknown, ", ".join(unknown) or f"{len(tags)} tags, {len(set(tags))} kinds")
    report.check("README has no HTML tables or dashboards", "<table" not in readme.lower() and not re.search(r"^\|\s*:?-{3,}", readme, flags=re.MULTILINE), "native headings only")

    lowered = readme.lower()
    unsafe = [needle for needle in ("<script", "javascript:", " onclick", " onerror", " onload", " style=", "<iframe", "<style", "<foreignobject") if needle in lowered]
    report.check("README contains no scripts, styles or event handlers", not unsafe, ", ".join(unsafe) or "clean")

    pictures = re.findall(r"<picture>.*?</picture>", readme, flags=re.DOTALL)
    img_tags = re.findall(r"<img\b[^>]*>", readme)
    source_tags = re.findall(r"<source\b[^>]*>", readme)
    missing_alt = [t for t in img_tags if ' alt="' not in t]
    nav_imgs = [t for t in img_tags if 'src="assets/nav/' in t]
    visual_imgs = [t for t in img_tags if 'src="assets/nav/' not in t]
    bad_visual_width = [t for t in visual_imgs if ' width="100%"' not in t]
    bad_nav_width = [t for t in nav_imgs if " width=" in t or "style=" in t.lower()]
    report.check(
        "every README <img> has alt; visuals use width=100%; nav controls omit percentage width",
        len(img_tags) == len(pictures) and len(pictures) > 0 and not missing_alt
        and not bad_visual_width and not bad_nav_width,
        f"{len(pictures)} pictures, {len(img_tags)} images ({len(nav_imgs)} intrinsic nav controls), {len(source_tags)} sources",
    )
    centered_blocks = re.findall(r'<p align="center">.*?</p>', readme, flags=re.DOTALL)
    centered_nav = set(re.findall(r'src="(assets/nav/[^"]+)"', "\n".join(b for b in centered_blocks if "assets/nav/" in b)))
    all_nav = set(re.findall(r'src="(assets/nav/[^"]+)"', readme))
    nav_blocks = [b for b in centered_blocks if "assets/nav/" in b]
    ready_count = sum(1 for p in catalog["projects"] if p["publication"]["status"] == "ready")
    report.check(
        "project/resource navigation groups are centered and use intrinsic img sizing",
        centered_nav == all_nav and len(nav_blocks) == ready_count + 1 and len(all_nav) == len(nav_imgs),
        f"{len(nav_blocks)} centered rows, {len(nav_imgs)} intrinsic controls; no width=100%",
    )

    picture_problems: list[str] = []
    for pic in pictures:
        srcs = re.findall(r"<source\b[^>]*>", pic)
        media = re.findall(r'\bmedia="([^"]+)"', pic)
        srcsets = re.findall(r'\bsrcset="([^"]+)"', pic)
        if len(srcs) != len(media) or len(srcs) != len(srcsets):
            picture_problems.append("source missing media/srcset")
            continue
        if "discord-widget" in pic:
            if media != ["(prefers-color-scheme: dark)"]:
                picture_problems.append("discord picture should have only dark source")
            continue
        expected_media = [
            "(prefers-color-scheme: dark) and (max-width: 640px)",
            "(max-width: 640px)",
            "(prefers-color-scheme: dark)",
        ]
        if media != expected_media:
            picture_problems.append("unexpected media order: " + " | ".join(media))
        if not srcsets[0].endswith("-dark-narrow.svg") or not srcsets[1].endswith("-light-narrow.svg") or not srcsets[2].endswith("-dark.svg"):
            picture_problems.append("unexpected responsive srcset variants")
    report.check("every picture has desktop/narrow light/dark sources", not picture_problems, "; ".join(picture_problems[:2]) or f"{len(pictures)} pictures")

    refs: list[str] = []
    for tag in img_tags:
        m = re.search(r'\bsrc="([^"]+)"', tag)
        if m:
            refs.append(m.group(1))
    for tag in source_tags:
        m = re.search(r'\bsrcset="([^"]+)"', tag)
        if m:
            refs.append(m.group(1))
    bad_refs = []
    resolved: set[Path] = set()
    for ref in refs:
        target = _resolve_relative(base, ref)
        if target is None or not target.is_file():
            bad_refs.append(ref)
        else:
            resolved.add(target)
    report.check("README asset references are relative and exist", not bad_refs, ", ".join(bad_refs[:3]) or f"{len(refs)} references under profile/")

    all_assets = {p.resolve() for p in (root / "profile" / "assets").rglob("*.svg")}
    unreferenced = sorted(p.relative_to(root).as_posix() for p in all_assets - resolved)
    missing_generated = sorted(p.relative_to(root).as_posix() for p in resolved - all_assets)
    report.check("every generated SVG asset is referenced by the README", not unreferenced and not missing_generated,
                 ", ".join((unreferenced + missing_generated)[:3]) or f"{len(all_assets)} assets referenced")

    # Link integrity: all README links must be HTTPS or anchors, and project links must match catalog declarations.
    hrefs = re.findall(r'<a\b[^>]*href="([^"]+)"', readme) + re.findall(r"\]\((https://[^)\s]+)\)", readme)
    bad_links = [h for h in hrefs if not (h.startswith("https://") or h.startswith("#"))]
    report.check("all README links are HTTPS or in-page anchors", not bad_links, ", ".join(bad_links[:3]) or f"{len(hrefs)} links")
    anchors = re.findall(r'href="#([^"]+)"', readme)
    broken_anchors = [a for a in anchors if a not in headings]
    report.check("README anchors resolve to native headings", not broken_anchors, ", ".join(broken_anchors) or f"{len(anchors)} anchors")

    ready = [p for p in catalog["projects"] if p["publication"]["status"] == "ready"]
    expected_urls = {p["repository"]["url"] for p in ready}
    expected_urls |= {p["links"]["docs"] for p in ready if p["links"].get("docs")}
    expected_urls |= {p["links"]["projectPage"] for p in ready if p["links"].get("projectPage")}
    expected_urls |= {link["url"] for link in catalog["presentation"]["explore"]["links"]}
    expected_urls.add(catalog["presentation"]["discord"]["inviteUrl"])
    missing_urls = sorted(u for u in expected_urls if f"]({u})" not in readme and f'href="{u}"' not in readme)
    report.check("all declared ready-project, explore and Discord links are present", not missing_urls, ", ".join(missing_urls[:3]) or f"{len(expected_urls)} links")

    declared_allowed = expected_urls | {
        catalog["organization"]["url"], catalog["organization"]["maintainerUrl"],
    }
    undeclared = sorted({h for h in hrefs if h.startswith("https://") and h not in declared_allowed})
    report.check("README introduces no undeclared external links", not undeclared, ", ".join(undeclared[:3]) or "all links catalogued")

    excluded = [p for p in catalog["projects"] if p["publication"]["status"] == "excluded"]
    leaked = []
    for p in excluded:
        needles = [p["repository"]["name"], p["repository"]["url"], p["id"]]
        for needle in needles:
            if re.search(rf"(?<![A-Za-z0-9-]){re.escape(needle)}(?![A-Za-z0-9-])", readme, flags=re.IGNORECASE):
                leaked.append(needle)
    report.check("excluded projects do not appear in the README", not leaked, ", ".join(sorted(set(leaked))[:3]) or f"{len(excluded)} exclusions clean")
    return readme


def check_exclusions_and_frozen(root: Path, catalog: dict, report: Report) -> None:
    excluded = [p for p in catalog["projects"] if p["publication"]["status"] == "excluded"]
    hits: list[str] = []
    public_files = [root / "profile" / "README.md"] + sorted((root / "profile" / "assets").rglob("*"))
    for path in public_files:
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        text = rel + "\n"
        if path.suffix in (".md", ".svg", ".json"):
            text += path.read_text(encoding="utf-8", errors="ignore")
        for p in excluded:
            for needle in (p["repository"]["name"], p["repository"]["url"], f"/{p['id']}-"):
                if re.search(rf"(?<![A-Za-z0-9-]){re.escape(needle)}(?![A-Za-z0-9-])", text, flags=re.IGNORECASE):
                    hits.append(f"{rel}: {needle}")
    report.check("excluded projects are absent from all published README/assets/metadata", not hits, "; ".join(sorted(set(hits))[:3]) or f"{len(excluded)} exclusions absent")

    metadata = json.loads((root / "profile/assets/generated/metadata.json").read_text(encoding="utf-8"))
    ready_keys = {f"{p['repository']['owner']}/{p['repository']['name']}" for p in catalog["projects"] if p["publication"]["status"] == "ready"}
    report.check(
        "metadata snapshot v2 contains ready repositories only",
        metadata.get("version") == 2 and set(metadata.get("repos", {})) == ready_keys,
        f"version {metadata.get('version')}, {len(metadata.get('repos', {}))} repos",
    )
    actual_hashes = {}
    for rel in EXPECTED_PRESERVED_DISCORD_SHA256:
        target = root / rel
        actual_hashes[rel] = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else "missing"
    report.check(
        "frozen Discord widget, top identity and Explore Discord assets remain byte-identical",
        actual_hashes == EXPECTED_PRESERVED_DISCORD_SHA256,
        "all 10 preserved hashes match" if actual_hashes == EXPECTED_PRESERVED_DISCORD_SHA256 else "; ".join(f"{k}: {v[:12]}" for k, v in actual_hashes.items()),
    )
    icon = catalog["presentation"]["serverIdentity"]
    icon_path = root / icon["asset"]
    icon_ok = icon_path.is_file() and hashlib.sha256(icon_path.read_bytes()).hexdigest() == icon["sha256"]
    embedded = 0
    for rel in ("profile/assets/generated/community-identity-light.svg",
                "profile/assets/generated/community-identity-dark.svg",
                "profile/assets/generated/community-identity-light-narrow.svg",
                "profile/assets/generated/community-identity-dark-narrow.svg",
                "profile/assets/nav/explore-discord-light.svg",
                "profile/assets/nav/explore-discord-dark.svg",
                "profile/assets/nav/explore-discord-light-narrow.svg",
                "profile/assets/nav/explore-discord-dark-narrow.svg"):
        target = root / rel
        if target.is_file() and "data:image/png;base64," in target.read_text(encoding="utf-8"):
            embedded += 1
    report.check(
        "official Discord server icon asset and independent identity placements verified",
        icon_ok and embedded == 8,
        f"sha256 matches; embedded in {embedded}/8 identity/Discord Explore assets" if icon_ok and embedded == 8 else f"icon_ok={icon_ok}, embedded={embedded}",
    )


def _count_tag(html_text: str, tag: str) -> int:
    return len(re.findall(rf"<{tag}\b", html_text, flags=re.IGNORECASE))


def check_github_rendering(root: Path, readme: str, report: Report) -> None:
    if shutil.which("gh") is None:
        report.check("GitHub Markdown API rendering", False, "GitHub CLI (gh) is not installed")
        return
    catalog = json.loads((root / "catalog" / "projects.json").read_text(encoding="utf-8"))
    context = catalog["organization"]["profileRepository"]
    payload = json.dumps({"text": readme, "mode": "gfm", "context": context})
    try:
        proc = subprocess.run(
            ["gh", "api", "markdown", "--input", "-"],
            input=payload, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.check("GitHub Markdown API rendering", False, str(exc))
        return
    if proc.returncode != 0:
        report.check("GitHub Markdown API rendering", False, proc.stderr.strip()[:200] or "gh api markdown failed")
        return
    rendered = proc.stdout
    markdown_links = len(re.findall(r"\]\(https://[^)\s]+\)", readme))
    expected = {
        "picture": _count_tag(readme, "picture"),
        "source": _count_tag(readme, "source"),
        "img": _count_tag(readme, "img"),
        "a": _count_tag(readme, "a") + markdown_links,
    }
    actual = {tag: _count_tag(rendered, tag) for tag in expected}
    escaped = "&lt;picture" in rendered or "&lt;source" in rendered
    report.check(
        "GitHub GFM rendering preserves pictures, responsive sources and links",
        expected == actual and not escaped,
        f"expected {expected} -> rendered {actual}",
    )
    report.check(
        "GitHub wraps theme-aware pictures (themed-picture)",
        rendered.count("<themed-picture") == expected["picture"],
        f"{rendered.count('<themed-picture')} themed pictures",
    )
    first_imgs = re.findall(r'<img\b[^>]*>', rendered)[:2]
    report.check(
        "GitHub keeps relative asset paths intact for repository resolution",
        bool(first_imgs) and all('src="assets/' in tag for tag in first_imgs),
        "; ".join(tag[:90] for tag in first_imgs),
    )
    rendered_nav_imgs = [tag for tag in re.findall(r'<img\b[^>]*>', rendered) if 'src="assets/nav/' in tag]
    report.check(
        "GitHub preserves intrinsic nav/resource widths without full-width expansion",
        len(rendered_nav_imgs) == len([t for t in re.findall(r'<img\b[^>]*>', readme) if 'src="assets/nav/' in t])
        and bool(rendered_nav_imgs)
        and all("width=" not in tag for tag in rendered_nav_imgs),
        f"{len(rendered_nav_imgs)} nav images rendered with intrinsic SVG dimensions",
    )
    rendered_media = re.findall(r'<source\b[^>]*media="([^"]+)"', rendered)
    report.check(
        "GitHub preserves narrow and dark responsive media queries",
        "(max-width: 640px)" in rendered_media
        and "(prefers-color-scheme: dark) and (max-width: 640px)" in rendered_media
        and "(prefers-color-scheme: dark)" in rendered_media
        and len(rendered_media) == expected["source"],
        f"{len(rendered_media)} media queries preserved",
    )


def check_no_secrets(root: Path, report: Report) -> None:
    patterns = [re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), re.compile(r"github_pat_[A-Za-z0-9_]{20,}")]
    hits: list[str] = []
    skip_dirs = {".git", "__pycache__", ".venv", "node_modules"}
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if any(part in skip_dirs for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if any(pattern.search(text) for pattern in patterns):
            hits.append(path.relative_to(root).as_posix())
    report.check("no GitHub tokens committed in text files", not hits, ", ".join(hits) or "clean")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify the generated DEV-VERN showcase.")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root (default: project root).")
    parser.add_argument("--github", action="store_true", help="Also validate rendering through GitHub's Markdown API via gh.")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    report = Report()

    print("== Reproducibility ==")
    check_reproducible(root, report)
    print("== Catalog v2 ==")
    catalog = check_catalog(root, report)
    print("== SVG assets ==")
    _svgs, dimensions = check_svgs(root, report)
    print("== Responsive assets ==")
    check_responsive_assets(root, catalog, dimensions, report)
    print("== README / GitHub Markdown constraints ==")
    readme = check_readme(root, catalog, report)
    print("== Exclusions and frozen Discord widget ==")
    check_exclusions_and_frozen(root, catalog, report)
    if args.github:
        print("== GitHub rendering ==")
        check_github_rendering(root, readme, report)
    else:
        print("[SKIP] GitHub Markdown API rendering — pass --github to run")
    print("== Repository hygiene ==")
    check_no_secrets(root, report)

    if report.failures:
        print(f"\nVerification FAILED: {report.failures} check(s) failed.")
        return 1
    print("\nVerification passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
