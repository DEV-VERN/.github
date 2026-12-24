#!/usr/bin/env python3
"""Tests for the production Catalog v2 data contract and showcase catalog."""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("catalog_v2", ROOT / "scripts" / "catalog_v2.py")
catalog_v2 = importlib.util.module_from_spec(SPEC)
sys.modules["catalog_v2"] = catalog_v2
SPEC.loader.exec_module(catalog_v2)

SCHEMA_PATH = ROOT / "catalog" / "schema.json"
CATALOG_PATH = ROOT / "catalog" / "projects.json"


class CatalogV2ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

    def clone(self):
        return copy.deepcopy(self.catalog)

    def project(self, catalog, pid):
        return next(p for p in catalog["projects"] if p["id"] == pid)

    def errors(self, catalog):
        errs, _warnings = catalog_v2.validate_catalog_v2(catalog)
        return errs

    def assert_invalid(self, catalog, fragment):
        errs = self.errors(catalog)
        self.assertTrue(any(fragment in e for e in errs), f"expected {fragment!r} in {errs}")

    # ------------------------------------------------------------------ #
    # Production schema and catalog
    # ------------------------------------------------------------------ #

    def test_schema_and_catalog_parse_and_catalog_is_valid(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(self.schema["properties"]["version"]["const"], 2)
        self.assertEqual(self.catalog["version"], 2)
        errors, warnings = catalog_v2.validate_catalog_v2(self.catalog)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        self.assertEqual(self.schema["$defs"]["publication"]["properties"]["status"]["enum"],
                         ["ready", "held", "excluded"])
        project_props = self.schema["$defs"]["project"]["properties"]
        for removed in ("featured", "description", "ownership", "labels", "image", "upstream",
                        "presentation", "language", "stars", "forks"):
            self.assertNotIn(removed, project_props)
        for present in ("repository", "tier", "order", "developers", "attribution", "editorial", "links", "publication"):
            self.assertIn(present, project_props)
        pres = self.schema["$defs"]["presentation"]
        self.assertIn("serverIdentity", pres["required"])
        self.assertEqual(set(pres["properties"]["serverIdentity"]["required"]),
                         {"source", "asset", "sha256", "alt"})

    def test_final_editorial_tiers_and_exclusions(self):
        self.assertEqual(len(self.catalog["projects"]), 15)
        ready = [p for p in self.catalog["projects"] if p["publication"]["status"] == "ready"]
        excluded = [p for p in self.catalog["projects"] if p["publication"]["status"] == "excluded"]
        self.assertEqual(len(ready), 10)
        self.assertEqual(len(excluded), 5)
        featured = sorted((p for p in ready if p["tier"] == "featured"), key=lambda p: p["order"])
        highlights = sorted((p for p in ready if p["tier"] == "community-highlight"), key=lambda p: p["order"])
        community = sorted((p for p in ready if p["tier"] == "community"), key=lambda p: p["order"])
        self.assertEqual([p["id"] for p in featured], ["vern", "forgecore", "ramforge", "fluent"])
        self.assertEqual([p["id"] for p in highlights], ["0rbis-7b", "neosense", "flux", "lidar-hd-viewer"])
        self.assertEqual([p["id"] for p in community], ["neodesk", "nullsec-phone"])
        self.assertEqual([p["order"] for p in community], [10, 20])
        self.assertEqual(sorted(p["id"] for p in excluded),
                         ["flow", "gitmesh", "neofetch-loader", "serpantinum-studio", "webuilder"])
        for p in ready:
            self.assertEqual(p["publication"]["reasons"], [])
            self.assertIsNotNone(p["tier"])
            self.assertIsInstance(p["order"], int)
            self.assertTrue(p["editorial"]["technicalContext"])
            self.assertEqual(p["attribution"]["status"], "verified")
        for p in excluded:
            self.assertIsNone(p["tier"])
            self.assertIsNone(p["order"])
            self.assertTrue(p["publication"]["reasons"])
            self.assertIsNone(p["links"]["docs"])
            self.assertIsNone(p["links"]["projectPage"])

    def test_repository_ownership_and_canonical_urls(self):
        self.assertEqual(len(self.catalog["projects"]), 15)
        personal = 0
        external = 0
        for p in self.catalog["projects"]:
            repo = p["repository"]
            self.assertIsNone(repo["upstream"])
            self.assertEqual(repo["url"], f"https://github.com/{repo['owner']}/{repo['name']}")
            if p["id"] == "nullsec-phone":
                external += 1
                self.assertEqual(repo["owner"], "W1CHMANOW")
                self.assertEqual(repo["ownership"], "external-user")
                self.assertEqual(repo["url"], "https://github.com/W1CHMANOW/NullSec-Phone")
            else:
                personal += 1
                self.assertEqual(repo["owner"], "NeonMC23")
                self.assertEqual(repo["ownership"], "personal")
                self.assertNotIn("DEV-VERN/", json.dumps(repo))
        self.assertEqual((personal, external), (14, 1))
        # Deleted organization forks are reconciled to canonical personal repositories with documented evidence.
        for pid, name in (("vern", "VERN"), ("neosense", "NeoSense"), ("fluent", "Fluent")):
            p = self.project(self.catalog, pid)
            evidence = " ".join(p["attribution"]["evidence"] + p["attribution"]["notes"])
            self.assertIn("DEV-VERN/", evidence)
            self.assertIn(f"NeonMC23/{name}", evidence)
        self.assertTrue(any("no repository transfer" in n for n in self.catalog["editorialNotes"]))

    def test_vern_attribution_is_confirmed_and_ordered(self):
        p = self.project(self.catalog, "vern")
        self.assertEqual(p["developers"], [
            {"login": "NeonMC23", "role": "owner", "representative": True},
            {"login": "OxaC2000", "role": "maintainer", "representative": False},
        ])
        self.assertEqual(p["attribution"]["status"], "verified")
        self.assertEqual(p["attribution"]["consent"], "confirmed")
        text = " ".join(p["attribution"]["evidence"] + p["attribution"]["notes"])
        self.assertIn("founder", text)
        self.assertIn("principal representative", text)
        self.assertIn("OxaC2000", text)
        self.assertIn("consented", text)

    def test_ramforge_forgecore_credit_only_owner_and_exclude_agent_identities(self):
        for pid in ("ramforge", "forgecore"):
            p = self.project(self.catalog, pid)
            self.assertEqual(p["developers"], [{"login": "NeonMC23", "role": "owner", "representative": True}])
            self.assertEqual(p["attribution"]["status"], "verified")
            self.assertEqual(p["attribution"]["consent"], "not-required")
            text = " ".join(p["attribution"]["evidence"] + p["attribution"]["notes"])
            self.assertIn("automation", text.lower())
            forbidden = ("RAMforge Agent", "ForgeCORE Agent", "forgecore-agent", "Forge Engineering", "P-SOUCHON")
            for login in forbidden:
                self.assertNotIn(login, [d["login"] for d in p["developers"]])
            if pid == "ramforge":
                for login in ("RAMforge Agent", "Forge Engineering", "P-SOUCHON", "ramforge"):
                    self.assertIn(login, text)
                self.assertIn("consent", text.lower())
            else:
                for login in ("ForgeCORE Agent", "forgecore-agent", "Forge Engineering"):
                    self.assertIn(login, text)

    def test_owner_only_projects_have_verified_attribution(self):
        for pid in ("fluent", "0rbis-7b", "neosense", "flux", "lidar-hd-viewer", "neodesk"):
            p = self.project(self.catalog, pid)
            self.assertEqual(p["developers"], [{"login": "NeonMC23", "role": "owner", "representative": True}])
            self.assertEqual(p["attribution"]["status"], "verified")
            self.assertEqual(p["attribution"]["consent"], "not-required")
            self.assertTrue(p["attribution"]["evidence"])

    def test_neodesk_community_classification_and_links(self):
        p = self.project(self.catalog, "neodesk")
        self.assertEqual(p["repository"], {
            "owner": "NeonMC23", "name": "NeoDesk", "url": "https://github.com/NeonMC23/NeoDesk",
            "ownership": "personal", "upstream": None,
        })
        self.assertEqual((p["tier"], p["order"]), ("community", 10))
        self.assertEqual(p["category"], "web-apps")
        self.assertEqual(p["publication"], {"status": "ready", "reasons": []})
        self.assertEqual(p["links"], {"docs": None, "projectPage": "https://neonmc23.github.io/NeoDesk/"})
        self.assertEqual(p["attribution"]["status"], "verified")
        self.assertEqual(p["attribution"]["consent"], "not-required")
        notes = " ".join(p["attribution"]["notes"])
        self.assertIn("Community Projects editorial placement", notes)
        self.assertIn("does not change repository ownership", notes)
        self.assertIn("new-tab", p["editorial"]["description"])
        self.assertIn("Vanilla HTML, CSS and JavaScript", p["editorial"]["technicalContext"])
        self.assertNotIn("excluded", json.dumps(p["publication"]).lower())

    def test_nullsec_phone_external_attribution_and_grounded_copy(self):
        p = self.project(self.catalog, "nullsec-phone")
        self.assertEqual(p["repository"], {
            "owner": "W1CHMANOW", "name": "NullSec-Phone",
            "url": "https://github.com/W1CHMANOW/NullSec-Phone",
            "ownership": "external-user", "upstream": None,
        })
        self.assertEqual((p["tier"], p["order"], p["category"]), ("community", 20, "mobile"))
        self.assertEqual(p["developers"], [
            {"login": "W1CHMANOW", "role": "owner", "representative": True},
            {"login": "NeonMC23", "role": "contributor", "representative": False},
        ])
        self.assertEqual(p["attribution"]["status"], "verified")
        self.assertEqual(p["attribution"]["consent"], "confirmed")
        evidence = " ".join(p["attribution"]["evidence"])
        notes = " ".join(p["attribution"]["notes"])
        self.assertIn("W1CHMANOW (5 contributions) and NeonMC23 (3 contributions)", evidence)
        self.assertIn("Created by W1DEV", evidence)
        self.assertIn("W1DEV", evidence)
        self.assertIn("no separate external consent statement was recorded", notes)
        self.assertIn("NeonMC23 own contributor credit", notes)
        self.assertEqual(p["links"], {"docs": None, "projectPage": None})
        self.assertEqual(p["publication"], {"status": "ready", "reasons": []})
        copy = p["editorial"]["description"] + " " + p["editorial"]["technicalContext"]
        for fact in ("Redmi Note 5A", "ugglite", "OrangeFox", "Magisk", "F-Droid", "No application source code",
                     "no license file was present"):
            self.assertIn(fact, copy)
        self.assertEqual(sum(d["representative"] for d in p["developers"]), 1)

    def test_selected_projects_have_grounded_copy_and_only_declared_links(self):
        for p in self.catalog["projects"]:
            self.assertIn("editorial", p)
            self.assertGreaterEqual(len(p["editorial"]["description"]), 80)
            self.assertNotIn("DEV-VERN/", json.dumps({"repository": p["repository"], "editorial": p["editorial"], "links": p["links"]}))
            for key in ("docs", "projectPage"):
                val = p["links"][key]
                if val is not None:
                    self.assertTrue(val.startswith("https://"))
        expected_docs = {
            "forgecore": "https://github.com/NeonMC23/forgeCORE/tree/main/docs",
            "ramforge": "https://github.com/NeonMC23/RAMforge/tree/main/docs",
            "fluent": "https://github.com/NeonMC23/Fluent/tree/main/docs",
            "neosense": "https://github.com/NeonMC23/NeoSense/tree/main/docs",
            "flux": "https://github.com/NeonMC23/Flux/tree/main/docs",
        }
        for p in self.catalog["projects"]:
            expected_docs.setdefault(p["id"], None)
        self.assertEqual({p["id"]: p["links"]["docs"] for p in self.catalog["projects"]}, expected_docs)
        expected_pages = {
            "vern": "https://neonmc23.github.io/VERN/",
            "0rbis-7b": "https://neonmc23.github.io/0rbis-7B/",
            "neodesk": "https://neonmc23.github.io/NeoDesk/",
        }
        for p in self.catalog["projects"]:
            self.assertEqual(p["links"]["projectPage"], expected_pages.get(p["id"]), p["id"])

    def test_approved_presentation_banner_style_and_server_identity(self):
        pres = self.catalog["presentation"]
        self.assertEqual(pres["hero"]["variant"], "hero-a")
        self.assertEqual(pres["sectionBannerStyle"], "banner-b")
        self.assertEqual(pres["positioning"], "An independent, open and community-driven technology ecosystem.")
        self.assertEqual(pres["tiers"]["featured"]["title"], "Featured Projects")
        self.assertEqual(pres["tiers"]["communityHighlights"]["title"], "Community Highlights")
        self.assertEqual(pres["tiers"]["communityProjects"]["title"], "Community Projects")
        self.assertEqual(pres["build"]["title"], "Build with VΞRN")
        self.assertEqual(pres["explore"]["title"], "Explore VΞRN")
        self.assertEqual([link["label"] for link in pres["explore"]["links"]],
                         ["VΞRN website", "Discord community", "DEV-VERN GitHub", "NeonMC23"])
        icon = pres["serverIdentity"]
        self.assertEqual(icon["source"],
                         "https://cdn.discordapp.com/icons/1530884809336033290/673e3a96a3305cfe7ffa4f588cb6e90e.png?size=256")
        self.assertEqual(icon["asset"], "assets/discord-server-icon.png")
        self.assertEqual(icon["sha256"], "f20eefd14a7a1a15a8efe05021e4825eaafa74a8b5b7936bcf0693573199431a")
        self.assertEqual(icon["alt"], "VΞRN - NullSec Community Discord server icon")
        notes = " ".join(self.catalog["editorialNotes"])
        self.assertIn("Style B", notes)
        self.assertIn("Excluded records", notes)
        self.assertIn("Discord", notes)
        self.assertIn("NeoDesk moves from excluded to Community Projects", notes)
        self.assertIn("NullSec-Phone", notes)

    def test_discord_configuration_is_frozen(self):
        discord = self.catalog["presentation"]["discord"]
        self.assertEqual(discord, {
            "inviteUrl": "https://discord.gg/VAK8RP43a9",
            "serverName": "VΞRN - NullSec Community",
            "message": "Discover, share, learn and build.",
            "callToAction": "Join Server",
        })

    # ------------------------------------------------------------------ #
    # Validator gates
    # ------------------------------------------------------------------ #

    def test_ready_gate_requires_verified_attribution_and_consent(self):
        c = self.clone()
        self.project(c, "fluent")["attribution"]["status"] = "pending"
        self.assert_invalid(c, "ready requires attribution.status 'verified'")

        c = self.clone()
        p = self.project(c, "vern")
        p["attribution"]["consent"] = "pending"
        self.assert_invalid(c, "requires attribution.consent 'not-required' or 'confirmed'")
        self.assert_invalid(c, "require 'confirmed' consent")

    def test_ready_gate_requires_tier_and_developer(self):
        c = self.clone()
        p = self.project(c, "flux")
        p["tier"] = None
        p["order"] = None
        self.assert_invalid(c, "ready records must declare an editorial tier")

        c = self.clone()
        self.project(c, "flux")["developers"] = []
        self.assert_invalid(c, "ready records require at least one credited developer")

    def test_ready_records_cannot_keep_reasons(self):
        c = self.clone()
        self.project(c, "flux")["publication"]["reasons"] = ["hold"]
        self.assert_invalid(c, "ready records must have no hold reasons")

    def test_held_records_require_reasons_and_allow_pending_attribution(self):
        c = self.clone()
        p = self.project(c, "flux")
        p["tier"] = None
        p["order"] = None
        p["attribution"]["status"] = "pending"
        p["attribution"]["consent"] = "not-recorded"
        p["publication"] = {"status": "held", "reasons": ["Waiting for review."]}
        self.assertEqual(self.errors(c), [])

        c = self.clone()
        p = self.project(c, "flux")
        p["tier"] = None
        p["order"] = None
        p["publication"] = {"status": "held", "reasons": []}
        self.assert_invalid(c, "held records require at least one explicit reason")

    def test_excluded_records_require_reasons_and_null_placement(self):
        c = self.clone()
        p = self.project(c, "flow")
        p["tier"] = "community"
        p["order"] = 10
        self.assert_invalid(c, "excluded records must have tier null and order null")

        c = self.clone()
        self.project(c, "flow")["publication"]["reasons"] = []
        self.assert_invalid(c, "excluded records require at least one explicit reason")

    def test_editorial_tier_is_independent_of_repository_ownership(self):
        c = self.clone()
        p = self.project(c, "neosense")
        self.assertEqual(p["repository"]["ownership"], "personal")
        self.assertEqual(p["tier"], "community-highlight")
        self.assertEqual(self.errors(c), [])

        c = self.clone()
        p = self.project(c, "neosense")
        p["tier"] = "community"
        p["order"] = 30
        self.assertEqual(self.errors(c), [])

    def test_community_tier_accepts_external_owner_with_confirmed_consent(self):
        c = self.clone()
        p = self.project(c, "neosense")
        p["tier"] = "community"
        p["order"] = 30
        p["repository"] = {
            "owner": "external-user", "name": "demo", "url": "https://github.com/external-user/demo",
            "ownership": "external-user", "upstream": None,
        }
        p["developers"] = [{"login": "external-user", "role": "owner", "representative": True}]
        p["attribution"] = {"status": "verified", "consent": "not-required", "evidence": ["owner"]}
        self.assertEqual(self.errors(c), [])

    def test_order_rules_and_uniqueness_per_tier(self):
        c = self.clone()
        self.project(c, "flux")["order"] = 10  # same as 0rbis-7b in community-highlight
        self.assert_invalid(c, "duplicate order 10 in tier 'community-highlight'")

        c = self.clone()
        self.project(c, "flow")["order"] = 10
        self.assert_invalid(c, "must be null when tier is null")

    def test_developer_credit_rules(self):
        c = self.clone()
        p = self.project(c, "fluent")
        p["developers"] = [{"login": "SomeoneElse", "role": "owner", "representative": True}]
        self.assert_invalid(c, "role 'owner' must match repository owner")

        c = self.clone()
        p = self.project(c, "vern")
        p["developers"].append({"login": "OxaC2000", "role": "contributor", "representative": False})
        self.assert_invalid(c, "duplicate developer 'OxaC2000'")

        c = self.clone()
        p = self.project(c, "vern")
        p["developers"][1]["representative"] = True
        self.assert_invalid(c, "at most one representative")

    def test_attribution_requires_evidence_and_valid_states(self):
        c = self.clone()
        p = self.project(c, "fluent")
        p["attribution"]["evidence"] = []
        self.assert_invalid(c, "attribution.evidence")

        c = self.clone()
        p = self.project(c, "fluent")
        p["attribution"]["status"] = "guessed"
        self.assert_invalid(c, "attribution.status")

    def test_repository_identity_ownership_and_legacy_fields(self):
        c = self.clone()
        p = self.project(c, "fluent")
        p["repository"]["url"] = "https://github.com/DEV-VERN/Fluent"
        self.assert_invalid(c, "repository.url: must equal")

        c = self.clone()
        p = self.project(c, "fluent")
        p["repository"]["ownership"] = "organization"
        self.assert_invalid(c, "ownership")

        c = self.clone()
        self.project(c, "fluent")["stars"] = 10
        self.assert_invalid(c, "unknown field")

        c = self.clone()
        p = self.project(c, "fluent")
        p["repository"]["owner"] = "SomeOtherUser"
        self.assert_invalid(c, "is not NeonMC23")

    def test_optional_links_must_be_https_or_null(self):
        c = self.clone()
        self.project(c, "fluent")["links"]["docs"] = "http://example.org/docs"
        self.assert_invalid(c, "does not match required pattern")

        c = self.clone()
        self.project(c, "fluent")["links"]["docs"] = None
        self.assertEqual(self.errors(c), [])

    def test_presentation_contract_rejects_rejected_or_unknown_variants(self):
        c = self.clone()
        c["presentation"]["hero"]["variant"] = "hero-b"
        self.assert_invalid(c, "approved Hero A")

        c = self.clone()
        c["presentation"]["sectionBannerStyle"] = "banner-c"
        self.assert_invalid(c, "sectionBannerStyle: must be 'banner-a' or 'banner-b'")

        c = self.clone()
        c["presentation"]["sectionBannerStyle"] = None
        self.assert_invalid(c, "sectionBannerStyle: must be 'banner-a' or 'banner-b'")

        c = self.clone()
        c["presentation"]["sectionBannerStyle"] = "banner-a"
        self.assertEqual(self.errors(c), [])

        c = self.clone()
        c["presentation"]["serverIdentity"]["source"] = "https://example.org/icon.png"
        self.assert_invalid(c, "does not match required pattern")

        c = self.clone()
        del c["presentation"]["serverIdentity"]
        self.assert_invalid(c, "missing required field(s): serverIdentity")

        c = self.clone()
        c["presentation"]["explore"]["links"][0]["url"] = "http://example.org"
        self.assert_invalid(c, "does not match required pattern")

    def test_cli_validates_production_catalog_and_reports_invalid_file(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts" / "catalog_v2.py"), str(CATALOG_PATH)],
            capture_output=True, text=True, cwd=ROOT, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Catalog v2 valid", proc.stdout)

        bad = self.clone()
        self.project(bad, "flux")["publication"] = {"status": "ready", "reasons": ["x"]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts" / "catalog_v2.py"), str(path)],
                capture_output=True, text=True, cwd=ROOT, timeout=30,
            )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Catalog v2 validation failed", proc.stderr)


if __name__ == "__main__":
    unittest.main()
