#!/usr/bin/env python3
"""DEV-VERN organization showcase generator (Catalog v2).

Reads the declarative catalog (`catalog/projects.json`), validates it with the
production Catalog v2 contract, retrieves public GitHub metadata for ready
projects only (or reads the committed metadata snapshot in --offline mode), and
renders:

  * `profile/README.md` — Hero A, Family B cards, native Markdown headings
  * `profile/assets/cards/*` — desktop and narrow light/dark cards
  * `profile/assets/branding/hero-*` — Hero A desktop and narrow, light/dark
  * `profile/assets/generated/sections/*` — section banners (Style B)
  * `profile/assets/generated/discord-widget-*` — frozen community widget
  * `profile/assets/generated/metadata.json` — deterministic metadata snapshot

Excluded catalog records are never fetched, rendered or written. Python standard
library only; no third-party dependencies.

Usage:
    python3 scripts/generate_showcase.py              # fetch metadata, regenerate
    python3 scripts/generate_showcase.py --offline    # use committed metadata snapshot
    python3 scripts/generate_showcase.py --check      # fail if outputs would change
    python3 scripts/generate_showcase.py --strict     # fail if a ready repository is unavailable

Exit codes: 0 success, 1 invalid catalog / drift (--check) / strict unavailable,
2 metadata or network failure.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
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

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from catalog_v2 import is_int, validate_catalog_v2  # noqa: E402
from showcase_render import (  # noqa: E402
    BANNER_NOTES,
    ellipsize,
    esc,
    estimate_text_width,
    num,
    explore_link_specs,
    project_link_specs,
    render_banner,
    render_card,
    render_community_identity,
    render_hero,
    render_link_button,
    render_readme as render_profile_readme,
    render_resource_card,
    text_el,
)

REPO_ROOT = HERE.parent
API_ROOT = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "DEV-VERN-showcase-generator/2.0 (+https://github.com/DEV-VERN)"
EXIT_OK, EXIT_INVALID, EXIT_FETCH = 0, 1, 2

README_PATH = "profile/README.md"
METADATA_PATH = "profile/assets/generated/metadata.json"
CARDS_DIR = "profile/assets/cards"
GENERATED_DIR = "profile/assets/generated"
BRANDING_DIR = "profile/assets/branding"
SECTIONS_DIR = f"{GENERATED_DIR}/sections"
NAV_DIR = "profile/assets/nav"
SNAPSHOT_VERSION = 2

# Discord community data: only the public invite endpoint is used, for aggregate
# approximate counts. No token, bot, widget.json or member-level data.
DISCORD_API_ROOT = "https://discord.com/api/v10"
DISCORD_TIMEOUT = 8.0
DISCORD_MAX_ATTEMPTS = 2
DISCORD_INVITE_RE = re.compile(r"^https://discord\.(?:gg|com/invite)/([A-Za-z0-9-]+)$")
DISCORD_WIDGET_WIDTH = 1000
DISCORD_WIDGET_HEIGHT = 112

# Official Discord "Clyde" symbol, copied unmodified from Discord's Brand
# Guidelines asset Symbol.svg (https://discord.com/branding, asset
# 66e3d7f4ef6498ac018f2c55_Symbol.svg, viewBox 0 0 64 48, retrieved 2026-12-24).
# Rendered in white on Blurple (#5865F2), an approved colour combination per
# Discord's brand guidelines. Do not distort, recolor or reconfigure the mark.
DISCORD_ICON_SOURCE = "https://discord.com/branding"
DISCORD_ICON_VIEWBOX = "0 0 64 48"
DISCORD_ICON_PATH = (
    "M40.575 0C39.9562 1.09866 39.4006 2.2352 38.8954 3.397C34.0967 2.67719 29.2096 2.67719 24.3982 3.397"
    "C23.9057 2.2352 23.3374 1.09866 22.7186 0C18.2104 0.770324 13.8157 2.12155 9.64839 4.02841"
    "C1.38951 16.2652 -0.845688 28.1863 0.265599 39.9432C5.10222 43.517 10.5197 46.2447 16.2909 47.9874"
    "C17.5916 46.2447 18.7407 44.3883 19.7257 42.4562C17.8568 41.7616 16.0509 40.8903 14.3208 39.88"
    "C14.7755 39.5517 15.2175 39.2107 15.6468 38.8824C25.7873 43.6559 37.5316 43.6559 47.6847 38.8824"
    "C48.1141 39.236 48.5561 39.577 49.0107 39.88C47.2806 40.9029 45.4748 41.7616 43.5931 42.4688"
    "C44.5781 44.4009 45.7273 46.2573 47.028 48C52.7991 46.2573 58.2167 43.5422 63.0533 39.9684"
    "C64.3666 26.3299 60.8055 14.5099 53.6452 4.04104C49.4905 2.13418 45.0959 0.782952 40.5876 0.0252565"
    "L40.575 0ZM21.1401 32.7072C18.0209 32.7072 15.4321 29.8785 15.4321 26.3804C15.4321 22.8824 17.9199 20.041 21.1275 20.041"
    "C24.3351 20.041 26.886 22.895 26.8354 26.3804C26.7849 29.8658 24.3224 32.7072 21.1401 32.7072Z"
    "M42.1788 32.7072C39.047 32.7072 36.4834 29.8785 36.4834 26.3804C36.4834 22.8824 38.9712 20.041 42.1788 20.041"
    "C45.3864 20.041 47.9246 22.895 47.8741 26.3804C47.8236 29.8658 45.3611 32.7072 42.1788 32.7072Z"
)

FONT_SANS = "Inter, 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"


class ShowcaseError(RuntimeError):
    """Fatal error that aborts generation without touching outputs."""


class MetadataError(ShowcaseError):
    """GitHub API or network failure while retrieving metadata."""


def dump_json(data: Any) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def ready_projects(catalog: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Only ready records are fetched, rendered or published."""
    return sorted(
        (p for p in catalog["projects"] if p.get("publication", {}).get("status") == "ready"),
        key=lambda p: (
            ("featured", "community-highlight", "community").index(p["tier"]),
            p["order"],
            p["id"],
        ),
    )


