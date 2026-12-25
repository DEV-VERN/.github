#!/usr/bin/env python3
"""Production SVG and README rendering for the approved VΞRN visual system.

Renders Hero A, the Family B cards (Featured / Community Highlights / Community
Projects, desktop + narrow, light + dark), section banners (Styles A/B), and
the native-Markdown profile README. The Discord widget renderer remains in
generate_showcase.py and is intentionally untouched.
"""
from __future__ import annotations

import json
import math
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping

HERE = Path(__file__).resolve().parent
LINGUIST_DB = json.loads((HERE / "linguist-colors.json").read_text(encoding="utf-8"))
LINGUIST: dict[str, str | None] = LINGUIST_DB["languages"]
_LINGUIST_CI = {name.lower(): name for name in LINGUIST}

FONT_SANS = "Inter, 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"
NARROW_WIDTH = 360
NARROW_MAX_WIDTH = 640

TOKENS: dict[str, dict[str, str]] = {
    "light": {
        "panel": "#F7F6F3", "ink": "#1B1B1A", "muted": "#55554F", "faint": "#6B6B66",
        "rule": "#D8D7D0", "accent": "#B80072", "index": "#8C887D", "indicator_outline": "#8C887D",
        "panel_alt": "#EFEDE7", "primary_ink": "#FFFFFF",
    },
    "dark": {
        "panel": "#141414", "ink": "#F4F4F2", "muted": "#ADADA8", "faint": "#85857F",
        "rule": "#2D2D2D", "accent": "#FF66C4", "index": "#6A6A66", "indicator_outline": "#85857F",
        "panel_alt": "#1C1C1C", "primary_ink": "#141414",
    },
}

TIER_ORDER = ("featured", "community-highlight", "community")
TIER_SECTION = {
    "featured": ("featured-projects", "featured"),
    "community-highlight": ("community-highlights", "communityHighlights"),
    "community": ("community-projects", "communityProjects"),
}
TIER_SHORT = {
    "featured": "Featured B",
    "community-highlight": "Highlight B",
    "community": "Community B",
}
TIER_LAYOUT_NAME = {
    "featured": "Masthead",
    "community-highlight": "Index Feature",
    "community": "Index Row",
}
TIER_DIMENSIONS = {
    "featured": {"desktop": (1000, 252), "narrow": (360, 212)},
    "community-highlight": {"desktop": (1000, 196), "narrow": (360, 200)},
    "community": {"desktop": (1000, 150), "narrow": (360, 190)},
}
HERO_DIMENSIONS = {"desktop": (1200, 280), "narrow": (360, 184)}
BANNER_NOTES = {
    "featured-projects": "SELECTED BY THE FOUNDER",
    "community-highlights": "CURATED HIGHLIGHTS FROM THE ECOSYSTEM",
    "community-projects": "PROJECTS FROM THE VΞRN COMMUNITY",
    "build-with-vern": "LEARN · SHARE · CONTRIBUTE",
    "explore-vern": "WHERE TO FIND VΞRN",
}
RESOURCE_CARD_DIMENSIONS = {"desktop": (210, 80), "narrow": (300, 80)}
COMMUNITY_IDENTITY_DIMENSIONS = {"desktop": (460, 76), "narrow": (320, 88)}
LINK_BUTTON_HEIGHT = {"desktop": 36, "narrow": 32}
LINK_BUTTON_MAX_WIDTH = {"desktop": 184, "narrow": 164}
DISCORD_GLYPH_PATH = (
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


# --------------------------------------------------------------------------- #
# Text / number / colour helpers (signature compatible with frozen widget)
# --------------------------------------------------------------------------- #

def esc(value: Any) -> str:
    from xml.sax.saxutils import escape as _xml_escape
    return _xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def num(value: float | int) -> str:
    if isinstance(value, int):
        return str(value)
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def compact_count(value: Any) -> str:
    """1,200→1.2K; 200,000→200K; 1,400,000→1.4M; None→—."""
    if value is None:
        return "—"
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"invalid count: {value!r}")
    if value < 1000:
        return str(value)
    units = [(10 ** 12, "T"), (10 ** 9, "B"), (10 ** 6, "M"), (10 ** 3, "K")]
    for i, (base, suffix) in enumerate(units):
        if value >= base:
            val = Decimal(value) / Decimal(base)
            q = val.quantize(Decimal("0.1") if val < 100 else Decimal("1"), rounding=ROUND_HALF_UP)
            if q >= 1000 and i > 0:
                base2, suffix2 = units[i - 1]
                val2 = Decimal(value) / Decimal(base2)
                q = val2.quantize(Decimal("0.1") if val2 < 100 else Decimal("1"), rounding=ROUND_HALF_UP)
                suffix = suffix2
            text = format(q, "f")
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return text + suffix
    return str(value)


def language_info(language: Any) -> dict[str, Any]:
    if not isinstance(language, str) or not language.strip():
        return {"language": None, "color": None, "status": "missing"}
    key = language
    if key not in LINGUIST:
        canonical = _LINGUIST_CI.get(language.lower())
        if canonical is not None:
            key = canonical
        else:
            return {"language": language, "color": None, "status": "unknown"}
    color = LINGUIST[key]
    return {"language": language, "color": color, "status": "linguist" if color else "no_color"}


def language_status_phrase(info: Mapping[str, Any]) -> str:
    name = info.get("language")
    if info["status"] == "missing":
        return "primary language not reported"
    if info["status"] == "linguist":
        return f"primary language {name}"
    if info["status"] == "no_color":
        return f"primary language {name} (listed in GitHub Linguist without a colour; neutral indicator)"
    return f"primary language {name} (not in GitHub Linguist; neutral indicator)"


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


def estimate_text_width(text: str, size: float, weight: str = "regular", letter_spacing: float = 0.0,
                        mono: bool = False) -> float:
    total = sum(_char_em(ch, mono) for ch in text) * size
    if not mono and weight in ("600", "700", "750", "800", "bold"):
        total *= 1.03
    if letter_spacing and len(text) > 1:
        total += (len(text) - 1) * letter_spacing
    return total


def ellipsize(text: str, max_width: float, size: float, weight: str = "regular", mono: bool = False,
              letter_spacing: float = 0.0) -> str:
    if max_width <= 0:
        return ""
    if estimate_text_width(text, size, weight, letter_spacing, mono) <= max_width:
        return text
    trimmed = text.rstrip()
    while trimmed and estimate_text_width(trimmed + "…", size, weight, letter_spacing, mono) > max_width:
        trimmed = trimmed[:-1].rstrip()
    return (trimmed + "…") if trimmed else "…"


