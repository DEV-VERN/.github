#!/usr/bin/env python3
"""DEV-VERN organization showcase generator.

Reads the declarative catalog (catalog/projects.json), retrieves public GitHub
repository metadata, and renders the organization profile README, the SVG
repository cards, the branding banners, the overview strip and a deterministic
metadata snapshot. Python standard library only; no third-party dependencies.

Usage:
    python3 scripts/generate_showcase.py              # fetch metadata, regenerate
    python3 scripts/generate_showcase.py --offline    # use committed metadata snapshot
    python3 scripts/generate_showcase.py --check      # fail if outputs would change
    python3 scripts/generate_showcase.py --strict     # fail if a repository is unavailable

Exit codes: 0 success, 1 invalid catalog / drift (--check) / strict unavailable,
2 metadata or network failure.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape as _xml_escape

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

REPO_ROOT = Path(__file__).resolve().parent.parent
API_ROOT = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "DEV-VERN-showcase-generator/1.0 (+https://github.com/DEV-VERN)"
EXIT_OK, EXIT_INVALID, EXIT_FETCH = 0, 1, 2

README_PATH = "profile/README.md"
METADATA_PATH = "profile/assets/generated/metadata.json"
CARDS_DIR = "profile/assets/cards"
GENERATED_DIR = "profile/assets/generated"
BRANDING_DIR = "profile/assets/branding"
SNAPSHOT_VERSION = 1

# Discord community data: only the public invite endpoint is used, for aggregate
# approximate counts. No token, bot, widget.json or member-level data.
DISCORD_API_ROOT = "https://discord.com/api/v10"
DISCORD_TIMEOUT = 8.0
DISCORD_MAX_ATTEMPTS = 2
DISCORD_INVITE_RE = re.compile(r"^https://discord\.(?:gg|com/invite)/([A-Za-z0-9-]+)$")
DISCORD_WIDGET_WIDTH = 1000
DISCORD_WIDGET_HEIGHT = 276

FONT_SANS = "Inter, 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

CARD_WIDTH = 600
IMAGE_STRIP_HEIGHT = 70
MAX_IMAGE_BYTES = 300 * 1024

# (dark-theme colour, light-theme colour) — each pair is contrast-checked.
ACCENTS: dict[str, tuple[str, str]] = {
    "pink": ("#FF66C4", "#B80072"),
    "green": ("#A3E635", "#4D7C0F"),
    "violet": ("#A99BEA", "#6A5B96"),
    "cyan": ("#74C0D4", "#2F7086"),
    "amber": ("#E6B96B", "#8A6A2E"),
    "orange": ("#F09A6A", "#A64B1E"),
    "blue": ("#86A9D6", "#3F6497"),
    "teal": ("#72BDB0", "#2F766C"),
}

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg_a": "#1E1E1E",
        "bg_b": "#131313",
        "strip": "#1F1F1F",
        "strip_border": "#343434",
        "divider": "#303030",
        "border": "#323232",
        "text": "#F4F4F2",
        "text_strong": "#FFFFFF",
        "muted": "#C4C4C0",
        "faint": "#8E8E8A",
        "pattern": "#FFFFFF",
        "pattern_opacity": "0.045",
        "dots_opacity": "0.10",
        "circuit_opacity": "0.12",
        "glow_opacity": "0.16",
        "tag_bg": "#1B1B1B",
    },
    "light": {
        "bg_a": "#FFFFFF",
        "bg_b": "#F5F4F0",
        "strip": "#F1F0EC",
        "strip_border": "#D8D7D0",
        "divider": "#DDDCD5",
        "border": "#D9D8D1",
        "text": "#1B1B1A",
        "text_strong": "#0D0D0C",
        "muted": "#454541",
        "faint": "#6B6B66",
        "pattern": "#1B1B1A",
        "pattern_opacity": "0.04",
        "dots_opacity": "0.085",
        "circuit_opacity": "0.105",
        "glow_opacity": "0.11",
        "tag_bg": "#F6F5F2",
    },
}

BANNER_THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg0": "#181818",
        "bg1": "#1E1E1E",
        "bg2": "#0F1512",
        "grid": "#FFFFFF",
        "grid_opacity": "0.05",
        "text": "#F4F4F2",
        "body": "#D6D6D2",
        "muted": "#A6A6A3",
        "faint": "#85857F",
        "accent": "#FF66C4",
        "green": "#A3E635",
        "window": "#1F1F1F",
        "window_stroke": "#363636",
        "window_text": "#E9E9E6",
        "window_faint": "#9A9A95",
        "border": "#FFFFFF",
        "border_opacity": "0.10",
    },
    "light": {
        "bg0": "#FCFBF9",
        "bg1": "#F2F1EC",
        "bg2": "#F8F7F4",
        "grid": "#1B1B1A",
        "grid_opacity": "0.045",
        "text": "#1B1B1A",
        "body": "#33332F",
        "muted": "#54544F",
        "faint": "#7A7A73",
        "accent": "#B80072",
        "green": "#4D7C0F",
        "window": "#FFFFFF",
        "window_stroke": "#D9D8D1",
        "window_text": "#242422",
        "window_faint": "#6B6B66",
        "border": "#1B1B1A",
        "border_opacity": "0.08",
    },
}

OWNERSHIP: dict[str, dict[str, str]] = {
    "organization": {"pill": "ORG-OWNED", "bg": "#FF66C4", "fg": "#171717"},
    "personal": {"pill": "PERSONAL", "bg": "#A3E635", "fg": "#171717"},
    "external-user": {"pill": "EXTERNAL", "bg": "#E6B96B", "fg": "#171717"},
    "external-org": {"pill": "EXTERNAL", "bg": "#E6B96B", "fg": "#171717"},
}

CARD_SIZES: dict[bool, dict[str, float | int | bool]] = {
    True: {
        "pad": 26,
        "top": 24,
        "pill_h": 22,
        "pill_font": 10.2,
        "title_y": 84,
        "title_font": 32,
        "title_min": 21,
        "tile": 56,
        "tile_y": 54,
        "path_dy": 25,
        "path_font": 12.0,
        "desc_dy": 27,
        "desc_font": 15.4,
        "desc_lh": 21.0,
        "desc_lines": 3,
        "label_top_gap": 14,
        "label_h": 22,
        "label_font": 10.4,
        "strip_gap": 18,
        "strip_h": 46,
        "strip_capt_dy": 15,
        "strip_val_dy": 19.5,
        "cap_font": 8.8,
        "val_font": 13.2,
        "footer": True,
        "bottom": 18,
    },
    False: {
        "pad": 24,
        "top": 22,
        "pill_h": 20,
        "pill_font": 9.8,
        "title_y": 66,
        "title_font": 26,
        "title_min": 18,
        "tile": 44,
        "tile_y": 46,
        "path_dy": 21,
        "path_font": 11.4,
        "desc_dy": 26,
        "desc_font": 14.6,
        "desc_lh": 19.5,
        "desc_lines": 2,
        "label_top_gap": 12,
        "label_h": 20,
        "label_font": 9.8,
        "strip_gap": 14,
        "strip_h": 42,
        "strip_capt_dy": 14,
        "strip_val_dy": 18.0,
        "cap_font": 8.4,
        "val_font": 12.6,
        "footer": False,
        "bottom": 18,
    },
}

CELL_WEIGHTS = [128, 86, 86, 100, 148]
CELL_BOUNDS = [0, 128, 214, 300, 400, 548]

LANGUAGE_COLORS = {
    "Rust": "#DEA584",
    "JavaScript": "#F1E05A",
    "TypeScript": "#3178C6",
    "Python": "#5A9FD4",
    "HTML": "#E34C26",
    "CSS": "#8E6BC4",
    "Shell": "#89E051",
    "QML": "#44A51C",
    "C": "#7A7A7A",
    "C++": "#F34B7D",
    "Go": "#00ADD8",
    "Java": "#B07219",
    "Ruby": "#701516",
    "Lua": "#000080",
}

LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
UPSTREAM_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9_.-]+$")
IMAGE_RE = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.(png|jpe?g|webp)$")
URL_RE = re.compile(r"^https://[^\s]+$")
USER_URL_RE = re.compile(r"^https://github\.com/[A-Za-z0-9-]+$")
REPO_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$")


class ShowcaseError(RuntimeError):
    """Fatal error that aborts generation without touching outputs."""


class MetadataError(ShowcaseError):
    """GitHub API or network failure while retrieving metadata."""


# --------------------------------------------------------------------------- #
# Small utilities
# --------------------------------------------------------------------------- #


def esc(value: Any) -> str:
    """Escape text for use in XML/HTML text nodes and double-quoted attributes."""
    return _xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def num(value: float | int) -> str:
    if isinstance(value, int):
        return str(value)
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def dump_json(data: Any) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _char_em(ch: str, mono: bool) -> float:
    if mono:
        return 0.60
    if ch == " ":
        return 0.28
    if ch in "iljtfrI.,:;'`|!()[]{}":
        return 0.33
    if ch in "mwMW@#%&":
        return 0.86
    if ch.isupper():
        return 0.68
    if ch.isdigit():
        return 0.58
    if ord(ch) > 0x2E80:
        return 1.0
    return 0.54


def estimate_text_width(
    text: str,
    size: float,
    weight: str = "regular",
    mono: bool = False,
    letter_spacing: float = 0.0,
) -> float:
    """Deterministic, conservative width estimate used for wrapping and layout."""
    total = sum(_char_em(ch, mono) for ch in text) * size
    if not mono and weight in ("600", "700", "750", "800", "bold"):
        total *= 1.03
    if letter_spacing and len(text) > 1:
        total += (len(text) - 1) * letter_spacing
    return total


def ellipsize(
    text: str,
    max_width: float,
    size: float,
    weight: str = "regular",
    mono: bool = False,
    letter_spacing: float = 0.0,
    ellipsis: str = "…",
) -> str:
    if max_width <= 0:
        return ""
    if estimate_text_width(text, size, weight, mono, letter_spacing) <= max_width:
        return text
    trimmed = text.rstrip()
    while trimmed and estimate_text_width(trimmed + ellipsis, size, weight, mono, letter_spacing) > max_width:
        trimmed = trimmed[:-1].rstrip()
    return (trimmed + ellipsis) if trimmed else ellipsis


def wrap_text(
    text: str,
    max_width: float,
    size: float,
    max_lines: int,
    weight: str = "regular",
) -> list[str]:
    """Greedy word wrap with ellipsis on the last line when text is truncated."""
    words = text.split()
    lines: list[str] = []
    current = ""

    def fits(candidate: str) -> bool:
        return estimate_text_width(candidate, size, weight) <= max_width

    for word in words:
        candidate = word if not current else f"{current} {word}"
        if fits(candidate):
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        if fits(word):
            current = word
            continue
        piece = ""
        for ch in word:
            if fits(piece + ch) or not piece:
                piece += ch
            else:
                lines.append(piece)
                piece = ch
        current = piece
    if current:
        lines.append(current)
    if not lines:
        return [""]
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        kept[-1] = ellipsize(kept[-1] + "…", max_width, size, weight)
        # ellipsize() only shortens when needed; force the ellipsis suffix.
        if not kept[-1].endswith("…"):
            kept[-1] = ellipsize(kept[-1].rstrip("…") + "…", max_width, size, weight)
        return kept
    return lines


def github_slug(text: str) -> str:
    """Approximate GitHub's heading anchor algorithm."""
    lowered = text.strip().lower()
    cleaned = re.sub(r"[^\w\- ]", "", lowered, flags=re.UNICODE)
    return cleaned.replace(" ", "-")


def derive_monogram(title: str) -> str:
    words = [w for w in re.split(r"[^0-9A-Za-z]+", title) if w]
    if not words:
        return "DV"
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    word = words[0]
    return word[:2].upper() if len(word) > 1 else word.upper()


def format_license(spdx: Any) -> str:
    if spdx is None:
        return "None"
    if spdx == "NOASSERTION":
        return "Custom"
    return str(spdx)


def format_date(iso: Any) -> str:
    if isinstance(iso, str) and len(iso) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", iso):
        return iso[:10]
    return "—"


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# --------------------------------------------------------------------------- #
# Catalog validation
# --------------------------------------------------------------------------- #


