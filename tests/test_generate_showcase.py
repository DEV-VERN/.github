#!/usr/bin/env python3
"""Unit and integration tests for the DEV-VERN showcase generator.

Run:  python3 -m unittest discover -s tests -v

The suite is offline: GitHub API interactions use an injected fake transport,
and integration tests generate from the committed metadata snapshot.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("generate_showcase", ROOT / "scripts" / "generate_showcase.py")
gs = importlib.util.module_from_spec(SPEC)
sys.modules["generate_showcase"] = gs
SPEC.loader.exec_module(gs)

REAL_CATALOG = json.loads((ROOT / "catalog" / "projects.json").read_text(encoding="utf-8"))
REAL_SNAPSHOT = json.loads((ROOT / "profile" / "assets" / "generated" / "metadata.json").read_text(encoding="utf-8"))
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def repo_payload(owner: str, name: str, **overrides):
    """A GitHub /repos response with sensible defaults for tests."""
    owner_type = overrides.pop("owner_type", "User")
    data = {
        "full_name": f"{owner}/{name}",
        "html_url": f"https://github.com/{owner}/{name}",
        "owner": {"login": owner, "type": owner_type},
        "description": "A repository used by the test suite.",
        "language": "Rust",
        "stargazers_count": 0,
        "forks_count": 0,
        "license": {"spdx_id": "MIT"},
        "pushed_at": "2026-01-02T03:04:05Z",
        "archived": False,
        "fork": False,
        "parent": None,
        "default_branch": "main",
    }
    data.update(overrides)
    return data


def make_transport(handler):
    """Build an injectable transport from a handler(url, headers) -> (status, headers, body)."""
    calls = []

    def transport(url, headers, timeout):
        calls.append({"url": url, "headers": dict(headers), "timeout": timeout})
        result = handler(url, headers)
        status, resp_headers, body = result
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        return status, {k.lower(): v for k, v in resp_headers.items()}, body

    transport.calls = calls  # type: ignore[attr-defined]
    return transport


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dirs: list[Path] = []

    def tearDown(self):
        for path in self._tmp_dirs:
            shutil.rmtree(path, ignore_errors=True)

    def tmpdir(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="devvern-test-"))
        self._tmp_dirs.append(path)
        return path

    def make_workspace(self, catalog=None, snapshot=None, include_catalog=True) -> Path:
        root = self.tmpdir()
        if include_catalog:
            (root / "catalog").mkdir(parents=True)
            (root / "catalog" / "schema.json").write_text(
                (ROOT / "catalog" / "schema.json").read_text(encoding="utf-8"), encoding="utf-8"
            )
            (root / "catalog" / "projects.json").write_text(
                json.dumps(catalog if catalog is not None else REAL_CATALOG, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if snapshot is not None:
            target = root / gs.METADATA_PATH
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return root

    def offline_workspace(self, catalog=None, snapshot=None) -> Path:
        return self.make_workspace(
            catalog=copy.deepcopy(catalog) if catalog is not None else copy.deepcopy(REAL_CATALOG),
            snapshot=copy.deepcopy(snapshot) if snapshot is not None else copy.deepcopy(REAL_SNAPSHOT),
        )

    def run_generate(self, root: Path, **kwargs) -> int:
        kwargs.setdefault("offline", True)
        kwargs.setdefault("quiet", True)
        return gs.generate(root=root, **kwargs)


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #


class TextUtilsTest(unittest.TestCase):
    def test_wrap_text_wraps_and_ellipsizes(self):
        text = (
            "An independent, AGPL-3.0 appearance customization application for the Serpantinum bar "
            "that runs standalone or with an experimental patched-Guide integration."
        )
        lines = gs.wrap_text(text, 552, 14.6, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))
        for line in lines:
            self.assertLessEqual(gs.estimate_text_width(line, 14.6), 552 + 14.6)  # ellipsis tolerance

    def test_wrap_text_short_text_is_untouched(self):
        lines = gs.wrap_text("Short description.", 500, 15, 2)
        self.assertEqual(lines, ["Short description."])

    def test_wrap_text_hard_breaks_a_giant_word(self):
        lines = gs.wrap_text("X" * 120, 100, 10, 10)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(gs.estimate_text_width(line, 10) <= 100 for line in lines))

    def test_ellipsize_respects_width(self):
        result = gs.ellipsize("Serpantinum-Studio-Extended", 80, 12)
        self.assertTrue(result.endswith("…"))
        self.assertLessEqual(gs.estimate_text_width(result, 12), 80)

    def test_github_slug(self):
        self.assertEqual(gs.github_slug("Community and Links"), "community-and-links")
        self.assertEqual(gs.github_slug("Featured Projects"), "featured-projects")
        self.assertEqual(gs.github_slug("A & B"), "a--b")

    def test_monograms(self):
        self.assertEqual(gs.derive_monogram("RAMforge"), "RA")
        self.assertEqual(gs.derive_monogram("LiDAR-HD-Viewer"), "LH")
        self.assertEqual(gs.derive_monogram("0rbis-7B"), "07")
        self.assertEqual(gs.derive_monogram("X"), "X")

    def test_formatters_distinguish_missing_from_real_values(self):
        self.assertEqual(gs.format_license(None), "None")
        self.assertEqual(gs.format_license("NOASSERTION"), "Custom")
        self.assertEqual(gs.format_license("Apache-2.0"), "Apache-2.0")
        self.assertEqual(gs.format_date("2026-12-23T17:59:44Z"), "2026-12-23")
        self.assertEqual(gs.format_date(None), "—")
        self.assertEqual(gs.format_date("not-a-date"), "—")
        self.assertEqual(gs.num(1.0), "1")
        self.assertEqual(gs.num(0.5), "0.5")
        self.assertEqual(gs.num(-0.0), "0")


# --------------------------------------------------------------------------- #
# Catalog validation
# --------------------------------------------------------------------------- #


class CatalogValidationTest(WorkspaceCase):
    def errors_for(self, mutate, root: Path | None = None) -> list[str]:
        catalog = copy.deepcopy(REAL_CATALOG)
        mutate(catalog)
        errors: list[str] = []
        gs.validate_catalog(catalog, root or ROOT, errors)
        return errors

    def project(self, catalog, pid):
        return next(p for p in catalog["projects"] if p["id"] == pid)

    def test_real_catalog_is_valid(self):
        self.assertEqual(self.errors_for(lambda c: None), [])

    def test_url_must_match_owner_and_name(self):
        errors = self.errors_for(lambda c: self.project(c, "vern").update(url="https://github.com/NeonMC23/VERN"))
        self.assertTrue(any("must equal https://github.com/DEV-VERN/VERN" in e for e in errors), errors)

    def test_organization_ownership_must_be_org_owned(self):
        errors = self.errors_for(lambda c: self.project(c, "ramforge").update(ownership="organization"))
        self.assertTrue(any("ownership" in e and "is not DEV-VERN" in e for e in errors), errors)

    def test_personal_ownership_must_be_maintainer_owned(self):
        errors = self.errors_for(lambda c: self.project(c, "vern").update(ownership="personal"))
        self.assertTrue(any("ownership" in e and "is not NeonMC23" in e for e in errors), errors)

    def test_maintainer_repo_cannot_be_labeled_external(self):
        errors = self.errors_for(lambda c: self.project(c, "flux").update(ownership="external-user"))
        self.assertTrue(any("belongs to the organization or its maintainer" in e for e in errors), errors)

    def test_third_party_external_owner_is_accepted(self):
        def mutate(c):
            c["projects"].append({
                "id": "octocat-hello",
                "name": "Hello-World",
                "owner": "octocat",
                "url": "https://github.com/octocat/Hello-World",
                "description": "A third-party example repository used to exercise external ownership support.",
                "category": "developer-tools",
                "ownership": "external-user",
                "featured": False,
                "order": 900,
            })
        self.assertEqual(self.errors_for(mutate), [])

    def test_duplicate_ids_repos_and_orders(self):
        def mutate(c):
            c["projects"].append(copy.deepcopy(self.project(c, "vern")))  # same id, repo and order
        errors = self.errors_for(mutate)
        self.assertTrue(any("duplicate project id 'vern'" in e for e in errors), errors)
        self.assertTrue(any("is already catalogued" in e for e in errors), errors)
        self.assertTrue(any("duplicate order 10" in e for e in errors), errors)

    def test_unknown_category_and_duplicate_category(self):
        def mutate(c):
            self.project(c, "flow")["category"] = "does-not-exist"
            c["categories"].append(copy.deepcopy(c["categories"][0]))
        errors = self.errors_for(mutate)
        self.assertTrue(any("unknown category 'does-not-exist'" in e for e in errors), errors)
        self.assertTrue(any("duplicate category id 'knowledge'" in e for e in errors), errors)
        self.assertTrue(any("duplicate order 10" in e for e in errors), errors)

    def test_labels_and_presentation_limits(self):
        def mutate(c):
            self.project(c, "vern")["labels"] = ["a", "b", "c", "d"]
            self.project(c, "ramforge")["presentation"] = {"accent": "chartreuse", "monogram": "TOOLONG", "motif": "spiral"}
        errors = self.errors_for(mutate)
        self.assertTrue(any("at most 3 labels" in e for e in errors), errors)
        self.assertTrue(any("presentation.accent" in e for e in errors), errors)
        self.assertTrue(any("presentation.motif" in e for e in errors), errors)
        self.assertTrue(any("presentation.monogram" in e for e in errors), errors)

    def test_featured_must_be_boolean_and_upstream_cannot_be_self(self):
        def mutate(c):
            self.project(c, "vern")["featured"] = "yes"
            self.project(c, "vern")["upstream"] = "DEV-VERN/VERN"
        errors = self.errors_for(mutate)
        self.assertTrue(any("featured: must be true or false" in e for e in errors), errors)
        self.assertTrue(any("upstream: must differ" in e for e in errors), errors)

    def test_missing_and_oversized_images_are_rejected(self):
        root = self.tmpdir()
        errs = self.errors_for(lambda c: self.project(c, "vern").update(image="assets/branding/missing.png"), root=root)
        self.assertTrue(any("file not found" in e for e in errs), errs)

        image = root / "assets" / "branding" / "banner.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(TINY_PNG)
        errs = self.errors_for(lambda c: self.project(c, "vern").update(image="assets/branding/banner.png"), root=root)
        self.assertEqual(errs, [])

        image.write_bytes(b"0" * (gs.MAX_IMAGE_BYTES + 1))
        errs = self.errors_for(lambda c: self.project(c, "vern").update(image="assets/branding/banner.png"), root=root)
        self.assertTrue(any("larger than 300 KiB" in e for e in errs), errs)

    def test_duplicate_repository_is_rejected_even_with_different_casing(self):
        def mutate(c):
            duplicate = copy.deepcopy(self.project(c, "ramforge"))
            duplicate["id"] = "ramforge-copy"
            duplicate["order"] = 500
            duplicate["owner"] = "neonmc23"
            duplicate["url"] = "https://github.com/neonmc23/RAMforge"
            c["projects"].append(duplicate)
        errors = self.errors_for(mutate)
        self.assertTrue(any("is already catalogued" in e for e in errors), errors)


# --------------------------------------------------------------------------- #
# GitHub metadata client and ownership cross-checks
# --------------------------------------------------------------------------- #


class MetadataTest(WorkspaceCase):
    def test_fetch_normalizes_zero_values_and_language_fallback(self):
        def handler(url, headers):
            if url.endswith("/repos/Org/alpha"):
                return 200, {}, repo_payload(
                    "Org", "alpha", language=None, stargazers_count=0, forks_count=0,
                    license=None, owner_type="Organization", fork=True, parent={"full_name": "Org/upstream"},
                )
            if url.endswith("/repos/Org/alpha/languages"):
                return 200, {}, {"Rust": 100, "Shell": 250, "Python": 250}
            if url.endswith("/repos/Org/beta"):
                return 200, {}, repo_payload("Org", "beta", language="Python", stargazers_count=7, forks_count=3,
                                             license={"spdx_id": "Apache-2.0"})
            raise AssertionError(f"unexpected URL {url}")

        transport = make_transport(handler)
        client = gs.GitHubClient(token="test-token", transport=transport, sleep=lambda s: None)
        projects = [
            {"owner": "Org", "name": "beta"},
            {"owner": "Org", "name": "alpha"},
            {"owner": "Org", "name": "alpha"},  # duplicate reference must be consolidated
        ]
        snapshot = gs.fetch_snapshot(projects, client)
        self.assertEqual(list(snapshot["repos"]), ["Org/alpha", "Org/beta"])
        alpha = snapshot["repos"]["Org/alpha"]
        self.assertEqual(alpha["status"], "ok")
        self.assertEqual(alpha["stars"], 0)  # real zero, not missing
        self.assertEqual(alpha["forks"], 0)
        self.assertIsNone(alpha["license"])  # GitHub reported no license
        self.assertEqual(alpha["language"], "Python")  # deterministic alphabetical tie-break
        self.assertEqual(alpha["language_source"], "languages")
        self.assertTrue(alpha["fork"])
        self.assertEqual(alpha["parent"], "Org/upstream")
        beta = snapshot["repos"]["Org/beta"]
        self.assertEqual(beta["language"], "Python")
        self.assertEqual(beta["language_source"], "repository")
        self.assertEqual(beta["license"], "Apache-2.0")
        self.assertEqual(len(transport.calls), 3)  # alpha, alpha/languages, beta
        self.assertEqual(transport.calls[0]["headers"]["Authorization"], "Bearer test-token")
        self.assertEqual(transport.calls[0]["headers"]["X-GitHub-Api-Version"], "2022-11-28")
        self.assertIn("DEV-VERN-showcase-generator", transport.calls[0]["headers"]["User-Agent"])

    def test_language_fallback_tolerates_missing_languages_endpoint(self):
        def handler(url, headers):
            if url.endswith("/languages"):
                return 404, {}, {"message": "Not Found"}
            return 200, {}, repo_payload("Org", "empty", language=None)

        transport = make_transport(handler)
        client = gs.GitHubClient(transport=transport, sleep=lambda s: None)
        snapshot = gs.fetch_snapshot([{"owner": "Org", "name": "empty"}], client)
        meta = snapshot["repos"]["Org/empty"]
        self.assertIsNone(meta["language"])
        self.assertIsNone(meta["language_source"])
        self.assertEqual(meta["stars"], 0)

    def test_404_is_recorded_as_unavailable_not_raised(self):
        transport = make_transport(lambda url, headers: (404, {}, {"message": "Not Found"}))
        client = gs.GitHubClient(transport=transport, sleep=lambda s: None)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            snapshot = gs.fetch_snapshot([{"owner": "Org", "name": "gone"}], client)
        self.assertEqual(
            snapshot["repos"]["Org/gone"],
            {"status": "unavailable", "http_status": 404, "reason": "not_found"},
        )
        self.assertIn("unavailable", err.getvalue())

    def test_retry_then_success(self):
        responses = [(503, {}, {"message": "unavailable"}), (200, {}, repo_payload("Org", "retry"))]
        transport = make_transport(lambda url, headers: responses.pop(0))
        sleeps: list[float] = []
        client = gs.GitHubClient(transport=transport, sleep=sleeps.append, max_attempts=3)
        snapshot = gs.fetch_snapshot([{"owner": "Org", "name": "retry"}], client)
        self.assertEqual(snapshot["repos"]["Org/retry"]["status"], "ok")
        self.assertEqual(sleeps, [1.0])
        self.assertEqual(len(transport.calls), 2)

    def test_network_error_raises_after_retries(self):
        transport = make_transport(lambda url, headers: (None, {}, "timed out"))
        sleeps: list[float] = []
        client = gs.GitHubClient(transport=transport, sleep=sleeps.append, max_attempts=2)
        with self.assertRaises(gs.MetadataError):
            gs.fetch_snapshot([{"owner": "Org", "name": "down"}], client)
        self.assertEqual(sleeps, [1.0])

    def test_rate_limit_far_reset_fails_without_sleeping(self):
        reset = int(time.time()) + 3600
        transport = make_transport(
            lambda url, headers: (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)},
                                  {"message": "API rate limit exceeded"})
        )
        sleeps: list[float] = []
        client = gs.GitHubClient(transport=transport, sleep=sleeps.append, max_wait=5, max_attempts=3)
        root = self.make_workspace(include_catalog=True)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root, offline=False, client=client)
        self.assertEqual(code, gs.EXIT_FETCH)
        self.assertEqual(sleeps, [])
        self.assertIn("rate limit", err.getvalue().lower())
        self.assertIn("no output files were modified", err.getvalue())
        self.assertFalse((root / "profile").exists())
        self.assertEqual(len(transport.calls), 1)

    def test_short_rate_limit_wait_retries(self):
        responses = [
            (403, {"retry-after": "1"}, {"message": "You have exceeded a secondary rate limit"}),
            (200, {}, repo_payload("Org", "ok")),
        ]
        transport = make_transport(lambda url, headers: responses.pop(0))
        sleeps: list[float] = []
        client = gs.GitHubClient(transport=transport, sleep=sleeps.append, max_wait=10, max_attempts=3)
        snapshot = gs.fetch_snapshot([{"owner": "Org", "name": "ok"}], client)
        self.assertEqual(snapshot["repos"]["Org/ok"]["status"], "ok")
        self.assertEqual(sleeps, [1.0])

    def test_metadata_cross_checks_catch_ownership_and_upstream_mismatches(self):
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        vern = snapshot["repos"]["DEV-VERN/VERN"]
        vern["full_name"] = "dev-vern/VERN"
        vern["owner_type"] = "User"
        vern["parent"] = "Someone/VERN"
        ramforge = snapshot["repos"]["NeonMC23/RAMforge"]
        ramforge["fork"] = True
        ramforge["parent"] = "NeonMC23/upstream"
        errors: list[str] = []
        warnings: list[str] = []
        gs.validate_against_metadata(REAL_CATALOG, snapshot, errors, warnings)
        joined = "\n".join(errors)
        self.assertIn("canonical repository name", joined)
        self.assertIn("ownership 'organization' expects GitHub owner type Organization", joined)
        self.assertIn("catalog declares upstream 'NeonMC23/VERN'", joined)
        self.assertTrue(any("NeonMC23/RAMforge" in w and "no 'upstream' is declared" in w for w in warnings), warnings)

        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"]["DEV-VERN/VERN"]["fork"] = False
        errors, warnings = [], []
        gs.validate_against_metadata(REAL_CATALOG, snapshot, errors, warnings)
        self.assertTrue(any("not a fork" in e for e in errors), errors)

    def test_clean_snapshot_has_no_warnings_or_errors(self):
        errors: list[str] = []
        warnings: list[str] = []
        gs.validate_against_metadata(REAL_CATALOG, REAL_SNAPSHOT, errors, warnings)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])


# --------------------------------------------------------------------------- #
# End-to-end generation
# --------------------------------------------------------------------------- #


class GenerationTest(WorkspaceCase):
    def test_offline_generation_is_complete_deterministic_and_unchanged_on_rerun(self):
        root = self.offline_workspace()
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)

        catalog_projects = REAL_CATALOG["projects"]
        expected = {
            "profile/README.md",
            "profile/assets/generated/metadata.json",
            "profile/assets/generated/overview-light.svg",
            "profile/assets/generated/overview-dark.svg",
            "profile/assets/branding/banner-light.svg",
            "profile/assets/branding/banner-dark.svg",
        }
        for project in catalog_projects:
            for theme in ("light", "dark"):
                expected.add(f"profile/assets/cards/{project['id']}-{theme}.svg")
        for relative in expected:
            self.assertTrue((root / relative).is_file(), relative)

        for svg_path in sorted((root / "profile" / "assets").rglob("*.svg")):
            svg = ET.fromstring(svg_path.read_bytes())
            self.assertTrue(svg.tag.endswith("svg"))
            self.assertTrue(svg.attrib.get("viewBox"))
            self.assertTrue(svg.attrib.get("width") and svg.attrib.get("height"))

        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        for project in catalog_projects:
            self.assertIn(project["url"], readme)
            self.assertIn(f"assets/cards/{project['id']}-light.svg", readme)
            self.assertIn(f"assets/cards/{project['id']}-dark.svg", readme)
        self.assertNotIn("http://", readme)

        # Pure function of inputs: rebuilding twice yields identical bytes.
        first = gs.build_outputs(REAL_CATALOG, REAL_SNAPSHOT, ROOT)
        second = gs.build_outputs(REAL_CATALOG, REAL_SNAPSHOT, ROOT)
        self.assertEqual(first, second)

        # Second write pass touches nothing.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.run_generate(root, quiet=False), gs.EXIT_OK)
        self.assertIn(f"0 written, {len(expected)} unchanged", out.getvalue())

    def test_committed_outputs_are_current_and_reproducible_offline(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.run_generate(ROOT, check=True, quiet=False)
        self.assertEqual(code, gs.EXIT_OK, out.getvalue())
        committed = gs.build_outputs(REAL_CATALOG, REAL_SNAPSHOT, ROOT)
        for relative, payload in committed.items():
            self.assertEqual((ROOT / relative).read_bytes(), payload, f"stale committed file: {relative}")

    def test_committed_snapshot_matches_catalog_and_is_well_formed(self):
        self.assertEqual(REAL_SNAPSHOT["version"], gs.SNAPSHOT_VERSION)
        catalog_keys = {f"{p['owner']}/{p['name']}" for p in REAL_CATALOG["projects"]}
        self.assertEqual(set(REAL_SNAPSHOT["repos"]), catalog_keys)
        for key, meta in REAL_SNAPSHOT["repos"].items():
            self.assertIn(meta["status"], ("ok", "unavailable"), key)
            if meta["status"] == "ok":
                self.assertEqual(meta["full_name"], key)
                self.assertIsInstance(meta["stars"], int)
                self.assertIsInstance(meta["forks"], int)

    def test_check_mode_detects_drift_without_writing(self):
        root = self.offline_workspace()
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = root / "profile" / "README.md"
        original = readme.read_text(encoding="utf-8")
        readme.write_text(original + "\ndrift\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root, check=True)
        self.assertEqual(code, gs.EXIT_INVALID)
        self.assertIn("profile/README.md", err.getvalue())
        self.assertTrue(readme.read_text(encoding="utf-8").endswith("drift\n"))  # untouched
        readme.write_text(original, encoding="utf-8")
        self.assertEqual(self.run_generate(root, check=True), gs.EXIT_OK)

    def test_stale_cards_are_removed_but_unrelated_files_survive(self):
        root = self.offline_workspace()
        cards = root / "profile" / "assets" / "cards"
        cards.mkdir(parents=True)
        (cards / "old-project-light.svg").write_text("<svg/>", encoding="utf-8")
        (cards / "old-project-dark.svg").write_text("<svg/>", encoding="utf-8")
        (cards / "custom.svg").write_text("<svg/>", encoding="utf-8")
        (cards / "notes.txt").write_text("keep me", encoding="utf-8")
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        self.assertFalse((cards / "old-project-light.svg").exists())
        self.assertFalse((cards / "old-project-dark.svg").exists())
        self.assertTrue((cards / "custom.svg").exists())
        self.assertTrue((cards / "notes.txt").exists())

    def test_invalid_catalog_exits_1_and_writes_nothing(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["projects"][0]["url"] = "https://github.com/NeonMC23/VERN"
        root = self.make_workspace(catalog=catalog)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_INVALID)
        self.assertIn("must equal https://github.com/DEV-VERN/VERN", err.getvalue())
        self.assertFalse((root / "profile" / "README.md").exists())

    def test_external_owners_render_as_external_and_validate(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["projects"].extend([
            {
                "id": "octocat-hello",
                "name": "Hello-World",
                "owner": "octocat",
                "url": "https://github.com/octocat/Hello-World",
                "description": "A third-party user repository used to exercise external ownership support.",
                "category": "developer-tools",
                "ownership": "external-user",
                "featured": False,
                "order": 800,
                "labels": ["External"],
                "presentation": {"accent": "pink", "monogram": "OH", "motif": "plain"},
            },
            {
                "id": "acme-toolkit",
                "name": "toolkit",
                "owner": "acme-org",
                "url": "https://github.com/acme-org/toolkit",
                "description": "A third-party organization repository used to exercise external-org ownership support.",
                "category": "web-apps",
                "ownership": "external-org",
                "featured": False,
                "order": 810,
            },
        ])
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"]["octocat/Hello-World"] = {
            "status": "ok", "full_name": "octocat/Hello-World", "owner_login": "octocat", "owner_type": "User",
            "url": "https://github.com/octocat/Hello-World", "language": "Ruby", "language_source": "repository",
            "stars": 12, "forks": 3, "license": "MIT", "pushed_at": "2026-01-01T00:00:00Z", "archived": False,
            "fork": False, "parent": None, "default_branch": "master",
        }
        snapshot["repos"]["acme-org/toolkit"] = {
            "status": "ok", "full_name": "acme-org/toolkit", "owner_login": "acme-org", "owner_type": "Organization",
            "url": "https://github.com/acme-org/toolkit", "language": "TypeScript", "language_source": "repository",
            "stars": 4, "forks": 1, "license": None, "pushed_at": "2026-02-02T00:00:00Z", "archived": False,
            "fork": False, "parent": None, "default_branch": "main",
        }
        errors: list[str] = []
        warnings: list[str] = []
        gs.validate_catalog(catalog, ROOT, errors)
        gs.validate_against_metadata(catalog, snapshot, errors, warnings)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

        root = self.offline_workspace(catalog=catalog, snapshot=snapshot)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertIn("<strong>EXTERNAL</strong> = repository owned by its original owner, not by DEV-VERN", readme)
        self.assertIn("<strong>PERSONAL</strong> = repository owned by NeonMC23", readme)
        self.assertIn("https://github.com/octocat/Hello-World", readme)
        for card in ("octocat-hello-light.svg", "acme-toolkit-dark.svg"):
            svg = (root / "profile" / "assets" / "cards" / card).read_text(encoding="utf-8")
            self.assertIn(">EXTERNAL<", svg)
            self.assertNotIn(">ORG-OWNED<", svg)
        overview = (root / "profile" / "assets" / "generated" / "overview-dark.svg").read_text(encoding="utf-8")
        self.assertIn(">16<", overview)  # 16 catalogued
        self.assertIn(">03<", overview)  # 3 organization-owned
        self.assertIn(">13<", overview)  # 13 independently owned

    def test_ownership_mismatch_with_api_writes_nothing(self):
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"]["NeonMC23/RAMforge"]["owner_type"] = "Organization"
        root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_INVALID)
        self.assertIn("ownership 'personal' expects GitHub owner type User", err.getvalue())
        self.assertFalse((root / "profile" / "README.md").exists())

    def test_custom_image_is_embedded_as_data_uri(self):
        root = self.offline_workspace()
        image = root / "assets" / "branding" / "vern-banner.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(TINY_PNG)
        catalog = json.loads((root / "catalog" / "projects.json").read_text(encoding="utf-8"))
        catalog["projects"][0]["image"] = "assets/branding/vern-banner.png"
        (root / "catalog" / "projects.json").write_text(json.dumps(catalog), encoding="utf-8")

        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        card_path = root / "profile" / "assets" / "cards" / "vern-light.svg"
        card_text = card_path.read_text(encoding="utf-8")
        self.assertIn('href="data:image/png;base64,', card_text)
        svg = ET.fromstring(card_text)
        images = [el for el in svg.iter() if el.tag.endswith("image")]
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0].attrib["href"].startswith("data:image/png;base64,"))
        # Featured card height grows by the 70 px banner strip.
        no_image_height = int(gs.render_card(
            {k: v for k, v in catalog["projects"][0].items() if k != "image"},
            REAL_SNAPSHOT["repos"]["DEV-VERN/VERN"],
            catalog["categories"][0],
            "light",
        ).split('height="', 1)[1].split('"', 1)[0])
        self.assertEqual(int(svg.attrib["height"]), no_image_height + gs.IMAGE_STRIP_HEIGHT)

    def test_unavailable_repository_gets_placeholder_and_strict_mode_refuses(self):
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"]["NeonMC23/Flow"] = {"status": "unavailable", "http_status": 404, "reason": "not_found"}
        root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_OK)
        self.assertIn("NeonMC23/Flow", err.getvalue())
        card = (root / "profile" / "assets" / "cards" / "flow-light.svg").read_text(encoding="utf-8")
        self.assertIn("metadata unavailable (HTTP 404)", card)
        self.assertIn(">—<", card)
        self.assertNotIn(">None<", card)
        self.assertNotIn(">0<", card)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/NeonMC23/Flow", readme)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_generate(root, check=True), gs.EXIT_OK)

        strict_root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(strict_root, strict=True)
        self.assertEqual(code, gs.EXIT_INVALID)
        self.assertIn("--strict", err.getvalue())
        self.assertFalse((strict_root / "profile" / "README.md").exists())

    def test_missing_snapshot_entry_degrades_gracefully_offline(self):
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        del snapshot["repos"]["NeonMC23/WeBuilder"]
        root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_OK)
        self.assertIn("no entry in the metadata snapshot", err.getvalue())
        card = (root / "profile" / "assets" / "cards" / "webuilder-dark.svg").read_text(encoding="utf-8")
        self.assertIn("metadata unavailable", card)
        snapshot_out = json.loads((root / gs.METADATA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(snapshot_out["repos"]["NeonMC23/WeBuilder"]["reason"], "missing_from_snapshot")

    def test_offline_without_snapshot_exits_2(self):
        root = self.make_workspace(include_catalog=True)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_FETCH)
        self.assertIn("Offline mode needs a metadata snapshot", err.getvalue())

    def test_zero_stars_are_rendered_as_zero_not_a_dash(self):
        meta = REAL_SNAPSHOT["repos"]["DEV-VERN/VERN"]
        self.assertEqual(meta["stars"], 0)
        card = gs.render_card(
            REAL_CATALOG["projects"][0], meta, REAL_CATALOG["categories"][0], "dark"
        )
        # The star cell shows "0", and the language/forks/license/date cells are populated.
        self.assertIn(">0</text>", card)
        self.assertIn("JavaScript", card)
        self.assertIn(">None</text>", card)  # license: GitHub reported none
        self.assertIn("2026-12-18", card)
        self.assertNotIn("metadata unavailable", card)

    def test_odd_featured_count_produces_balanced_rows(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["projects"] = [p for p in catalog["projects"] if p["id"] != "lidar-hd-viewer"]
        root = self.offline_workspace(catalog=catalog)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertIn('<td width="50%" valign="top">&nbsp;</td>', readme)
        self.assertEqual(readme.count("<tr>"), 7)  # 3 featured rows + 4 additional rows
        self.assertEqual(readme.count("<td "), readme.count("<tr>") * 2)  # filler keeps the grid rectangular
        self.assertEqual(readme.count('<td width="50%" valign="top">&nbsp;</td>'), 1)
        self.assertEqual(readme.count('<td width="50%" valign="top">'), 14)
        self.assertFalse((root / "profile" / "assets" / "cards" / "lidar-hd-viewer-light.svg").exists())

    def test_empty_links_section_is_omitted_and_anchors_stay_valid(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["presentation"]["links"] = []
        root = self.offline_workspace(catalog=catalog)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("## Community and Links", readme)
        self.assertNotIn('href="#community-and-links"', readme)
        self.assertIn('href="#featured-projects"', readme)

    def test_card_separates_editorial_and_automatic_information(self):
        card = (ROOT / "profile" / "assets" / "cards" / "ramforge-dark.svg").read_text(encoding="utf-8")
        self.assertIn("PERSONAL", card)
        self.assertIn("AUTO · GITHUB", card)
        self.assertIn("Inference runtime", card)  # editorial label
        self.assertIn("Apache-2.0", card)  # automatic metadata
        self.assertNotIn("<script", card)
        self.assertNotIn("https://", card)


if __name__ == "__main__":
    unittest.main()