def fit_text(text: str, max_width: float, start: float, minimum: float, *, weight: str = "regular",
             mono: bool = False, ls: float = 0.0) -> tuple[str, float]:
    size = start
    while size + 1e-9 >= minimum:
        if estimate_text_width(text, size, weight, ls, mono) <= max_width:
            return text, round(size, 2)
        size -= 0.5
    return ellipsize(text, max_width, minimum, weight, mono, ls), round(minimum, 2)


def text_el(x: float, y: float, markup: str, size: float, fill: str, *, weight: str | None = None,
            anchor: str | None = None, mono: bool = False, ls: float | None = None,
            opacity: float | None = None) -> str:
    attrs = [f'x="{num(x)}"', f'y="{num(y)}"', f'font-size="{num(size)}"', f'fill="{fill}"']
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
    return f'<text {" ".join(attrs)}>{markup}</text>'


def rect(x: float, y: float, w: float, h: float, fill: str, rx: float | None = None) -> str:
    extra = f' rx="{num(rx)}"' if rx is not None else ""
    return f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}"{extra} fill="{fill}"/>'


def line(x1: float, y1: float, x2: float, y2: float, stroke: str) -> str:
    return f'<line x1="{num(x1)}" y1="{num(y1)}" x2="{num(x2)}" y2="{num(y2)}" stroke="{stroke}" stroke-width="1"/>'


def _frame(w: int, h: int, p: Mapping[str, str]) -> list[str]:
    return [rect(0, 0, w, h, p["panel"]), rect(0, 0, w, 1, p["rule"]), rect(0, h - 1, w, 1, p["rule"])]


def _doc_svg(w: int, h: int, title: str, desc: str, body: list[str], *, id_prefix: str = "card") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="{id_prefix}-title {id_prefix}-desc" font-family="{FONT_SANS}">\n'
        f'  <title id="{id_prefix}-title">{esc(title)}</title>\n'
        f'  <desc id="{id_prefix}-desc">{esc(desc)}</desc>\n'
        + "\n".join("  " + el for el in body) + "\n</svg>\n"
    )


