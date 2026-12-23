#!/usr/bin/env python3
"""Verify the generated DEV-VERN showcase without modifying it.

Checks, in order:
  1. Reproducibility: `generate_showcase.py --offline --check` passes.
  2. SVG safety: every SVG parses, is self-contained and contains no active content.
  3. README compatibility: every raw HTML tag is on GitHub's allow-list, every asset
     reference is relative and exists under profile/, every anchor resolves, and
     every generated asset is referenced.
  4. Optional (`--github`): send the README to GitHub's own GFM rendering API
     (`gh api markdown`) and confirm that the browser-visible structure survives
     GitHub's sanitizer.

Python standard library only (plus the GitHub CLI for `--github`).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SVG_NS = "{http://www.w3.org/2000/svg}"

ALLOWED_README_TAGS = {
    "a", "br", "code", "em", "img", "p", "picture", "source", "strong", "sub", "sup",
    "table", "tbody", "td", "th", "thead", "tr",
}
FORBIDDEN_SVG_TAGS = {
    "script", "foreignObject", "iframe", "object", "embed", "style", "form", "input",
    "video", "audio", "animate", "animateMotion", "animateTransform", "set",
}
TEXT_EXTENSIONS = {".md", ".svg", ".json", ".py", ".yml", ".yaml"}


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


def check_svgs(root: Path, report: Report) -> list[Path]:
    assets = root / "profile" / "assets"
    svg_files = sorted(assets.rglob("*.svg"))
    report.check("SVG assets found", bool(svg_files), f"{len(svg_files)} files under profile/assets")

    bad_xml: list[str] = []
    bad_tags: list[str] = []
    bad_attrs: list[str] = []
    bad_refs: list[str] = []
    missing_a11y: list[str] = []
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

    report.check("all SVGs are well-formed XML with viewBox", not bad_xml, "; ".join(bad_xml[:3]) or f"{len(svg_files)} parsed")
    report.check("SVGs contain no active content", not bad_tags, "; ".join(bad_tags[:3]) or "no script/foreignObject/style/animation")
    report.check("SVGs are self-contained (no external resources)", not bad_refs, "; ".join(bad_refs[:3]) or "only inline paint and data URIs")
    report.check("SVG presentation uses attributes only", not bad_attrs, "; ".join(bad_attrs[:3]) or "no inline styles, event handlers or web fonts")
    report.check("every SVG has title + desc accessibility text", not missing_a11y, ", ".join(missing_a11y[:3]) or f"{len(svg_files)} accessible")
    return svg_files


def _readme_headings(markdown: str) -> set[str]:
    headings = set()
    for line in markdown.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            title = match.group(1).strip().lower()
            title = re.sub(r"[^\w\- ]", "", title, flags=re.UNICODE).replace(" ", "-")
            headings.add(title)
    return headings


def check_readme(root: Path, report: Report) -> str:
    readme_path = root / "profile" / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    base = readme_path.parent
    headings = _readme_headings(readme)

    tags = re.findall(r"</?([A-Za-z][A-Za-z0-9-]*)\b[^>]*>", readme)
    unknown = sorted({t for t in tags if t.lower() not in ALLOWED_README_TAGS})
    report.check("README raw HTML uses only GitHub-safe tags", not unknown, ", ".join(unknown) or f"{len(tags)} tags, {len(set(tags))} kinds")

    lowered = readme.lower()
    unsafe = [needle for needle in ("<script", "javascript:", " onclick", " onerror", " onload", " style=", "<iframe", "<style", "<foreignobject") if needle in lowered]
    report.check("README contains no scripts, styles or event handlers", not unsafe, ", ".join(unsafe) or "clean")

    # <img> and <source> attributes
    img_tags = re.findall(r"<img\b[^>]*>", readme)
    source_tags = re.findall(r"<source\b[^>]*>", readme)
    missing_alt = [t for t in img_tags if " alt=" not in t or " width=" not in t]
    report.check("every README <img> has alt and width", len(img_tags) == len(source_tags) and not missing_alt,
                 f"{len(img_tags)} images, {len(source_tags)} theme sources")

    bad_media = [t for t in source_tags if 'media="(prefers-color-scheme: dark)"' not in t or "srcset=" not in t]
    report.check("every <source> is a dark-theme srcset", not bad_media, f"{len(source_tags)} sources")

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
    report.check("every generated SVG asset is referenced by the README", not unreferenced, ", ".join(unreferenced[:3]) or f"{len(all_assets)} assets referenced")

    anchors = re.findall(r'href="#([^"]+)"', readme)
    broken_anchors = [a for a in anchors if a not in headings]
    report.check("README navigation anchors resolve to headings", not broken_anchors, ", ".join(broken_anchors) or f"{len(anchors)} anchors")

    catalog = json.loads((root / "catalog" / "projects.json").read_text(encoding="utf-8"))
    upstream_projects = [p for p in catalog["projects"] if p.get("upstream")]
    missing_upstream_links = [
        f"{p['owner']}/{p['name']} -> {p['upstream']}"
        for p in upstream_projects
        if f"](https://github.com/{p['upstream']})" not in readme
    ]
    report.check(
        "every fork links to its upstream repository from the native README",
        not missing_upstream_links,
        ", ".join(missing_upstream_links) or f"{len(upstream_projects)} upstream link(s) present",
    )

    hrefs = re.findall(r'<a\b[^>]*href="([^"]+)"', readme) + re.findall(r"\]\((https://[^)\s]+)\)", readme)
    bad_links = [h for h in hrefs if not (h.startswith("https://") or h.startswith("#"))]
    report.check("all README links are HTTPS or in-page anchors", not bad_links, ", ".join(bad_links[:3]) or f"{len(hrefs)} links")
    return readme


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
    markdown_tables = len(re.findall(r"^\|\s*:?-{3,}", readme, flags=re.MULTILINE))
    expected = {
        "picture": _count_tag(readme, "picture"),
        "source": _count_tag(readme, "source"),
        "img": _count_tag(readme, "img"),
        "table": _count_tag(readme, "table") + markdown_tables,
    }
    actual = {tag: _count_tag(rendered, tag) for tag in expected}
    escaped = "&lt;picture" in rendered or "&lt;table" in rendered
    report.check(
        "GitHub GFM rendering preserves pictures, images and tables",
        expected == actual and not escaped,
        f"source {expected} -> rendered {actual}",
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
    print("== SVG assets ==")
    check_svgs(root, report)
    print("== README / GitHub Markdown constraints ==")
    readme = check_readme(root, report)
    if args.github:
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
