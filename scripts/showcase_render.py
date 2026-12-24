#!/usr/bin/env python3
"""Production SVG and README rendering for the approved VΞRN visual system.

Renders Hero A, the Family B cards (Featured / Community Highlights / Community
Projects, desktop + narrow, light + dark), section banners (Styles A/B), and
the native-Markdown profile README. The Discord widget renderer remains in
generate_showcase.py and is intentionally untouched.
"""
from __future__ import annotations

import json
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
    },
    "dark": {
        "panel": "#141414", "ink": "#F4F4F2", "muted": "#ADADA8", "faint": "#85857F",
        "rule": "#2D2D2D", "accent": "#FF66C4", "index": "#6A6A66", "indicator_outline": "#85857F",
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
# README composition
# --------------------------------------------------------------------------- #

def _picture(base: str, alt: str, *, narrow: bool = True) -> str:
    sources = []
    if narrow:
        sources.append(f'  <source media="(prefers-color-scheme: dark) and (max-width: {NARROW_MAX_WIDTH}px)" srcset="{base}-dark-narrow.svg">')
        sources.append(f'  <source media="(max-width: {NARROW_MAX_WIDTH}px)" srcset="{base}-light-narrow.svg">')
    sources.append(f'  <source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">')
    return (
        "<picture>\n" + "\n".join(sources) + "\n"
        f'  <img src="{base}-light.svg" alt="{esc(alt)}" width="100%">\n'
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


def _project_links_markdown(project: Mapping[str, Any]) -> str:
    parts = [f"[Repository]({project['repository']['url']})"]
    docs = project["links"].get("docs")
    if docs:
        parts.append(f"[Documentation]({docs})")
    project_page = project["links"].get("projectPage")
    if project_page:
        parts.append(f"[VΞRN project page]({project_page})")
    return " · ".join(parts)


def _project_entry_markdown(project: Mapping[str, Any], meta: Mapping[str, Any], tier: str, index: str) -> str:
    alt = card_alt(project, meta, tier, index)
    picture = _picture(f"assets/cards/{project['id']}", alt)
    lines = [picture, "", project["editorial"]["description"].strip()]
    tech = project["editorial"].get("technicalContext")
    if tech:
        lines.extend(["", tech.strip()])
    lines.extend(["", _project_links_markdown(project)])
    return "\n".join(lines)


def render_readme(catalog: Mapping[str, Any], snapshot: Mapping[str, Any]) -> str:
    pres = catalog["presentation"]
    repos = snapshot.get("repos", {})
    discord_state = snapshot.get("discord") or {"status": "unavailable", "reason": "missing"}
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
    discord_config = pres["discord"]
    invite_url = discord_config["inviteUrl"]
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
    for link in explore["links"]:
        out.append(f"- [{_md_cell(link['label'])}]({link['url']}) — {_md_cell(link['description'])}")
    out.extend(["", '<p align="center">', f"  <sub>{esc(pres['footer'])}</sub>", "</p>", ""])
    return "\n".join(out)