def _oxford(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f" and {items[-1]}"


def project_name(project: Mapping[str, Any]) -> str:
    return project.get("displayName") or project["repository"]["name"]


def project_developers(project: Mapping[str, Any]) -> list[dict[str, Any]]:
    return list(project.get("developers") or [])


def accessible_developers(project: Mapping[str, Any]) -> str:
    logins = [d["login"] for d in project_developers(project)]
    return _oxford(logins) if logins else "unknown developer"


def byline_candidates(project: Mapping[str, Any]) -> list[str]:
    devs = project_developers(project)
    logins = [d["login"] for d in devs]
    if not logins:
        return ["unknown developer"]
    candidates = [", ".join(logins)]
    if len(logins) > 1:
        rep = next((d["login"] for d in devs if d.get("representative")), None)
        if rep:
            others = len(logins) - 1
            unit = "contributor" if others == 1 else "contributors"
            candidates.append(f"{rep} + {others} {unit}")
        if len(logins) >= 3:
            candidates.append(f"{logins[0]}, {logins[1]} +{len(logins) - 2} more")
        candidates.append(f"{logins[0]} +{len(logins) - 1} more")
    return candidates


def fit_byline(project: Mapping[str, Any], max_width: float, start: float, minimum: float) -> tuple[str, float]:
    candidates = byline_candidates(project)
    for candidate in candidates:
        size = start
        while size + 1e-9 >= minimum:
            if estimate_text_width("by " + candidate, size, "600") + 6 <= max_width:
                return candidate, round(size, 2)
            size -= 0.5
    size = minimum
    allowed = max_width - estimate_text_width("by ", size, "600") - 6
    return ellipsize(candidates[-1], max(20.0, allowed), size, "600"), round(minimum, 2)


def byline_el(x: float, y: float, rest: str, size: float, p: Mapping[str, str], *, anchor: str | None = None) -> str:
    attrs = [f'x="{num(x)}"', f'y="{num(y)}"', f'font-size="{num(size)}"', f'fill="{p["muted"]}"']
    if anchor:
        attrs.append(f'text-anchor="{anchor}"')
    markup = (
        f'<tspan fill="{p["muted"]}">by</tspan>'
        f'<tspan dx="6" fill="{p["ink"]}" font-weight="600">{esc(rest)}</tspan>'
    )
    return f'<text {" ".join(attrs)}>{markup}</text>'


def stats_sentence(project: Mapping[str, Any], meta: Mapping[str, Any]) -> str:
    stars = "stars not reported" if meta.get("stars") is None else f"{meta['stars']:,} stars"
    if meta.get("forks") is None:
        forks = "forks not reported"
    elif meta["forks"] == 1:
        forks = "1 fork"
    else:
        forks = f"{meta['forks']:,} forks"
    return f"{stars}, {forks}, {language_status_phrase(language_info(meta.get('language')))}."


def card_index_note(tier: str, index: str) -> str:
    return f" Editorial index {index}." if tier in ("community-highlight", "community") else ""


def card_title(project: Mapping[str, Any], tier: str) -> str:
    return f"{project_name(project)} — {TIER_SHORT[tier]} ({tier.replace('-', ' ').title()})"


def card_desc(project: Mapping[str, Any], meta: Mapping[str, Any], tier: str, index: str, layout: str) -> str:
    return (
        f"{project_name(project)} — {TIER_SHORT[tier]} card, Family B "
        f"({TIER_LAYOUT_NAME[tier]}, {layout} layout). By {accessible_developers(project)}. "
        f"{stats_sentence(project, meta)}{card_index_note(tier, index)}"
    )


def card_alt(project: Mapping[str, Any], meta: Mapping[str, Any], tier: str, index: str) -> str:
    return (
        f"{project_name(project)} — {tier.replace('-', ' ').title()} card. By {accessible_developers(project)}. "
        f"{stats_sentence(project, meta)}{card_index_note(tier, index)}"
    )


def _indicator_svg(cx: float, cy: float, info: Mapping[str, Any], p: Mapping[str, str], r: float) -> str:
    if info.get("color"):
        return (
            f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="{info["color"]}" '
            f'stroke="{p["indicator_outline"]}" stroke-width="1.1"/>'
        )
    return (
        f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="none" '
        f'stroke="{p["faint"]}" stroke-width="1.5"/>'
    )


def _draw_metric_group(body: list[str], x: float, y: float, label: str, value: Any, end_x: float,
                       p: Mapping[str, str], *, base: float, minimum: float, label_size: float = 10.5,
                       label_ls: float = 1.6) -> None:
    body.append(text_el(x, y, label, label_size, p["faint"], weight="600", mono=True, ls=label_ls))
    label_w = estimate_text_width(label, label_size, "600", label_ls, True)
    value_x = x + label_w + 8
    value_text, vsize = fit_text(compact_count(value), end_x - value_x, base, minimum, weight="600")
    body.append(text_el(value_x, y, esc(value_text), vsize, p["muted"] if value is None else p["ink"], weight="600"))


def _draw_language_group(body: list[str], x: float, y: float, label: str | None, meta: Mapping[str, Any],
                         end_x: float, p: Mapping[str, str], *, base: float, minimum: float,
                         r: float = 4.2, show_label: bool = True, label_size: float = 10.5,
                         label_ls: float = 1.6) -> None:
    info = language_info(meta.get("language"))
    cursor = x
    if show_label and label:
        body.append(text_el(x, y, label, label_size, p["faint"], weight="600", mono=True, ls=label_ls))
        cursor += estimate_text_width(label, label_size, "600", label_ls, True) + 8
    body.append(_indicator_svg(cursor + r, y - base * 0.29, info, p, r))
    text_x = cursor + 2 * r + 6
    display = info["language"] if info["language"] else "—"
    value, tsize = fit_text(display, end_x - text_x, base, minimum, weight="600")
    body.append(text_el(text_x, y, esc(value), tsize, p["ink"] if info["language"] else p["muted"], weight="600"))


def _draw_language_row(body: list[str], x: float, y: float, meta: Mapping[str, Any], end_x: float,
                       p: Mapping[str, str], *, base: float, minimum: float, r: float = 4.3) -> None:
    _draw_language_group(body, x, y, None, meta, end_x, p, base=base, minimum=minimum, r=r, show_label=False)


# --------------------------------------------------------------------------- #
# Family B cards
# --------------------------------------------------------------------------- #

def _render_featured_desktop(project: Mapping[str, Any], meta: Mapping[str, Any], index: str, p: Mapping[str, str]) -> str:
    w, h = TIER_DIMENSIONS["featured"]["desktop"]
    body = _frame(w, h, p)
    body.append(rect(480, 28, 40, 2.5, p["accent"]))
    body.append(text_el(500, 52, "FEATURED PROJECT", 11, p["accent"], weight="600", anchor="middle", mono=True, ls=2.2))
    title_text, title_size = fit_text(project_name(project), 872, 64.0, 34.0, weight="700", ls=-1.4)
    body.append(text_el(500, 124, esc(title_text), title_size, p["ink"], weight="700", anchor="middle", ls=-1.4))
    by_text, by_size = fit_byline(project, 872, 18.5, 13.0)
    body.append(byline_el(500, 160, by_text, by_size, p, anchor="middle"))
    body.append(line(64, 190, 936, 190, p["rule"]))
    _draw_metric_group(body, 64, 226, "STARS", meta.get("stars"), 224, p, base=17.0, minimum=12.0)
    body.append(line(232, 205, 232, 237, p["rule"]))
    _draw_metric_group(body, 256, 226, "FORKS", meta.get("forks"), 416, p, base=17.0, minimum=12.0)
    body.append(line(424, 205, 424, 237, p["rule"]))
    _draw_language_group(body, 448, 226, "LANGUAGE", meta, 960, p, base=17.0, minimum=13.0, r=4.2, show_label=True)
    return _doc_svg(w, h, card_title(project, "featured"), card_desc(project, meta, "featured", index, "desktop"), body)


def _render_featured_narrow(project: Mapping[str, Any], meta: Mapping[str, Any], index: str, p: Mapping[str, str]) -> str:
    w, h = TIER_DIMENSIONS["featured"]["narrow"]
    body = _frame(w, h, p)
    body.append(rect(164, 20, 32, 2.5, p["accent"]))
    body.append(text_el(180, 42, "FEATURED PROJECT", 10.5, p["accent"], weight="600", anchor="middle", mono=True, ls=1.5))
    title_text, title_size = fit_text(project_name(project), 320, 34.0, 19.0, weight="700", ls=-0.7)
    body.append(text_el(180, 84, esc(title_text), title_size, p["ink"], weight="700", anchor="middle", ls=-0.7))
    by_text, by_size = fit_byline(project, 320, 15.0, 11.5)
    body.append(byline_el(180, 109, by_text, by_size, p, anchor="middle"))
    body.append(line(20, 127, 340, 127, p["rule"]))
    _draw_language_row(body, 20, 153, meta, 340, p, base=15.5, minimum=11.5)
    _draw_metric_group(body, 20, 183, "STARS", meta.get("stars"), 170, p, base=15.5, minimum=12.0)
    _draw_metric_group(body, 184, 183, "FORKS", meta.get("forks"), 340, p, base=15.5, minimum=12.0)
    return _doc_svg(w, h, card_title(project, "featured"), card_desc(project, meta, "featured", index, "narrow"), body)


def _render_highlight_desktop(project: Mapping[str, Any], meta: Mapping[str, Any], index: str, p: Mapping[str, str]) -> str:
    w, h = TIER_DIMENSIONS["community-highlight"]["desktop"]
    body = _frame(w, h, p)
    body.append(text_el(44, 38, "INDEX", 10.5, p["accent"], weight="600", mono=True, ls=1.8))
    body.append(text_el(38, 140, esc(index), 84, p["index"], weight="700", ls=-1.8))
    body.append(line(172, 30, 172, 154, p["rule"]))
    body.append(rect(198, 35, 22, 2.5, p["accent"]))
    body.append(text_el(232, 46, "COMMUNITY HIGHLIGHT", 11, p["muted"], weight="600", mono=True, ls=1.9))
    title_text, title_size = fit_text(project_name(project), 762, 44.0, 27.0, weight="700", ls=-0.9)
    body.append(text_el(198, 96, esc(title_text), title_size, p["ink"], weight="700", ls=-0.9))
    by_text, by_size = fit_byline(project, 762, 18.0, 13.0)
    body.append(byline_el(198, 128, by_text, by_size, p))
    body.append(line(198, 146, 960, 146, p["rule"]))
    _draw_metric_group(body, 198, 174, "STARS", meta.get("stars"), 354, p, base=17.0, minimum=12.0)
    body.append(line(360, 158, 360, 181, p["rule"]))
    _draw_metric_group(body, 384, 174, "FORKS", meta.get("forks"), 530, p, base=17.0, minimum=12.0)
    body.append(line(540, 158, 540, 181, p["rule"]))
    _draw_language_group(body, 566, 174, "LANGUAGE", meta, 960, p, base=17.0, minimum=13.0, r=4.2, show_label=True)
    return _doc_svg(w, h, card_title(project, "community-highlight"),
                    card_desc(project, meta, "community-highlight", index, "desktop"), body)


def _render_highlight_narrow(project: Mapping[str, Any], meta: Mapping[str, Any], index: str, p: Mapping[str, str]) -> str:
    w, h = TIER_DIMENSIONS["community-highlight"]["narrow"]
    body = _frame(w, h, p)
    body.append(text_el(20, 27, "INDEX", 10, p["accent"], weight="600", mono=True, ls=1.4))
    body.append(text_el(20, 61, esc(index), 34, p["index"], weight="700", ls=-1.0))
    body.append(line(66, 18, 66, 67, p["rule"]))
    body.append(rect(82, 20, 18, 2.5, p["accent"]))
    body.append(text_el(106, 32, "COMMUNITY HIGHLIGHT", 10.5, p["muted"], weight="600", mono=True, ls=1.1))
    title_text, title_size = fit_text(project_name(project), 320, 29.0, 18.0, weight="700", ls=-0.5)
    body.append(text_el(20, 94, esc(title_text), title_size, p["ink"], weight="700", ls=-0.5))
    by_text, by_size = fit_byline(project, 320, 14.5, 11.5)
    body.append(byline_el(20, 118, by_text, by_size, p))
    body.append(line(20, 134, 340, 134, p["rule"]))
    _draw_language_row(body, 20, 157, meta, 340, p, base=15.5, minimum=11.5)
    _draw_metric_group(body, 20, 181, "STARS", meta.get("stars"), 170, p, base=15.5, minimum=12.0)
    _draw_metric_group(body, 184, 181, "FORKS", meta.get("forks"), 340, p, base=15.5, minimum=12.0)
    return _doc_svg(w, h, card_title(project, "community-highlight"),
                    card_desc(project, meta, "community-highlight", index, "narrow"), body)


def _render_community_desktop(project: Mapping[str, Any], meta: Mapping[str, Any], index: str, p: Mapping[str, str]) -> str:
    w, h = TIER_DIMENSIONS["community"]["desktop"]
    body = _frame(w, h, p)
    body.append(text_el(40, 36, "INDEX", 10, p["accent"], weight="600", mono=True, ls=1.6))
    body.append(text_el(40, 106, esc(index), 48, p["index"], weight="700", ls=-1.3))
    body.append(line(110, 28, 110, 122, p["rule"]))
    body.append(text_el(136, 40, "COMMUNITY PROJECT", 10.5, p["faint"], weight="600", mono=True, ls=1.8))
    title_text, title_size = fit_text(project_name(project), 460, 30.0, 19.0, weight="700", ls=-0.4)
    body.append(text_el(136, 80, esc(title_text), title_size, p["ink"], weight="700", ls=-0.4))
    by_text, by_size = fit_byline(project, 460, 15.0, 11.5)
    body.append(byline_el(136, 106, by_text, by_size, p))
    body.append(line(620, 28, 620, 122, p["rule"]))
    body.append(text_el(652, 42, "LANGUAGE", 10, p["faint"], weight="600", mono=True, ls=1.7))
    info = language_info(meta.get("language"))
    body.append(_indicator_svg(656.0, 65 - 15.5 * 0.29, info, p, 4.0))
    text_x = 652 + 8 + 7
    display = info["language"] if info["language"] else "—"
    lang_text, lang_size = fit_text(display, 960 - text_x, 15.5, 11.5, weight="600")
    body.append(text_el(text_x, 65, esc(lang_text), lang_size, p["ink"] if info["language"] else p["muted"], weight="600"))
    body.append(line(652, 82, 960, 82, p["rule"]))
    body.append(text_el(652, 104, "STARS", 10, p["faint"], weight="600", mono=True, ls=1.7))
    stars_text, stars_size = fit_text(compact_count(meta.get("stars")), 120, 16.0, 12.0, weight="600")
    body.append(text_el(652, 127, esc(stars_text), stars_size, p["muted"] if meta.get("stars") is None else p["ink"], weight="600"))
    body.append(line(790, 94, 790, 134, p["rule"]))
    body.append(text_el(808, 104, "FORKS", 10, p["faint"], weight="600", mono=True, ls=1.7))
    forks_text, forks_size = fit_text(compact_count(meta.get("forks")), 132, 16.0, 12.0, weight="600")
    body.append(text_el(808, 127, esc(forks_text), forks_size, p["muted"] if meta.get("forks") is None else p["ink"], weight="600"))
    return _doc_svg(w, h, card_title(project, "community"),
                    card_desc(project, meta, "community", index, "desktop"), body)


def _render_community_narrow(project: Mapping[str, Any], meta: Mapping[str, Any], index: str, p: Mapping[str, str]) -> str:
    w, h = TIER_DIMENSIONS["community"]["narrow"]
    body = _frame(w, h, p)
    body.append(text_el(20, 25, "INDEX", 10, p["accent"], weight="600", mono=True, ls=1.4))
    body.append(text_el(20, 54, esc(index), 28, p["index"], weight="700", ls=-0.8))
    body.append(line(58, 15, 58, 60, p["rule"]))
    body.append(text_el(72, 31, "COMMUNITY PROJECT", 10.5, p["faint"], weight="600", mono=True, ls=1.2))
    title_text, title_size = fit_text(project_name(project), 320, 26.0, 16.0, weight="700", ls=-0.3)
    body.append(text_el(20, 84, esc(title_text), title_size, p["ink"], weight="700", ls=-0.3))
    by_text, by_size = fit_byline(project, 320, 14.5, 11.5)
    body.append(byline_el(20, 107, by_text, by_size, p))
    body.append(line(20, 123, 340, 123, p["rule"]))
    _draw_language_row(body, 20, 146, meta, 340, p, base=15.5, minimum=11.5)
    _draw_metric_group(body, 20, 170, "STARS", meta.get("stars"), 170, p, base=15.5, minimum=12.0)
    _draw_metric_group(body, 184, 170, "FORKS", meta.get("forks"), 340, p, base=15.5, minimum=12.0)
    return _doc_svg(w, h, card_title(project, "community"),
                    card_desc(project, meta, "community", index, "narrow"), body)


CARD_RENDERERS = {
    ("featured", "desktop"): _render_featured_desktop,
    ("featured", "narrow"): _render_featured_narrow,
    ("community-highlight", "desktop"): _render_highlight_desktop,
    ("community-highlight", "narrow"): _render_highlight_narrow,
    ("community", "desktop"): _render_community_desktop,
    ("community", "narrow"): _render_community_narrow,
}


def render_card(project: Mapping[str, Any], meta: Mapping[str, Any], tier: str, index: str,
                theme: str, layout: str) -> str:
    if (tier, layout) not in CARD_RENDERERS:
        raise ValueError(f"unsupported card tier/layout: {tier}/{layout}")
    return CARD_RENDERERS[(tier, layout)](project, meta, index, TOKENS[theme])


# --------------------------------------------------------------------------- #
# Hero A and section banners
# --------------------------------------------------------------------------- #

def _wordmark(x: float, y: float, size: float, p: Mapping[str, str], anchor: str | None = None) -> str:
    attrs = [f'x="{num(x)}"', f'y="{num(y)}"', f'font-size="{num(size)}"', f'fill="{p["ink"]}"',
             'font-weight="700"', 'letter-spacing="0.8"']
    if anchor:
        attrs.append(f'text-anchor="{anchor}"')
    markup = (
        f'<tspan fill="{p["ink"]}">V</tspan>'
        f'<tspan fill="{p["accent"]}">Ξ</tspan>'
        f'<tspan fill="{p["ink"]}">RN</tspan>'
    )
    return f'<text {" ".join(attrs)}>{markup}</text>'


def render_hero(theme: str, narrow: bool, alt: str) -> str:
    p = TOKENS[theme]
    if not narrow:
        w, h = HERO_DIMENSIONS["desktop"]
        body = _frame(w, h, p)
        body.append(text_el(56, 52, "ø", 24, p["accent"], weight="600"))
        body.append(text_el(84, 49, "FORMERLY NULLSEC COMMUNITY", 12.5, p["faint"], weight="600", mono=True, ls=1.8))
        body.append(_wordmark(600, 170, 112, p, anchor="middle"))
        body.append(text_el(600, 222, "OPEN SOURCE  ·  DIGITAL SOVEREIGNTY  ·  PRIVACY  ·  COMMUNITY",
                            13, p["muted"], weight="600", anchor="middle", mono=True, ls=2.0))
        desc = (f"{alt}. Centred VΞRN wordmark on a warm paper panel with a discreet former NullSec Community "
                "reference and values: open source, digital sovereignty, privacy, community.")
    else:
        w, h = HERO_DIMENSIONS["narrow"]
        body = _frame(w, h, p)
        body.append(text_el(20, 34, "ø", 18, p["accent"], weight="600"))
        body.append(text_el(42, 32, "FORMERLY NULLSEC COMMUNITY", 10.5, p["faint"], weight="600", mono=True, ls=1.2))
        body.append(_wordmark(180, 102, 70, p, anchor="middle"))
        body.append(text_el(180, 133, "OPEN SOURCE · DIGITAL SOVEREIGNTY", 10.5, p["muted"], weight="600", anchor="middle", mono=True, ls=1.0))
        body.append(text_el(180, 149, "PRIVACY · COMMUNITY", 10.5, p["muted"], weight="600", anchor="middle", mono=True, ls=1.0))
        desc = (f"{alt}. Narrow Hero A layout with a centred VΞRN wordmark, discreet former NullSec Community "
                "reference and values: open source, digital sovereignty, privacy, community.")
    return _doc_svg(w, h, "VΞRN — Quiet Wordmark", desc, body, id_prefix="hero")


def render_banner(style_id: str, section_id: str, title: str, theme: str, narrow: bool) -> str:
    if style_id not in ("banner-a", "banner-b"):
        raise ValueError(f"unsupported banner style: {style_id}")
    p = TOKENS[theme]
    note = BANNER_NOTES[section_id]
    if not narrow:
        w, h = (1000, 88) if style_id == "banner-a" else (1000, 80)
        body = _frame(w, h, p)
        note_w = estimate_text_width(note, 10.5, "600", 1.7, True)
        note_x = 960
        if style_id == "banner-a":
            body.append(text_el(40, 53, BANNER_NOTES.get(section_id + ":index", ""), 12, p["accent"], weight="700", mono=True, ls=1.6))
            body.append(line(68, 30, 68, 58, p["rule"]))
            title_x = 86
            body.append(text_el(note_x, 53, esc(note), 10.5, p["faint"], weight="600", anchor="end", mono=True, ls=1.7))
            title_base, y = 28.0, 54
        else:
            body.append(rect(40, 35, 22, 2.5, p["accent"]))
            title_x = 76
            body.append(text_el(note_x, 48, esc(note), 10.5, p["faint"], weight="600", anchor="end", mono=True, ls=1.7))
            title_base, y = 27.0, 48
        title_text, title_size = fit_text(title, note_x - note_w - 28 - title_x, title_base, 19.0, weight="700", ls=-0.5)
        body.append(text_el(title_x, y, esc(title_text), title_size, p["ink"], weight="700", ls=-0.5))
        desc = f"Section banner: {title}. Curatorial note: {note}."
    else:
        w, h = NARROW_WIDTH, 60
        body = _frame(w, h, p)
        if style_id == "banner-a":
            # Index number is not stored in the catalog; keep title-fit layout for compatibility.
            title_x = 60
            body.append(line(46, 20, 46, 40, p["rule"]))
        else:
            body.append(rect(20, 30, 20, 2.5, p["accent"]))
            title_x = 52
        title_text, title_size = fit_text(title, 340 - title_x, 22.0, 16.0, weight="700", ls=-0.3)
        body.append(text_el(title_x, 39, esc(title_text), title_size, p["ink"], weight="700", ls=-0.3))
        desc = f"Narrow section banner: {title}. Curatorial note omitted visually at narrow width: {note}."
    return _doc_svg(w, h, f"{title} — section banner", desc, body, id_prefix="banner")


# --------------------------------------------------------------------------- #
# Navigation components and community identity
# --------------------------------------------------------------------------- #

def _icon_path(kind: str, x: float, y: float, size: float, color: str) -> str:
    """Small restrained vector glyph drawn within a size x size square."""
    s = size
    if kind == "discord":
        scale = s / 64.0
        ty = y + s * 0.125
        return (
            f'<path transform="translate({num(x)} {num(ty)}) scale({num(scale)})" '
            f'd="{DISCORD_GLYPH_PATH}" fill="{color}"/>'
        )
    if kind == "docs":
        sw = max(1.1, s * 0.095)
        return (
            f'<g fill="none" stroke="{color}" stroke-width="{num(sw)}" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="M {num(x+s*0.22)} {num(y+s*0.08)} H {num(x+s*0.60)} L {num(x+s*0.80)} {num(y+s*0.28)} '
            f'V {num(y+s*0.92)} H {num(x+s*0.22)} Z"/>'
            f'<path d="M {num(x+s*0.60)} {num(y+s*0.08)} V {num(y+s*0.28)} H {num(x+s*0.80)}"/>'
            f'<path d="M {num(x+s*0.34)} {num(y+s*0.50)} H {num(x+s*0.68)}"/>'
            f'<path d="M {num(x+s*0.34)} {num(y+s*0.67)} H {num(x+s*0.68)}"/>'
            f'</g>'
        )
    if kind == "website":
        sw = max(1.1, s * 0.095)
        cx, cy, r = x + s * 0.5, y + s * 0.5, s * 0.40
        return (
            f'<g fill="none" stroke="{color}" stroke-width="{num(sw)}" stroke-linecap="round">'
            f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}"/>'
            f'<ellipse cx="{num(cx)}" cy="{num(cy)}" rx="{num(r*0.45)}" ry="{num(r)}"/>'
            f'<path d="M {num(cx-r)} {num(cy)} H {num(cx+r)}"/>'
            f'<path d="M {num(cx-r*0.86)} {num(cy-r*0.42)} H {num(cx+r*0.86)}"/>'
            f'<path d="M {num(cx-r*0.86)} {num(cy+r*0.42)} H {num(cx+r*0.86)}"/>'
            f'</g>'
        )
    if kind == "github":
        sw = max(1.1, s * 0.095)
        return (
            f'<g fill="none" stroke="{color}" stroke-width="{num(sw)}" stroke-linecap="round" stroke-linejoin="round">'
            f'<rect x="{num(x+s*0.36)}" y="{num(y+s*0.08)}" width="{num(s*0.28)}" height="{num(s*0.24)}" rx="{num(s*0.05)}"/>'
            f'<rect x="{num(x+s*0.08)}" y="{num(y+s*0.66)}" width="{num(s*0.28)}" height="{num(s*0.24)}" rx="{num(s*0.05)}"/>'
            f'<rect x="{num(x+s*0.64)}" y="{num(y+s*0.66)}" width="{num(s*0.28)}" height="{num(s*0.24)}" rx="{num(s*0.05)}"/>'
            f'<path d="M {num(x+s*0.5)} {num(y+s*0.32)} V {num(y+s*0.50)}"/>'
            f'<path d="M {num(x+s*0.22)} {num(y+s*0.66)} V {num(y+s*0.50)} H {num(x+s*0.78)} V {num(y+s*0.66)}"/>'
            f'</g>'
        )
    if kind == "maintainer":
        sw = max(1.1, s * 0.095)
        return (
            f'<g fill="none" stroke="{color}" stroke-width="{num(sw)}" stroke-linecap="round" stroke-linejoin="round">'
            f'<circle cx="{num(x+s*0.5)}" cy="{num(y+s*0.32)}" r="{num(s*0.16)}"/>'
            f'<path d="M {num(x+s*0.18)} {num(y+s*0.90)} C {num(x+s*0.20)} {num(y+s*0.62)} '
            f'{num(x+s*0.80)} {num(y+s*0.62)} {num(x+s*0.82)} {num(y+s*0.90)}"/>'
            f'</g>'
        )
    # repository (default): git branch glyph
    sw = max(1.1, s * 0.095)
    return (
        f'<g fill="none" stroke="{color}" stroke-width="{num(sw)}" stroke-linecap="round" stroke-linejoin="round">'
        f'<circle cx="{num(x+s*0.30)}" cy="{num(y+s*0.22)}" r="{num(s*0.13)}"/>'
        f'<circle cx="{num(x+s*0.30)}" cy="{num(y+s*0.78)}" r="{num(s*0.13)}"/>'
        f'<circle cx="{num(x+s*0.72)}" cy="{num(y+s*0.34)}" r="{num(s*0.13)}"/>'
        f'<path d="M {num(x+s*0.30)} {num(y+s*0.35)} V {num(y+s*0.65)}"/>'
        f'<path d="M {num(x+s*0.72)} {num(y+s*0.47)} V {num(y+s*0.58)} Q {num(x+s*0.72)} {num(y+s*0.72)} '
        f'{num(x+s*0.55)} {num(y+s*0.72)} H {num(x+s*0.43)}"/>'
        f'</g>'
    )


