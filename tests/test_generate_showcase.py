#!/usr/bin/env python3
"""Tests for the Catalog v2 showcase generator, renderers, verifier and assets."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import generate_showcase as gen  # noqa: E402
import showcase_render as sr  # noqa: E402

DEFER = os.environ.get("SHOWCASE_DEFER_COMMITTED_CHECKS") == "1"
DISCORD_HASHES = {
    "profile/assets/generated/discord-widget-light.svg": "ceb1a764bcf1538f2b4bbf3aa191260e27da489ab0b8badaa862d368bed4aff1",
    "profile/assets/generated/discord-widget-dark.svg": "aa9f3a9e0e02029ec9c165bf21b01391b2f98dfbbb9c497f1de6594a7cc48167",
}
PRESERVED_DISCORD_HASHES = {
    **DISCORD_HASHES,
    "profile/assets/generated/community-identity-light.svg": "26ced455c36484a7c180cc064d2d43aeb5b17864fbbe045d6335fafc52b0f5f2",
    "profile/assets/generated/community-identity-dark.svg": "ff09fd74185e66eaeb34133cd1ebc55aa347044900711f828bb46454f807c7c5",
    "profile/assets/generated/community-identity-light-narrow.svg": "ca0f20df0aedf4e8fe2b4756721608da2a8e7b91b7def9b04283540eb8e474ec",
    "profile/assets/generated/community-identity-dark-narrow.svg": "9a02f41181f3f36327a83178a7de21b726250a26f5db5bd6236250081367d19c",
    "profile/assets/nav/explore-discord-light.svg": "9788925c856150dc164ab0b71fc8380b95f5e975a122d56ccf051c71cd2714e4",
    "profile/assets/nav/explore-discord-dark.svg": "b34d7efcdc822173944f4edf03bc7fe2a12ad696e363ff633b63c9ff7a8ce9bd",
    "profile/assets/nav/explore-discord-light-narrow.svg": "d78d8c50390405877ebcabfd31637d444ccb8f67a2f98357c97de0cb8852d20a",
    "profile/assets/nav/explore-discord-dark-narrow.svg": "32cc2548f65a3650c74f678c3b4e4d1406b33f5649009be4e03012e54269d645",
}
EXCLUDED_IDS = ["flow", "gitmesh", "neofetch-loader", "serpantinum-studio", "webuilder"]
EXCLUDED_NAMES = ["Flow", "GitMesh", "NeoFetch-Loader", "Serpantinum-Studio", "WeBuilder"]
READY_ORDER = ["vern", "forgecore", "ramforge", "fluent", "0rbis-7b", "neosense", "flux", "lidar-hd-viewer",
               "neodesk", "nullsec-phone"]
ICON_SHA256 = "f20eefd14a7a1a15a8efe05021e4825eaafa74a8b5b7936bcf0693573199431a"


def load_catalog():
    return json.loads((ROOT / "catalog" / "projects.json").read_text(encoding="utf-8"))


def load_metadata():
    return json.loads((ROOT / "profile/assets/generated/metadata.json").read_text(encoding="utf-8"))


def meta(language="Rust", stars=0, forks=0, status="ok"):
    if status != "ok":
        return {"status": status, "http_status": 404, "reason": "not_found"}
    return {"status": "ok", "language": language, "stars": stars, "forks": forks}


class HelperTests(unittest.TestCase):
    def test_compact_count(self):
        cases = {
            None: "—", 0: "0", 42: "42", 999: "999", 1000: "1K", 1200: "1.2K", 1250: "1.3K",
            99_949: "99.9K", 999_449: "999K", 999_500: "1M", 1_400_000: "1.4M", 2_000_000_000: "2B",
        }
        for value, expected in cases.items():
            self.assertEqual(sr.compact_count(value), expected, value)
        for bad in (-1, True, "10", 1.5):
            with self.assertRaises(ValueError):
                sr.compact_count(bad)

    def test_language_info_known_case_insensitive_and_neutral(self):
        js = sr.language_info("JavaScript")
        self.assertEqual(js, {"language": "JavaScript", "color": "#F1E05A", "status": "linguist"})
        rust = sr.language_info("rust")
        self.assertEqual(rust["color"], "#DEA584")
        self.assertEqual(rust["status"], "linguist")
        unknown = sr.language_info("MadeUpLang")
        self.assertEqual(unknown, {"language": "MadeUpLang", "color": None, "status": "unknown"})
        no_color = sr.language_info("Limbo")
        self.assertEqual(no_color, {"language": "Limbo", "color": None, "status": "no_color"})
        self.assertEqual(sr.language_info(None)["status"], "missing")
        self.assertEqual(sr.language_info("  ")["status"], "missing")
        self.assertIn("not in GitHub Linguist", sr.language_status_phrase(unknown))
        self.assertIn("without a colour", sr.language_status_phrase(no_color))
        self.assertIn("not reported", sr.language_status_phrase(sr.language_info(None)))

    def test_linguist_palette_pinned_and_primary_languages_known(self):
        self.assertEqual(sr.LINGUIST_DB["source_commit"], "ebda35ed17a8c60935e25f0a9845507b1417e479")
        self.assertEqual(sr.LINGUIST["Rust"], "#DEA584")
        self.assertEqual(sr.LINGUIST["Python"], "#3572A5")
        self.assertEqual(sr.LINGUIST["HTML"], "#E34C26")
        self.assertEqual(sr.LINGUIST["JavaScript"], "#F1E05A")
        self.assertEqual(len(sr.LINGUIST), 869)

    def test_text_escaping_and_fit(self):
        self.assertEqual(sr.esc('A & "B" <C>'), "A &amp; &quot;B&quot; &lt;C&gt;")
        self.assertEqual(sr.ellipsize("VΞRN Community Showcase", 400, 16), "VΞRN Community Showcase")
        self.assertTrue(sr.ellipsize("A very long project name that cannot fit", 80, 16).endswith("…"))
        fitted, size = sr.fit_text("Some title", 300, 40, 19, weight="700")
        self.assertGreaterEqual(size, 19)


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.metadata = load_metadata()
        cls.by_id = {p["id"]: p for p in cls.catalog["projects"]}
        cls.ready = [p for p in cls.catalog["projects"] if p["publication"]["status"] == "ready"]

    def test_hero_a_variants_and_palette(self):
        for theme, accent in (("light", "#B80072"), ("dark", "#FF66C4")):
            desktop = sr.render_hero(theme, False, self.catalog["presentation"]["hero"]["alt"])
            narrow = sr.render_hero(theme, True, self.catalog["presentation"]["hero"]["alt"])
            self.assertIn('width="1200" height="280"', desktop)
            self.assertIn('width="360" height="184"', narrow)
            self.assertIn(">V</tspan>", desktop)
            self.assertIn(f'fill="{accent}">Ξ</tspan>', desktop)
            self.assertIn("FORMERLY NULLSEC COMMUNITY", desktop)
            self.assertIn("OPEN SOURCE", desktop)
            self.assertIn("DIGITAL SOVEREIGNTY", desktop)
            self.assertIn("PRIVACY", desktop)
            self.assertIn("COMMUNITY", desktop)
            self.assertIn("Quiet Wordmark", desktop)
            self.assertIn(f'fill="{accent}">Ξ</tspan>', narrow)
            self.assertNotIn("<image", desktop)

    def test_family_b_cards_all_ready_projects(self):
        for p in self.ready:
            key = gen.repo_key(p)
            m = self.metadata["repos"][key]
            tier = p["tier"]
            tier_peers = sorted((q for q in self.ready if q["tier"] == tier), key=lambda q: q["order"])
            index = f"{tier_peers.index(p) + 1:02d}"
            for layout in ("desktop", "narrow"):
                w, h = sr.TIER_DIMENSIONS[tier][layout]
                for theme, accent in (("light", "#B80072"), ("dark", "#FF66C4")):
                    svg = sr.render_card(p, m, tier, index, theme, layout)
                    self.assertIn(f'width="{w}" height="{h}"', svg)
                    self.assertIn(sr.esc(sr.project_name(p)), svg)
                    self.assertIn(f'fill="{accent}"', svg)
                    self.assertIn("By ", svg.split("<desc", 1)[1])
                    self.assertIn("<title", svg)
                    self.assertIn("<desc", svg)
                    lang = sr.language_info(m.get("language"))
                    if lang["color"] is None:
                        self.assertIn('fill="none"', svg)
                    else:
                        self.assertIn(lang["color"], svg)
                    if tier == "community-highlight":
                        self.assertIn("COMMUNITY HIGHLIGHT", svg)
                        self.assertIn(f">{index}</text>", svg)
                    elif tier == "community":
                        self.assertIn("COMMUNITY PROJECT", svg)
                        self.assertIn(f">{index}</text>", svg)
                    else:
                        self.assertIn("FEATURED PROJECT", svg)
                    for excl in EXCLUDED_NAMES:
                        self.assertNotIn(excl, svg)

    def test_vern_card_orders_credited_developers(self):
        p = self.by_id["vern"]
        m = self.metadata["repos"]["NeonMC23/VERN"]
        svg = sr.render_card(p, m, "featured", "01", "light", "desktop")
        desc = svg.split("<desc", 1)[1].split("</desc>", 1)[0]
        self.assertIn("By NeonMC23 and OxaC2000", desc)
        self.assertIn("2 forks", desc)
        self.assertIn("primary language JavaScript", desc)
        self.assertLess(svg.index("NeonMC23"), svg.index("OxaC2000"))

    def test_linguist_colors_and_neutral_fallbacks(self):
        p = copy.deepcopy(self.by_id["fluent"])
        p["tier"] = "featured"
        svg = sr.render_card(p, meta("Rust", 3, 1), "featured", "01", "dark", "desktop")
        self.assertIn('fill="#DEA584"', svg)
        self.assertIn("1 fork,", svg)
        unknown = sr.render_card(p, meta("MadeUpLang", 0, 0), "featured", "01", "light", "desktop")
        self.assertIn('fill="none"', unknown)
        self.assertIn("MadeUpLang", unknown)
        self.assertIn("not in GitHub Linguist", unknown.split("<desc", 1)[1])
        no_color = sr.render_card(p, meta("Limbo", 0, 0), "featured", "01", "light", "narrow")
        self.assertIn('fill="none"', no_color)
        self.assertIn("Limbo", no_color)
        self.assertIn("without a colour", no_color.split("<desc", 1)[1])
        missing = sr.render_card(p, meta(None, None, None), "featured", "01", "dark", "narrow")
        self.assertIn("stars not reported", missing.split("<desc", 1)[1])
        self.assertIn("primary language not reported", missing.split("<desc", 1)[1])
        self.assertIn("—", missing)

    def test_banner_style_b_geometry_and_notes(self):
        self.assertEqual(self.catalog["presentation"]["sectionBannerStyle"], "banner-b")
        notes = {
            "featured-projects": "SELECTED BY THE FOUNDER",
            "community-highlights": "CURATED HIGHLIGHTS FROM THE ECOSYSTEM",
            "community-projects": "PROJECTS FROM THE VΞRN COMMUNITY",
            "build-with-vern": "LEARN · SHARE · CONTRIBUTE",
            "explore-vern": "WHERE TO FIND VΞRN",
        }
        for section, note in notes.items():
            desktop = sr.render_banner("banner-b", section, section.replace("-", " ").title(), "light", False)
            narrow = sr.render_banner("banner-b", section, section.replace("-", " ").title(), "dark", True)
            self.assertIn('width="1000" height="80"', desktop)
            self.assertIn('width="360" height="60"', narrow)
            self.assertIn('width="22" height="2.5"', desktop)
            self.assertIn(sr.esc(note), desktop)
            self.assertNotIn("SECTION", desktop)
            self.assertNotIn(f">{note}<", narrow)  # curatorial note omitted visually at narrow width
        with self.assertRaises(ValueError):
            sr.render_banner("banner-c", "featured-projects", "Featured Projects", "light", False)

    def test_project_navigation_specs_only_include_existing_links(self):
        self.assertEqual(
            [(s["slot"], s["kind"], s["label"], s["primary"]) for s in sr.project_link_specs(self.by_id["vern"])],
            [("repository", "repository", "Repository", True), ("website", "website", "Website", False)],
        )
        self.assertEqual(
            [(s["slot"], s["label"]) for s in sr.project_link_specs(self.by_id["forgecore"])],
            [("repository", "Repository"), ("docs", "Documentation")],
        )
        self.assertEqual(
            [(s["slot"], s["label"]) for s in sr.project_link_specs(self.by_id["nullsec-phone"])],
            [("repository", "Repository")],
        )
        # No empty placeholders: every slot corresponds to a non-null catalog URL.
        for p in self.ready:
            for spec in sr.project_link_specs(p):
                self.assertTrue(spec["url"].startswith("https://"))
                if spec["slot"] == "docs":
                    self.assertEqual(spec["url"], p["links"]["docs"])
                if spec["slot"] == "website":
                    self.assertEqual(spec["url"], p["links"]["projectPage"])
        explore = sr.explore_link_specs(self.catalog)
        self.assertEqual([s["key"] for s in explore], ["website", "discord", "github", "maintainer"])
        self.assertEqual([s["kind"] for s in explore], ["website", "discord", "github", "maintainer"])
        self.assertEqual([s["primary"] for s in explore], [True, False, False, False])

    def test_link_button_components_light_dark_narrow_and_primary(self):
        for theme, accent in (("light", "#B80072"), ("dark", "#FF66C4")):
            primary = sr.render_link_button("Repository", "repository", theme, False, primary=True)
            secondary = sr.render_link_button("Documentation", "docs", theme, False, primary=False)
            narrow = sr.render_link_button("Website", "website", theme, True, primary=False)
            w, h = sr.link_button_dimensions("Repository", "repository", False)
            self.assertIn(f'width="{w}" height="{h}"', primary)
            self.assertIn(f'fill="{accent}"', primary)
            self.assertIn("Repository", primary)
            self.assertNotIn('<rect x="0.5"', primary)  # primary is filled, no secondary outline
            self.assertIn('fill="none"', secondary)
            self.assertIn("Documentation", secondary)
            nw, nh = sr.link_button_dimensions("Website", "website", True)
            self.assertIn(f'width="{nw}" height="{nh}"', narrow)
            self.assertIn("Website", narrow)
            self.assertIn("<title", primary)
            self.assertIn("<desc", primary)
            self.assertNotIn("https://", primary)
        self.assertLess(sr.link_button_dimensions("Website", "website", True)[1],
                        sr.link_button_dimensions("Website", "website", False)[1])
        self.assertEqual(sr.LINK_BUTTON_HEIGHT, {"desktop": 36, "narrow": 32})
        self.assertEqual(sr.LINK_BUTTON_MAX_WIDTH, {"desktop": 184, "narrow": 164})
        for label, kind in (("Repository", "repository"), ("Documentation", "docs"), ("Website", "website")):
            self.assertEqual(sr.link_button_dimensions(label, kind, False)[1], 36)
            self.assertEqual(sr.link_button_dimensions(label, kind, True)[1], 32)
        long_label = "A Very Long Resource Label That Must Stay Readable"
        self.assertEqual(sr.link_button_dimensions(long_label, "repository", False), (184, 36))
        self.assertEqual(sr.link_button_dimensions(long_label, "repository", True), (164, 32))
        long_svg = sr.render_link_button(long_label, "repository", "light", False, primary=True)
        self.assertIn("…", long_svg)
        self.assertIn("A Very Long Resource", long_svg)
        self.assertIn('width="184" height="36"', long_svg)

    def test_compact_nav_representative_combinations_and_centered_intrinsic_markup(self):
        # Representative combinations: repository only, +website, +documentation, and all three.
        combos = [
            ("nullsec-phone", [("repository", "Repository")]),
            ("vern", [("repository", "Repository"), ("website", "Website")]),
            ("forgecore", [("repository", "Repository"), ("docs", "Documentation")]),
        ]
        for pid, expected in combos:
            self.assertEqual([(s["slot"], s["label"]) for s in sr.project_link_specs(self.by_id[pid])], expected)
        three = copy.deepcopy(self.by_id["forgecore"])
        three["links"]["projectPage"] = "https://example.org/forgecore"
        specs3 = sr.project_link_specs(three)
        self.assertEqual([s["slot"] for s in specs3], ["repository", "docs", "website"])
        widths = [sr.link_button_dimensions(s["label"], s["kind"], True)[0] for s in specs3]
        self.assertEqual([sr.link_button_dimensions(s["label"], s["kind"], False)[1] for s in specs3], [36, 36, 36])
        self.assertEqual([sr.link_button_dimensions(s["label"], s["kind"], True)[1] for s in specs3], [32, 32, 32])
        self.assertLess(sum(widths) + 16, 360)  # three narrow buttons fit one 360px line with balanced gaps
        readme = sr.render_readme(self.catalog, self.metadata)
        nav_img_tags = re.findall(r'<img\b[^>]*src="assets/nav/[^"]+"[^>]*>', readme)
        self.assertEqual(len(nav_img_tags), 22)
        for tag in nav_img_tags:
            self.assertIn(' alt="', tag)
            self.assertNotIn(" width=", tag)
            self.assertNotIn("style=", tag)
        # Non-nav visuals remain full-width as approved.
        for tag in re.findall(r'<img\b[^>]*>', readme):
            if 'src="assets/nav/' not in tag:
                self.assertIn(' width="100%"', tag)
        # Nav rows are centered and every button/card sits inside one of them.
        rows = [block for block in re.findall(r'<p align="center">.*?</p>', readme, flags=re.DOTALL) if "assets/nav/" in block]
        self.assertEqual(len(rows), 11)
        self.assertIn("VΞRN - NullSec Community", readme.split("## About VΞRN", 1)[0])
        self.assertIn('assets/generated/community-identity-light.svg" alt="VΞRN - NullSec Community', readme.split("## About VΞRN", 1)[0])

    def test_resource_cards_and_official_server_icon_embedding(self):
        icon_uri = gen.load_server_icon_data_uri(self.catalog, ROOT)
        self.assertTrue(icon_uri.startswith("data:image/png;base64,"))
        for theme, accent in (("light", "#B80072"), ("dark", "#FF66C4")):
            for narrow in (False, True):
                w, h = sr.RESOURCE_CARD_DIMENSIONS["narrow" if narrow else "desktop"]
                website = sr.render_resource_card("VΞRN website", "website", "The published platform.", theme, narrow)
                github = sr.render_resource_card("DEV-VERN GitHub", "github", "Organization profile.", theme, narrow)
                discord = sr.render_resource_card("Discord community", "discord", "Community server.", theme, narrow,
                                                  server_icon_data_uri=icon_uri)
                self.assertIn(f'width="{w}" height="{h}"', website)
                self.assertIn("WEBSITE", website)
                self.assertIn(f'fill="{accent}"', website)
                self.assertIn("VΞRN website", website)
                self.assertIn('fill="none"', github)
                self.assertIn("GITHUB", github)
                self.assertIn("<image href=\"data:image/png;base64,", discord)
                self.assertIn('clip-path="url(#rcd-icon)"', discord)
                self.assertIn("DISCORD", discord)
                self.assertIn("Discord community", discord)
                self.assertNotIn("https://", discord)

    def test_community_identity_uses_official_server_icon(self):
        icon_uri = gen.load_server_icon_data_uri(self.catalog, ROOT)
        config = self.catalog["presentation"]["discord"]
        for theme in ("light", "dark"):
            for narrow in (False, True):
                w, h = sr.COMMUNITY_IDENTITY_DIMENSIONS["narrow" if narrow else "desktop"]
                svg = sr.render_community_identity(theme, narrow, config, icon_uri)
                self.assertIn(f'width="{w}" height="{h}"', svg)
                self.assertIn("<image href=\"data:image/png;base64,", svg)
                self.assertIn('clip-path="url(#ci-icon)"', svg)
                self.assertIn("VΞRN - NullSec Community", svg)
                self.assertIn("Discover, share, learn and build.", svg)
                self.assertIn("COMMUNITY ON DISCORD", svg)
                self.assertIn("Join →", svg)
                self.assertNotIn("https://", svg)

    def test_readme_structure_links_and_exclusions(self):
        readme = sr.render_readme(self.catalog, self.metadata)
        headings = [line[3:] for line in readme.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, [
            "About VΞRN", "Featured Projects", "Community Highlights", "Community Projects",
            "Build with VΞRN", "Explore VΞRN",
        ])
        self.assertNotIn("<table", readme)
        self.assertNotIn("<h1", readme)
        self.assertNotIn("No community projects are currently selected.", readme)
        self.assertIn("An independent, open and community-driven technology ecosystem.", readme)
        self.assertIn("OPEN SOURCE", sr.render_hero("light", False, "alt"))
        self.assertEqual(readme.count("<picture>"), 40)
        # Community identity near the top, before About, and official server icon card in Explore.
        top = readme.split("## About VΞRN", 1)[0]
        self.assertIn("assets/generated/community-identity-light.svg", top)
        self.assertIn("VΞRN - NullSec Community", top)
        explore = readme.split("## Explore VΞRN", 1)[1]
        for key in ("website", "discord", "github", "maintainer"):
            self.assertIn(f"assets/nav/explore-{key}-light.svg", explore)
        self.assertIn("assets/nav/explore-discord-light.svg", explore)
        self.assertIn("Discord community — VΞRN - NullSec Community", explore)
        for pid in READY_ORDER:
            p = self.by_id[pid]
            self.assertIn(p["editorial"]["description"], readme)
            self.assertIn(p["editorial"]["technicalContext"], readme)
            self.assertIn(f'<a href="{p["repository"]["url"]}">', readme)
            self.assertIn(f"assets/nav/{pid}-repository-light.svg", readme)
            if p["links"]["docs"]:
                self.assertIn(f'<a href="{p["links"]["docs"]}">', readme)
                self.assertIn(f"assets/nav/{pid}-docs-light.svg", readme)
            else:
                self.assertNotIn(f"assets/nav/{pid}-docs-", readme)
            if p["links"]["projectPage"]:
                self.assertIn(f'<a href="{p["links"]["projectPage"]}">', readme)
                self.assertIn(f"assets/nav/{pid}-website-light.svg", readme)
            else:
                self.assertNotIn(f"assets/nav/{pid}-website-", readme)
        for pid in EXCLUDED_IDS:
            self.assertNotIn(self.by_id[pid]["repository"]["name"], readme, pid)
            self.assertNotIn(f"assets/cards/{pid}", readme, pid)
        self.assertNotIn("DEV-VERN/VERN", readme)
        self.assertNotIn("DEV-VERN/NeoSense", readme)
        self.assertNotIn("DEV-VERN/Fluent", readme)
        self.assertIn('href="https://discord.gg/VAK8RP43a9"', readme)
        self.assertIn("discord-widget-light.svg", readme)
        self.assertIn("discord-widget-dark.svg", readme)
        self.assertIn("https://neonmc23.github.io/VERN/", readme)
        self.assertIn("GitHub Linguist colours", readme)


class BuildAndPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.metadata = load_metadata()
        cls.outputs = gen.build_outputs(cls.catalog, cls.metadata, ROOT)

    def test_build_outputs_asset_inventory(self):
        expected = {"profile/README.md", "profile/assets/generated/metadata.json"}
        expected |= {f"profile/assets/generated/discord-widget-{t}.svg" for t in ("light", "dark")}
        for theme in ("light", "dark"):
            for suffix in ("", "-narrow"):
                expected.add(f"profile/assets/branding/hero-{theme}{suffix}.svg")
                expected.add(f"profile/assets/generated/community-identity-{theme}{suffix}.svg")
        for section in gen.BANNER_NOTES:
            for theme in ("light", "dark"):
                for suffix in ("", "-narrow"):
                    expected.add(f"profile/assets/generated/sections/{section}-{theme}{suffix}.svg")
        ready_projects = [p for p in self.catalog["projects"] if p["publication"]["status"] == "ready"]
        for p in ready_projects:
            for theme in ("light", "dark"):
                for suffix in ("", "-narrow"):
                    expected.add(f"profile/assets/cards/{p['id']}-{theme}{suffix}.svg")
                    for spec in sr.project_link_specs(p):
                        expected.add(f"profile/assets/nav/{p['id']}-{spec['slot']}-{theme}{suffix}.svg")
            self.assertIn(p["id"], READY_ORDER)
        for spec in sr.explore_link_specs(self.catalog):
            for theme in ("light", "dark"):
                for suffix in ("", "-narrow"):
                    expected.add(f"profile/assets/nav/explore-{spec['key']}-{theme}{suffix}.svg")
        self.assertEqual(set(self.outputs), expected)
        self.assertEqual(len(self.outputs), 160)
        self.assertEqual(sum(1 for k in self.outputs if k.startswith("profile/assets/nav/")), 88)
        self.assertEqual(sum(1 for k in self.outputs if k.startswith("profile/assets/cards/")), 40)

    def test_outputs_never_contain_excluded_projects(self):
        import re
        for path, data in self.outputs.items():
            if path.endswith("metadata.json"):
                obj = json.loads(data.decode("utf-8"))
                self.assertEqual(obj["version"], 2)
                self.assertEqual(set(obj["repos"]), {self._key(pid) for pid in READY_ORDER})
                self.assertIn("W1CHMANOW/NullSec-Phone", obj["repos"])
                self.assertIn("NeonMC23/NeoDesk", obj["repos"])
                continue
            text = data.decode("utf-8", "ignore")
            for needle in EXCLUDED_IDS + EXCLUDED_NAMES:
                self.assertIsNone(
                    re.search(rf"(?<![A-Za-z0-9-]){re.escape(needle)}(?![A-Za-z0-9-])", path + "\n" + text, re.IGNORECASE),
                    f"{path} leaks {needle}",
                )

    def _key(self, pid):
        p = next(p for p in self.catalog["projects"] if p["id"] == pid)
        return f"{p['repository']['owner']}/{p['repository']['name']}"

    def _name(self, pid):
        return next(p["repository"]["name"] for p in self.catalog["projects"] if p["id"] == pid)

    def test_discord_widget_is_byte_identical_to_frozen_assets(self):
        for rel, expected in PRESERVED_DISCORD_HASHES.items():
            self.assertIn(rel, self.outputs)
            self.assertEqual(hashlib.sha256(self.outputs[rel]).hexdigest(), expected, rel)
            self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), expected, rel)

    def test_discord_widget_unavailable_fallback_is_neutral(self):
        config = self.catalog["presentation"]["discord"]
        svg = gen.render_discord_widget({"status": "unavailable", "reason": "timeout"}, config, "light")
        self.assertIn("Community counts temporarily unavailable", svg)
        self.assertIn('fill="none"', svg)
        self.assertIn("Join Server", svg)
        self.assertIn("discord.gg/VAK8RP43a9", svg.split("<desc", 1)[1])

    @unittest.skipIf(DEFER, "committed freshness checks deferred until after online regeneration")
    def test_committed_outputs_match_build(self):
        for rel, data in self.outputs.items():
            self.assertTrue((ROOT / rel).is_file(), rel)
            self.assertEqual((ROOT / rel).read_bytes(), data, rel)

    def test_generate_offline_check_passes(self):
        self.assertEqual(gen.generate(root=ROOT, offline=True, check=True, quiet=True), gen.EXIT_OK)

    def _temp_root(self):
        tmp = Path(tempfile.mkdtemp(prefix="vern-showcase-test-"))
        shutil.copytree(ROOT / "catalog", tmp / "catalog")
        shutil.copytree(ROOT / "assets", tmp / "assets")
        (tmp / "profile/assets/generated").mkdir(parents=True)
        shutil.copy2(ROOT / "profile/assets/generated/metadata.json", tmp / "profile/assets/generated/metadata.json")
        return tmp

    def test_generate_writes_assets_and_removes_stale_files(self):
        tmp = self._temp_root()
        try:
            (tmp / "profile/assets/cards").mkdir(parents=True)
            stale_cards = tmp / "profile/assets/cards/flow-light.svg"
            stale_cards.write_text("old", encoding="utf-8")
            (tmp / "profile/assets/branding").mkdir(parents=True)
            stale_banner = tmp / "profile/assets/branding/banner-light.svg"
            stale_banner.write_text("old", encoding="utf-8")
            (tmp / "profile/assets/generated/sections").mkdir(parents=True)
            stale_section = tmp / "profile/assets/generated/sections/old-light.svg"
            stale_section.write_text("old", encoding="utf-8")
            stale_overview = tmp / "profile/assets/generated/overview-light.svg"
            stale_overview.write_text("old", encoding="utf-8")
            (tmp / "profile/assets/nav").mkdir(parents=True)
            stale_nav = tmp / "profile/assets/nav/old-repository-light.svg"
            stale_nav.write_text("old", encoding="utf-8")
            stale_identity = tmp / "profile/assets/generated/community-identity-old.svg"
            stale_identity.write_text("old", encoding="utf-8")

            rc = gen.generate(root=tmp, offline=True, strict=True, quiet=True)
            self.assertEqual(rc, gen.EXIT_OK)
            for rel, data in self.outputs.items():
                self.assertEqual((tmp / rel).read_bytes(), data, rel)
            for stale in (stale_cards, stale_banner, stale_section, stale_overview, stale_nav, stale_identity):
                self.assertFalse(stale.exists(), stale)
            self.assertFalse((tmp / "profile/assets/cards/flow-dark.svg").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_check_mode_reports_stale_without_writing(self):
        tmp = self._temp_root()
        try:
            (tmp / "profile/assets/cards").mkdir(parents=True)
            stale = tmp / "profile/assets/cards/flow-light.svg"
            stale.write_text("old", encoding="utf-8")
            rc = gen.generate(root=tmp, offline=True, check=True, quiet=True)
            self.assertEqual(rc, gen.EXIT_INVALID)
            self.assertTrue(stale.exists())
            self.assertFalse((tmp / "profile/README.md").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_invalid_catalog_fails_before_rendering(self):
        tmp = self._temp_root()
        try:
            cat = load_catalog()
            cat["projects"][0]["publication"] = {"status": "ready", "reasons": ["not allowed"]}
            (tmp / "catalog/projects.json").write_text(json.dumps(cat), encoding="utf-8")
            rc = gen.generate(root=tmp, offline=True, quiet=True)
            self.assertEqual(rc, gen.EXIT_INVALID)
            self.assertFalse((tmp / "profile/README.md").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_strict_mode_fails_on_unavailable_ready_repository(self):
        tmp = self._temp_root()
        try:
            snap = json.loads((tmp / "profile/assets/generated/metadata.json").read_text(encoding="utf-8"))
            snap["repos"].pop("NeonMC23/VERN")
            (tmp / "profile/assets/generated/metadata.json").write_text(json.dumps(snap), encoding="utf-8")
            self.assertEqual(gen.generate(root=tmp, offline=True, strict=True, quiet=True), gen.EXIT_INVALID)
            self.assertFalse((tmp / "profile/README.md").exists())
            rc = gen.generate(root=tmp, offline=True, strict=False, quiet=True)
            self.assertEqual(rc, gen.EXIT_OK)
            card = (tmp / "profile/assets/cards/vern-light.svg").read_text(encoding="utf-8")
            self.assertIn("stars not reported", card.split("<desc", 1)[1])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_validate_against_metadata_checks_ownership_and_repository_identity(self):
        errors, warnings = [], []
        gen.validate_against_metadata(self.catalog, self.metadata, errors, warnings)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

        snap = copy.deepcopy(self.metadata)
        snap["repos"]["NeonMC23/VERN"]["full_name"] = "DEV-VERN/VERN"
        snap["repos"]["NeonMC23/VERN"]["owner_type"] = "Organization"
        errors, warnings = [], []
        gen.validate_against_metadata(self.catalog, snap, errors, warnings)
        self.assertTrue(any("canonical repository name" in e for e in errors))
        self.assertTrue(any("ownership 'personal' expects" in e for e in errors))

        snap = copy.deepcopy(self.metadata)
        snap["repos"]["NeonMC23/flow"] = {"status": "ok"}
        errors, warnings = [], []
        gen.validate_against_metadata(self.catalog, snap, errors, warnings)
        self.assertTrue(any("non-ready repositories" in e for e in errors))

    def test_fetch_snapshot_normalizes_and_falls_back_to_languages(self):
        calls = []

        def transport(url, headers, timeout):
            calls.append(url)
            if url.endswith("/repos/NeonMC23/LanguagesFallback"):
                return 200, {}, json.dumps({
                    "full_name": "NeonMC23/LanguagesFallback", "html_url": "https://github.com/NeonMC23/LanguagesFallback",
                    "stargazers_count": 5, "forks_count": 1, "language": None, "license": {"spdx_id": "MIT"},
                    "owner": {"login": "NeonMC23", "type": "User"}, "fork": False, "default_branch": "main",
                    "pushed_at": "2026-01-01T00:00:00Z", "archived": False,
                }).encode()
            if url.endswith("/repos/NeonMC23/LanguagesFallback/languages"):
                return 200, {}, json.dumps({"Rust": 100, "Python": 40}).encode()
            if url.endswith("/repos/NeonMC23/Gone"):
                return 404, {}, b'{"message": "Not Found"}'
            raise AssertionError(url)

        client = gen.GitHubClient(transport=transport)
        projects = [
            {"repository": {"owner": "NeonMC23", "name": "LanguagesFallback"}},
            {"repository": {"owner": "NeonMC23", "name": "Gone"}},
        ]
        snap = gen.fetch_snapshot(projects, client)
        self.assertEqual(snap["version"], 2)
        ok = snap["repos"]["NeonMC23/LanguagesFallback"]
        self.assertEqual(ok["language"], "Rust")
        self.assertEqual(ok["language_source"], "languages")
        self.assertEqual(ok["license"], "MIT")
        self.assertEqual(snap["repos"]["NeonMC23/Gone"], {"status": "unavailable", "http_status": 404, "reason": "not_found"})
        self.assertEqual(len(calls), 3)

    def test_github_client_retries_rate_limit_and_server_errors(self):
        responses = [
            (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "130"}, b'{"message":"rate limit"}'),
            (502, {}, b"bad gateway"),
            (200, {}, b'{"ok": true}'),
        ]
        sleeps = []
        client = gen.GitHubClient(
            transport=lambda url, headers, timeout: responses.pop(0),
            sleep=sleeps.append, clock=lambda: 100.0, max_wait=60.0,
        )
        status, payload = client.get("/repos/NeonMC23/VERN")
        self.assertEqual((status, payload), (200, {"ok": True}))
        self.assertEqual(len(sleeps), 2)

        client = gen.GitHubClient(
            transport=lambda url, headers, timeout: (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "9999999999"},
                                                     b'{"message":"rate limit"}'),
            sleep=lambda _: None, clock=lambda: 100.0, max_wait=20.0,
        )
        with self.assertRaises(gen.MetadataError) as ctx:
            client.get("/repos/NeonMC23/VERN")
        self.assertIn("rate limit exceeded", str(ctx.exception))

    def test_discord_fetch_success_and_fallback(self):
        ok = gen.fetch_discord_community(
            "https://discord.gg/VAK8RP43a9",
            transport=lambda url, headers, timeout: (
                200, {}, json.dumps({"approximate_member_count": 120, "approximate_presence_count": 30}).encode()
            ),
        )
        self.assertEqual(ok, {"status": "ok", "members": 120, "online": 30})
        bad = gen.fetch_discord_community(
            "https://discord.gg/VAK8RP43a9",
            transport=lambda url, headers, timeout: (None, {}, b"timed out"),
            sleep=lambda _: None,
        )
        self.assertEqual(bad, {"status": "unavailable", "reason": "timeout"})
        self.assertEqual(gen.fetch_discord_community("https://example.org/x"), {"status": "unavailable", "reason": "invalid_invite"})

    def test_online_generation_preserves_frozen_discord_widget_by_default(self):
        tmp = self._temp_root()
        try:
            keys = {self._key(pid): next(p for p in self.catalog["projects"] if p["id"] == pid)
                    for pid in READY_ORDER}
            seen = []

            def transport(url, headers, timeout):
                seen.append(url)
                prefix = "https://api.github.com/repos/"
                if not url.startswith(prefix):
                    raise AssertionError(f"unexpected network request: {url}")
                key = url[len(prefix):]
                if key.endswith("/languages"):
                    return 200, {}, b"{}"
                p = keys[key]
                repo = p["repository"]
                owner_type = "User"
                language = self.metadata["repos"][key]["language"]
                return 200, {}, json.dumps({
                    "full_name": key, "html_url": repo["url"],
                    "stargazers_count": 0, "forks_count": 0, "language": language,
                    "license": None, "owner": {"login": repo["owner"], "type": owner_type},
                    "fork": False, "default_branch": "main", "pushed_at": "2026-12-24T00:00:00Z",
                    "archived": False,
                }).encode()

            client = gen.GitHubClient(transport=transport)
            rc = gen.generate(root=tmp, offline=False, strict=True, client=client, quiet=True)
            self.assertEqual(rc, gen.EXIT_OK)
            self.assertTrue(all("discord.com" not in url for url in seen))
            self.assertIn("https://api.github.com/repos/W1CHMANOW/NullSec-Phone", seen)
            self.assertIn("https://api.github.com/repos/W1CHMANOW/NullSec-Phone/languages", seen)
            for rel, expected_hash in DISCORD_HASHES.items():
                self.assertEqual(hashlib.sha256((tmp / rel).read_bytes()).hexdigest(), expected_hash)
            snap = json.loads((tmp / "profile/assets/generated/metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(snap["discord"], {"status": "ok", "members": 118, "online": 26})
            self.assertEqual(len(snap["repos"]), 10)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_server_icon_hash_and_independent_embeddings(self):
        icon = ROOT / self.catalog["presentation"]["serverIdentity"]["asset"]
        self.assertEqual(hashlib.sha256(icon.read_bytes()).hexdigest(), ICON_SHA256)
        self.assertEqual(self.catalog["presentation"]["serverIdentity"]["sha256"], ICON_SHA256)
        uri = gen.load_server_icon_data_uri(self.catalog, ROOT)
        for rel in ("profile/assets/generated/community-identity-light.svg",
                    "profile/assets/generated/community-identity-dark.svg",
                    "profile/assets/generated/community-identity-light-narrow.svg",
                    "profile/assets/generated/community-identity-dark-narrow.svg",
                    "profile/assets/nav/explore-discord-light.svg",
                    "profile/assets/nav/explore-discord-dark-narrow.svg"):
            self.assertIn(uri, self.outputs[rel].decode("utf-8"))
        # The frozen widget is a separate renderer and does not contain the server image embed.
        for rel in DISCORD_HASHES:
            self.assertNotIn("data:image/png", self.outputs[rel].decode("utf-8"))
        tmp = self._temp_root()
        try:
            (tmp / "assets/discord-server-icon.png").write_bytes(b"tampered")
            with self.assertRaises(gen.ShowcaseError):
                gen.build_outputs(self.catalog, self.metadata, tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipIf(DEFER, "committed freshness checks deferred until after online regeneration")
    def test_verifier_passes_offline_checks(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "verify_showcase.py"), "--root", str(ROOT)],
            capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Verification passed.", proc.stdout)


if __name__ == "__main__":
    unittest.main()