def repo_key(project: Mapping[str, Any]) -> str:
    repo = project["repository"]
    return f"{repo['owner']}/{repo['name']}"


# --------------------------------------------------------------------------- #
# GitHub REST client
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


# --------------------------------------------------------------------------- #
# Discord community data (renderer preserved byte-for-byte from v1)
# --------------------------------------------------------------------------- #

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


# --------------------------------------------------------------------------- #
# Metadata snapshot
# --------------------------------------------------------------------------- #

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
    """Fetch metadata for each unique ready repository once, in catalog order."""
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
    """Cross-check ready project ownership/repository claims with retrieved metadata."""
    repos = snapshot.get("repos", {})
    expected_types = {
        "organization": "Organization",
        "personal": "User",
        "external-user": "User",
        "external-org": "Organization",
    }
    ready = ready_projects(catalog)
    for project in ready:
        key = repo_key(project)
        repo = project["repository"]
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
        if meta.get("url") != repo.get("url"):
            errors.append(f"{key}: catalog repository.url does not match GitHub html_url {meta.get('url')!r}")
        if meta.get("owner_type") != expected_types[repo["ownership"]]:
            errors.append(
                f"{key}: ownership '{repo['ownership']}' expects GitHub owner type "
                f"{expected_types[repo['ownership']]}, but the API reports {meta.get('owner_type')!r}"
            )
        upstream = repo.get("upstream")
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
        elif meta.get("fork") and repo["ownership"] in ("organization", "personal"):
            warnings.append(
                f"{key}: repository is a fork of {meta.get('parent')} but no 'upstream' is declared in the catalog"
            )

    ready_keys = {repo_key(p) for p in ready}
    stray = sorted(set(repos) - ready_keys)
    if stray:
        errors.append("metadata snapshot contains non-ready repositories: " + ", ".join(stray))


# --------------------------------------------------------------------------- #
# Frozen Discord widget renderer (byte-identical to the published v1 widget)
# --------------------------------------------------------------------------- #

DISCORD_WIDGET_THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "panel": "#161616",
        "ink": "#F4F4F2",
        "muted": "#B9B9B5",
        "faint": "#8A8A86",
        "blurple": "#5865F2",
        "green": "#2DC770",
    },
    "light": {
        "panel": "#F7F6F3",
        "ink": "#1B1B1A",
        "muted": "#55554F",
        "faint": "#6F6F68",
        "blurple": "#5865F2",
        "green": "#1F9D55",
    },
}