def link_button_dimensions(label: str, kind: str, narrow: bool) -> tuple[int, int]:
    """Content-driven pill size: icon + label + padding, capped for long labels."""
    font = 11.5 if narrow else 13.0
    pad = 11.0 if narrow else 15.0
    icon = 12.0 if narrow else 15.0
    gap = 5.0 if narrow else 7.0
    text_w = estimate_text_width(label, font, "600")
    width = int(math.ceil(pad * 2 + icon + gap + text_w))
    minimum = 78 if narrow else 96
    layout = "narrow" if narrow else "desktop"
    return (
        min(max(minimum, width), LINK_BUTTON_MAX_WIDTH[layout]),
        LINK_BUTTON_HEIGHT[layout],
    )


def render_link_button(label: str, kind: str, theme: str, narrow: bool, primary: bool = False) -> str:
    """Render a compact, intrinsic-width link pill with a restrained icon and label."""
    p = TOKENS[theme]
    w, h = link_button_dimensions(label, kind, narrow)
    pad = 11.0 if narrow else 15.0
    icon = 12.0 if narrow else 15.0
    gap = 5.0 if narrow else 7.0
    font = 11.5 if narrow else 13.0
    fill = p["accent"] if primary else p["panel"]
    ink = p["primary_ink"] if primary else p["ink"]
    icon_color = ink if primary else (("#5865F2" if theme == "light" else "#8C9BFF") if kind == "discord" else p["accent"])
    body = [rect(0, 0, w, h, fill, rx=9)]
    if not primary:
        body.append(
            f'<rect x="0.5" y="0.5" width="{num(w - 1)}" height="{num(h - 1)}" rx="9" '
            f'fill="none" stroke="{p["rule"]}" stroke-width="1"/>'
        )
    body.append(_icon_path(kind, pad, (h - icon) / 2, icon, icon_color))
    text_x = pad + icon + gap
    text_w = w - text_x - pad
    label_text, label_size = fit_text(
        label, text_w, font, 10.5 if narrow else 11.0, weight="600"
    )
    body.append(text_el(text_x, h / 2 + label_size * 0.36, esc(label_text), label_size, ink, weight="600"))
    return _doc_svg(
        w, h, f"{label} link", f"{label} resource link button ({kind}).", body, id_prefix="nav"
    )