def _check_object_keys(
    obj: Any,
    required: Iterable[str],
    optional: Iterable[str],
    where: str,
    errors: list[str],
) -> bool:
    if not isinstance(obj, dict):
        errors.append(f"{where}: must be an object")
        return False
    required_set, optional_set = set(required), set(optional)
    missing = sorted(required_set - obj.keys())
    unknown = sorted(obj.keys() - required_set - optional_set - {"$schema"})
    if missing:
        errors.append(f"{where}: missing required field(s): {', '.join(missing)}")
    if unknown:
        errors.append(f"{where}: unknown field(s): {', '.join(unknown)}")
    return True


def _check_string(
    value: Any,
    where: str,
    errors: list[str],
    *,
    pattern: re.Pattern[str] | None = None,
    min_len: int = 1,
    max_len: int = 1000,
    description: str = "",
) -> bool:
    if not isinstance(value, str):
        errors.append(f"{where}: must be a string")
        return False
    ok = True
    if len(value) < min_len or len(value) > max_len:
        errors.append(f"{where}: length must be between {min_len} and {max_len} characters")
        ok = False
    if pattern is not None and not pattern.match(value):
        errors.append(f"{where}: {description or 'does not match the required format'}")
        ok = False
    return ok


def validate_catalog(catalog: Any, root: Path, errors: list[str]) -> None:
    """Validate the catalog against the same rules documented in schema.json."""
    if not _check_object_keys(
        catalog,
        ("version", "organization", "presentation", "categories", "projects"),
        ("$schema",),
        "catalog",
        errors,
    ):
        return
    assert isinstance(catalog, dict)
    if catalog.get("version") != 1 or isinstance(catalog.get("version"), bool):
        errors.append("catalog.version: must be the integer 1")

    # ---- organization
    org = catalog.get("organization")
    org_login = maintainer = None
    if _check_object_keys(
        org,
        ("login", "displayName", "url", "profileRepository", "profilePath", "maintainer", "maintainerUrl"),
        (),
        "organization",
        errors,
    ):
        assert isinstance(org, dict)
        if _check_string(org.get("login"), "organization.login", errors, pattern=LOGIN_RE, max_len=39,
                         description="must be a valid GitHub login"):
            org_login = org["login"]
        _check_string(org.get("displayName"), "organization.displayName", errors, max_len=60)
        url = org.get("url")
        if _check_string(url, "organization.url", errors, pattern=USER_URL_RE, max_len=80,
                         description="must be https://github.com/<login>"):
            if org_login and url != f"https://github.com/{org_login}":
                errors.append(f"organization.url: must equal https://github.com/{org_login}")
        if _check_string(org.get("maintainer"), "organization.maintainer", errors, pattern=LOGIN_RE, max_len=39,
                         description="must be a valid GitHub login"):
            maintainer = org["maintainer"]
            if org_login and maintainer.lower() == org_login.lower():
                errors.append("organization.maintainer: must be a personal account, not the organization itself")
        murl = org.get("maintainerUrl")
        if _check_string(murl, "organization.maintainerUrl", errors, pattern=USER_URL_RE, max_len=80,
                         description="must be https://github.com/<maintainer>"):
            if maintainer and murl != f"https://github.com/{maintainer}":
                errors.append(f"organization.maintainerUrl: must equal https://github.com/{maintainer}")
        if org_login:
            expected_repo = f"{org_login}/.github"
            if org.get("profileRepository") != expected_repo:
                errors.append(f"organization.profileRepository: must be {expected_repo}")
        if org.get("profilePath") != "profile/README.md":
            errors.append("organization.profilePath: must be profile/README.md")

    # ---- presentation
    pres = catalog.get("presentation")
    hero_paths: list[str] = []
    if _check_object_keys(
        pres,
        ("hero", "tagline", "intro", "sections", "discord", "links", "footer"),
        (),
        "presentation",
        errors,
    ):
        assert isinstance(pres, dict)
        hero = pres.get("hero")
        if _check_object_keys(hero, ("dark", "light", "alt"), (), "presentation.hero", errors):
            assert isinstance(hero, dict)
            for theme_name in ("dark", "light"):
                value = hero.get(theme_name)
                if _check_string(value, f"presentation.hero.{theme_name}", errors, max_len=120,
                                 description="must be assets/branding/<name>.svg"):
                    if not re.match(r"^assets/branding/[A-Za-z0-9_.-]+\.svg$", value):
                        errors.append(f"presentation.hero.{theme_name}: must match assets/branding/<name>.svg")
                    else:
                        hero_paths.append(value)
            _check_string(hero.get("alt"), "presentation.hero.alt", errors, max_len=160)
        _check_string(pres.get("tagline"), "presentation.tagline", errors, max_len=160)
        intro = pres.get("intro")
        if not isinstance(intro, list) or not (1 <= len(intro) <= 6):
            errors.append("presentation.intro: must be an array of 1 to 6 paragraphs")
        else:
            for i, paragraph in enumerate(intro):
                _check_string(paragraph, f"presentation.intro[{i}]", errors, max_len=700)
        sections = pres.get("sections")
        if _check_object_keys(sections, ("featured", "ecosystem", "additional", "community"), (),
                               "presentation.sections", errors):
            assert isinstance(sections, dict)
            for key in ("featured", "ecosystem", "additional", "community"):
                sec = sections.get(key)
                if _check_object_keys(sec, ("title", "description"), (), f"presentation.sections.{key}", errors):
                    assert isinstance(sec, dict)
                    _check_string(sec.get("title"), f"presentation.sections.{key}.title", errors, max_len=60)
                    _check_string(sec.get("description"), f"presentation.sections.{key}.description", errors, max_len=400)
        discord = pres.get("discord")
        if _check_object_keys(
            discord,
            ("inviteUrl", "serverName", "eyebrow", "message", "description", "callToAction"),
            (),
            "presentation.discord",
            errors,
        ):
            assert isinstance(discord, dict)
            invite_url = discord.get("inviteUrl")
            if _check_string(
                invite_url,
                "presentation.discord.inviteUrl",
                errors,
                pattern=DISCORD_INVITE_RE,
                max_len=120,
                description="must be a Discord invite URL (https://discord.gg/<code> or https://discord.com/invite/<code>)",
            ):
                if discord_invite_code(invite_url) is None:
                    errors.append(
                        "presentation.discord.inviteUrl: must be a Discord invite URL "
                        "(https://discord.gg/<code> or https://discord.com/invite/<code>)"
                    )
            _check_string(discord.get("serverName"), "presentation.discord.serverName", errors, max_len=80)
            _check_string(discord.get("eyebrow"), "presentation.discord.eyebrow", errors, max_len=40)
            _check_string(discord.get("message"), "presentation.discord.message", errors, max_len=90)
            _check_string(discord.get("description"), "presentation.discord.description", errors, max_len=160)
            _check_string(discord.get("callToAction"), "presentation.discord.callToAction", errors, max_len=40)
        links = pres.get("links")
        if not isinstance(links, list) or len(links) > 12:
            errors.append("presentation.links: must be an array of at most 12 links")
        else:
            for i, link in enumerate(links):
                where = f"presentation.links[{i}]"
                if _check_object_keys(link, ("label", "url", "description"), (), where, errors):
                    assert isinstance(link, dict)
                    _check_string(link.get("label"), f"{where}.label", errors, max_len=60)
                    if _check_string(link.get("url"), f"{where}.url", errors, pattern=URL_RE, max_len=300,
                                     description="must be an absolute https:// URL"):
                        if not link["url"].startswith("https://"):
                            errors.append(f"{where}.url: must be an absolute https:// URL")
                    _check_string(link.get("description"), f"{where}.description", errors, max_len=200)
        _check_string(pres.get("footer"), "presentation.footer", errors, max_len=300)

    # ---- categories
    categories = catalog.get("categories")
    category_ids: dict[str, dict[str, Any]] = {}
    if not isinstance(categories, list) or not categories:
        errors.append("categories: must be a non-empty array")
    else:
        seen_ids: set[str] = set()
        seen_orders: dict[int, str] = {}
        for i, category in enumerate(categories):
            where = f"categories[{i}]"
            if not _check_object_keys(category, ("id", "title", "description", "order"), (), where, errors):
                continue
            assert isinstance(category, dict)
            cid = category.get("id")
            if _check_string(cid, f"{where}.id", errors, pattern=ID_RE, max_len=40,
                             description="must be a lowercase slug like local-ai"):
                if cid in seen_ids:
                    errors.append(f"{where}.id: duplicate category id '{cid}'")
                else:
                    seen_ids.add(cid)
                    category_ids[cid] = category
            _check_string(category.get("title"), f"{where}.title", errors, max_len=60)
            _check_string(category.get("description"), f"{where}.description", errors, max_len=240)
            order = category.get("order")
            if not is_int(order) or not (0 <= order <= 9999):
                errors.append(f"{where}.order: must be an integer between 0 and 9999")
            elif order in seen_orders:
                errors.append(f"{where}.order: duplicate order {order} (also used by {seen_orders[order]})")
            else:
                seen_orders[order] = where

    # ---- projects
    projects = catalog.get("projects")
    if not isinstance(projects, list) or not projects:
        errors.append("projects: must be a non-empty array")
        return

    org_login_l = org_login.lower() if org_login else None
    maintainer_l = maintainer.lower() if maintainer else None
    seen_project_ids: set[str] = set()
    seen_repos: dict[str, str] = {}
    seen_orders: dict[int, str] = {}

    for i, project in enumerate(projects):
        where = f"projects[{i}]"
        if not _check_object_keys(
            project,
            ("id", "name", "owner", "url", "description", "category", "ownership", "featured", "order"),
            ("displayName", "labels", "upstream", "image", "presentation"),
            where,
            errors,
        ):
            continue
        assert isinstance(project, dict)
        pid = project.get("id")
        if _check_string(pid, f"{where}.id", errors, pattern=ID_RE, max_len=48,
                         description="must be a lowercase slug like lidar-hd-viewer"):
            if pid in seen_project_ids:
                errors.append(f"{where}.id: duplicate project id '{pid}'")
            else:
                seen_project_ids.add(pid)
            where = f"{where} ({pid})" if pid else where

        name = project.get("name")
        name_ok = _check_string(name, f"{where}.name", errors, pattern=REPO_RE, max_len=100,
                                description="must be a GitHub repository name")
        if name_ok and name in (".", ".."):
            errors.append(f"{where}.name: must be a GitHub repository name")
            name_ok = False
        owner = project.get("owner")
        owner_ok = _check_string(owner, f"{where}.owner", errors, pattern=LOGIN_RE, max_len=39,
                                 description="must be a GitHub login")
        if "displayName" in project:
            _check_string(project.get("displayName"), f"{where}.displayName", errors, max_len=40)

        if owner_ok and name_ok:
            expected_url = f"https://github.com/{owner}/{name}"
            repo_key = f"{owner}/{name}".lower()
            if repo_key in seen_repos:
                errors.append(f"{where}: repository {owner}/{name} is already catalogued at {seen_repos[repo_key]}")
            else:
                seen_repos[repo_key] = where
            url = project.get("url")
            if _check_string(url, f"{where}.url", errors, pattern=REPO_URL_RE, max_len=200,
                             description="must be https://github.com/<owner>/<name>"):
                if url != expected_url:
                    errors.append(f"{where}.url: must equal {expected_url} (owner/name and URL disagree)")

        ownership = project.get("ownership")
        if ownership not in OWNERSHIP:
            errors.append(f"{where}.ownership: must be one of {', '.join(OWNERSHIP)}")
        elif owner_ok and org_login and maintainer:
            owner_l = owner.lower()
            if ownership == "organization" and owner_l != org_login_l:
                errors.append(f"{where}.ownership: is 'organization' but owner '{owner}' is not {org_login}")
            elif ownership == "personal" and owner_l != maintainer_l:
                errors.append(f"{where}.ownership: is 'personal' but owner '{owner}' is not {maintainer}")
            elif ownership in ("external-user", "external-org") and owner_l in (org_login_l, maintainer_l):
                errors.append(
                    f"{where}.ownership: owner '{owner}' belongs to the organization or its maintainer; "
                    f"use 'organization' or 'personal' instead of '{ownership}'"
                )

        _check_string(project.get("description"), f"{where}.description", errors,
                      pattern=re.compile(r"^[^\n\r\t]+$"), min_len=20, max_len=320,
                      description="must be a single line of plain text")

        category_id = project.get("category")
        if category_id not in category_ids:
            errors.append(f"{where}.category: unknown category '{category_id}' (declare it under categories)")

        if not isinstance(project.get("featured"), bool):
            errors.append(f"{where}.featured: must be true or false")
        order = project.get("order")
        if not is_int(order) or not (0 <= order <= 9999):
            errors.append(f"{where}.order: must be an integer between 0 and 9999")
        elif order in seen_orders:
            errors.append(f"{where}.order: duplicate order {order} (also used by {seen_orders[order]})")
        else:
            seen_orders[order] = where

        if "labels" in project:
            labels = project.get("labels")
            if not isinstance(labels, list) or len(labels) > 3:
                errors.append(f"{where}.labels: must be an array of at most 3 labels")
            else:
                seen_labels: set[str] = set()
                for j, label in enumerate(labels):
                    if _check_string(label, f"{where}.labels[{j}]", errors, pattern=re.compile(r"^[^\n\r\t]+$"),
                                     max_len=28):
                        folded = label.lower()
                        if folded in seen_labels:
                            errors.append(f"{where}.labels[{j}]: duplicate label '{label}'")
                        seen_labels.add(folded)

        if "upstream" in project:
            upstream = project.get("upstream")
            if _check_string(upstream, f"{where}.upstream", errors, pattern=UPSTREAM_RE, max_len=140,
                             description="must be <owner>/<repo>"):
                if owner_ok and name_ok and upstream.lower() == f"{owner}/{name}".lower():
                    errors.append(f"{where}.upstream: must differ from the project's own repository")

        if "image" in project:
            image = project.get("image")
            if not isinstance(image, str) or not IMAGE_RE.match(image) or ".." in image.split("/"):
                errors.append(f"{where}.image: must be a relative path to a .png, .jpg, .jpeg or .webp file")
            else:
                resolved = (root / image).resolve()
                try:
                    resolved.relative_to(root.resolve())
                except ValueError:
                    errors.append(f"{where}.image: path escapes the repository root")
                else:
                    if not resolved.is_file():
                        errors.append(f"{where}.image: file not found: {image}")
                    elif resolved.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                        errors.append(f"{where}.image: unsupported format (use PNG, JPEG or WebP): {image}")
                    elif resolved.stat().st_size > MAX_IMAGE_BYTES:
                        errors.append(f"{where}.image: larger than {MAX_IMAGE_BYTES // 1024} KiB: {image}")

        if "presentation" in project:
            pp = project.get("presentation")
            if _check_object_keys(pp, (), ("accent", "monogram", "motif"), f"{where}.presentation", errors):
                assert isinstance(pp, dict)
                if "accent" in pp and pp["accent"] not in ACCENTS:
                    errors.append(f"{where}.presentation.accent: must be one of {', '.join(ACCENTS)}")
                if "motif" in pp and pp["motif"] not in ("grid", "dots", "circuit", "plain"):
                    errors.append(f"{where}.presentation.motif: must be grid, dots, circuit or plain")
                if "monogram" in pp:
                    _check_string(pp.get("monogram"), f"{where}.presentation.monogram", errors, min_len=1, max_len=3,
                                  pattern=re.compile(r"^[^\n\r\t<>&\"']+$"),
                                  description="must be 1 to 3 characters without markup")

    # Hero files are branding assets that must exist in the profile bundle.
    for hero in set(hero_paths):
        if not (root / "profile" / hero).is_file():
            # The default banners are generated by this script, so only flag
            # custom names that are neither on disk nor among the generated files.
            if hero not in (f"assets/branding/banner-{t}.svg" for t in ("dark", "light")):
                errors.append(f"presentation.hero: referenced file not found: profile/{hero}")