def render_discord_widget(
    discord: Mapping[str, Any],
    config: Mapping[str, Any],
    theme_name: str,
) -> str:
    """Render the compact VΞRN - NullSec Community Discord component (1000 × 112 SVG).

    Only: official Discord symbol on a Blurple tile, exact server name, natural
    online/member counts with a simple green online indicator, the community
    sentence, a small Blurple "Join Server" action and one discreet approximate
    counts footnote. Flat VΞRN paper/charcoal panel; no gradients, decorative
    strips, invented server art, pills or extra accents. When counts are
    unavailable the green dot/numbers are replaced by a neutral hollow indicator
    and explicit fallback text, keeping the invitation usable. Self-contained:
    no scripts, iframes or external resources.
    """
    pal = DISCORD_WIDGET_THEMES[theme_name]
    width, height = DISCORD_WIDGET_WIDTH, DISCORD_WIDGET_HEIGHT
    state = normalize_discord_state(discord)
    ok = state["status"] == "ok"
    invite_url = str(config["inviteUrl"])
    display_invite = invite_url.removeprefix("https://")
    server_name = str(config["serverName"])
    sentence = str(config["message"])
    green = pal["green"]
    blurple = pal["blurple"]

    elements: list[str] = [
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="14" fill="{pal["panel"]}"/>',
        # Genuine Discord icon: official symbol, white on Blurple tile (unmodified path).
        f'<rect x="28" y="28" width="52" height="52" rx="12" fill="{blurple}"/>',
        f'<path transform="translate(36.67 41) scale(0.5417)" d="{DISCORD_ICON_PATH}" fill="#FFFFFF"/>',
    ]

    # Exact server name.
    title_size = 24.0
    while title_size > 18 and estimate_text_width(server_name, title_size, "700", letter_spacing=-0.3) > 560:
        title_size -= 1.0
    headline = ellipsize(server_name, 560, title_size, "700", letter_spacing=-0.3)
    elements.append(text_el(96, 48, esc(headline), title_size, pal["ink"], weight="700", ls=-0.3))

    # Counts (natural, no "~"/"APPROX." clutter) + community sentence.
    if ok:
        elements.append(f'<circle cx="101" cy="67" r="4.2" fill="{green}"/>')
        status_plain = f"{state['online']:,} online · {state['members']:,} members"
        status_markup = (
            f'<tspan fill="{pal["ink"]}" font-weight="700">{state["online"]:,}</tspan>'
            f'<tspan dx="4" fill="{pal["muted"]}" font-weight="500">online</tspan>'
            f'<tspan dx="7" fill="{pal["faint"]}" font-weight="500">·</tspan>'
            f'<tspan dx="7" fill="{pal["ink"]}" font-weight="700">{state["members"]:,}</tspan>'
            f'<tspan dx="4" fill="{pal["muted"]}" font-weight="500">members</tspan>'
        )
        status_font, status_weight = 15.5, "600"
        status_w = estimate_text_width(status_plain, status_font, status_weight)
        elements.append(text_el(112, 72, status_markup, status_font, pal["ink"], weight="500"))
        counts_description = (
            f"{state['online']:,} online and {state['members']:,} members "
            "(approximate counts, not real-time)."
        )
    else:
        elements.append(f'<circle cx="101" cy="67" r="4.0" fill="none" stroke="{pal["faint"]}" stroke-width="1.5"/>')
        status_plain = "Community counts temporarily unavailable"
        status_w = estimate_text_width(status_plain, 14.5, "500")
        elements.append(text_el(112, 72, esc(status_plain), 14.5, pal["muted"], weight="500"))
        counts_description = "Approximate community counts are temporarily unavailable."

    sep_x = 112 + status_w + 12
    elements.append(text_el(sep_x, 72, "·", 15, pal["faint"], weight="500"))
    sentence_x = sep_x + 12
    sentence_text = ellipsize(sentence, max(80.0, 824.0 - sentence_x), 14.5, "500")
    elements.append(text_el(sentence_x, 72, esc(sentence_text), 14.5, pal["muted"], weight="500"))

    # Simple compact Join Server action.
    cta = ellipsize(str(config["callToAction"]), 112, 15, "700", letter_spacing=-0.1)
    elements.append(f'<rect x="836" y="35" width="136" height="38" rx="8" fill="{blurple}"/>')
    elements.append(
        text_el(904, 59, f'{esc(cta)} <tspan dx="6">→</tspan>', 15, "#FFFFFF",
                weight="700", anchor="middle", ls=-0.1)
    )

    # Single discreet approximate-counts note.
    elements.append(text_el(28, 100, "Counts are approximate and may not be real-time.", 11, pal["faint"],
                            weight="500"))

    title_attr = f"{server_name} — Discord community widget"
    desc_attr = f"{server_name} on Discord. {counts_description} {sentence} Join at {display_invite}."
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-labelledby="dw-title dw-desc" font-family="{FONT_SANS}">\n'
        '  <!-- Discord symbol from Discord Brand Guidelines (discord.com/branding), used unmodified in white '
        'on Blurple #5865F2. -->\n'
        f'  <title id="dw-title">{esc(title_attr)}</title>\n'
        f'  <desc id="dw-desc">{esc(desc_attr)}</desc>\n'
        + "\n".join(f"  {element}" for element in elements) + "\n</svg>\n"
    )