def render_resource_card(
    label: str,
    kind: str,
    description: str,
    theme: str,
    narrow: bool,
    *,
    server_icon_data_uri: str | None = None,
) -> str:
    """Render a larger Explore destination card, using the official server icon for Discord."""
    p = TOKENS[theme]
    w, h = RESOURCE_CARD_DIMENSIONS["narrow" if narrow else "desktop"]
    primary = kind == "website"
    border = p["accent"] if primary else p["rule"]
    body = [rect(0, 0, w, h, p["panel"], rx=12)]
    body.append(
        f'<rect x="0.5" y="0.5" width="{num(w - 1)}" height="{num(h - 1)}" rx="12" '
        f'fill="none" stroke="{border}" stroke-width="{1.5 if primary else 1}"/>'
    )
    tile_x, tile_y, tile = 16.0, 22.0, 36.0
    if kind == "discord" and server_icon_data_uri:
        body.append(f'<clipPath id="rcd-icon"><rect x="{num(tile_x)}" y="{num(tile_y)}" width="{num(tile)}" height="{num(tile)}" rx="9"/></clipPath>')
        body.append(
            f'<image href="{server_icon_data_uri}" x="{num(tile_x)}" y="{num(tile_y)}" '
            f'width="{num(tile)}" height="{num(tile)}" preserveAspectRatio="xMidYMid slice" clip-path="url(#rcd-icon)"/>'
        )
        body.append(
            f'<rect x="{num(tile_x + 0.5)}" y="{num(tile_y + 0.5)}" width="{num(tile - 1)}" height="{num(tile - 1)}" '
            f'rx="9" fill="none" stroke="{p["rule"]}" stroke-width="1"/>'
        )
    else:
        tile_fill = p["accent"] if primary else p["panel_alt"]
        icon_color = p["primary_ink"] if primary else p["accent"]
        body.append(rect(tile_x, tile_y, tile, tile, tile_fill, rx=9))
        body.append(_icon_path(kind, tile_x + 9, tile_y + 9, 18, icon_color))
    body.append(rect(64, 16, 18, 2.5, p["accent"]))
    eyebrow = {
        "website": "WEBSITE", "discord": "DISCORD",
        "github": "GITHUB", "maintainer": "MAINTAINER",
    }.get(kind, "RESOURCE")
    body.append(text_el(64, 34, eyebrow, 9.5, p["accent"] if primary else p["faint"], weight="600", mono=True, ls=1.4))
    title_w = w - 64 - 28
    title_text, title_size = fit_text(label, title_w, 14.5, 10.5, weight="700", ls=-0.25)
    body.append(text_el(64, 58, esc(title_text), title_size, p["ink"], weight="700", ls=-0.25))
    body.append(text_el(w - 15, 31, "↗", 12, p["accent"] if primary else p["faint"], weight="700", anchor="end"))
    return _doc_svg(
        w, h, f"{label} — Explore VΞRN", f"{label} — {description}", body, id_prefix="rcd"
    )