# --------------------------------------------------------------------------- #
# GitHub metadata retrieval
# --------------------------------------------------------------------------- #


class GitHubClient:
    """Minimal GitHub REST client with retry and rate-limit handling."""

    def __init__(
        self,
        token: str | None = None,
        timeout: float = 20.0,
        max_attempts: int = 3,
        max_wait: float = 20.0,
        transport: Callable[[str, dict[str, str], float], tuple[int | None, dict[str, str], bytes]] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.token = token
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.max_wait = max_wait
        self.transport = transport or _default_transport
        self.sleep = sleep
        self.clock = clock
        self.request_count = 0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def get(self, path: str) -> tuple[int, Any]:
        url = f"{API_ROOT}{path}"
        last_problem = "unknown error"
        for attempt in range(1, self.max_attempts + 1):
            self.request_count += 1
            status, headers, body = self.transport(url, self._headers(), self.timeout)
            headers = {k.lower(): v for k, v in headers.items()}
            if status is None:
                last_problem = f"network error ({body[:160].decode('utf-8', 'replace')})"
                if attempt < self.max_attempts:
                    self.sleep(min(2 ** (attempt - 1), 8))
                    continue
                raise MetadataError(f"Could not reach the GitHub API for {url}: {last_problem}")
            if status == 200:
                try:
                    return 200, json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise MetadataError(f"Invalid JSON from GitHub API for {url}: {exc}") from exc
            if status in (403, 429) and _is_rate_limited(status, headers, body):
                wait = _rate_limit_wait(headers, attempt, self.clock)
                if attempt < self.max_attempts and wait <= self.max_wait:
                    self.sleep(wait)
                    continue
                reset_hint = f" Resets in about {int(wait)}s." if wait > self.max_wait else ""
                raise MetadataError(
                    "GitHub API rate limit exceeded while requesting "
                    f"{url}.{reset_hint} Set GITHUB_TOKEN (or GH_TOKEN) to an authenticated token "
                    "and try again; no output files were modified."
                )
            if status >= 500:
                last_problem = f"HTTP {status}"
                if attempt < self.max_attempts:
                    self.sleep(min(2 ** (attempt - 1), 8))
                    continue
                raise MetadataError(f"GitHub API error for {url}: {last_problem}. No output files were modified.")
            payload = _parse_json_quiet(body)
            return status, payload
        raise MetadataError(f"GitHub API request failed for {url}: {last_problem}")

    def get_optional(self, path: str) -> tuple[int, Any] | None:
        """GET for auxiliary endpoints: transient failures never abort generation."""
        try:
            return self.get(path)
        except MetadataError:
            return None


def _default_transport(url: str, headers: dict[str, str], timeout: float) -> tuple[int | None, dict[str, str], bytes]:
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https API root
            raw_headers = {k.lower(): v for k, v in response.headers.items()}
            return int(response.status), raw_headers, response.read()
    except HTTPError as exc:
        raw_headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
        try:
            body = exc.read()
        except Exception:  # pragma: no cover - defensive
            body = b""
        return int(exc.code), raw_headers, body
    except (URLError, TimeoutError, OSError) as exc:
        return None, {}, str(exc).encode("utf-8")


def _parse_json_quiet(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"message": body[:200].decode("utf-8", "replace")}


def _is_rate_limited(status: int, headers: Mapping[str, str], body: bytes) -> bool:
    if status == 429:
        return True
    if status != 403:
        return False
    return headers.get("x-ratelimit-remaining") == "0" or b"rate limit" in body.lower()


def _rate_limit_wait(headers: Mapping[str, str], attempt: int, clock: Callable[[], float]) -> float:
    retry_after = headers.get("retry-after")
    if retry_after:
        try:
            return float(max(1.0, float(retry_after)))
        except ValueError:
            pass
    remaining = headers.get("x-ratelimit-remaining")
    reset = headers.get("x-ratelimit-reset")
    if remaining == "0" and reset:
        try:
            return float(max(1, math.ceil(int(reset) - clock())))
        except ValueError:
            pass
    # Secondary rate limit without guidance: bounded exponential backoff.
    return float(min(5 * attempt, 15))


def resolve_token(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None


def discord_invite_code(invite_url: Any) -> str | None:
    """Return the invite code from a supported Discord invite URL, or None."""
    if not isinstance(invite_url, str):
        return None
    match = DISCORD_INVITE_RE.match(invite_url)
    return match.group(1) if match else None


def _discord_unavailable(reason: str, http_status: int | None = None) -> dict[str, Any]:
    state: dict[str, Any] = {"status": "unavailable", "reason": reason}
    if http_status is not None:
        state["http_status"] = int(http_status)
    return state


def normalize_discord_state(value: Any) -> dict[str, Any]:
    """Coerce stored/foreign Discord community data into the canonical shape."""
    if isinstance(value, Mapping) and value.get("status") == "ok":
        members, online = value.get("members"), value.get("online")
        if is_int(members) and is_int(online) and members >= 0 and online >= 0:
            return {"status": "ok", "members": members, "online": online}
        return _discord_unavailable("missing_counts")
    if isinstance(value, Mapping) and value.get("status") == "unavailable":
        reason = value.get("reason")
        if not isinstance(reason, str) or not reason:
            reason = "unavailable"
        http_status = value.get("http_status")
        return _discord_unavailable(reason, http_status if is_int(http_status) else None)
    return _discord_unavailable("missing_from_snapshot")


def fetch_discord_community(
    invite_url: str,
    *,
    transport: Callable[[str, dict[str, str], float], tuple[int | None, dict[str, str], bytes]] | None = None,
    timeout: float = DISCORD_TIMEOUT,
    sleep: Callable[[float], None] = time.sleep,
    max_attempts: int = DISCORD_MAX_ATTEMPTS,
) -> dict[str, Any]:
    """Fetch aggregate approximate counts from Discord's public invite endpoint.

    Never raises: any failure returns a canonical ``unavailable`` state so the
    showcase can render an explicit neutral fallback. Only the invite code and
    aggregate counts are used; no member-level data is requested or stored.
    """
    code = discord_invite_code(invite_url)
    if code is None:
        return _discord_unavailable("invalid_invite")
    url = f"{DISCORD_API_ROOT}/invites/{quote(code, safe='')}?with_counts=true"
    send = transport or _default_transport
    # Deliberately no Authorization header: never send GitHub credentials to Discord.
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}

    last_reason = "network_error"
    for attempt in range(1, max_attempts + 1):
        try:
            status, _response_headers, body = send(url, headers, timeout)
        except Exception as exc:  # transport failures must never break generation
            detail = str(exc).lower()
            last_reason = "timeout" if "timed out" in detail or "timeout" in detail else "network_error"
            if attempt < max_attempts:
                sleep(1.0)
                continue
            return _discord_unavailable(last_reason)

        if status is None:
            detail = body.decode("utf-8", "replace").lower()
            last_reason = "timeout" if "timed out" in detail or "timeout" in detail else "network_error"
            if attempt < max_attempts:
                sleep(1.0)
                continue
            return _discord_unavailable(last_reason)

        if status == 429 or status >= 500:
            last_reason = "http_error"
            if attempt < max_attempts:
                sleep(1.0)
                continue
            return _discord_unavailable("http_error", status)

        if status != 200:
            return _discord_unavailable("http_error", status)

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _discord_unavailable("invalid_json")
        if not isinstance(payload, Mapping):
            return _discord_unavailable("invalid_json")

        members = payload.get("approximate_member_count")
        online = payload.get("approximate_presence_count")
        if not (is_int(members) and is_int(online) and members >= 0 and online >= 0):
            return _discord_unavailable("missing_counts")
        return {"status": "ok", "members": members, "online": online}
    return _discord_unavailable(last_reason)


def repo_key(project: Mapping[str, Any]) -> str:
    return f"{project['owner']}/{project['name']}"


def normalize_repository(key: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """Reduce a GitHub repository payload to the stable fields used by the showcase."""
    if not isinstance(data, Mapping):
        raise MetadataError(f"Unexpected GitHub API payload for {key}: expected an object")
    stars = data.get("stargazers_count")
    forks = data.get("forks_count")
    if not is_int(stars) or not is_int(forks):
        raise MetadataError(f"Unexpected GitHub API payload for {key}: stars/forks are not integers")
    license_obj = data.get("license")
    spdx: str | None = None
    if isinstance(license_obj, Mapping):
        raw_spdx = license_obj.get("spdx_id")
        if isinstance(raw_spdx, str) and raw_spdx and raw_spdx != "NOASSERTION":
            spdx = raw_spdx
        elif raw_spdx == "NOASSERTION":
            spdx = "NOASSERTION"
    owner = data.get("owner") if isinstance(data.get("owner"), Mapping) else {}
    parent = data.get("parent") if isinstance(data.get("parent"), Mapping) else None
    language = data.get("language")
    pushed_at = data.get("pushed_at")
    return {
        "status": "ok",
        "full_name": data.get("full_name") if isinstance(data.get("full_name"), str) else None,
        "owner_login": owner.get("login") if isinstance(owner.get("login"), str) else None,
        "owner_type": owner.get("type") if isinstance(owner.get("type"), str) else None,
        "url": data.get("html_url") if isinstance(data.get("html_url"), str) else None,
        "language": language if isinstance(language, str) and language else None,
        "language_source": "repository" if isinstance(language, str) and language else None,
        "stars": stars,
        "forks": forks,
        "license": spdx,
        "pushed_at": pushed_at if isinstance(pushed_at, str) else None,
        "archived": bool(data.get("archived", False)),
        "fork": bool(data.get("fork", False)),
        "parent": parent.get("full_name") if parent and isinstance(parent.get("full_name"), str) else None,
        "default_branch": data.get("default_branch") if isinstance(data.get("default_branch"), str) else None,
    }


def fetch_snapshot(projects: Iterable[Mapping[str, Any]], client: GitHubClient) -> dict[str, Any]:
    """Fetch metadata for each unique repository once, in catalog order."""
    keys: list[str] = []
    seen: set[str] = set()
    for project in projects:
        key = repo_key(project)
        if key not in seen:
            seen.add(key)
            keys.append(key)

    repos: dict[str, Any] = {}
    for key in sorted(keys):
        owner, name = key.split("/", 1)
        path = f"/repos/{quote(owner, safe='')}/{quote(name, safe='')}"
        status, payload = client.get(path)
        if status in (404, 410, 451):
            reason = {404: "not_found", 410: "gone", 451: "unavailable_for_legal_reasons"}[status]
            repos[key] = {"status": "unavailable", "http_status": status, "reason": reason}
            print(f"warning: {key}: repository is unavailable to the public GitHub API (HTTP {status})", file=sys.stderr)
            continue
        if status != 200:
            message = payload.get("message") if isinstance(payload, Mapping) else None
            raise MetadataError(f"Unexpected GitHub API status {status} for {key}: {message or 'no message'}")
        meta = normalize_repository(key, payload)
        if meta["language"] is None:
            # Forks and some repositories expose no `language` field but do expose
            # byte counts from /languages. Use the largest language as a fallback.
            extra = client.get_optional(f"{path}/languages")
            if extra is not None and extra[0] == 200 and isinstance(extra[1], Mapping) and extra[1]:
                ranked = sorted(
                    ((str(lang), int(size)) for lang, size in extra[1].items() if isinstance(size, (int, float))),
                    key=lambda item: (-item[1], item[0]),
                )
                if ranked:
                    meta["language"] = ranked[0][0]
                    meta["language_source"] = "languages"
        repos[key] = meta
    return {"version": SNAPSHOT_VERSION, "repos": repos}


def load_snapshot_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ShowcaseError(
            f"Offline mode needs a metadata snapshot, but {path} does not exist. "
            "Run once without --offline to fetch metadata."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ShowcaseError(f"Could not read metadata snapshot {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != SNAPSHOT_VERSION or not isinstance(data.get("repos"), dict):
        raise ShowcaseError(f"Metadata snapshot {path} has an unsupported or invalid format")
    return data


def snapshot_for_offline(snapshot: Mapping[str, Any], projects: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    repos: dict[str, Any] = {}
    stored = snapshot.get("repos", {})
    for project in projects:
        key = repo_key(project)
        entry = stored.get(key)
        if isinstance(entry, Mapping) and entry.get("status") in ("ok", "unavailable"):
            repos[key] = dict(entry)
        else:
            repos[key] = {"status": "unavailable", "http_status": None, "reason": "missing_from_snapshot"}
            print(f"warning: {key}: no entry in the metadata snapshot; treating as unavailable", file=sys.stderr)
    return {
        "version": SNAPSHOT_VERSION,
        "repos": {key: repos[key] for key in sorted(repos)},
        "discord": normalize_discord_state(snapshot.get("discord")),
    }


def validate_against_metadata(
    catalog: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    errors: list[str],
    warnings: list[str],
) -> None:
    """Cross-check editorial ownership/upstream claims with retrieved metadata."""
    repos = snapshot.get("repos", {})
    expected_types = {
        "organization": "Organization",
        "personal": "User",
        "external-user": "User",
        "external-org": "Organization",
    }
    for project in catalog["projects"]:
        key = repo_key(project)
        meta = repos.get(key)
        if not isinstance(meta, Mapping) or meta.get("status") != "ok":
            if isinstance(meta, Mapping) and meta.get("status") == "unavailable":
                http = meta.get("http_status")
                suffix = f" (HTTP {http})" if http else ""
                warnings.append(f"{key}: metadata unavailable{suffix}; card generated with placeholder values")
            continue
        if meta.get("full_name") != key:
            errors.append(
                f"{key}: GitHub reports the canonical repository name as {meta.get('full_name')!r}; "
                "update owner/name/url casing in the catalog"
            )
        if meta.get("owner_type") != expected_types[project["ownership"]]:
            errors.append(
                f"{key}: ownership '{project['ownership']}' expects GitHub owner type "
                f"{expected_types[project['ownership']]}, but the API reports {meta.get('owner_type')!r}"
            )
        upstream = project.get("upstream")
        if upstream:
            if not meta.get("fork"):
                errors.append(
                    f"{key}: catalog declares upstream '{upstream}', but GitHub reports this repository is not a fork"
                )
            elif (meta.get("parent") or "").lower() != upstream.lower():
                errors.append(
                    f"{key}: catalog declares upstream '{upstream}', but GitHub reports parent "
                    f"'{meta.get('parent')}'"
                )
        elif meta.get("fork") and project["ownership"] in ("organization", "personal"):
            warnings.append(
                f"{key}: repository is a fork of {meta.get('parent')} but no 'upstream' is declared in the catalog"
            )


# --------------------------------------------------------------------------- #
# SVG helpers
# --------------------------------------------------------------------------- #


def text_el(
    x: float,
    y: float,
    content_markup: str,
    size: float,
    fill: str,
    *,
    weight: str | None = None,
    anchor: str | None = None,
    mono: bool = False,
    ls: float | None = None,
    opacity: float | None = None,
) -> str:
    attrs = [f'x="{num(x)}"', f'y="{num(y)}"', f'font-size="{num(size)}"', f'fill="{esc(fill)}"']
    if weight:
        attrs.append(f'font-weight="{weight}"')
    if anchor:
        attrs.append(f'text-anchor="{anchor}"')
    if mono:
        attrs.append(f'font-family="{FONT_MONO}"')
    if ls is not None:
        attrs.append(f'letter-spacing="{num(ls)}"')
    if opacity is not None:
        attrs.append(f'opacity="{num(opacity)}"')
    return f'<text {" ".join(attrs)}>{content_markup}</text>'


def _star_points(cx: float, cy: float, outer: float, inner: float) -> str:
    points = []
    for i in range(10):
        radius = outer if i % 2 == 0 else inner
        angle = -math.pi / 2 + i * math.pi / 5
        points.append(f"{num(round(cx + radius * math.cos(angle), 2))},{num(round(cy + radius * math.sin(angle), 2))}")
    return " ".join(points)


def _fork_icon(cx: float, cy: float, colour: str) -> str:
    return (
        f'<g fill="none" stroke="{colour}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        f'<circle cx="{num(cx - 3.8)}" cy="{num(cy - 3.4)}" r="1.65"/>'
        f'<circle cx="{num(cx + 3.8)}" cy="{num(cy - 3.4)}" r="1.65"/>'
        f'<circle cx="{num(cx)}" cy="{num(cy + 3.8)}" r="1.65"/>'
        f'<path d="M{num(cx - 3.8)} {num(cy - 1.75)}V{num(cy - 0.4)}Q{num(cx - 3.8)} {num(cy + 1.0)} {num(cx - 2.3)} {num(cy + 1.0)}'
        f'H{num(cx + 2.3)}Q{num(cx + 3.8)} {num(cy + 1.0)} {num(cx + 3.8)} {num(cy - 0.4)}V{num(cy - 1.75)}"/>'
        f'<path d="M{num(cx)} {num(cy + 1.0)}V{num(cy + 2.15)}"/></g>'
    )


def _pattern_def(motif: str, pal: Mapping[str, str], accent: str) -> str:
    if motif == "grid":
        return (
            '<pattern id="motif" width="28" height="28" patternUnits="userSpaceOnUse">'
            f'<path d="M28 0H0V28" fill="none" stroke="{pal["pattern"]}" '
            f'stroke-opacity="{pal["pattern_opacity"]}" stroke-width="1"/></pattern>'
        )
    if motif == "dots":
        return (
            '<pattern id="motif" width="22" height="22" patternUnits="userSpaceOnUse">'
            f'<circle cx="3" cy="3" r="1.2" fill="{pal["pattern"]}" fill-opacity="{pal["dots_opacity"]}"/></pattern>'
        )
    if motif == "circuit":
        return (
            '<pattern id="motif" width="72" height="72" patternUnits="userSpaceOnUse" fill="none" '
            f'stroke="{accent}" stroke-opacity="{pal["circuit_opacity"]}" stroke-width="1.3" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M0 18H26V44H52V72"/>'
            '<path d="M46 0V10H72"/>'
            '<path d="M72 58H62V72"/>'
            '<circle cx="26" cy="18" r="2.4"/>'
            '<circle cx="52" cy="44" r="2.4"/>'
            '<circle cx="62" cy="58" r="2.4"/>'
            '</pattern>'
        )
    return ""


def _project_reference(project: Mapping[str, Any]) -> str:
    """Native Markdown link to a project, with an explicit upstream link for forks."""
    label = _md_cell(project.get("displayName") or project["name"])
    link = f"[{label}]({project['url']})"
    upstream = project.get("upstream")
    if upstream:
        link += f" (upstream: [{_md_cell(upstream)}](https://github.com/{upstream}))"
    return link


def _upstream_attribution(projects: Iterable[Mapping[str, Any]]) -> str:
    """Native Markdown paragraph pairing every fork repository with its original upstream."""
    forks = [p for p in projects if p.get("upstream")]
    if not forks:
        return ""
    label = "organization-owned forks" if all(p["ownership"] == "organization" for p in forks) else "forks"
    pairs = ", ".join(_project_reference(project) for project in forks)
    return (
        f"**Upstream sources:** {label} in this showcase and their original repositories — {pairs}."
    )


def _ownership_legend(catalog: Mapping[str, Any], ownerships: Iterable[str]) -> str:
    org = catalog["organization"]
    order = ["organization", "personal", "external-user", "external-org"]
    present = set(ownerships)
    texts: list[str] = []
    if "organization" in present:
        texts.append(f"<strong>ORG-OWNED</strong> = repository owned by {esc(org['login'])}")
    if "personal" in present:
        texts.append(f"<strong>PERSONAL</strong> = repository owned by {esc(org['maintainer'])}")
    if present & {"external-user", "external-org"}:
        texts.append(f"<strong>EXTERNAL</strong> = repository owned by its original owner, not by {esc(org['login'])}")
    return " &nbsp;·&nbsp; ".join(texts)


def _ownership_sentence(project: Mapping[str, Any]) -> str:
    ownership = project["ownership"]
    if ownership == "organization":
        return f"Owned by {project['owner']}"
    if ownership == "personal":
        return f"Independent project by {project['owner']}"
    return f"Owned by {project['owner']}"


# --------------------------------------------------------------------------- #
# Card rendering
# --------------------------------------------------------------------------- #


def _load_image_data_uri(root: Path, relative: str) -> str:
    path = (root / relative).resolve()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}[
        path.suffix.lower()
    ]
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def render_card(
    project: Mapping[str, Any],
    meta: Mapping[str, Any],
    category: Mapping[str, Any],
    theme_name: str,
    image_data_uri: str | None = None,
) -> str:
    """Render one self-contained repository card (600 px wide viewBox)."""
    featured = bool(project["featured"])
    s = CARD_SIZES[featured]
    pal = THEMES[theme_name]
    pres = project.get("presentation") or {}
    accent = ACCENTS[pres.get("accent", "pink")][0 if theme_name == "dark" else 1]
    amber = ACCENTS["amber"][0 if theme_name == "dark" else 1]
    motif = pres.get("motif", "grid")
    width = CARD_WIDTH
    pad = int(s["pad"])
    right = width - pad

    title = project.get("displayName") or project["name"]
    owner, repo_name = project["owner"], project["name"]
    ownership = project["ownership"]
    ok = meta.get("status") == "ok"
    dy = IMAGE_STRIP_HEIGHT if image_data_uri else 0

    elements: list[str] = []

    # --- ownership pill + category
    pill_h = int(s["pill_h"])
    pill_font = float(s["pill_font"])
    ownership_style = OWNERSHIP[ownership]
    pill_w = estimate_text_width(ownership_style["pill"], pill_font, "bold", letter_spacing=1.0) + 24
    top = float(s["top"]) + dy
    elements.append(
        f'<rect x="{num(pad)}" y="{num(top)}" width="{num(pill_w)}" height="{num(pill_h)}" '
        f'rx="{num(pill_h / 2)}" fill="{ownership_style["bg"]}"/>'
    )
    elements.append(
        text_el(pad + pill_w / 2, top + pill_h / 2 + pill_font * 0.36, esc(ownership_style["pill"]),
                pill_font, ownership_style["fg"], weight="800", anchor="middle", ls=1.0)
    )
    elements.append(
        text_el(right, top + pill_h / 2 + pill_font * 0.34, esc(str(category["title"]).upper()),
                pill_font, pal["faint"], anchor="end", mono=True, ls=1.1)
    )

    # --- title + monogram tile
    tile = int(s["tile"])
    max_title_w = width - 2 * pad - tile - 18
    title_size = float(s["title_font"])
    while title_size > float(s["title_min"]) and estimate_text_width(title, title_size, "750", letter_spacing=-0.3) > max_title_w:
        title_size -= 1
    title_text = ellipsize(title, max_title_w, title_size, "750", letter_spacing=-0.3)
    title_y = float(s["title_y"]) + dy
    elements.append(text_el(pad, title_y, esc(title_text), title_size, pal["text_strong"], weight="750", ls=-0.3))

    tx, ty = right - tile, float(s["tile_y"]) + dy
    monogram = str(pres.get("monogram") or derive_monogram(title))
    mono_size = 20.0 if featured else 16.0
    if len(monogram) >= 3:
        mono_size -= 4.0
    elif len(monogram) == 1:
        mono_size += 3.0
    elements.append(
        f'<rect x="{num(tx)}" y="{num(ty)}" width="{tile}" height="{tile}" rx="13" fill="{accent}" '
        f'fill-opacity="0.14" stroke="{accent}" stroke-opacity="0.6" stroke-width="1.2"/>'
    )
    elements.append(
        text_el(tx + tile / 2, ty + tile / 2 + mono_size * 0.36, esc(monogram), mono_size, accent,
                weight="800", anchor="middle", ls=0.4)
    )

    # --- repository path line (editorial upstream note + automatic archive flag)
    path_y = title_y + float(s["path_dy"])
    path_font = float(s["path_font"])
    base_plain = f"github.com/{owner}/{repo_name}"
    max_path_w = width - 2 * pad - tile - 12
    suffix_parts: list[str] = []
    suffix_colour = pal["faint"]
    if project.get("upstream"):
        suffix_parts.append(f"fork of {project['upstream']}")
    if not ok:
        http = meta.get("http_status")
        suffix_parts = [f"metadata unavailable{f' (HTTP {http})' if http else ''}"]
        suffix_colour = amber
    elif meta.get("archived"):
        suffix_parts.append("archived")
        suffix_colour = amber
    suffix = "  ·  ".join(suffix_parts)
    separator = "  ·  "
    if suffix:
        base_w = estimate_text_width(base_plain, path_font, mono=True)
        sep_w = estimate_text_width(separator, path_font, mono=True)
        suffix = ellipsize(suffix, max_path_w - base_w - sep_w, path_font, mono=True)
    path_markup = (
        f'<tspan fill="{pal["faint"]}">github.com/</tspan>'
        f'<tspan fill="{pal["text"]}">{esc(owner)}/{esc(repo_name)}</tspan>'
    )
    if suffix:
        path_markup += f'<tspan fill="{suffix_colour}">{esc(separator + suffix)}</tspan>'
    elements.append(
        f'<text x="{num(pad)}" y="{num(path_y)}" font-family="{FONT_MONO}" font-size="{num(path_font)}" '
        f'font-weight="500">{path_markup}</text>'
    )

    # --- description
    desc_font = float(s["desc_font"])
    desc_lines = wrap_text(project["description"], width - 2 * pad, desc_font, int(s["desc_lines"]))
    desc_first_y = path_y + float(s["desc_dy"])
    desc_last_y = desc_first_y
    for i, line in enumerate(desc_lines):
        y = desc_first_y + i * float(s["desc_lh"])
        elements.append(text_el(pad, y, esc(line), desc_font, pal["muted"]))
        desc_last_y = y

    # --- editorial labels
    labels = project.get("labels") or []
    label_h = int(s["label_h"])
    label_font = float(s["label_font"])
    label_top = desc_last_y + float(s["label_top_gap"])
    cursor = float(pad)
    chip_elements: list[str] = []
    for label in labels:
        chip_w = estimate_text_width(label, label_font, "600", letter_spacing=0.3) + 20
        if cursor + chip_w > right:
            break
        chip_elements.append(
            f'<rect x="{num(cursor)}" y="{num(label_top)}" width="{num(chip_w)}" height="{label_h}" '
            f'rx="{num(label_h / 2)}" fill="{pal["strip"]}" stroke="{pal["divider"]}" stroke-width="1"/>'
        )
        chip_elements.append(
            text_el(cursor + 10, label_top + label_h / 2 + label_font * 0.36, esc(label), label_font,
                    pal["text"], weight="600", ls=0.3)
        )
        cursor += chip_w + 7
    if chip_elements:
        elements.extend(chip_elements)
        anchor_y = label_top + label_h
    else:
        anchor_y = desc_last_y

    # --- automatic metadata strip (visually separated from editorial data)
    strip_top = anchor_y + float(s["strip_gap"])
    strip_h = int(s["strip_h"])
    strip_left = float(pad)
    strip_w = float(width - 2 * pad)
    elements.append(
        f'<rect x="{num(strip_left)}" y="{num(strip_top)}" width="{num(strip_w)}" height="{strip_h}" rx="10" '
        f'fill="{pal["strip"]}" stroke="{pal["strip_border"]}" stroke-width="1"/>'
    )
    cap_font = float(s["cap_font"])
    val_font = float(s["val_font"])
    capt_y = strip_top + float(s["strip_capt_dy"])
    val_y = capt_y + float(s["strip_val_dy"])
    bounds = [strip_left + strip_w * b / CELL_BOUNDS[-1] for b in CELL_BOUNDS]
    for i, caption in enumerate(("LANGUAGE", "STARS", "FORKS", "LICENSE", "UPDATED")):
        elements.append(text_el(bounds[i] + 12, capt_y, caption, cap_font, pal["faint"], weight="600", mono=True, ls=1.0))
        if i > 0:
            elements.append(
                f'<line x1="{num(bounds[i])}" y1="{num(strip_top + 10)}" x2="{num(bounds[i])}" '
                f'y2="{num(strip_top + strip_h - 10)}" stroke="{pal["divider"]}" stroke-width="1"/>'
            )

    def usable(i: int) -> float:
        return (bounds[i + 1] - bounds[i]) - 24

    value_fill = pal["text"] if ok else pal["faint"]
    language = meta.get("language") if ok else None
    if ok and isinstance(language, str) and language:
        lang_text = ellipsize(language, usable(0) - 14, val_font, "600")
        dot_colour = LANGUAGE_COLORS.get(language, accent)
        elements.append(f'<circle cx="{num(bounds[0] + 16)}" cy="{num(val_y - 4.3)}" r="3.4" fill="{dot_colour}"/>')
        elements.append(text_el(bounds[0] + 26, val_y, esc(lang_text), val_font, pal["text"], weight="600"))
    else:
        elements.append(text_el(bounds[0] + 12, val_y, "—", val_font, pal["faint"], weight="600"))

    icon_colour = pal["muted"] if ok else pal["faint"]
    stars_text = str(meta.get("stars")) if ok else "—"
    forks_text = str(meta.get("forks")) if ok else "—"
    license_text = format_license(meta.get("license")) if ok else "—"
    updated_text = format_date(meta.get("pushed_at")) if ok else "—"

    elements.append(
        f'<polygon points="{_star_points(bounds[1] + 17, val_y - 4.3, 5.0, 2.15)}" fill="{icon_colour}"/>'
    )
    elements.append(text_el(bounds[1] + 27, val_y, esc(ellipsize(stars_text, usable(1) - 16, val_font, "600")),
                            val_font, value_fill, weight="600"))
    elements.append(_fork_icon(bounds[2] + 17, val_y - 4.3, icon_colour))
    elements.append(text_el(bounds[2] + 27, val_y, esc(ellipsize(forks_text, usable(2) - 16, val_font, "600")),
                            val_font, value_fill, weight="600"))
    elements.append(text_el(bounds[3] + 12, val_y, esc(ellipsize(license_text, usable(3), val_font, "600")),
                            val_font, value_fill, weight="600"))
    elements.append(text_el(bounds[4] + 12, val_y, esc(ellipsize(updated_text, usable(4), val_font, "600")),
                            val_font, value_fill, weight="600"))

    tag_text = "AUTO · GITHUB"
    tag_font = cap_font - 0.6
    tag_w = estimate_text_width(tag_text, tag_font, "600", mono=True, letter_spacing=0.9) + 18
    tag_h = 17.0
    tag_x = strip_left + strip_w - tag_w - 14
    elements.append(
        f'<rect x="{num(tag_x)}" y="{num(strip_top - tag_h / 2)}" width="{num(tag_w)}" height="{num(tag_h)}" '
        f'rx="{num(tag_h / 2)}" fill="{pal["tag_bg"]}" stroke="{pal["divider"]}" stroke-width="1"/>'
    )
    elements.append(
        text_el(tag_x + tag_w / 2, strip_top + tag_font * 0.36, esc(tag_text), tag_font, pal["faint"],
                weight="600", anchor="middle", mono=True, ls=0.9)
    )

    strip_bottom = strip_top + strip_h
    if s["footer"]:
        foot_y = strip_bottom + 23
        elements.append(text_el(pad, foot_y, esc(_ownership_sentence(project).upper()), cap_font + 1.6,
                                pal["faint"], weight="600", mono=True, ls=0.9))
        cta = "CHECK REPOSITORY →" if not ok else "VIEW REPOSITORY →"
        elements.append(text_el(right, foot_y, cta, cap_font + 2.0, accent, weight="700", anchor="end", ls=1.0))
        height = int(math.ceil(foot_y + 18))
    else:
        height = int(math.ceil(strip_bottom + float(s["bottom"])))

    # --- assemble document
    defs = [
        f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{pal["bg_a"]}"/><stop offset="1" stop-color="{pal["bg_b"]}"/></linearGradient>',
        f'<radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">'
        f'<stop offset="0" stop-color="{accent}" stop-opacity="{pal["glow_opacity"]}"/>'
        f'<stop offset="1" stop-color="{accent}" stop-opacity="0"/></radialGradient>',
        f'<linearGradient id="rail" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{accent}"/><stop offset="0.5" stop-color="{accent}" stop-opacity="0.6"/>'
        f'<stop offset="1" stop-color="{accent}" stop-opacity="0.1"/></linearGradient>',
        f'<clipPath id="clip"><rect width="{width}" height="{height}" rx="18"/></clipPath>',
    ]
    if motif != "plain":
        defs.append(_pattern_def(motif, pal, accent))
    if image_data_uri:
        defs.append(
            f'<linearGradient id="imgFade" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0.35" stop-color="{pal["bg_a"]}" stop-opacity="0"/>'
            f'<stop offset="1" stop-color="{pal["bg_a"]}" stop-opacity="0.94"/></linearGradient>'
        )

    body: list[str] = ['<g clip-path="url(#clip)">']
    body.append(f'<rect width="{width}" height="{height}" fill="url(#bg)"/>')
    if motif != "plain":
        body.append(f'<rect width="{width}" height="{height}" fill="url(#motif)"/>')
    body.append(f'<ellipse cx="{width - 30}" cy="0" rx="300" ry="210" fill="url(#glow)"/>')
    if image_data_uri:
        body.append(
            f'<image href="{image_data_uri}" x="0" y="0" width="{width}" height="{IMAGE_STRIP_HEIGHT}" '
            'preserveAspectRatio="xMidYMid slice"/>'
        )
        body.append(f'<rect x="0" y="0" width="{width}" height="{IMAGE_STRIP_HEIGHT}" fill="url(#imgFade)"/>')
        body.append(
            f'<line x1="0" y1="{IMAGE_STRIP_HEIGHT}" x2="{width}" y2="{IMAGE_STRIP_HEIGHT}" '
            f'stroke="{pal["divider"]}" stroke-width="1"/>'
        )
    body.append(f'<rect x="0" y="0" width="4" height="{height}" fill="url(#rail)"/>')
    body.extend(elements)
    body.append('</g>')
    body.append(
        f'<rect x="0.75" y="0.75" width="{num(width - 1.5)}" height="{num(height - 1.5)}" rx="17.25" '
        f'fill="none" stroke="{pal["border"]}" stroke-width="1.5"/>'
    )

    title_attr = f"{title} — {owner}/{repo_name}"
    if ok:
        meta_summary = (
            f"GitHub metadata: language {language or 'not reported'}, {meta.get('stars')} stars, "
            f"{meta.get('forks')} forks, license {format_license(meta.get('license'))}, "
            f"last push {format_date(meta.get('pushed_at'))}."
        )
    else:
        meta_summary = "GitHub metadata is currently unavailable."
    desc_attr = (
        f"{ownership_style['pill']} project in the {category['title']} category. {project['description']} "
        f"{meta_summary}"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="card-title card-desc" '
        f'font-family="{FONT_SANS}">\n'
        f'  <title id="card-title">{esc(title_attr)}</title>\n'
        f'  <desc id="card-desc">{esc(desc_attr)}</desc>\n'
        '  <defs>\n' + "\n".join(f"    {d}" for d in defs) + "\n  </defs>\n"
        + "\n".join(f"  {line}" for line in body) + "\n</svg>\n"
    )


# --------------------------------------------------------------------------- #
# Branding banner + overview strip
# --------------------------------------------------------------------------- #


def render_banner(theme_name: str) -> str:
    """Render the organization hero banner (1200 × 300 SVG)."""
    p = BANNER_THEMES[theme_name]
    w, h = 1200, 300
    terminal = (
        f'<rect x="792" y="58" width="344" height="184" rx="16" fill="{p["window"]}" '
        f'stroke="{p["window_stroke"]}" stroke-width="1.5"/>'
        f'<circle cx="818" cy="82" r="4.5" fill="{p["accent"]}"/>'
        f'<circle cx="836" cy="82" r="4.5" fill="{p["green"]}"/>'
        f'<circle cx="854" cy="82" r="4.5" fill="{p["faint"]}" fill-opacity="0.55"/>'
        f'<text x="876" y="86" font-family="{FONT_MONO}" font-size="10.5" fill="{p["window_faint"]}" '
        'letter-spacing="0.6">dev-vern — shell</text>'
        f'<line x1="810" y1="100" x2="1118" y2="100" stroke="{p["window_stroke"]}" stroke-width="1"/>'
        f'<text x="818" y="128" font-family="{FONT_MONO}" font-size="13.5" font-weight="500">'
        f'<tspan fill="{p["accent"]}">$</tspan><tspan fill="{p["window_text"]}"> whoami</tspan></text>'
        f'<text x="818" y="149" font-family="{FONT_MONO}" font-size="13.5" fill="{p["window_faint"]}">dev-vern</text>'
        f'<text x="818" y="177" font-family="{FONT_MONO}" font-size="13.5" font-weight="500">'
        f'<tspan fill="{p["accent"]}">$</tspan><tspan fill="{p["window_text"]}"> cat motto</tspan></text>'
        f'<text x="818" y="198" font-family="{FONT_MONO}" font-size="13.5" fill="{p["window_text"]}">'
        f'Learn <tspan fill="{p["accent"]}">→</tspan> Explore <tspan fill="{p["accent"]}">→</tspan> Build</text>'
        f'<rect x="1018" y="186" width="8" height="14" rx="2" fill="{p["accent"]}"/>'
    )
    circuits = (
        '<g fill="none" stroke-width="1.5" opacity="0.4">'
        f'<path d="M706 0V28H756V64H716" stroke="{p["green"]}"/>'
        f'<path d="M1180 270H1132V250H1064V226H1010" stroke="{p["accent"]}"/>'
        f'<path d="M1168 0V18H1140V40H1200" stroke="{p["accent"]}"/>'
        f'<path d="M742 300V276H770" stroke="{p["accent"]}"/>'
        f'<circle cx="716" cy="64" r="3" fill="{p["green"]}" stroke="none"/>'
        f'<circle cx="1010" cy="226" r="3" fill="{p["accent"]}" stroke="none"/>'
        f'<circle cx="1140" cy="40" r="3" fill="{p["accent"]}" stroke="none"/>'
        '</g>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
        'aria-labelledby="banner-title banner-desc" font-family="' + FONT_SANS + '">\n'
        '  <title id="banner-title">VΞRN — DEV-VERN organization profile</title>\n'
        '  <desc id="banner-desc">Technical banner with the VΞRN wordmark, pink Xi glyph and a terminal window '
        'showing the commands whoami and cat motto, answered with dev-vern and Learn → Explore → Build.</desc>\n'
        '  <defs>\n'
        f'    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p["bg0"]}"/>'
        f'<stop offset="0.55" stop-color="{p["bg1"]}"/><stop offset="1" stop-color="{p["bg2"]}"/></linearGradient>\n'
        f'    <linearGradient id="accentLine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{p["accent"]}"/>'
        f'<stop offset="0.55" stop-color="{p["accent"]}"/><stop offset="1" stop-color="{p["green"]}"/></linearGradient>\n'
        f'    <radialGradient id="pinkGlow"><stop stop-color="{p["accent"]}" stop-opacity="0.20"/>'
        f'<stop offset="1" stop-color="{p["accent"]}" stop-opacity="0"/></radialGradient>\n'
        f'    <radialGradient id="greenGlow"><stop stop-color="{p["green"]}" stop-opacity="0.16"/>'
        f'<stop offset="1" stop-color="{p["green"]}" stop-opacity="0"/></radialGradient>\n'
        f'    <pattern id="grid" width="34" height="34" patternUnits="userSpaceOnUse"><path d="M34 0H0V34" '
        f'fill="none" stroke="{p["grid"]}" stroke-opacity="{p["grid_opacity"]}" stroke-width="1"/></pattern>\n'
        f'    <clipPath id="frame"><rect width="{w}" height="{h}" rx="22"/></clipPath>\n'
        '  </defs>\n'
        '  <g clip-path="url(#frame)">\n'
        f'    <rect width="{w}" height="{h}" fill="url(#bg)"/>\n'
        f'    <rect width="{w}" height="{h}" fill="url(#grid)"/>\n'
        '    <ellipse cx="180" cy="70" rx="360" ry="260" fill="url(#pinkGlow)"/>\n'
        '    <ellipse cx="1080" cy="270" rx="310" ry="230" fill="url(#greenGlow)"/>\n'
        f'    {circuits}\n'
        f'    <rect x="64" y="56" width="44" height="4" rx="2" fill="url(#accentLine)"/>\n'
        f'    <text x="122" y="64" font-family="{FONT_MONO}" font-size="12.5" font-weight="600" fill="{p["muted"]}" '
        'letter-spacing="2.4">DEV-VERN  //  ORGANIZATION PROFILE</text>\n'
        f'    <text x="60" y="182" font-size="114" font-weight="800" letter-spacing="1" fill="{p["text"]}">'
        f'&gt;V<tspan fill="{p["accent"]}">Ξ</tspan>RN</text>\n'
        f'    <text x="64" y="224" font-size="20" font-weight="500" fill="{p["body"]}">'
        'Open-source systems, local AI and developer tools.</text>\n'
        f'    <text x="64" y="256" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" fill="{p["faint"]}" '
        'letter-spacing="2.2">KNOWLEDGE  /  LOCAL INFERENCE  /  DESKTOP  /  DEVELOPER TOOLS</text>\n'
        f'    <rect x="64" y="274" width="1072" height="2.5" rx="1.25" fill="url(#accentLine)" opacity="0.9"/>\n'
        f'    {terminal}\n'
        '  </g>\n'
        f'  <rect x="0.75" y="0.75" width="{num(w - 1.5)}" height="{num(h - 1.5)}" rx="21.25" fill="none" '
        f'stroke="{p["border"]}" stroke-opacity="{p["border_opacity"]}" stroke-width="1.5"/>\n'
        '</svg>\n'
    )


def render_overview(stats: Mapping[str, int], theme_name: str) -> str:
    """Render the generated overview strip (1200 × 124 SVG)."""
    pal = THEMES[theme_name]
    w, h = 1200, 124
    pink = ACCENTS["pink"][0 if theme_name == "dark" else 1]
    green = ACCENTS["green"][0 if theme_name == "dark" else 1]
    cells = [
        (stats["projects"], "CATALOGUED PROJECTS", pink),
        (stats["organization"], "ORGANIZATION-OWNED", pink),
        (stats["independent"], "INDEPENDENTLY OWNED", green),
        (stats["categories"], "ECOSYSTEM CATEGORIES", pal["faint"]),
    ]
    parts = []
    for i, (value, caption, colour) in enumerate(cells):
        x = 36 + i * 300
        parts.append(
            f'<text x="{x}" y="62" font-size="46" font-weight="800" fill="{pal["text_strong"]}" '
            f'letter-spacing="-0.5">{value:02d}</text>'
        )
        parts.append(f'<rect x="{x + 2}" y="79" width="20" height="3" rx="1.5" fill="{colour}"/>')
        parts.append(
            text_el(x + 31, 86, caption, 10.8, pal["muted"], weight="600", mono=True, ls=1.4)
        )
        if i > 0:
            parts.append(
                f'<line x1="{i * 300}" y1="24" x2="{i * 300}" y2="100" stroke="{pal["divider"]}" stroke-width="1"/>'
            )
    alt_desc = (
        f"Ecosystem overview: {stats['projects']} catalogued projects; {stats['organization']} owned by the "
        f"organization; {stats['independent']} independently owned; {stats['categories']} categories."
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
        f'aria-labelledby="overview-title overview-desc" font-family="{FONT_SANS}">\n'
        '  <title id="overview-title">Ecosystem overview</title>\n'
        f'  <desc id="overview-desc">{esc(alt_desc)}</desc>\n'
        '  <defs>\n'
        f'    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{pal["bg_a"]}"/>'
        f'<stop offset="1" stop-color="{pal["bg_b"]}"/></linearGradient>\n'
        f'    <linearGradient id="rail" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{pink}"/>'
        f'<stop offset="1" stop-color="{green}"/></linearGradient>\n'
        f'    <pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" '
        f'fill="none" stroke="{pal["pattern"]}" stroke-opacity="{pal["pattern_opacity"]}" stroke-width="1"/></pattern>\n'
        f'    <clipPath id="frame"><rect width="{w}" height="{h}" rx="18"/></clipPath>\n'
        '  </defs>\n'
        '  <g clip-path="url(#frame)">\n'
        f'    <rect width="{w}" height="{h}" fill="url(#bg)"/>\n'
        f'    <rect width="{w}" height="{h}" fill="url(#grid)"/>\n'
        f'    <rect x="0" y="0" width="4" height="{h}" fill="url(#rail)"/>\n'
        + "\n".join(f"    {p}" for p in parts) + "\n"
        '  </g>\n'
        f'  <rect x="0.75" y="0.75" width="{num(w - 1.5)}" height="{num(h - 1.5)}" rx="17.25" fill="none" '
        f'stroke="{pal["border"]}" stroke-width="1.5"/>\n'
        '</svg>\n'
    )


# --------------------------------------------------------------------------- #
# Discord community widget (self-hosted, flat editorial panel)
# --------------------------------------------------------------------------- #

DISCORD_WIDGET_THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "panel": "#161616",
        "border": "#303030",
        "rule": "#2E2E2E",
        "ink": "#F4F4F2",
        "muted": "#B9B9B5",
        "faint": "#8A8A86",
        "green": "#2DC770",
        "blurple": "#5865F2",
        "violet": "#8B5CF6",
        "icon_from": "#7C5CFF",
        "icon_to": "#5865F2",
    },
    "light": {
        "panel": "#F7F6F3",
        "border": "#D9D8D1",
        "rule": "#D8D7D0",
        "ink": "#1B1B1A",
        "muted": "#55554F",
        "faint": "#6F6F68",
        "green": "#1F9D55",
        "blurple": "#5865F2",
        "violet": "#7C3AED",
        "icon_from": "#7C5CFF",
        "icon_to": "#5865F2",
    },
}


def render_discord_widget(
    discord: Mapping[str, Any],
    config: Mapping[str, Any],
    theme_name: str,
) -> str:
    """Render the VΞRN - NullSec Community Discord server card (1000 × 276 SVG).

    A custom Discord-inspired community server card: a restrained pink → violet
    → blurple accent strip, a server icon tile with an online-status dot, the
    exact server name as headline, prominent presence counts with a green online
    indicator, a blurple "Join Server" action and one discreet note that counts
    are approximate. When counts are unavailable it renders an explicit neutral
    fallback while keeping the invitation fully usable. It never embeds scripts,
    iframes or external resources.
    """
    pal = DISCORD_WIDGET_THEMES[theme_name]
    accent = ACCENTS["pink"][0 if theme_name == "dark" else 1]
    width, height = DISCORD_WIDGET_WIDTH, DISCORD_WIDGET_HEIGHT
    state = normalize_discord_state(discord)
    ok = state["status"] == "ok"
    invite_url = str(config["inviteUrl"])
    display_invite = invite_url.removeprefix("https://")
    server_name = str(config["serverName"])
    green = pal["green"]
    blurple = pal["blurple"]

    elements: list[str] = [
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" fill="{pal["panel"]}"/>',
        f'<rect x="1" y="1" width="{width - 2}" height="7" fill="url(#dw-strip)"/>',
    ]

    # Server icon tile: a custom VΞRN/NullSec mark (not the Discord logo) with a
    # recognizable online-status dot; neutral hollow dot when counts are down.
    elements.append('<rect x="40" y="46" width="88" height="88" rx="22" fill="url(#dw-icon)"/>')
    elements.append('<rect x="41.5" y="47.5" width="85" height="85" rx="20.5" fill="none" '
                    'stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1.5"/>')
    elements.append(text_el(84, 110, "ø", 50, "#FFFFFF", weight="700", anchor="middle"))
    if ok:
        elements.append(f'<circle cx="120" cy="126" r="9.5" fill="{green}" stroke="{pal["panel"]}" stroke-width="4"/>')
    else:
        elements.append(f'<circle cx="120" cy="126" r="9.5" fill="{pal["panel"]}" stroke="{pal["faint"]}" stroke-width="2"/>')

    # VΞRN ecosystem eyebrow + exact Discord server name headline.
    elements.append(f'<rect x="154" y="53" width="18" height="2.5" rx="1.25" fill="{accent}"/>')
    eyebrow = ellipsize(str(config["eyebrow"]).upper(), 500, 11.5, "600", mono=True, letter_spacing=1.8)
    elements.append(text_el(180, 60, esc(eyebrow), 11.5, pal["muted"], weight="600", mono=True, ls=1.8))
    title_size = 40.0
    while title_size > 26 and estimate_text_width(server_name, title_size, "700", letter_spacing=-0.8) > 580:
        title_size -= 2.0
    headline = ellipsize(server_name, 580, title_size, "700", letter_spacing=-0.8)
    elements.append(text_el(154, 104, esc(headline), title_size, pal["ink"], weight="700", ls=-0.8))

    # Community presence: green online indicator + counts, or explicit neutral fallback.
    if ok:
        elements.append(f'<circle cx="160" cy="132" r="5.2" fill="{green}"/>')
        presence_markup = (
            f'<tspan fill="{pal["ink"]}" font-weight="700">{state["online"]:,}</tspan>'
            f'<tspan dx="5" fill="{pal["muted"]}" font-weight="500">online</tspan>'
            f'<tspan dx="12" fill="{pal["faint"]}" font-weight="500">·</tspan>'
            f'<tspan dx="12" fill="{pal["ink"]}" font-weight="700">{state["members"]:,}</tspan>'
            f'<tspan dx="5" fill="{pal["muted"]}" font-weight="500">members</tspan>'
        )
        elements.append(text_el(174, 138, presence_markup, 18, pal["ink"], weight="500"))
        counts_description = (
            f"{state['online']:,} online and {state['members']:,} members "
            "(approximate counts, not real-time)."
        )
    else:
        elements.append(f'<circle cx="160" cy="132" r="4.5" fill="none" stroke="{pal["faint"]}" stroke-width="1.6"/>')
        fallback_line = ellipsize("Community counts temporarily unavailable", 500, 15.5, "500")
        elements.append(text_el(174, 138, esc(fallback_line), 15.5, pal["muted"], weight="500"))
        counts_description = "Approximate community counts are temporarily unavailable."

    message = ellipsize(str(config["message"]), 560, 20, "600", letter_spacing=-0.2)
    elements.append(text_el(154, 172, esc(message), 20, pal["ink"], weight="600", ls=-0.2))
    for index, line in enumerate(wrap_text(str(config["description"]), 560, 14.5, 2)):
        elements.append(text_el(154, 196 + index * 18, esc(line), 14.5, pal["muted"]))

    # Discord-style invitation action: blurple "Join Server" button + invite label.
    cta = ellipsize(str(config["callToAction"]), 164, 17, "700", letter_spacing=-0.1)
    elements.append(f'<rect x="760" y="82" width="200" height="48" rx="12" fill="{blurple}"/>')
    elements.append(
        text_el(860, 111.5, f'{esc(cta)} <tspan dx="8">→</tspan>', 17, "#FFFFFF",
                weight="700", anchor="middle", ls=-0.1)
    )
    elements.append(text_el(860, 152, esc(display_invite), 10.8, pal["muted"], weight="500",
                            anchor="middle", mono=True, ls=0.2))

    # Footer: one discreet approximate-counts note + restrained NullSec heritage mark.
    elements.append(f'<line x1="40" y1="224" x2="960" y2="224" stroke="{pal["rule"]}" stroke-width="1"/>')
    elements.append(text_el(40, 250, "Counts are approximate and may not be real-time.", 12, pal["faint"],
                            weight="500"))
    elements.append(
        f'<text x="960" y="250" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" '
        'font-weight="600" letter-spacing="1.2">'
        f'<tspan fill="{accent}" font-size="12">ø</tspan>'
        f'<tspan dx="8" fill="{pal["faint"]}">NULLSEC HERITAGE</tspan></text>'
    )

    title_attr = f"{server_name} — Discord community widget"
    desc_attr = (
        f"{server_name} on Discord. {counts_description} "
        f"{config['message']} {config['description']} Join at {display_invite}."
    )
    defs = (
        '  <defs>\n'
        f'    <linearGradient id="dw-strip" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{accent}"/><stop offset="0.5" stop-color="{pal["violet"]}"/>'
        f'<stop offset="1" stop-color="{blurple}"/></linearGradient>\n'
        f'    <linearGradient id="dw-icon" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{pal["icon_from"]}"/><stop offset="1" stop-color="{pal["icon_to"]}"/>'
        f'</linearGradient>\n'
        f'    <clipPath id="dw-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="20"/></clipPath>\n'
        '  </defs>\n'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-labelledby="dw-title dw-desc" font-family="{FONT_SANS}">\n'
        f'  <title id="dw-title">{esc(title_attr)}</title>\n'
        f'  <desc id="dw-desc">{esc(desc_attr)}</desc>\n'
        + defs
        + '  <g clip-path="url(#dw-clip)">\n'
        + "\n".join(f"    {element}" for element in elements)
        + "\n  </g>\n"
        + f'  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="20" fill="none" '
          f'stroke="{pal["border"]}" stroke-width="1.5"/>\n'
        + '</svg>\n'
    )


# --------------------------------------------------------------------------- #
# README rendering
# --------------------------------------------------------------------------- #


def _md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _picture(light: str, dark: str, alt: str) -> str:
    return (
        "<picture>\n"
        f'  <source media="(prefers-color-scheme: dark)" srcset="{esc(dark)}">\n'
        f'  <img src="{esc(light)}" alt="{esc(alt)}" width="100%">\n'
        "</picture>"
    )


def _card_cell(project: Mapping[str, Any]) -> str:
    title = project.get("displayName") or project["name"]
    pill = OWNERSHIP[project["ownership"]]["pill"]
    relation = f", fork of {project['upstream']}" if project.get("upstream") else ""
    alt = f"{title} — {project['owner']}/{project['name']} ({pill}{relation}). {project['description']}"
    if len(alt) > 240:
        alt = alt[:236].rstrip() + "…"
    light = f"assets/cards/{project['id']}-light.svg"
    dark = f"assets/cards/{project['id']}-dark.svg"
    picture = _picture(light, dark, alt).replace("\n", "\n    ")
    return (
        '<td width="50%" valign="top">\n'
        f'  <a href="{esc(project["url"])}">\n'
        f"    {picture}\n"
        "  </a>\n"
        "</td>"
    )


def _card_table(projects: list[Mapping[str, Any]]) -> str:
    rows: list[str] = []
    for i in range(0, len(projects), 2):
        chunk = projects[i:i + 2]
        cells = [_card_cell(p) for p in chunk]
        if len(cells) == 1:
            cells.append('<td width="50%" valign="top">&nbsp;</td>')
        rendered = []
        for cell in cells:
            lines = cell.split("\n")
            rendered.append("    " + lines[0] + "\n" + "\n".join("    " + line for line in lines[1:]))
        rows.append("  <tr>\n" + "\n".join(rendered) + "\n  </tr>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def compute_stats(catalog: Mapping[str, Any]) -> dict[str, int]:
    projects = catalog["projects"]
    organization = sum(1 for p in projects if p["ownership"] == "organization")
    used_categories = {p["category"] for p in projects}
    return {
        "projects": len(projects),
        "organization": organization,
        "independent": len(projects) - organization,
        "categories": len(used_categories),
    }


def render_readme(catalog: Mapping[str, Any], discord: Mapping[str, Any] | None = None) -> str:
    """Render the organization profile README (Markdown + raw HTML supported by GitHub)."""
    org = catalog["organization"]
    pres = catalog["presentation"]
    sections = pres["sections"]
    discord_config = pres["discord"]
    discord_state = normalize_discord_state(discord)
    projects = sorted(catalog["projects"], key=lambda p: (p["order"], p["id"]))
    categories = sorted(catalog["categories"], key=lambda c: (c["order"], c["id"]))
    featured = [p for p in projects if p["featured"]]
    additional = [p for p in projects if not p["featured"]]
    links = pres.get("links") or []
    stats = compute_stats(catalog)

    category_projects: dict[str, list[Mapping[str, Any]]] = {}
    for project in projects:
        category_projects.setdefault(project["category"], []).append(project)
    active_categories = [c for c in categories if category_projects.get(c["id"])]

    # Decide which sections are present and build the page navigation.
    present: list[tuple[str, str]] = []
    if featured:
        present.append(("featured", sections["featured"]["title"]))
    if active_categories:
        present.append(("ecosystem", sections["ecosystem"]["title"]))
    if additional:
        present.append(("additional", sections["additional"]["title"]))
    if links or discord_config:
        present.append(("community", sections["community"]["title"]))

    out: list[str] = [
        "<!-- GENERATED FILE — do not edit directly.",
        "     Source of truth: catalog/projects.json",
        "     Generator: scripts/generate_showcase.py",
        "     Published as: DEV-VERN/.github/profile/README.md",
        "-->",
        "",
        '<p align="center">',
    ]
    hero = _picture(pres["hero"]["light"], pres["hero"]["dark"], pres["hero"]["alt"]).replace("\n", "\n  ")
    out.append(f"  {hero}")
    out.extend([
        "</p>",
        "",
        '<p align="center">',
        f"  <strong>{esc(pres['tagline'])}</strong>",
        "</p>",
        "",
    ])
    for paragraph in pres["intro"]:
        out.extend([paragraph.strip(), ""])

    if present:
        nav = " &nbsp;·&nbsp; ".join(
            f'<a href="#{github_slug(title)}">{esc(title)}</a>' for _, title in present
        )
        out.extend(["<p align=\"center\">", f"  {nav}", "</p>", ""])

    # --- overview strip + ownership legend
    overview_alt = (
        f"Ecosystem overview: {stats['projects']} catalogued projects; {stats['organization']} owned by the "
        f"organization; {stats['independent']} independently owned; {stats['categories']} categories."
    )
    overview = _picture(
        "assets/generated/overview-light.svg",
        "assets/generated/overview-dark.svg",
        overview_alt,
    ).replace("\n", "\n  ")
    legend = _ownership_legend(catalog, {p["ownership"] for p in projects})
    out.extend(['<p align="center">', f"  {overview}", "</p>", ""])
    if legend:
        out.extend([
            '<p align="center">',
            f"  <sub>{legend}</sub>",
            "</p>",
            "",
        ])
    upstream_attribution = _upstream_attribution(projects)
    if upstream_attribution:
        out.extend([upstream_attribution, ""])

    # --- featured projects
    if featured:
        sec = sections["featured"]
        out.extend([f"## {sec['title']}", "", sec["description"].strip(), "", _card_table(featured), ""])
        out.extend([
            "<sub><strong>How to read the cards:</strong> ownership, category, labels and descriptions are "
            "curated in the catalog. The <strong>GITHUB METADATA</strong> strip — language, stars, forks, "
            "license and last push date — is refreshed automatically from the public GitHub API. "
            "A dash (—) means GitHub did not report a value; it is not a zero.</sub>",
            "",
        ])

    # --- ecosystem categories
    if active_categories:
        sec = sections["ecosystem"]
        out.extend([f"## {sec['title']}", "", sec["description"].strip(), ""])
        out.extend(["| Category | Focus | Projects |", "| --- | --- | --- |"])
        for category in active_categories:
            members = category_projects[category["id"]]
            count = len(members)
            noun = "project" if count == 1 else "projects"
            project_links = " · ".join(_project_reference(p) for p in members)
            out.append(
                f"| **{_md_cell(category['title'])}** ({count} {noun}) | "
                f"{_md_cell(category['description'])} | {project_links} |"
            )
        out.append("")

    # --- additional projects
    if additional:
        sec = sections["additional"]
        out.extend([f"## {sec['title']}", "", sec["description"].strip(), "", _card_table(additional), ""])

    # --- community and links
    if links or discord_config:
        sec = sections["community"]
        out.extend([f"## {sec['title']}", "", sec["description"].strip(), ""])
        invite_url = str(discord_config["inviteUrl"])
        display_invite = invite_url.removeprefix("https://")
        server_name = str(discord_config["serverName"])
        if discord_state["status"] == "ok":
            widget_alt = (
                f"{server_name} on Discord — approximately {discord_state['members']:,} members and "
                f"{discord_state['online']:,} online. {discord_config['message']} Join at {display_invite}."
            )
        else:
            widget_alt = (
                f"{server_name} on Discord — {discord_config['message']} Community counts are "
                f"temporarily unavailable. Join at {display_invite}."
            )
        widget = _picture(
            "assets/generated/discord-widget-light.svg",
            "assets/generated/discord-widget-dark.svg",
            widget_alt,
        ).replace("\n", "\n    ")
        out.extend([
            '<p align="center">',
            f'  <a href="{esc(invite_url)}">',
            f"    {widget}",
            "  </a>",
            "</p>",
            "",
        ])
        if links:
            out.extend(["| Link | What you'll find |", "| --- | --- |"])
            for link in links:
                out.append(f"| [{_md_cell(link['label'])}]({link['url']}) | {_md_cell(link['description'])} |")
            out.append("")

    out.extend([
        "---",
        "",
        '<p align="center">',
        f"  <sub>{esc(pres['footer'])}</sub>",
        "</p>",
        "",
    ])
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Output collection and writing
# --------------------------------------------------------------------------- #


def build_outputs(
    catalog: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    root: Path,
) -> dict[str, bytes]:
    """Build every generated artifact in memory. Pure function of its inputs."""
    projects = sorted(catalog["projects"], key=lambda p: (p["order"], p["id"]))
    categories = {c["id"]: c for c in catalog["categories"]}
    repos = snapshot.get("repos", {})
    discord_state = normalize_discord_state(snapshot.get("discord"))
    stats = compute_stats(catalog)
    outputs: dict[str, str] = {}

    outputs[README_PATH] = render_readme(catalog, discord_state)
    outputs[METADATA_PATH] = dump_json(
        {"version": SNAPSHOT_VERSION, "repos": {k: repos[k] for k in sorted(repos)}, "discord": discord_state}
    )

    discord_config = catalog["presentation"]["discord"]
    for theme_name in ("light", "dark"):
        outputs[f"{BRANDING_DIR}/banner-{theme_name}.svg"] = render_banner(theme_name)
        outputs[f"{GENERATED_DIR}/overview-{theme_name}.svg"] = render_overview(stats, theme_name)
        outputs[f"{GENERATED_DIR}/discord-widget-{theme_name}.svg"] = render_discord_widget(
            discord_state, discord_config, theme_name
        )

    for project in projects:
        key = repo_key(project)
        meta = repos.get(key) or {"status": "unavailable", "http_status": None, "reason": "missing_from_snapshot"}
        image_uri = _load_image_data_uri(root, project["image"]) if project.get("image") else None
        for theme_name in ("light", "dark"):
            outputs[f"{CARDS_DIR}/{project['id']}-{theme_name}.svg"] = render_card(
                project, meta, categories[project["category"]], theme_name, image_uri
            )

    return {path: text.encode("utf-8") for path, text in outputs.items()}


def apply_outputs(outputs: Mapping[str, bytes], root: Path, check: bool) -> dict[str, list[str]]:
    """Write changed files only. Returns written, unchanged, removed and pending lists."""
    written: list[str] = []
    unchanged: list[str] = []
    removed: list[str] = []
    pending: list[str] = []

    for relative in sorted(outputs):
        target = root / relative
        new_bytes = outputs[relative]
        old_bytes = target.read_bytes() if target.is_file() else None
        if old_bytes == new_bytes:
            unchanged.append(relative)
            continue
        pending.append(relative)
        if check:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(new_bytes)
        written.append(relative)

    cards_dir = root / CARDS_DIR
    expected_cards = {Path(p).name for p in outputs if p.startswith(f"{CARDS_DIR}/")}
    if cards_dir.is_dir():
        for existing in sorted(cards_dir.iterdir()):
            if not existing.is_file() or not re.match(r"^[a-z0-9-]+-(?:light|dark)\.svg$", existing.name):
                continue
            if existing.name in expected_cards:
                continue
            relative = f"{CARDS_DIR}/{existing.name}"
            pending.append(relative)
            if check:
                continue
            existing.unlink()
            removed.append(relative)

    return {"written": written, "unchanged": unchanged, "removed": removed, "pending": pending}


def generate(
    root: Path = REPO_ROOT,
    catalog_path: Path | None = None,
    *,
    offline: bool = False,
    check: bool = False,
    strict: bool = False,
    client: GitHubClient | None = None,
    token: str | None = None,
    quiet: bool = False,
) -> int:
    """Run the full pipeline. Returns the process exit code."""
    def info(message: str) -> None:
        if not quiet:
            print(message)

    root = Path(root)
    catalog_file = Path(catalog_path) if catalog_path else root / "catalog" / "projects.json"
    schema_file = catalog_file.parent / "schema.json"

    # 1. Load + validate catalog (no network touched on catalog errors).
    if not catalog_file.is_file():
        print(f"error: catalog not found: {catalog_file}", file=sys.stderr)
        return EXIT_FETCH
    try:
        catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: could not parse catalog {catalog_file}: {exc}", file=sys.stderr)
        return EXIT_INVALID
    if not schema_file.is_file():
        print(f"error: schema not found next to the catalog: {schema_file}", file=sys.stderr)
        return EXIT_INVALID
    try:
        json.loads(schema_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: could not parse schema {schema_file}: {exc}", file=sys.stderr)
        return EXIT_INVALID

    errors: list[str] = []
    warnings: list[str] = []
    validate_catalog(catalog, root, errors)
    if errors:
        print(f"error: catalog validation failed with {len(errors)} problem(s):", file=sys.stderr)
        for problem in errors:
            print(f"  - {problem}", file=sys.stderr)
        return EXIT_INVALID

    # 2. Obtain metadata snapshot.
    if offline:
        try:
            stored = load_snapshot_file(root / METADATA_PATH)
        except ShowcaseError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_FETCH
        snapshot = snapshot_for_offline(stored, catalog["projects"])
    else:
        api = client or GitHubClient(token=resolve_token(token))
        try:
            snapshot = fetch_snapshot(catalog["projects"], api)
        except MetadataError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_FETCH
        info(f"Fetched metadata for {len(snapshot['repos'])} repositories ({api.request_count} API requests).")
        # Discord community counts are best-effort: any failure becomes a
        # neutral fallback and never aborts generation or the workflow.
        discord_state = fetch_discord_community(catalog["presentation"]["discord"]["inviteUrl"])
        snapshot["discord"] = discord_state
        if discord_state["status"] == "ok":
            info(
                "Refreshed Discord community counts (approximate): "
                f"{discord_state['members']} members, {discord_state['online']} online."
            )
        else:
            print(
                "warning: Discord community counts unavailable "
                f"({discord_state['reason']}); rendering the neutral fallback widget.",
                file=sys.stderr,
            )

    # 3. Cross-check editorial claims against metadata.
    validate_against_metadata(catalog, snapshot, errors, warnings)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if errors:
        print(f"error: catalog/metadata validation failed with {len(errors)} problem(s):", file=sys.stderr)
        for problem in errors:
            print(f"  - {problem}", file=sys.stderr)
        return EXIT_INVALID

    unavailable = [key for key, meta in snapshot["repos"].items() if meta.get("status") != "ok"]
    if strict and unavailable:
        print(
            f"error: --strict: {len(unavailable)} repositories are unavailable: {', '.join(unavailable)}",
            file=sys.stderr,
        )
        return EXIT_INVALID

    # 4. Render and apply (only changed bytes are written).
    outputs = build_outputs(catalog, snapshot, root)
    result = apply_outputs(outputs, root, check)
    pending = result["pending"]

    if check:
        if pending:
            print(f"Check failed: {len(pending)} generated file(s) differ from the workspace:", file=sys.stderr)
            for relative in pending:
                print(f"  - {relative}", file=sys.stderr)
            return EXIT_INVALID
        info(f"Check passed: all {len(outputs)} generated files are up to date.")
        return EXIT_OK

    info(
        f"Generated {len(outputs)} files: {len(result['written'])} written, "
        f"{len(result['unchanged'])} unchanged, {len(result['removed'])} stale removed."
    )
    if result["removed"]:
        info("Removed stale generated cards: " + ", ".join(result["removed"]))
    if unavailable and not strict:
        info(
            "Placeholder cards were generated for unavailable repositories: "
            + ", ".join(f"{k} ({snapshot['repos'][k].get('http_status') or 'no status'})" for k in unavailable)
        )
    return EXIT_OK


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="generate_showcase.py",
        description="Generate the DEV-VERN organization profile, SVG cards and metadata snapshot.",
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT,
                        help="Repository root that contains catalog/ and profile/ (default: project root).")
    parser.add_argument("--catalog", type=Path, default=None,
                        help="Path to projects.json (default: <root>/catalog/projects.json).")
    parser.add_argument("--offline", action="store_true",
                        help="Use the committed metadata snapshot instead of calling the GitHub API.")
    parser.add_argument("--check", action="store_true",
                        help="Do not write; exit 1 if any generated file is missing, stale or different.")
    parser.add_argument("--strict", action="store_true",
                        help="Exit 1 without writing if any catalogued repository is unavailable on GitHub.")
    parser.add_argument("--timeout", type=float, default=20.0, help="GitHub API request timeout in seconds.")
    parser.add_argument("--max-wait", type=float, default=20.0,
                        help="Longest rate-limit wait in seconds before failing instead of sleeping.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = GitHubClient(token=resolve_token(), timeout=args.timeout, max_wait=args.max_wait)
    try:
        return generate(
            root=args.root,
            catalog_path=args.catalog,
            offline=args.offline,
            check=args.check,
            strict=args.strict,
            client=client if not args.offline else None,
        )
    except KeyboardInterrupt:
        print("error: interrupted; no partial outputs were committed by this process", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
