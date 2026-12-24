#!/usr/bin/env python3
"""Unit and integration tests for the DEV-VERN showcase generator.

Run:  python3 -m unittest discover -s tests -v

The suite is offline: GitHub API interactions use an injected fake transport,
and integration tests generate from the committed metadata snapshot.

Set SHOWCASE_DEFER_COMMITTED_CHECKS=1 to skip the three tests that assert the
committed generated files match the catalog/generator. The update-showcase
workflow sets this for its pre-regeneration test run, then runs the complete
suite afterwards. All other tests use synthetic or temporary workspaces and do
not require committed output to be current, so catalog-only changes can reach
the regeneration step.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("generate_showcase", ROOT / "scripts" / "generate_showcase.py")
gs = importlib.util.module_from_spec(SPEC)
sys.modules["generate_showcase"] = gs
SPEC.loader.exec_module(gs)

REAL_CATALOG = json.loads((ROOT / "catalog" / "projects.json").read_text(encoding="utf-8"))
REAL_SNAPSHOT = json.loads((ROOT / "profile" / "assets" / "generated" / "metadata.json").read_text(encoding="utf-8"))
DEFER_COMMITTED_CHECKS = os.environ.get("SHOWCASE_DEFER_COMMITTED_CHECKS") == "1"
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


def discord_invite_payload(members=119, online=27):
    """A Discord GET /invites/{code}?with_counts=true response for tests."""
    return {
        "code": "VAK8RP43a9",
        "approximate_member_count": members,
        "approximate_presence_count": online,
        "guild": {"id": "1530884809336033290", "name": "VΞRN - NullSec Community"},
        "channel": {"id": "1530891045867618395", "name": "general", "type": 0},
    }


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
        first = REAL_CATALOG["projects"][0]
        expected = f"https://github.com/{first['owner']}/{first['name']}"

        def mutate(c):
            c["projects"][0]["url"] = "https://github.com/example/not-the-repo"
        errors = self.errors_for(mutate)
        self.assertTrue(any(f"must equal {expected}" in e for e in errors), errors)

    def test_organization_ownership_must_be_org_owned(self):
        org_login = REAL_CATALOG["organization"]["login"].lower()
        index = next((i for i, p in enumerate(REAL_CATALOG["projects"]) if p["owner"].lower() != org_login), None)
        if index is None:
            self.skipTest("catalog has no non-organization project to contradict")

        def mutate(c):
            c["projects"][index]["ownership"] = "organization"
        errors = self.errors_for(mutate)
        self.assertTrue(any("ownership" in e and "is not DEV-VERN" in e for e in errors), errors)

    def test_personal_ownership_must_be_maintainer_owned(self):
        org_login = REAL_CATALOG["organization"]["login"].lower()
        index = next((i for i, p in enumerate(REAL_CATALOG["projects"]) if p["owner"].lower() == org_login), None)
        if index is None:
            self.skipTest("catalog has no organization-owned project to contradict")

        def mutate(c):
            c["projects"][index]["ownership"] = "personal"
        errors = self.errors_for(mutate)
        self.assertTrue(any("ownership" in e and "is not NeonMC23" in e for e in errors), errors)

    def test_maintainer_repo_cannot_be_labeled_external(self):
        maintainer = REAL_CATALOG["organization"]["maintainer"].lower()
        index = next((i for i, p in enumerate(REAL_CATALOG["projects"]) if p["owner"].lower() == maintainer), None)
        if index is None:
            self.skipTest("catalog has no maintainer-owned project to contradict")

        def mutate(c):
            c["projects"][index]["ownership"] = "external-user"
        errors = self.errors_for(mutate)
        self.assertTrue(any("belongs to the organization or its maintainer" in e for e in errors), errors)

    def test_third_party_external_owner_is_accepted(self):
        def mutate(c):
            existing_orders = {p["order"] for p in c["projects"]}
            order = next(n for n in range(0, 10000) if n not in existing_orders)
            c["projects"].append({
                "id": "test-external-user",
                "name": "Hello-World",
                "owner": "octocat",
                "url": "https://github.com/octocat/Hello-World",
                "description": "A third-party example repository used to exercise external ownership support.",
                "category": c["categories"][0]["id"],
                "ownership": "external-user",
                "featured": False,
                "order": order,
            })
        self.assertEqual(self.errors_for(mutate), [])

    def test_duplicate_ids_repos_and_orders(self):
        first = copy.deepcopy(REAL_CATALOG["projects"][0])

        def mutate(c):
            c["projects"].append(copy.deepcopy(first))  # same id, repo and order
        errors = self.errors_for(mutate)
        self.assertTrue(any(f"duplicate project id '{first['id']}'" in e for e in errors), errors)
        self.assertTrue(any("is already catalogued" in e for e in errors), errors)
        self.assertTrue(any(f"duplicate order {first['order']}" in e for e in errors), errors)

    def test_unknown_category_and_duplicate_category(self):
        first_category = copy.deepcopy(REAL_CATALOG["categories"][0])

        def mutate(c):
            c["projects"][-1]["category"] = "does-not-exist"
            c["categories"].append(copy.deepcopy(first_category))
        errors = self.errors_for(mutate)
        self.assertTrue(any("unknown category 'does-not-exist'" in e for e in errors), errors)
        self.assertTrue(any(f"duplicate category id '{first_category['id']}'" in e for e in errors), errors)
        self.assertTrue(any(f"duplicate order {first_category['order']}" in e for e in errors), errors)

    def test_labels_and_presentation_limits(self):
        def mutate(c):
            c["projects"][0]["labels"] = ["a", "b", "c", "d"]
            c["projects"][-1]["presentation"] = {"accent": "chartreuse", "monogram": "TOOLONG", "motif": "spiral"}
        errors = self.errors_for(mutate)
        self.assertTrue(any("at most 3 labels" in e for e in errors), errors)
        self.assertTrue(any("presentation.accent" in e for e in errors), errors)
        self.assertTrue(any("presentation.motif" in e for e in errors), errors)
        self.assertTrue(any("presentation.monogram" in e for e in errors), errors)

    def test_discord_configuration_is_validated(self):
        errors = self.errors_for(lambda c: c["presentation"].pop("discord"))
        self.assertTrue(any("presentation: missing required field(s): discord" in e for e in errors), errors)

        def mutate(c):
            discord = c["presentation"]["discord"]
            discord["inviteUrl"] = "https://example.com/invite/abc"
            discord["serverName"] = "x" * 81
            discord["title"] = "VΞRN Community"  # removed alias must be rejected
            discord["callToAction"] = ""
        errors = self.errors_for(mutate)
        self.assertTrue(any("presentation.discord.inviteUrl" in e for e in errors), errors)
        self.assertTrue(any("presentation.discord.serverName: length" in e for e in errors), errors)
        self.assertTrue(any("presentation.discord: unknown field(s): title" in e for e in errors), errors)
        self.assertTrue(any("presentation.discord.callToAction: length" in e for e in errors), errors)

    def test_catalog_validation_rejects_removed_legacy_discord_fields(self):
        def mutate(c):
            c["presentation"]["discord"]["eyebrow"] = "VΞRN ON DISCORD"
            c["presentation"]["discord"]["description"] = "legacy description"
        errors = self.errors_for(mutate)
        joined = "\n".join(errors)
        self.assertIn("presentation.discord: unknown field(s): description, eyebrow", joined)

    def test_featured_must_be_boolean_and_upstream_cannot_be_self(self):
        def mutate(c):
            project = c["projects"][0]
            project["featured"] = "yes"
            project["upstream"] = f"{project['owner']}/{project['name']}"
        errors = self.errors_for(mutate)
        self.assertTrue(any("featured: must be true or false" in e for e in errors), errors)
        self.assertTrue(any("upstream: must differ" in e for e in errors), errors)

    def test_missing_and_oversized_images_are_rejected(self):
        root = self.tmpdir()

        def set_image(c, path):
            c["projects"][0]["image"] = path

        errs = self.errors_for(lambda c: set_image(c, "assets/branding/missing.png"), root=root)
        self.assertTrue(any("file not found" in e for e in errs), errs)

        image = root / "assets" / "branding" / "banner.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(TINY_PNG)
        errs = self.errors_for(lambda c: set_image(c, "assets/branding/banner.png"), root=root)
        self.assertEqual(errs, [])

        image.write_bytes(b"0" * (gs.MAX_IMAGE_BYTES + 1))
        errs = self.errors_for(lambda c: set_image(c, "assets/branding/banner.png"), root=root)
        self.assertTrue(any("larger than 300 KiB" in e for e in errs), errs)

    def test_duplicate_repository_is_rejected_even_with_different_casing(self):
        original = copy.deepcopy(REAL_CATALOG["projects"][0])
        existing_orders = {p["order"] for p in REAL_CATALOG["projects"]}
        fresh_order = next(n for n in range(0, 10000) if n not in existing_orders)
        fresh_id = f"{original['id']}-copy"

        def mutate(c):
            duplicate = copy.deepcopy(c["projects"][0])
            duplicate["id"] = fresh_id
            duplicate["order"] = fresh_order
            duplicate["owner"] = original["owner"].lower()
            duplicate["url"] = f"https://github.com/{original['owner'].lower()}/{original['name']}"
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
        # Synthetic catalog/snapshot pair: independent of the current editorial catalog.
        org = REAL_CATALOG["organization"]
        org_login, maintainer = org["login"], org["maintainer"]
        fork_key = f"{org_login}/Sample"
        tool_key = f"{maintainer}/Tool"
        catalog = {
            "organization": org,
            "projects": [
                {"owner": org_login, "name": "Sample", "ownership": "organization", "upstream": "Someone/Sample"},
                {"owner": maintainer, "name": "Tool", "ownership": "personal"},
            ],
        }

        def ok_meta(key: str, owner_login: str, owner_type: str, fork: bool = False, parent=None):
            return {
                "status": "ok", "full_name": key, "owner_login": owner_login, "owner_type": owner_type,
                "url": f"https://github.com/{key}", "language": "Rust", "language_source": "repository",
                "stars": 0, "forks": 0, "license": None, "pushed_at": "2026-01-01T00:00:00Z",
                "archived": False, "fork": fork, "parent": parent, "default_branch": "main",
            }

        snapshot = {"version": 1, "repos": {
            fork_key: ok_meta(fork_key.lower(), org_login.lower(), "User", fork=True, parent="Someone/Else"),
            tool_key: ok_meta(tool_key, maintainer, "User", fork=True, parent="Elsewhere/Tool"),
        }}
        errors: list[str] = []
        warnings: list[str] = []
        gs.validate_against_metadata(catalog, snapshot, errors, warnings)
        joined = "\n".join(errors)
        self.assertIn("canonical repository name", joined)
        self.assertIn("ownership 'organization' expects GitHub owner type Organization", joined)
        self.assertIn("catalog declares upstream 'Someone/Sample'", joined)
        self.assertTrue(any(tool_key in w and "no 'upstream' is declared" in w for w in warnings), warnings)

        snapshot["repos"][fork_key]["fork"] = False
        errors, warnings = [], []
        gs.validate_against_metadata(catalog, snapshot, errors, warnings)
        self.assertTrue(any("not a fork" in e for e in errors), errors)


class CliAuthenticationTest(WorkspaceCase):
    """CLI-level regression tests: env tokens must reach the real HTTP request headers."""

    def cli_project(self) -> dict:
        for project in REAL_CATALOG["projects"]:
            if project["ownership"] == "personal" and not project.get("upstream"):
                return copy.deepcopy(project)
        # Fallback keeps the CLI tests independent of catalog contents.
        org = REAL_CATALOG["organization"]
        return {
            "id": "cli-sample",
            "name": "cli-sample",
            "owner": org["login"],
            "url": f"https://github.com/{org['login']}/cli-sample",
            "description": "A synthetic project used to exercise the authenticated CLI path.",
            "category": REAL_CATALOG["categories"][0]["id"],
            "ownership": "organization",
            "featured": False,
            "order": 1,
        }

    def cli_workspace(self) -> tuple[Path, dict]:
        project = self.cli_project()
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["projects"] = [copy.deepcopy(project)]
        return self.make_workspace(catalog=catalog), project

    @staticmethod
    def project_transport(project: dict):
        owner, name = project["owner"], project["name"]
        owner_type = "Organization" if project["ownership"] == "organization" else "User"

        def handler(url, headers):
            if url.startswith("https://discord.com/api/"):
                return 200, {}, {
                    "code": "VAK8RP43a9",
                    "approximate_member_count": 119,
                    "approximate_presence_count": 27,
                    "guild": {"id": "1530884809336033290", "name": "VΞRN - NullSec Community"},
                }
            if url.endswith(f"/repos/{owner}/{name}"):
                payload = repo_payload(owner, name, language="Rust", license={"spdx_id": "MIT"}, owner_type=owner_type)
                if project.get("upstream"):
                    payload["fork"] = True
                    payload["parent"] = {"full_name": project["upstream"]}
                return 200, {}, payload
            if url.endswith(f"/repos/{owner}/{name}/languages"):
                return 200, {}, {"Rust": 100}
            raise AssertionError(f"unexpected API URL: {url}")

        return make_transport(handler)

    def run_cli(self, root: Path, token_env: dict[str, str], transport):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, token_env, clear=False), \
                mock.patch.object(gs, "_default_transport", transport), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = gs.main(["--root", str(root)])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_cli_sends_environment_token_in_authorization_header(self):
        cases = [
            ({"GITHUB_TOKEN": "", "GH_TOKEN": "gh-token-cli-secret"}, "gh-token-cli-secret"),
            ({"GITHUB_TOKEN": "github-token-cli-secret", "GH_TOKEN": ""}, "github-token-cli-secret"),
            ({"GITHUB_TOKEN": "primary-cli-secret", "GH_TOKEN": "secondary-cli-secret"}, "primary-cli-secret"),
        ]
        for token_env, expected in cases:
            with self.subTest(expected=expected):
                root, project = self.cli_workspace()
                transport = self.project_transport(project)
                code, out, err = self.run_cli(root, token_env, transport)
                self.assertEqual(code, gs.EXIT_OK, out + err)
                self.assertTrue(transport.calls)
                github_calls = [c for c in transport.calls if c["url"].startswith("https://api.github.com/")]
                discord_calls = [c for c in transport.calls if c["url"].startswith("https://discord.com/api/")]
                self.assertTrue(github_calls)
                self.assertEqual(len(discord_calls), 1)
                for call in github_calls:
                    self.assertEqual(call["headers"].get("Authorization"), f"Bearer {expected}")
                    self.assertEqual(call["headers"].get("X-GitHub-Api-Version"), "2022-11-28")
                    self.assertIn("DEV-VERN-showcase-generator", call["headers"].get("User-Agent", ""))
                # GitHub credentials must never be forwarded to Discord.
                self.assertNotIn("Authorization", discord_calls[0]["headers"])
                self.assertEqual(discord_calls[0]["headers"].get("Accept"), "application/json")
                self.assertIn("DEV-VERN-showcase-generator", discord_calls[0]["headers"].get("User-Agent", ""))
                for value in discord_calls[0]["headers"].values():
                    self.assertNotIn(expected, value)
                self.assertIn("Refreshed Discord community counts (approximate): 119 members, 27 online.", out)
                self.assertTrue((root / "profile" / "README.md").is_file())
                readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
                self.assertIn("assets/generated/discord-widget-light.svg", readme)
                self.assertIn("assets/generated/discord-widget-dark.svg", readme)
                self.assertIn("approximately 119 members and 27 online", readme)
                self.assertIn('href="https://discord.gg/VAK8RP43a9"', readme)
                # Secrets never appear in command output or generated files.
                for secret in token_env.values():
                    if secret:
                        self.assertNotIn(secret, out + err)
                for path in root.rglob("*"):
                    if path.is_file():
                        self.assertNotIn(expected, path.read_text(encoding="utf-8", errors="ignore"), str(path))

    def test_cli_without_environment_token_sends_no_authorization_header(self):
        root, project = self.cli_workspace()
        transport = self.project_transport(project)
        code, out, err = self.run_cli(root, {"GITHUB_TOKEN": "", "GH_TOKEN": ""}, transport)
        self.assertEqual(code, gs.EXIT_OK, out + err)
        self.assertTrue(transport.calls)
        for call in transport.calls:
            self.assertNotIn("Authorization", call["headers"])

    def test_cli_error_output_never_contains_token(self):
        root, _ = self.cli_workspace()
        token = "rate-limited-cli-secret-token"
        reset = str(int(time.time()) + 3600)
        transport = make_transport(
            lambda url, headers: (
                403,
                {"x-ratelimit-remaining": "0", "x-ratelimit-reset": reset},
                {"message": "API rate limit exceeded"},
            )
        )
        code, out, err = self.run_cli(root, {"GITHUB_TOKEN": "", "GH_TOKEN": token}, transport)
        self.assertEqual(code, gs.EXIT_FETCH)
        self.assertIn("rate limit", err.lower())
        self.assertNotIn(token, out + err)
        self.assertFalse((root / "profile").exists())
        self.assertEqual(transport.calls[0]["headers"].get("Authorization"), f"Bearer {token}")

    def test_explicit_token_argument_overrides_environment_token(self):
        root, project = self.cli_workspace()
        transport = self.project_transport(project)
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "", "GH_TOKEN": "env-token"}, clear=False), \
                mock.patch.object(gs, "_default_transport", transport), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = gs.generate(root=root, token="explicit-token", quiet=True)
        self.assertEqual(code, gs.EXIT_OK)
        github_call = next(c for c in transport.calls if c["url"].startswith("https://api.github.com/"))
        self.assertEqual(github_call["headers"].get("Authorization"), "Bearer explicit-token")
        discord_call = next(c for c in transport.calls if c["url"].startswith("https://discord.com/api/"))
        self.assertNotIn("Authorization", discord_call["headers"])


# --------------------------------------------------------------------------- #
# Discord community data + widget
# --------------------------------------------------------------------------- #


class DiscordCommunityTest(WorkspaceCase):
    INVITE = "https://discord.gg/VAK8RP43a9"
    CONFIG = REAL_CATALOG["presentation"]["discord"]

    def single_project_workspace(self):
        for project in REAL_CATALOG["projects"]:
            if project["ownership"] == "personal" and not project.get("upstream"):
                break
        else:  # pragma: no cover - current catalog always has one
            self.skipTest("no personal project to exercise the online path")
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["projects"] = [copy.deepcopy(project)]
        root = self.make_workspace(catalog=catalog)
        key = f"{project['owner']}/{project['name']}"

        def handler(url, headers):
            if url.endswith(f"/repos/{key}"):
                return 200, {}, repo_payload(project["owner"], project["name"], language="Rust",
                                             license={"spdx_id": "MIT"})
            raise AssertionError(f"unexpected GitHub URL: {url}")

        github_transport = make_transport(handler)
        client = gs.GitHubClient(transport=github_transport, sleep=lambda s: None)
        return root, project, client, github_transport

    # --- data retrieval -------------------------------------------------- #

    def test_invite_code_supports_documented_url_forms(self):
        self.assertEqual(gs.discord_invite_code("https://discord.gg/VAK8RP43a9"), "VAK8RP43a9")
        self.assertEqual(gs.discord_invite_code("https://discord.com/invite/VAK8RP43a9"), "VAK8RP43a9")
        for bad in ("http://discord.gg/VAK8RP43a9", "https://discord.gg/", "https://example.com/invite/x", None, 42):
            self.assertIsNone(gs.discord_invite_code(bad))

    def test_fetch_valid_invite_returns_only_aggregate_counts(self):
        transport = make_transport(lambda url, headers: (200, {}, discord_invite_payload()))
        sleeps: list[float] = []
        state = gs.fetch_discord_community(self.INVITE, transport=transport, sleep=sleeps.append)
        self.assertEqual(state, {"status": "ok", "members": 119, "online": 27})
        self.assertEqual(set(state), {"status", "members", "online"})
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["url"], "https://discord.com/api/v10/invites/VAK8RP43a9?with_counts=true")
        self.assertEqual(call["headers"].get("Accept"), "application/json")
        self.assertIn("DEV-VERN-showcase-generator", call["headers"].get("User-Agent", ""))
        self.assertNotIn("Authorization", call["headers"])  # never send GitHub credentials to Discord
        self.assertEqual(call["timeout"], gs.DISCORD_TIMEOUT)
        self.assertEqual(sleeps, [])

        # discord.com/invite/<code> URLs resolve to the same endpoint.
        transport2 = make_transport(lambda url, headers: (200, {}, discord_invite_payload(5, 2)))
        state2 = gs.fetch_discord_community("https://discord.com/invite/VAK8RP43a9", transport=transport2,
                                            sleep=lambda s: None)
        self.assertEqual(state2, {"status": "ok", "members": 5, "online": 2})
        self.assertEqual(transport2.calls[0]["url"], transport.calls[0]["url"])

    def test_fetch_retries_transient_errors_then_succeeds(self):
        responses = [(500, {}, {"message": "oops"}), (200, {}, discord_invite_payload(members=120, online=30))]
        transport = make_transport(lambda url, headers: responses.pop(0))
        sleeps: list[float] = []
        state = gs.fetch_discord_community(self.INVITE, transport=transport, sleep=sleeps.append)
        self.assertEqual(state, {"status": "ok", "members": 120, "online": 30})
        self.assertEqual(sleeps, [1.0])
        self.assertEqual(len(transport.calls), 2)

    def test_fetch_http_errors_degrade_without_raising(self):
        # Non-retryable client error.
        transport = make_transport(lambda url, headers: (404, {}, {"message": "Unknown Invite", "code": 10006}))
        state = gs.fetch_discord_community(self.INVITE, transport=transport, sleep=lambda s: None)
        self.assertEqual(state, {"status": "unavailable", "reason": "http_error", "http_status": 404})
        self.assertEqual(len(transport.calls), 1)

        # Retryable errors are bounded.
        for status in (500, 429):
            transport = make_transport(lambda url, headers, s=status: (s, {}, {"message": "busy"}))
            sleeps: list[float] = []
            state = gs.fetch_discord_community(self.INVITE, transport=transport, sleep=sleeps.append)
            self.assertEqual(state, {"status": "unavailable", "reason": "http_error", "http_status": status})
            self.assertEqual(len(transport.calls), 2)
            self.assertEqual(sleeps, [1.0])

    def test_fetch_malformed_or_missing_counts_degrade_neutral(self):
        cases = [
            ("invalid_json", (200, {}, "not json at all")),
            ("invalid_json", (200, {}, [1, 2, 3])),
            ("missing_counts", (200, {}, {"approximate_member_count": 119})),
            ("missing_counts", (200, {}, {"approximate_member_count": "119", "approximate_presence_count": 27})),
            ("missing_counts", (200, {}, {"approximate_member_count": True, "approximate_presence_count": 27})),
            ("missing_counts", (200, {}, {"approximate_member_count": 119, "approximate_presence_count": -1})),
            ("missing_counts", (200, {}, {"message": "Unknown Invite", "code": 10006})),
        ]
        for expected_reason, response in cases:
            with self.subTest(response=response):
                transport = make_transport(lambda url, headers, r=response: r)
                state = gs.fetch_discord_community(self.INVITE, transport=transport, sleep=lambda s: None)
                self.assertEqual(state, {"status": "unavailable", "reason": expected_reason})
                self.assertEqual(len(transport.calls), 1)

    def test_fetch_network_failures_never_raise(self):
        for body, expected_reason in ((b"timed out", "timeout"), (b"connection refused", "network_error")):
            transport = make_transport(lambda url, headers, b=body: (None, {}, b))
            sleeps: list[float] = []
            state = gs.fetch_discord_community(self.INVITE, transport=transport, sleep=sleeps.append)
            self.assertEqual(state, {"status": "unavailable", "reason": expected_reason})
            self.assertEqual(len(transport.calls), 2)
            self.assertEqual(sleeps, [1.0])

        raised_calls = []

        def raising_transport(url, headers, timeout):
            raised_calls.append(url)
            raise OSError("socket closed")

        state = gs.fetch_discord_community(self.INVITE, transport=raising_transport, sleep=lambda s: None)
        self.assertEqual(state, {"status": "unavailable", "reason": "network_error"})
        self.assertEqual(len(raised_calls), 2)

        def must_not_be_called(*args, **kwargs):  # pragma: no cover
            raise AssertionError("invalid invite URL should not trigger a request")

        state = gs.fetch_discord_community("https://example.com/nope", transport=must_not_be_called)
        self.assertEqual(state, {"status": "unavailable", "reason": "invalid_invite"})

    # --- widget rendering ------------------------------------------------ #

    def test_widget_renders_presence_counts_in_both_themes(self):
        state = {"status": "ok", "members": 119, "online": 27}
        server = self.CONFIG["serverName"]
        svgs = {}
        for theme, panel, green, blurple in (
            ("light", "#F7F6F3", "#1F9D55", "#5865F2"),
            ("dark", "#161616", "#2DC770", "#5865F2"),
        ):
            svg = gs.render_discord_widget(state, self.CONFIG, theme)
            svgs[theme] = svg
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertEqual((root.attrib["width"], root.attrib["height"]), ("1000", "112"))
            self.assertEqual(len(list(root.iter("{http://www.w3.org/2000/svg}title"))), 1)
            self.assertEqual(len(list(root.iter("{http://www.w3.org/2000/svg}desc"))), 1)
            for expected in (
                server, "Discover, share, learn and build.",
                ">27</tspan>", ">119</tspan>", ">online</tspan>", ">members</tspan>",
                "Join Server", "Counts are approximate and may not be real-time.",
                panel, green, blurple,
                f'<path transform="translate(36.67 41) scale(0.5417)" d="{gs.DISCORD_ICON_PATH}" fill="#FFFFFF"/>',
            ):
                self.assertIn(expected, svg)
            self.assertIn(f">{server}</text>", svg)  # exact server name is the visual identity
            self.assertIn(f'<title id="dw-title">{server} — Discord community widget</title>', svg)
            self.assertIn(f'<desc id="dw-desc">{server} on Discord. 27 online and 119 members '
                          '(approximate counts, not real-time). Discover, share, learn and build.', svg)
            self.assertNotIn("VΞRN Community", svg)  # never use the ecosystem alias as the server name
            # Counts read naturally: one discreet footnote, no repeated "~"/"APPROX." clutter.
            self.assertNotIn("~", svg)
            self.assertNotIn("APPROX.", svg)
            self.assertNotIn("APPROXIMATE COUNTS", svg)
            self.assertEqual(svg.count("Counts are approximate and may not be real-time."), 1)
            self.assertNotIn("temporarily unavailable", svg)
            self.assertNotIn("<script", svg)
            self.assertNotIn("<iframe", svg)
            self.assertNotIn("https://", svg)  # no external resources or links embedded in the image
            self.assertNotIn("http://", svg.replace('xmlns="http://www.w3.org/2000/svg"', ""))
        self.assertNotEqual(svgs["light"], svgs["dark"])

    def test_widget_uses_official_discord_icon_and_compact_structure(self):
        self.assertEqual(gs.DISCORD_ICON_SOURCE, "https://discord.com/branding")
        self.assertTrue(gs.DISCORD_ICON_PATH.startswith("M40.575 0C"))
        ok = gs.render_discord_widget({"status": "ok", "members": 118, "online": 29}, self.CONFIG, "light")
        # Genuine Discord symbol: official path used unmodified, white on a small Blurple tile.
        self.assertIn('<rect x="28" y="28" width="52" height="52" rx="12" fill="#5865F2"/>', ok)
        self.assertIn(
            f'<path transform="translate(36.67 41) scale(0.5417)" d="{gs.DISCORD_ICON_PATH}" fill="#FFFFFF"/>', ok
        )
        # One simple green online indicator and a small blurple Join Server action.
        self.assertEqual(ok.count('fill="#1F9D55"'), 1)
        self.assertIn('<rect x="836" y="35" width="136" height="38" rx="8" fill="#5865F2"/>', ok)
        self.assertIn('>Join Server <tspan dx="6">→</tspan>', ok)
        self.assertEqual(ok.count("Counts are approximate and may not be real-time."), 1)
        self.assertNotIn("~", ok)
        self.assertNotIn("APPROX", ok)
        # Minimal: no gradients/defs, accent strips, heritage colophon, invented ø icon or old identity copy.
        for banned in (
            "<linearGradient", "<defs", "dw-strip", "dw-icon", "NULLSEC HERITAGE", "VΞRN ON DISCORD", "ø",
            "#B80072", "#FF66C4", "#7C3AED", "#8B5CF6", "#7C5CFF",
        ):
            self.assertNotIn(banned, ok, banned)

        fallback = gs.render_discord_widget(
            {"status": "unavailable", "reason": "timeout"}, self.CONFIG, "light"
        )
        # No fake green online indicator or numbers when counts are unavailable; sentence and action stay.
        self.assertNotIn("#1F9D55", fallback)
        self.assertNotIn(">29</tspan>", fallback)
        self.assertIn("Community counts temporarily unavailable", fallback)
        self.assertIn("Discover, share, learn and build.", fallback)
        self.assertIn("Counts are approximate and may not be real-time.", fallback)
        self.assertIn('<rect x="836" y="35" width="136" height="38" rx="8" fill="#5865F2"/>', fallback)

    def test_widget_fallback_is_explicit_and_still_invites(self):
        states = (
            {"status": "unavailable", "reason": "timeout"},
            None,
            {"status": "ok", "members": None, "online": 27},
        )
        server = self.CONFIG["serverName"]
        for state in states:
            for theme in ("light", "dark"):
                svg = gs.render_discord_widget(state, self.CONFIG, theme)
                ET.fromstring(svg)
                for expected in (
                    server, "Discover, share, learn and build.",
                    "Community counts temporarily unavailable",
                    "Counts are approximate and may not be real-time.",
                    "Join Server",
                ):
                    self.assertIn(expected, svg)
                self.assertNotIn("VΞRN Community", svg)
                for banned in ("~", "APPROX.", "VΞRN ON DISCORD", "NULLSEC HERITAGE", "ø", "<linearGradient"):
                    self.assertNotIn(banned, svg, banned)
                self.assertNotIn(">119</tspan>", svg)
                self.assertNotIn(">27</tspan>", svg)
                self.assertNotIn(" online</tspan>", svg)
                self.assertNotIn(" members</tspan>", svg)
                # No green online-status indicator when counts are unavailable.
                self.assertNotIn(gs.DISCORD_WIDGET_THEMES[theme]["green"], svg)

    def test_widget_identity_is_confirmed_server_name_everywhere(self):
        server = "VΞRN - NullSec Community"
        self.assertEqual(self.CONFIG["serverName"], server)
        # Simplified config: one identity source, no legacy title/eyebrow/description fields.
        for removed in ("title", "eyebrow", "description"):
            self.assertNotIn(removed, self.CONFIG)
        for theme in ("light", "dark"):
            for state in ({"status": "ok", "members": 118, "online": 29},
                          {"status": "unavailable", "reason": "timeout"}):
                svg = gs.render_discord_widget(state, self.CONFIG, theme)
                self.assertIn(f">{server}</text>", svg)
                self.assertIn(f'<title id="dw-title">{server} — Discord community widget</title>', svg)
                self.assertIn(f'<desc id="dw-desc">{server} on Discord.', svg)
                self.assertNotIn("VΞRN Community", svg)

        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["discord"] = {"status": "ok", "members": 118, "online": 29}
        root = self.offline_workspace(snapshot=snapshot)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile/README.md").read_text(encoding="utf-8")
        self.assertIn(f'alt="{server} on Discord — approximately 118 members and 29 online.', readme)
        self.assertNotIn("VΞRN Community on Discord", readme)
        self.assertIn(f"{server} — Discord", readme)  # native links table label
        self.assertIn(f"join the {server} Discord server", readme)  # community section copy

    def test_widget_large_counts_stay_valid(self):
        state = {"status": "ok", "members": 1_234_567, "online": 123_456}
        svg = gs.render_discord_widget(state, self.CONFIG, "dark")
        ET.fromstring(svg)
        self.assertIn(">123,456</tspan>", svg)
        self.assertIn(">1,234,567</tspan>", svg)
        self.assertIn("Discover, share, learn and build.", svg)  # sentence is not pushed out/ellipsized
        self.assertNotIn("~", svg)
        self.assertIn("Counts are approximate and may not be real-time.", svg)

    # --- offline + pipeline behavior ------------------------------------- #

    def test_offline_generation_uses_snapshot_counts_without_network(self):
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["discord"] = {"status": "ok", "members": 119, "online": 27}
        root = self.offline_workspace(snapshot=snapshot)

        def no_network(*args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("offline generation must not access the network")

        with mock.patch.object(gs, "_default_transport", no_network):
            self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        light = (root / "profile/assets/generated/discord-widget-light.svg").read_text(encoding="utf-8")
        dark = (root / "profile/assets/generated/discord-widget-dark.svg").read_text(encoding="utf-8")
        self.assertIn(">119</tspan>", light)
        self.assertIn(">27</tspan>", dark)
        self.assertNotIn("~", light)
        self.assertNotIn("~", dark)
        readme = (root / "profile/README.md").read_text(encoding="utf-8")
        self.assertIn("VΞRN - NullSec Community on Discord — approximately 119 members and 27 online", readme)
        self.assertNotIn("VΞRN Community on Discord", readme)
        self.assertIn('href="https://discord.gg/VAK8RP43a9"', readme)
        self.assertIn("assets/generated/discord-widget-light.svg", readme)
        self.assertIn("assets/generated/discord-widget-dark.svg", readme)
        out_snapshot = json.loads((root / gs.METADATA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(out_snapshot["discord"], {"status": "ok", "members": 119, "online": 27})

    def test_offline_generation_falls_back_gracefully_without_discord_data(self):
        cases = (
            ({"status": "unavailable", "reason": "timeout"}, "timeout"),
            (None, "missing_from_snapshot"),
        )
        for discord_value, expected_reason in cases:
            with self.subTest(reason=expected_reason):
                snapshot = copy.deepcopy(REAL_SNAPSHOT)
                if discord_value is None:
                    snapshot.pop("discord", None)
                else:
                    snapshot["discord"] = discord_value
                root = self.offline_workspace(snapshot=snapshot)
                with mock.patch.object(gs, "_default_transport",
                                       side_effect=AssertionError("offline must not use network")):
                    self.assertEqual(self.run_generate(root), gs.EXIT_OK)
                svg = (root / "profile/assets/generated/discord-widget-light.svg").read_text(encoding="utf-8")
                self.assertIn("Community counts temporarily unavailable", svg)
                self.assertNotIn("~", svg)  # no numeric count values in the fallback
                self.assertNotIn(gs.DISCORD_WIDGET_THEMES["light"]["green"], svg)  # no fake online dot
                self.assertIn("Counts are approximate and may not be real-time.", svg)
                readme = (root / "profile/README.md").read_text(encoding="utf-8")
                self.assertIn("VΞRN - NullSec Community on Discord — Discover, share, learn and build. "
                              "Community counts are temporarily unavailable", readme)
                out_snapshot = json.loads((root / gs.METADATA_PATH).read_text(encoding="utf-8"))
                self.assertEqual(out_snapshot["discord"]["status"], "unavailable")
                self.assertEqual(out_snapshot["discord"]["reason"], expected_reason)

    def test_online_generation_fetches_discord_counts(self):
        root, _, client, github_transport = self.single_project_workspace()
        discord_transport = make_transport(lambda url, headers: (200, {}, discord_invite_payload()))
        with mock.patch.object(gs, "_default_transport", discord_transport):
            code = gs.generate(root=root, offline=False, client=client, quiet=True)
        self.assertEqual(code, gs.EXIT_OK)
        self.assertTrue(github_transport.calls)
        self.assertEqual(len(discord_transport.calls), 1)
        self.assertNotIn("Authorization", discord_transport.calls[0]["headers"])
        svg = (root / "profile/assets/generated/discord-widget-dark.svg").read_text(encoding="utf-8")
        self.assertIn(">119</tspan>", svg)
        self.assertIn(">27</tspan>", svg)
        self.assertNotIn("~", svg)
        self.assertIn("Join Server", svg)
        readme = (root / "profile/README.md").read_text(encoding="utf-8")
        self.assertIn("approximately 119 members and 27 online", readme)
        snapshot = json.loads((root / gs.METADATA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(snapshot["discord"], {"status": "ok", "members": 119, "online": 27})

    def test_online_generation_never_fails_when_discord_is_unavailable(self):
        root, _, client, github_transport = self.single_project_workspace()
        failing = make_transport(lambda url, headers: (403, {}, {"message": "Forbidden"}))
        stderr = io.StringIO()
        with mock.patch.object(gs, "_default_transport", failing), contextlib.redirect_stderr(stderr):
            code = gs.generate(root=root, offline=False, client=client, quiet=True, strict=True)
        self.assertEqual(code, gs.EXIT_OK)
        self.assertTrue(github_transport.calls)
        self.assertEqual(len(failing.calls), 1)
        self.assertIn("Discord community counts unavailable (http_error)", stderr.getvalue())
        svg = (root / "profile/assets/generated/discord-widget-light.svg").read_text(encoding="utf-8")
        self.assertIn("Community counts temporarily unavailable", svg)
        self.assertIn("Counts are approximate and may not be real-time.", svg)
        self.assertIn("Join Server", svg)
        self.assertNotIn("~119", svg)
        self.assertNotIn(gs.DISCORD_WIDGET_THEMES["light"]["green"], svg)  # no fake online dot
        readme = (root / "profile/README.md").read_text(encoding="utf-8")
        self.assertIn("Community counts are temporarily unavailable", readme)
        self.assertIn('href="https://discord.gg/VAK8RP43a9"', readme)
        snapshot = json.loads((root / gs.METADATA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(snapshot["discord"],
                         {"status": "unavailable", "reason": "http_error", "http_status": 403})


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
            "profile/assets/generated/discord-widget-light.svg",
            "profile/assets/generated/discord-widget-dark.svg",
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
        self.assertIn("assets/generated/discord-widget-light.svg", readme)
        self.assertIn("assets/generated/discord-widget-dark.svg", readme)
        self.assertIn('href="https://discord.gg/VAK8RP43a9"', readme)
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
        base_total = len(catalog["projects"])
        base_org = sum(1 for p in catalog["projects"] if p["ownership"] == "organization")
        next_order = max(p["order"] for p in catalog["projects"]) + 10
        catalog["projects"].extend([
            {
                "id": "test-octocat-hello",
                "name": "Hello-World",
                "owner": "octocat",
                "url": "https://github.com/octocat/Hello-World",
                "description": "A third-party user repository used to exercise external ownership support.",
                "category": catalog["categories"][0]["id"],
                "ownership": "external-user",
                "featured": False,
                "order": next_order,
                "labels": ["External"],
                "presentation": {"accent": "pink", "monogram": "OH", "motif": "plain"},
            },
            {
                "id": "test-acme-toolkit",
                "name": "toolkit",
                "owner": "acme-org",
                "url": "https://github.com/acme-org/toolkit",
                "description": "A third-party organization repository used to exercise external-org ownership support.",
                "category": catalog["categories"][-1]["id"],
                "ownership": "external-org",
                "featured": False,
                "order": next_order + 10,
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
        # The only allowed warnings concern catalogued repositories that are
        # currently unavailable upstream; adding external entries must not add any.
        unavailable_keys = {f"{p['owner']}/{p['name']}" for p in REAL_CATALOG["projects"]
                            if REAL_SNAPSHOT["repos"].get(f"{p['owner']}/{p['name']}", {}).get("status") != "ok"}
        unexpected_warnings = [w for w in warnings if w.split(":", 1)[0] not in unavailable_keys]
        self.assertEqual(unexpected_warnings, [])

        root = self.offline_workspace(catalog=catalog, snapshot=snapshot)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertIn("<strong>EXTERNAL</strong> = repository owned by its original owner, not by DEV-VERN", readme)
        self.assertIn("<strong>PERSONAL</strong> = repository owned by NeonMC23", readme)
        self.assertIn("https://github.com/octocat/Hello-World", readme)
        for card in ("test-octocat-hello-light.svg", "test-acme-toolkit-dark.svg"):
            svg = (root / "profile" / "assets" / "cards" / card).read_text(encoding="utf-8")
            self.assertIn(">EXTERNAL<", svg)
            self.assertNotIn(">ORG-OWNED<", svg)
        overview = (root / "profile" / "assets" / "generated" / "overview-dark.svg").read_text(encoding="utf-8")
        self.assertIn(f">{base_total + 2:02d}<", overview)  # catalogued
        self.assertIn(f">{base_org:02d}<", overview)  # organization-owned
        self.assertIn(f">{base_total + 2 - base_org:02d}<", overview)  # independently owned

    def test_ownership_mismatch_with_api_writes_nothing(self):
        candidates = [p for p in REAL_CATALOG["projects"] if p["ownership"] == "personal"]
        if not candidates:
            self.skipTest("catalog has no personal project to exercise this mismatch")
        project = candidates[0]
        key = f"{project['owner']}/{project['name']}"
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"].setdefault(key, {"status": "ok"})
        snapshot["repos"][key]["owner_type"] = "Organization"
        root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_INVALID)
        self.assertIn(f"{key}: ownership 'personal' expects GitHub owner type User", err.getvalue())
        self.assertFalse((root / "profile" / "README.md").exists())

    def test_custom_image_is_embedded_as_data_uri(self):
        root = self.offline_workspace()
        image = root / "assets" / "branding" / "project-banner.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(TINY_PNG)
        catalog = json.loads((root / "catalog" / "projects.json").read_text(encoding="utf-8"))
        project = catalog["projects"][0]
        project["image"] = "assets/branding/project-banner.png"
        (root / "catalog" / "projects.json").write_text(json.dumps(catalog), encoding="utf-8")

        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        card_path = root / "profile" / "assets" / "cards" / f"{project['id']}-light.svg"
        card_text = card_path.read_text(encoding="utf-8")
        self.assertIn('href="data:image/png;base64,', card_text)
        svg = ET.fromstring(card_text)
        images = [el for el in svg.iter() if el.tag.endswith("image")]
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0].attrib["href"].startswith("data:image/png;base64,"))
        # Card height grows by the 70 px banner strip.
        key = f"{project['owner']}/{project['name']}"
        category = next(c for c in catalog["categories"] if c["id"] == project["category"])
        no_image_height = int(gs.render_card(
            {k: v for k, v in project.items() if k != "image"},
            REAL_SNAPSHOT["repos"][key],
            category,
            "light",
        ).split('height="', 1)[1].split('"', 1)[0])
        self.assertEqual(int(svg.attrib["height"]), no_image_height + gs.IMAGE_STRIP_HEIGHT)

    def test_unavailable_repository_gets_placeholder_and_strict_mode_refuses(self):
        project = next((p for p in REAL_CATALOG["projects"] if not p["featured"]), REAL_CATALOG["projects"][0])
        key = f"{project['owner']}/{project['name']}"
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"][key] = {"status": "unavailable", "http_status": 404, "reason": "not_found"}
        root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_OK)
        self.assertIn(key, err.getvalue())
        card = (root / "profile" / "assets" / "cards" / f"{project['id']}-light.svg").read_text(encoding="utf-8")
        self.assertIn("metadata unavailable (HTTP 404)", card)
        self.assertIn(">—<", card)
        self.assertNotIn(">None<", card)
        self.assertNotIn(">0<", card)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertIn(project["url"], readme)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_generate(root, check=True), gs.EXIT_OK)

        strict_root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(strict_root, strict=True)
        self.assertEqual(code, gs.EXIT_INVALID)
        self.assertIn("--strict", err.getvalue())
        self.assertFalse((strict_root / "profile" / "README.md").exists())

    def test_missing_snapshot_entry_degrades_gracefully_offline(self):
        project = REAL_CATALOG["projects"][-1]
        key = f"{project['owner']}/{project['name']}"
        snapshot = copy.deepcopy(REAL_SNAPSHOT)
        snapshot["repos"].pop(key, None)
        root = self.offline_workspace(snapshot=snapshot)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_OK)
        self.assertIn("no entry in the metadata snapshot", err.getvalue())
        card = (root / "profile" / "assets" / "cards" / f"{project['id']}-dark.svg").read_text(encoding="utf-8")
        self.assertIn("metadata unavailable", card)
        snapshot_out = json.loads((root / gs.METADATA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(snapshot_out["repos"][key]["reason"], "missing_from_snapshot")

    def test_offline_without_snapshot_exits_2(self):
        root = self.make_workspace(include_catalog=True)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.run_generate(root)
        self.assertEqual(code, gs.EXIT_FETCH)
        self.assertIn("Offline mode needs a metadata snapshot", err.getvalue())

    def test_zero_stars_are_rendered_as_zero_not_a_dash(self):
        # Synthetic project/metadata keeps this behaviour test independent of catalog contents.
        project = {
            "id": "zero-sample",
            "name": "ZeroSample",
            "owner": "sample-owner",
            "url": "https://github.com/sample-owner/ZeroSample",
            "description": "A sample project rendered with explicit GitHub metadata for zero-value checks.",
            "category": "sample",
            "ownership": "personal",
            "featured": True,
            "order": 1,
            "labels": ["Sample"],
            "presentation": {"accent": "pink", "monogram": "ZS", "motif": "grid"},
        }
        category = {"id": "sample", "title": "Sample", "description": "Sample category.", "order": 1}
        meta = {
            "status": "ok", "language": "JavaScript", "language_source": "repository", "stars": 0, "forks": 0,
            "license": None, "pushed_at": "2026-12-18T22:17:04Z", "archived": False, "fork": False, "parent": None,
        }
        card = gs.render_card(project, meta, category, "dark")
        # The star cell shows "0", and the language/forks/license/date cells are populated.
        self.assertIn(">0</text>", card)
        self.assertIn("JavaScript", card)
        self.assertIn(">None</text>", card)  # license: GitHub reported none
        self.assertIn("2026-12-18", card)
        self.assertNotIn("metadata unavailable", card)

    def test_upstream_repositories_are_linked_natively_from_readme(self):
        forks = [p for p in REAL_CATALOG["projects"] if p.get("upstream")]
        if not forks:
            self.skipTest("catalog currently declares no forks")
        root = self.offline_workspace()
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        label = "organization-owned forks" if all(p["ownership"] == "organization" for p in forks) else "forks"
        self.assertIn(
            f"**Upstream sources:** {label} in this showcase and their original repositories",
            readme,
        )
        for project in forks:
            title = project.get("displayName") or project["name"]
            fork_repo = f"{project['owner']}/{project['name']}"
            upstream = project["upstream"]
            pair = f"[{title}](https://github.com/{fork_repo}) (upstream: [{upstream}](https://github.com/{upstream}))"
            # Once in the native attribution paragraph, once in the ecosystem table.
            self.assertEqual(readme.count(pair), 2, pair)
            # Card alt text carries the fork relationship for assistive technology as well.
            pill = gs.OWNERSHIP[project["ownership"]]["pill"]
            self.assertIn(f"{title} — {fork_repo} ({pill}, fork of {upstream}).", readme)
            # Attribution is normal native text, not hidden inside a <sub> tag.
            self.assertNotIn(f"<sub>[{upstream}]", readme)
        attribution_line = next(line for line in readme.splitlines() if line.startswith("**Upstream sources:**"))
        self.assertLess(readme.index(attribution_line), readme.index("## Featured Projects"))
        # Independent projects are not given a spurious upstream link.
        non_forks = [p for p in REAL_CATALOG["projects"] if not p.get("upstream")]
        if non_forks:
            project = non_forks[0]
            title = project.get("displayName") or project["name"]
            self.assertNotIn(f"[{title}]({project['url']}) (upstream:", readme)
        # The old unqualified claim is gone; the accurate attribution statement is present.
        self.assertNotIn("forks always link back to their upstream", readme)
        self.assertIn(
            "Organization-owned forks credit and link directly to their original upstream repositories.",
            readme,
        )

    def test_catalog_without_forks_omits_upstream_attribution(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        for project in catalog["projects"]:
            project.pop("upstream", None)
        root = self.offline_workspace(catalog=catalog)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("**Upstream sources:**", readme)
        self.assertNotIn("(upstream:", readme)

    def test_odd_featured_count_produces_balanced_rows(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["projects"] = [p for p in catalog["projects"] if p["id"] != "lidar-hd-viewer"]
        featured = [p for p in catalog["projects"] if p["featured"]]
        if featured and len(featured) % 2 == 0:
            featured[-1]["featured"] = False  # force an odd featured section to exercise the filler cell
        featured = [p for p in catalog["projects"] if p["featured"]]
        additional = [p for p in catalog["projects"] if not p["featured"]]
        rows = (len(featured) + 1) // 2 + (len(additional) + 1) // 2
        fillers = (len(featured) % 2) + (len(additional) % 2)
        root = self.offline_workspace(catalog=catalog)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        self.assertEqual(readme.count("<tr>"), rows)
        self.assertEqual(readme.count("<td "), rows * 2)  # filler cells keep every row rectangular
        self.assertEqual(readme.count('<td width="50%" valign="top">&nbsp;</td>'), fillers)
        self.assertEqual(readme.count('<td width="50%" valign="top">'), rows * 2)
        self.assertFalse((root / "profile" / "assets" / "cards" / "lidar-hd-viewer-light.svg").exists())

    def test_empty_links_table_is_omitted_but_discord_widget_stays(self):
        catalog = copy.deepcopy(REAL_CATALOG)
        catalog["presentation"]["links"] = []
        root = self.offline_workspace(catalog=catalog)
        self.assertEqual(self.run_generate(root), gs.EXIT_OK)
        readme = (root / "profile" / "README.md").read_text(encoding="utf-8")
        # The Discord community widget keeps the section and its anchor present.
        self.assertIn("## Community and Links", readme)
        self.assertIn('href="#community-and-links"', readme)
        self.assertIn('href="#featured-projects"', readme)
        self.assertIn("assets/generated/discord-widget-light.svg", readme)
        self.assertIn("assets/generated/discord-widget-dark.svg", readme)
        # Only the links table is omitted.
        self.assertNotIn("| Link | What you'll find |", readme)
        self.assertNotIn("DEV-VERN on GitHub", readme)

    def test_card_separates_editorial_and_automatic_information(self):
        project = {
            "id": "marker-sample",
            "name": "MarkerSample",
            "owner": "sample-owner",
            "url": "https://github.com/sample-owner/MarkerSample",
            "description": "A sample project used to check that editorial and automatic information stay distinct.",
            "category": "sample",
            "ownership": "personal",
            "featured": False,
            "order": 1,
            "labels": ["Inference runtime"],
            "presentation": {"accent": "pink", "monogram": "MS", "motif": "grid"},
        }
        category = {"id": "sample", "title": "Sample", "description": "Sample category.", "order": 1}
        meta = {
            "status": "ok", "language": "Rust", "language_source": "repository", "stars": 0, "forks": 0,
            "license": "Apache-2.0", "pushed_at": "2026-12-23T00:00:00Z", "archived": False, "fork": False,
            "parent": None,
        }
        card = gs.render_card(project, meta, category, "dark")
        self.assertIn("PERSONAL", card)
        self.assertIn("AUTO · GITHUB", card)
        self.assertIn("Inference runtime", card)  # editorial label
        self.assertIn("Apache-2.0", card)  # automatic metadata
        self.assertNotIn("<script", card)
        self.assertNotIn("https://", card)


@unittest.skipIf(DEFER_COMMITTED_CHECKS, "deferred until generated outputs have been refreshed")
class CommittedArtifactsTest(WorkspaceCase):
    """Checks that only make sense once outputs match the current catalog/generator.

    The workflow defers this class before regeneration via
    SHOWCASE_DEFER_COMMITTED_CHECKS=1 and runs it in the full suite afterwards.
    """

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
        discord = REAL_SNAPSHOT.get("discord")
        self.assertIsInstance(discord, dict)
        self.assertIn(discord.get("status"), ("ok", "unavailable"))
        if discord["status"] == "ok":
            self.assertIsInstance(discord.get("members"), int)
            self.assertIsInstance(discord.get("online"), int)
            self.assertGreaterEqual(discord["members"], 0)
            self.assertGreaterEqual(discord["online"], 0)
        else:
            self.assertIsInstance(discord.get("reason"), str)

    def test_committed_snapshot_has_no_validation_errors(self):
        errors: list[str] = []
        warnings: list[str] = []
        gs.validate_against_metadata(REAL_CATALOG, REAL_SNAPSHOT, errors, warnings)
        self.assertEqual(errors, [])
        # Warnings are allowed only for catalogued repositories that are
        # currently unavailable upstream (rendered with neutral placeholders).
        unavailable = {
            key for key, meta in REAL_SNAPSHOT["repos"].items() if meta.get("status") != "ok"
        }
        for warning in warnings:
            self.assertIn(warning.split(":", 1)[0], unavailable, warning)


class WorkflowContractTest(WorkspaceCase):
    """Regression tests for H2: regeneration must precede freshness checks."""

    WORKFLOW = ROOT / ".github" / "workflows" / "update-showcase.yml"

    def workflow_steps(self) -> list[dict[str, str]]:
        lines = self.WORKFLOW.read_text(encoding="utf-8").splitlines()
        start = next(i for i, line in enumerate(lines) if line.strip() == "steps:") + 1
        steps: list[dict[str, str]] = []
        current: dict[str, str] | None = None
        for line in lines[start:]:
            match = re.match(r"^      - name:\s*(.+?)\s*$", line)
            if match:
                if current is not None:
                    steps.append(current)
                current = {"name": match.group(1), "text": ""}
                continue
            if current is None:
                continue
            if line.strip() and len(line) - len(line.lstrip()) < 6:
                break
            current["text"] += line + "\n"
        if current is not None:
            steps.append(current)
        for step in steps:
            step["body"] = step["name"] + "\n" + step["text"]
        return steps

    def step_index(self, fragment: str) -> tuple[int, list[dict[str, str]]]:
        steps = self.workflow_steps()
        matches = [i for i, step in enumerate(steps) if fragment.lower() in step["name"].lower()]
        self.assertEqual(
            len(matches), 1,
            f"expected exactly one workflow step containing {fragment!r}; got {[s['name'] for s in steps]}",
        )
        return matches[0], steps

    def test_workflow_regenerates_before_full_test_suite(self):
        pre_i, _ = self.step_index("pre-regeneration tests")
        gen_i, _ = self.step_index("Refresh metadata and regenerate")
        full_i, steps = self.step_index("full test suite")
        verify_i, _ = self.step_index("Verify reproducibility")
        commit_i, _ = self.step_index("Commit generated changes")
        self.assertLess(pre_i, gen_i)
        self.assertLess(gen_i, full_i)
        self.assertLess(full_i, verify_i)
        self.assertLess(verify_i, commit_i)

        pre, gen, full, verify, commit = (steps[i]["body"] for i in (pre_i, gen_i, full_i, verify_i, commit_i))
        # Pre-regeneration: runs tests that do not need current generated files, with committed checks deferred.
        self.assertIn("unittest discover -s tests", pre)
        self.assertIn('SHOWCASE_DEFER_COMMITTED_CHECKS: "1"', pre)
        self.assertNotIn("generate_showcase.py", pre)
        # Regeneration: exactly the online generator, with the job token; no --offline/--check.
        self.assertEqual(re.findall(r"^\s*run:\s*(.+)$", gen, flags=re.MULTILINE), ["python3 scripts/generate_showcase.py"])
        self.assertIn("GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}", gen)
        # Full suite after regeneration without deferral, then offline consistency + GitHub verifier.
        self.assertIn("unittest discover -s tests", full)
        self.assertNotIn("SHOWCASE_DEFER_COMMITTED_CHECKS", full)
        self.assertIn("python3 scripts/generate_showcase.py --offline --check", verify)
        self.assertIn("python3 scripts/verify_showcase.py --github", verify)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", verify)
        # Commit only when staged generated output differs.
        self.assertIn(
            "git add -- profile/README.md profile/assets/cards profile/assets/generated profile/assets/branding", commit
        )
        self.assertIn("git diff --cached --quiet", commit)
        self.assertLess(commit.index("git diff --cached --quiet"), commit.index("git commit"))
        self.assertIn("git push", commit)

        raw = self.WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("permissions:\n  contents: write", raw)
        self.assertIn("concurrency:", raw)
        uses = re.findall(r"uses:\s*(\S+)", raw)
        self.assertEqual(len(uses), 2)
        for action in uses:
            self.assertRegex(action, r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")

    def test_deferred_committed_checks_are_skipped_before_regeneration(self):
        env = dict(os.environ, SHOWCASE_DEFER_COMMITTED_CHECKS="1", PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [
                sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests",
                "-p", "test_generate_showcase.py", "-k", "test_committed_", "-v",
            ],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
        )
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("skipped=3", output)
        self.assertIn("test_committed_outputs_are_current_and_reproducible_offline", output)


if __name__ == "__main__":
    unittest.main()