def render_community_identity(
    theme: str,
    narrow: bool,
    discord_config: Mapping[str, Any],
    server_icon_data_uri: str,
) -> str:
    """Compact top-of-profile Discord identity using the official server icon."""
    p = TOKENS[theme]
    w, h = COMMUNITY_IDENTITY_DIMENSIONS["narrow" if narrow else "desktop"]
    server_name = str(discord_config["serverName"])
    message = str(discord_config["message"])
    body = _frame(w, h, p)
    if not narrow:
        ix, iy, size = 18.0, 14.0, 48.0
        tx = 80.0
        body.append(f'<clipPath id="ci-icon"><rect x="{num(ix)}" y="{num(iy)}" width="{num(size)}" height="{num(size)}" rx="12"/></clipPath>')
        body.append(
            f'<image href="{server_icon_data_uri}" x="{num(ix)}" y="{num(iy)}" width="{num(size)}" height="{num(size)}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#ci-icon)"/>'
        )
        body.append(f'<rect x="{num(ix + 0.5)}" y="{num(iy + 0.5)}" width="{num(size - 1)}" height="{num(size - 1)}" rx="12" fill="none" stroke="{p["rule"]}" stroke-width="1"/>')
        body.append(text_el(tx, 26, "COMMUNITY ON DISCORD", 9.5, p["accent"], weight="600", mono=True, ls=1.5))
        title_text, title_size = fit_text(server_name, w - tx - 18 - 66, 17.0, 13.0, weight="700", ls=-0.3)
        body.append(text_el(tx, 48, esc(title_text), title_size, p["ink"], weight="700", ls=-0.3))
        body.append(text_el(tx, 65, esc(message), 10.5, p["muted"], weight="500"))
        body.append(text_el(w - 18, 42, "Join →", 11.5, p["accent"], weight="700", anchor="end"))
        desc = f"{server_name} on Discord. {message} Community identity link."
    else:
        ix, iy, size = 16.0, 18.0, 44.0
        tx = 72.0
        body.append(f'<clipPath id="ci-icon"><rect x="{num(ix)}" y="{num(iy)}" width="{num(size)}" height="{num(size)}" rx="11"/></clipPath>')
        body.append(
            f'<image href="{server_icon_data_uri}" x="{num(ix)}" y="{num(iy)}" width="{num(size)}" height="{num(size)}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#ci-icon)"/>'
        )
        body.append(f'<rect x="{num(ix + 0.5)}" y="{num(iy + 0.5)}" width="{num(size - 1)}" height="{num(size - 1)}" rx="11" fill="none" stroke="{p["rule"]}" stroke-width="1"/>')
        body.append(text_el(tx, 25, "COMMUNITY ON DISCORD", 8.8, p["accent"], weight="600", mono=True, ls=1.2))
        title_text, title_size = fit_text(server_name, w - tx - 16, 14.5, 11.5, weight="700", ls=-0.2)
        body.append(text_el(tx, 46, esc(title_text), title_size, p["ink"], weight="700", ls=-0.2))
        body.append(text_el(tx, 62, esc(message), 9.6, p["muted"], weight="500"))
        body.append(text_el(w - 16, 80, "Join →", 10.5, p["accent"], weight="700", anchor="end"))
        desc = f"{server_name} on Discord. {message} Narrow community identity link."
    return _doc_svg(w, h, "VΞRN community on Discord", desc, body, id_prefix="ci")