# --------------------------------------------------------------------------- #
# Output collection and writing
# --------------------------------------------------------------------------- #

def _section_titles(catalog: Mapping[str, Any]) -> list[tuple[str, str]]:
    pres = catalog["presentation"]
    return [
        ("featured-projects", pres["tiers"]["featured"]["title"]),
        ("community-highlights", pres["tiers"]["communityHighlights"]["title"]),
        ("community-projects", pres["tiers"]["communityProjects"]["title"]),
        ("build-with-vern", pres["build"]["title"]),
        ("explore-vern", pres["explore"]["title"]),
    ]


def load_server_icon_data_uri(catalog: Mapping[str, Any], root: Path) -> str:
    """Load the official committed Discord server icon and verify its SHA-256."""
    info = catalog["presentation"]["serverIdentity"]
    icon_path = Path(root) / info["asset"]
    if not icon_path.is_file():
        raise ShowcaseError(f"server icon asset not found: {icon_path}")
    raw = icon_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != info["sha256"]:
        raise ShowcaseError(
            f"server icon SHA-256 mismatch for {info['asset']}: expected {info['sha256']}, got {digest}"
        )
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def build_outputs(
    catalog: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    root: Path,
) -> dict[str, bytes]:
    """Build every generated artifact in memory. Pure function of its inputs."""
    projects = ready_projects(catalog)
    repos = snapshot.get("repos", {})
    discord_state = normalize_discord_state(snapshot.get("discord"))
    server_icon_uri = load_server_icon_data_uri(catalog, root)
    outputs: dict[str, str] = {}

    outputs[README_PATH] = render_profile_readme(catalog, {
        "version": SNAPSHOT_VERSION,
        "repos": {k: repos[k] for k in sorted(repos)},
        "discord": discord_state,
    })
    outputs[METADATA_PATH] = dump_json({
        "version": SNAPSHOT_VERSION,
        "repos": {k: repos[k] for k in sorted(repos)},
        "discord": discord_state,
    })

    discord_config = catalog["presentation"]["discord"]
    for theme_name in ("light", "dark"):
        outputs[f"{GENERATED_DIR}/discord-widget-{theme_name}.svg"] = render_discord_widget(
            discord_state, discord_config, theme_name
        )
        for layout, narrow in (("desktop", False), ("narrow", True)):
            suffix = "-narrow" if narrow else ""
            outputs[f"{GENERATED_DIR}/community-identity-{theme_name}{suffix}.svg"] = render_community_identity(
                theme_name, narrow, discord_config, server_icon_uri
            )

    hero_alt = catalog["presentation"]["hero"]["alt"]
    for theme_name in ("light", "dark"):
        for layout, narrow in (("desktop", False), ("narrow", True)):
            suffix = "-narrow" if narrow else ""
            outputs[f"{BRANDING_DIR}/hero-{theme_name}{suffix}.svg"] = render_hero(
                theme_name, narrow, hero_alt
            )

    banner_style = catalog["presentation"]["sectionBannerStyle"]
    for section_id, title in _section_titles(catalog):
        if section_id not in BANNER_NOTES:
            raise ValueError(f"missing banner note for section {section_id}")
        for theme_name in ("light", "dark"):
            for layout, narrow in (("desktop", False), ("narrow", True)):
                suffix = "-narrow" if narrow else ""
                outputs[f"{SECTIONS_DIR}/{section_id}-{theme_name}{suffix}.svg"] = render_banner(
                    banner_style, section_id, title, theme_name, narrow
                )

    for project in projects:
        key = repo_key(project)
        meta = repos.get(key) or {"status": "unavailable", "http_status": None, "reason": "missing_from_snapshot"}
        tier = project["tier"]
        # Index within tier for community index labels.
        tier_projects = [p for p in projects if p["tier"] == tier]
        index = f"{tier_projects.index(project) + 1:02d}"
        for theme_name in ("light", "dark"):
            for layout, narrow in (("desktop", False), ("narrow", True)):
                suffix = "-narrow" if narrow else ""
                outputs[f"{CARDS_DIR}/{project['id']}-{theme_name}{suffix}.svg"] = render_card(
                    project, meta, tier, index, theme_name, layout
                )
        for spec in project_link_specs(project):
            for theme_name in ("light", "dark"):
                for layout, narrow in (("desktop", False), ("narrow", True)):
                    suffix = "-narrow" if narrow else ""
                    outputs[f"{NAV_DIR}/{project['id']}-{spec['slot']}-{theme_name}{suffix}.svg"] = render_link_button(
                        spec["label"], spec["kind"], theme_name, narrow, primary=spec["primary"]
                    )

    for spec in explore_link_specs(catalog):
        for theme_name in ("light", "dark"):
            for layout, narrow in (("desktop", False), ("narrow", True)):
                suffix = "-narrow" if narrow else ""
                outputs[f"{NAV_DIR}/explore-{spec['key']}-{theme_name}{suffix}.svg"] = render_resource_card(
                    spec["label"], spec["kind"], spec["description"], theme_name, narrow,
                    server_icon_data_uri=server_icon_uri if spec["kind"] == "discord" else None,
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

    stale_candidates: list[Path] = []
    cards_dir = root / CARDS_DIR
    if cards_dir.is_dir():
        stale_candidates.extend(p for p in cards_dir.iterdir()
                                if p.is_file() and p.suffix == ".svg")
    sections_dir = root / SECTIONS_DIR
    if sections_dir.is_dir():
        stale_candidates.extend(p for p in sections_dir.iterdir()
                                if p.is_file() and p.suffix == ".svg")
    branding_dir = root / BRANDING_DIR
    if branding_dir.is_dir():
        stale_candidates.extend(p for p in branding_dir.iterdir()
                                if p.is_file() and re.match(r"^(?:banner|hero)-(?:light|dark)(?:-narrow)?\.svg$", p.name))
    nav_dir = root / NAV_DIR
    if nav_dir.is_dir():
        stale_candidates.extend(p for p in nav_dir.iterdir()
                                if p.is_file() and p.suffix == ".svg")
    generated_dir = root / GENERATED_DIR
    if generated_dir.is_dir():
        stale_candidates.extend(p for p in generated_dir.iterdir()
                                if p.is_file() and re.match(r"^(?:overview|discord-widget|community-identity)-.*\.svg$", p.name))

    for existing in sorted(set(stale_candidates)):
        relative = existing.relative_to(root).as_posix()
        if relative in outputs:
            continue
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
    refresh_discord: bool = False,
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

    errors, warnings = validate_catalog_v2(catalog, root=root)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if errors:
        print(f"error: catalog validation failed with {len(errors)} problem(s):", file=sys.stderr)
        for problem in errors:
            print(f"  - {problem}", file=sys.stderr)
        return EXIT_INVALID

    ready = ready_projects(catalog)

    # 2. Obtain metadata snapshot for ready projects only.
    if offline:
        try:
            stored = load_snapshot_file(root / METADATA_PATH)
        except ShowcaseError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_FETCH
        snapshot = snapshot_for_offline(stored, ready)
    else:
        api = client or GitHubClient(token=resolve_token(token))
        try:
            snapshot = fetch_snapshot(ready, api)
        except MetadataError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_FETCH
        info(f"Fetched metadata for {len(snapshot['repos'])} repositories ({api.request_count} API requests).")
        if refresh_discord:
            # Explicit opt-in: fetch aggregate approximate counts from the public
            # invite endpoint. This changes the frozen widget bytes/hashes and is
            # never used by the scheduled workflow by default.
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
        else:
            # Default: keep the published Discord widget byte-identical by
            # preserving the existing snapshot's aggregate counts.
            stored_discord = None
            existing = root / METADATA_PATH
            if existing.is_file():
                try:
                    stored_discord = json.loads(existing.read_text(encoding="utf-8")).get("discord")
                except (OSError, json.JSONDecodeError, AttributeError):
                    stored_discord = None
            snapshot["discord"] = normalize_discord_state(stored_discord)
            info("Preserved frozen Discord widget counts from the metadata snapshot.")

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
        info("Removed stale generated assets: " + ", ".join(result["removed"]))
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
        description="Generate the DEV-VERN organization profile, Family B SVG cards, Hero A assets and metadata snapshot.",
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
                        help="Exit 1 without writing if any ready repository is unavailable on GitHub.")
    parser.add_argument("--refresh-discord", action="store_true",
                        help="Opt in to refreshing approximate Discord counts (changes frozen widget bytes; default preserves snapshot counts).")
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
            refresh_discord=args.refresh_discord,
        )
    except KeyboardInterrupt:
        print("error: interrupted; no partial outputs were committed by this process", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