# --------------------------------------------------------------------------- #
# README composition
# --------------------------------------------------------------------------- #

def _picture(base: str, alt: str, *, narrow: bool = True, full_width: bool = True) -> str:
    sources = []
    if narrow:
        sources.append(f'  <source media="(prefers-color-scheme: dark) and (max-width: {NARROW_MAX_WIDTH}px)" srcset="{base}-dark-narrow.svg">')
        sources.append(f'  <source media="(max-width: {NARROW_MAX_WIDTH}px)" srcset="{base}-light-narrow.svg">')
    sources.append(f'  <source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">')
    width_attr = ' width="100%"' if full_width else ""
    return (
        "<picture>\n" + "\n".join(sources) + "\n"
        f'  <img src="{base}-light.svg" alt="{esc(alt)}"{width_attr}>\n'
        "</picture>"
    )


def _md_cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _ready_projects(catalog: Mapping[str, Any], tier: str) -> list[Mapping[str, Any]]:
    return sorted(
        (p for p in catalog["projects"] if p.get("tier") == tier and p["publication"]["status"] == "ready"),
        key=lambda p: (p["order"], p["id"]),
    )


def _discord_alt(discord_config: Mapping[str, Any], discord_state: Mapping[str, Any]) -> str:
    invite_url = str(discord_config["inviteUrl"])
    display_invite = invite_url.removeprefix("https://")
    server_name = str(discord_config["serverName"])
    if discord_state.get("status") == "ok":
        return (
            f"{server_name} on Discord — approximately {discord_state['members']:,} members and "
            f"{discord_state['online']:,} online. {discord_config['message']} Join at {display_invite}."
        )
    return (
        f"{server_name} on Discord — {discord_config['message']} Community counts are "
        f"temporarily unavailable. Join at {display_invite}."
    )


def project_link_specs(project: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Ordered link specs for a project: primary repository, then secondary resources."""
    repo = project["repository"]
    specs: list[dict[str, Any]] = [{
        "slot": "repository", "kind": "repository", "label": "Repository",
        "url": repo["url"], "primary": True,
        "alt": f"Repository: {repo['owner']}/{repo['name']}",
    }]
    docs = project["links"].get("docs")
    if docs:
        specs.append({
            "slot": "docs", "kind": "docs", "label": "Documentation",
            "url": docs, "primary": False,
            "alt": f"Documentation: {project_name(project)}",
        })
    project_page = project["links"].get("projectPage")
    if project_page:
        specs.append({
            "slot": "website", "kind": "website", "label": "Website",
            "url": project_page, "primary": False,
            "alt": f"Website: {project_name(project)}",
        })
    return specs


def explore_link_specs(catalog: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Explore destinations with derived resource kind and stable asset key."""
    org = catalog["organization"]
    specs: list[dict[str, Any]] = []
    used: set[str] = set()
    for index, link in enumerate(catalog["presentation"]["explore"]["links"]):
        url = str(link["url"])
        if url.startswith("https://discord."):
            kind = "discord"
        elif url == org["url"]:
            kind = "github"
        elif url == org["maintainerUrl"]:
            kind = "maintainer"
        else:
            kind = "website"
        key = kind
        if key in used:
            key = f"{kind}-{index + 1}"
        used.add(key)
        specs.append({
            "key": key, "kind": kind, "label": link["label"], "url": url,
            "description": link["description"], "primary": kind == "website",
        })
    return specs


def _link_row(items: list[tuple[str, str, str]]) -> str:
    """Inline responsive picture-link row for GitHub README HTML blocks."""
    lines = ['<p align="center">']
    for index, (url, base, alt) in enumerate(items):
        picture = _picture(base, alt, narrow=True, full_width=False)
        anchor = [f'  <a href="{esc(url)}">']
        anchor.extend("    " + line for line in picture.splitlines())
        anchor.append("  </a>")
        if index < len(items) - 1:
            anchor[-1] += "&nbsp;&nbsp;"
        lines.extend(anchor)
    lines.append("</p>")
    return "\n".join(lines)


def _project_entry_markdown(project: Mapping[str, Any], meta: Mapping[str, Any], tier: str, index: str) -> str:
    alt = card_alt(project, meta, tier, index)
    picture = _picture(f"assets/cards/{project['id']}", alt)
    lines = [picture, "", project["editorial"]["description"].strip()]
    tech = project["editorial"].get("technicalContext")
    if tech:
        lines.extend(["", tech.strip()])
    nav_items = [
        (spec["url"], f"assets/nav/{project['id']}-{spec['slot']}", spec["alt"])
        for spec in project_link_specs(project)
    ]
    lines.extend(["", _link_row(nav_items)])
    return "\n".join(lines)


def _community_identity_alt(discord_config: Mapping[str, Any]) -> str:
    display_invite = str(discord_config["inviteUrl"]).removeprefix("https://")
    return (
        f"{discord_config['serverName']} on Discord — {discord_config['message']} "
        f"Join the community at {display_invite}."
    )


def render_readme(catalog: Mapping[str, Any], snapshot: Mapping[str, Any]) -> str:
    pres = catalog["presentation"]
    repos = snapshot.get("repos", {})
    discord_state = snapshot.get("discord") or {"status": "unavailable", "reason": "missing"}
    discord_config = pres["discord"]
    invite_url = discord_config["inviteUrl"]
    out: list[str] = [
        "<!-- GENERATED FILE — do not edit directly.",
        "     Source of truth: catalog/projects.json",
        "     Generator: scripts/generate_showcase.py",
        "     Published as: DEV-VERN/.github/profile/README.md",
        "-->",
        "",
        '<p align="center">',
    ]
    hero = _picture("assets/branding/hero", pres["hero"]["alt"], narrow=True).replace("\n", "\n  ")
    out.extend([f"  {hero}", "</p>", "", '<p align="center">', f"  <strong>{esc(pres['positioning'])}</strong>", "</p>", ""])

    # Community identity near the top, using the official Discord server icon.
    identity_pic = _picture("assets/generated/community-identity", _community_identity_alt(discord_config), narrow=True)
    out.extend([
        '<p align="center">',
        f'  <a href="{esc(invite_url)}">',
        *("    " + line for line in identity_pic.splitlines()),
        "  </a>",
        "</p>",
        "",
    ])

    out.extend(["## About VΞRN", ""])
    for paragraph in pres["about"]:
        out.extend([paragraph.strip(), ""])

    def banner(section_id: str, title: str) -> list[str]:
        return [_picture(f"assets/generated/sections/{section_id}", f"{title} section banner", narrow=True), ""]

    tier_section_map = {
        "featured": ("featured-projects", pres["tiers"]["featured"]["title"]),
        "community-highlight": ("community-highlights", pres["tiers"]["communityHighlights"]["title"]),
        "community": ("community-projects", pres["tiers"]["communityProjects"]["title"]),
    }
    for tier in TIER_ORDER:
        section_id, title = tier_section_map[tier]
        projects = _ready_projects(catalog, tier)
        out.extend([f"## {title}", ""])
        out.extend(banner(section_id, title))
        if projects:
            for i, project in enumerate(projects, start=1):
                key = f"{project['repository']['owner']}/{project['repository']['name']}"
                meta = repos.get(key)
                if not isinstance(meta, Mapping):
                    meta = {"status": "unavailable", "http_status": None, "reason": "missing_from_snapshot"}
                out.extend([_project_entry_markdown(project, meta, tier, f"{i:02d}"), ""])
        elif tier == "community":
            out.extend(["No community projects are currently selected.", ""])

    build = pres["build"]
    out.extend([f"## {build['title']}", ""])
    out.extend(banner("build-with-vern", build["title"]))
    for paragraph in build["body"]:
        out.extend([paragraph.strip(), ""])
    discord_pic = _picture("assets/generated/discord-widget", _discord_alt(discord_config, discord_state), narrow=False)
    out.extend([
        '<p align="center">',
        f'  <a href="{esc(invite_url)}">',
        "    " + discord_pic.replace("\n", "\n    "),
        "  </a>",
        "</p>",
        "",
    ])

    explore = pres["explore"]
    out.extend([f"## {explore['title']}", ""])
    out.extend(banner("explore-vern", explore["title"]))
    explore_items: list[tuple[str, str, str]] = []
    for spec in explore_link_specs(catalog):
        alt = f"{spec['label']} — {spec['description']}"
        if spec["kind"] == "discord":
            alt = f"{spec['label']} — {discord_config['serverName']}. {spec['description']}"
        explore_items.append((spec["url"], f"assets/nav/explore-{spec['key']}", alt))
    out.extend([_link_row(explore_items), ""])
    out.extend(['<p align="center">', f"  <sub>{esc(pres['footer'])}</sub>", "</p>", ""])
    return "\n".join(out)
