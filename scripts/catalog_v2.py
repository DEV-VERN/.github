#!/usr/bin/env python3
"""Dependency-free validator for the production Catalog v2 data contract.

The production generator imports these rules directly before fetching metadata
or writing any output.

Usage:
    python3 scripts/catalog_v2.py catalog/projects.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping

LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
UPSTREAM_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9_.-]+$")
HTTPS_RE = re.compile(r"^https://[^\s]+$")
REPO_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$")
USER_URL_RE = re.compile(r"^https://github\.com/[A-Za-z0-9-]+$")
DISCORD_RE = re.compile(r"^https://discord\.(?:gg|com/invite)/[A-Za-z0-9-]+$")
TIERS = ("featured", "community-highlight", "community")
OWNERSHIPS = ("organization", "personal", "external-user", "external-org")
ROLES = ("owner", "maintainer", "contributor")
ATTR_STATUSES = ("verified", "pending", "unresolved")
CONSENT_STATES = ("not-required", "confirmed", "pending", "not-recorded")
PUB_STATUSES = ("ready", "held", "excluded")


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_keys(value: Any, required: tuple[str, ...], optional: tuple[str, ...], where: str, errors: list[str]) -> bool:
    if not isinstance(value, Mapping):
        errors.append(f"{where}: must be an object")
        return False
    keys = set(value)
    missing = [k for k in required if k not in keys]
    unknown = sorted(keys - set(required) - set(optional))
    if missing:
        errors.append(f"{where}: missing required field(s): {', '.join(missing)}")
    if unknown:
        errors.append(f"{where}: unknown field(s): {', '.join(unknown)}")
    return not missing and not unknown


def check_string(value: Any, where: str, errors: list[str], *, min_len: int = 1, max_len: int | None = None,
                 pattern: re.Pattern[str] | None = None, no_newlines: bool = False) -> bool:
    if not isinstance(value, str):
        errors.append(f"{where}: must be a string")
        return False
    if len(value) < min_len or (max_len is not None and len(value) > max_len):
        bound = f"{min_len}..{max_len}" if max_len is not None else f">= {min_len}"
        errors.append(f"{where}: length must be {bound}")
        return False
    if pattern is not None and not pattern.match(value):
        errors.append(f"{where}: does not match required pattern")
        return False
    if no_newlines and any(ch in value for ch in "\n\r\t"):
        errors.append(f"{where}: must be a single line without control whitespace")
        return False
    return True


def _validate_org(org: Any, errors: list[str]) -> tuple[str | None, str | None]:
    org_login = maintainer = None
    if not check_keys(org, ("login", "displayName", "url", "profileRepository", "profilePath", "maintainer", "maintainerUrl"),
                      (), "organization", errors):
        return None, None
    assert isinstance(org, Mapping)
    if check_string(org.get("login"), "organization.login", errors, pattern=LOGIN_RE, max_len=39):
        org_login = org["login"]
    check_string(org.get("displayName"), "organization.displayName", errors, max_len=60)
    url = org.get("url")
    if check_string(url, "organization.url", errors, max_len=80, pattern=USER_URL_RE) and org_login and url != f"https://github.com/{org_login}":
        errors.append(f"organization.url: must equal https://github.com/{org_login}")
    if check_string(org.get("maintainer"), "organization.maintainer", errors, pattern=LOGIN_RE, max_len=39):
        maintainer = org["maintainer"]
        if org_login and maintainer.lower() == org_login.lower():
            errors.append("organization.maintainer: must be a personal account, not the organization")
    murl = org.get("maintainerUrl")
    if check_string(murl, "organization.maintainerUrl", errors, max_len=80, pattern=USER_URL_RE) and maintainer and murl != f"https://github.com/{maintainer}":
        errors.append(f"organization.maintainerUrl: must equal https://github.com/{maintainer}")
    if org_login and org.get("profileRepository") != f"{org_login}/.github":
        errors.append(f"organization.profileRepository: must be {org_login}/.github")
    if org.get("profilePath") != "profile/README.md":
        errors.append("organization.profilePath: must be profile/README.md")
    return org_login, maintainer


def _validate_links_list(links: Any, where: str, errors: list[str]) -> None:
    if not isinstance(links, list) or not (1 <= len(links) <= 12):
        errors.append(f"{where}: must be an array of 1 to 12 links")
        return
    seen_labels: set[str] = set()
    seen_urls: set[str] = set()
    for i, link in enumerate(links):
        at = f"{where}[{i}]"
        if not check_keys(link, ("label", "url", "description"), (), at, errors):
            continue
        assert isinstance(link, Mapping)
        label = link.get("label")
        if check_string(label, f"{at}.label", errors, max_len=60):
            folded = label.lower()
            if folded in seen_labels:
                errors.append(f"{at}.label: duplicate link label '{label}'")
            seen_labels.add(folded)
        url = link.get("url")
        if check_string(url, f"{at}.url", errors, max_len=300, pattern=HTTPS_RE):
            if not url.startswith("https://"):
                errors.append(f"{at}.url: must be an absolute https:// URL")
            if url in seen_urls:
                errors.append(f"{at}.url: duplicate URL '{url}'")
            seen_urls.add(url)
        check_string(link.get("description"), f"{at}.description", errors, max_len=240)


def _validate_presentation(pres: Any, errors: list[str]) -> None:
    required = ("hero", "positioning", "about", "sectionBannerStyle", "serverIdentity", "tiers", "build", "explore", "discord", "footer")
    if not check_keys(pres, required, (), "presentation", errors):
        return
    assert isinstance(pres, Mapping)

    hero = pres.get("hero")
    if check_keys(hero, ("variant", "alt"), (), "presentation.hero", errors):
        assert isinstance(hero, Mapping)
        if hero.get("variant") != "hero-a":
            errors.append("presentation.hero.variant: must be 'hero-a' (approved Hero A — Quiet Wordmark)")
        check_string(hero.get("alt"), "presentation.hero.alt", errors, max_len=200)

    check_string(pres.get("positioning"), "presentation.positioning", errors, max_len=220)

    about = pres.get("about")
    if not isinstance(about, list) or not (1 <= len(about) <= 6):
        errors.append("presentation.about: must be an array of 1 to 6 paragraphs")
    else:
        for i, paragraph in enumerate(about):
            check_string(paragraph, f"presentation.about[{i}]", errors, max_len=900)

    style = pres.get("sectionBannerStyle")
    if style not in ("banner-a", "banner-b"):
        errors.append("presentation.sectionBannerStyle: must be 'banner-a' or 'banner-b' (a single approved style; no rejected style)")

    server_icon = pres.get("serverIdentity")
    if check_keys(server_icon, ("source", "asset", "sha256", "alt"), (), "presentation.serverIdentity", errors):
        assert isinstance(server_icon, Mapping)
        icon_source = server_icon.get("source")
        if check_string(icon_source, "presentation.serverIdentity.source", errors, max_len=300,
                        pattern=re.compile(r"^https://cdn\.discordapp\.com/icons/[0-9]+/[a-f0-9]+\.png\?size=(?:128|256|512|1024)$")):
            if not icon_source.startswith("https://cdn.discordapp.com/icons/"):
                errors.append("presentation.serverIdentity.source: must be the official Discord CDN server icon URL")
        check_string(server_icon.get("asset"), "presentation.serverIdentity.asset", errors, max_len=120,
                     pattern=re.compile(r"^assets/[A-Za-z0-9_.-]+$"))
        check_string(server_icon.get("sha256"), "presentation.serverIdentity.sha256", errors,
                     pattern=re.compile(r"^[a-f0-9]{64}$"))
        check_string(server_icon.get("alt"), "presentation.serverIdentity.alt", errors, max_len=200)

    tiers = pres.get("tiers")
    if check_keys(tiers, ("featured", "communityHighlights", "communityProjects"), (), "presentation.tiers", errors):
        assert isinstance(tiers, Mapping)
        for key in ("featured", "communityHighlights", "communityProjects"):
            section = tiers.get(key)
            at = f"presentation.tiers.{key}"
            if check_keys(section, ("title", "description"), (), at, errors):
                assert isinstance(section, Mapping)
                check_string(section.get("title"), f"{at}.title", errors, max_len=60)
                check_string(section.get("description"), f"{at}.description", errors, max_len=500)

    build = pres.get("build")
    if check_keys(build, ("title", "body"), (), "presentation.build", errors):
        assert isinstance(build, Mapping)
        check_string(build.get("title"), "presentation.build.title", errors, max_len=60)
        body = build.get("body")
        if not isinstance(body, list) or not (1 <= len(body) <= 6):
            errors.append("presentation.build.body: must be an array of 1 to 6 paragraphs")
        else:
            for i, paragraph in enumerate(body):
                check_string(paragraph, f"presentation.build.body[{i}]", errors, max_len=900)

    explore = pres.get("explore")
    if check_keys(explore, ("title", "links"), (), "presentation.explore", errors):
        assert isinstance(explore, Mapping)
        check_string(explore.get("title"), "presentation.explore.title", errors, max_len=60)
        _validate_links_list(explore.get("links"), "presentation.explore.links", errors)

    discord = pres.get("discord")
    if check_keys(discord, ("inviteUrl", "serverName", "message", "callToAction"), (), "presentation.discord", errors):
        assert isinstance(discord, Mapping)
        if check_string(discord.get("inviteUrl"), "presentation.discord.inviteUrl", errors, pattern=DISCORD_RE, max_len=120):
            if not discord["inviteUrl"].startswith("https://"):
                errors.append("presentation.discord.inviteUrl: must be an absolute https:// URL")
        check_string(discord.get("serverName"), "presentation.discord.serverName", errors, max_len=80)
        check_string(discord.get("message"), "presentation.discord.message", errors, max_len=90)
        check_string(discord.get("callToAction"), "presentation.discord.callToAction", errors, max_len=40)

    check_string(pres.get("footer"), "presentation.footer", errors, max_len=300)


def validate_catalog_v2(catalog: Any, *, root: Path | None = None) -> tuple[list[str], list[str]]:
    """Validate a v2 catalog object. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    if not check_keys(catalog, ("version", "organization", "presentation", "projects"),
                      ("$schema", "editorialNotes", "categories"), "catalog", errors):
        return errors, warnings
    assert isinstance(catalog, Mapping)
    if catalog.get("version") != 2 or isinstance(catalog.get("version"), bool):
        errors.append("catalog.version: must be the integer 2")
    if "$schema" in catalog:
        check_string(catalog.get("$schema"), "catalog.$schema", errors, max_len=120)
    if "editorialNotes" in catalog:
        notes = catalog.get("editorialNotes")
        if not isinstance(notes, list):
            errors.append("catalog.editorialNotes: must be an array of strings")
        else:
            for i, note in enumerate(notes):
                check_string(note, f"catalog.editorialNotes[{i}]", errors, max_len=500)

    org_login, maintainer = _validate_org(catalog.get("organization"), errors)
    _validate_presentation(catalog.get("presentation"), errors)

    category_ids: dict[str, dict[str, Any]] = {}
    if "categories" in catalog:
        cats = catalog.get("categories")
        if not isinstance(cats, list) or not cats:
            errors.append("categories: must be a non-empty array when present")
        else:
            seen_orders: dict[int, str] = {}
            for i, cat in enumerate(cats):
                at = f"categories[{i}]"
                if not check_keys(cat, ("id", "title", "description", "order"), (), at, errors):
                    continue
                assert isinstance(cat, Mapping)
                cid = cat.get("id")
                if check_string(cid, f"{at}.id", errors, pattern=ID_RE, max_len=40):
                    if cid in category_ids:
                        errors.append(f"{at}.id: duplicate category id '{cid}'")
                    else:
                        category_ids[cid] = cat
                check_string(cat.get("title"), f"{at}.title", errors, max_len=60)
                check_string(cat.get("description"), f"{at}.description", errors, max_len=240)
                order = cat.get("order")
                if not is_int(order) or not (0 <= order <= 9999):
                    errors.append(f"{at}.order: must be an integer between 0 and 9999")
                elif order in seen_orders:
                    errors.append(f"{at}.order: duplicate order {order} (also used by {seen_orders[order]})")
                else:
                    seen_orders[order] = at
    else:
        # no categories declared is allowed; project.category is checked below
        pass

    projects = catalog.get("projects")
    if not isinstance(projects, list) or not projects:
        errors.append("projects: must be a non-empty array")
        return errors, warnings

    seen_ids: set[str] = set()
    seen_repos: dict[str, str] = {}
    seen_orders: dict[str, dict[int, str]] = {tier: {} for tier in TIERS}
    org_l = org_login.lower() if org_login else None
    maint_l = maintainer.lower() if maintainer else None

    for i, project in enumerate(projects):
        where = f"projects[{i}]"
        required = ("id", "repository", "tier", "order", "developers", "attribution", "editorial", "links", "publication")
        optional = ("displayName", "category")
        if not check_keys(project, required, optional, where, errors):
            continue
        assert isinstance(project, Mapping)
        pid = project.get("id")
        if check_string(pid, f"{where}.id", errors, pattern=ID_RE, max_len=48):
            if pid in seen_ids:
                errors.append(f"{where}.id: duplicate project id '{pid}'")
            else:
                seen_ids.add(pid)
            where = f"{where} ({pid})" if pid else where
        if "displayName" in project:
            check_string(project.get("displayName"), f"{where}.displayName", errors, max_len=40)
        if "category" in project:
            cid = project.get("category")
            if check_string(cid, f"{where}.category", errors, pattern=ID_RE, max_len=40):
                if cid not in category_ids:
                    errors.append(f"{where}.category: unknown category '{cid}' (declare it under categories)")

        repo = project.get("repository")
        owner_l: str | None = None
        ownership: str | None = None
        if check_keys(repo, ("owner", "name", "url", "ownership"), ("upstream",), f"{where}.repository", errors):
            assert isinstance(repo, Mapping)
            owner = repo.get("owner")
            name = repo.get("name")
            owner_ok = check_string(owner, f"{where}.repository.owner", errors, pattern=LOGIN_RE, max_len=39)
            name_ok = check_string(name, f"{where}.repository.name", errors, pattern=REPO_RE, max_len=100)
            if name_ok and name in (".", ".."):
                errors.append(f"{where}.repository.name: must be a GitHub repository name")
                name_ok = False
            if owner_ok:
                owner_l = owner.lower()
            if owner_ok and name_ok:
                expected = f"https://github.com/{owner}/{name}"
                key = f"{owner}/{name}".lower()
                if key in seen_repos:
                    errors.append(f"{where}: repository {owner}/{name} is already catalogued at {seen_repos[key]}")
                else:
                    seen_repos[key] = where
                url = repo.get("url")
                if check_string(url, f"{where}.repository.url", errors, max_len=200, pattern=REPO_URL_RE):
                    if url != expected:
                        errors.append(f"{where}.repository.url: must equal {expected}")
            ownership = repo.get("ownership")
            if ownership not in OWNERSHIPS:
                errors.append(f"{where}.repository.ownership: must be one of {', '.join(OWNERSHIPS)}")
            elif owner_ok and org_login and maintainer:
                if ownership == "organization" and owner_l != org_l:
                    errors.append(f"{where}.repository.ownership: is 'organization' but owner '{owner}' is not {org_login}")
                elif ownership == "personal" and owner_l != maint_l:
                    errors.append(f"{where}.repository.ownership: is 'personal' but owner '{owner}' is not {maintainer}")
                elif ownership in ("external-user", "external-org") and owner_l in (org_l, maint_l):
                    errors.append(f"{where}.repository.ownership: owner '{owner}' belongs to the organization or its maintainer; use organization/personal")
            upstream = repo.get("upstream")
            if upstream is not None:
                if check_string(upstream, f"{where}.repository.upstream", errors, pattern=UPSTREAM_RE, max_len=140):
                    if owner_ok and name_ok and upstream.lower() == f"{owner}/{name}".lower():
                        errors.append(f"{where}.repository.upstream: must differ from the project's own repository")

        tier = project.get("tier")
        if tier is not None and tier not in TIERS:
            errors.append(f"{where}.tier: must be one of {', '.join(TIERS)} or null (held, placement unresolved)")
        order = project.get("order")
        if tier is None:
            if order is not None:
                errors.append(f"{where}.order: must be null when tier is null")
        else:
            if not is_int(order) or not (0 <= order <= 9999):
                errors.append(f"{where}.order: must be an integer between 0 and 9999 when tier is set")
            elif order in seen_orders[tier]:
                errors.append(f"{where}.order: duplicate order {order} in tier '{tier}' (also used by {seen_orders[tier][order]})")
            else:
                seen_orders[tier][order] = where
            # Editorial tier is independent of repository ownership (final editorial decision 2026-12-25).

        developers = project.get("developers")
        developer_logins: list[str] = []
        representatives = 0
        if not isinstance(developers, list) or len(developers) > 20:
            errors.append(f"{where}.developers: must be an array of at most 20 developer credits")
        else:
            for j, dev in enumerate(developers):
                at = f"{where}.developers[{j}]"
                if not check_keys(dev, ("login", "role"), ("representative",), at, errors):
                    continue
                assert isinstance(dev, Mapping)
                login = dev.get("login")
                login_ok = check_string(login, f"{at}.login", errors, pattern=LOGIN_RE, max_len=39)
                if login_ok:
                    folded = login.lower()
                    if folded in developer_logins:
                        errors.append(f"{at}.login: duplicate developer '{login}'")
                    developer_logins.append(folded)
                    if dev.get("role") == "owner" and owner_l and folded != owner_l:
                        errors.append(f"{at}.login: role 'owner' must match repository owner '{repo.get('owner') if isinstance(repo, Mapping) else ''}'")
                role = dev.get("role")
                if role not in ROLES:
                    errors.append(f"{at}.role: must be one of {', '.join(ROLES)}")
                rep = dev.get("representative", False)
                if not isinstance(rep, bool):
                    errors.append(f"{at}.representative: must be a boolean")
                elif rep:
                    representatives += 1
            if representatives > 1:
                errors.append(f"{where}.developers: at most one representative is allowed")

        attribution = project.get("attribution")
        attr_status = attr_consent = None
        if check_keys(attribution, ("status", "consent", "evidence"), ("notes",), f"{where}.attribution", errors):
            assert isinstance(attribution, Mapping)
            attr_status = attribution.get("status")
            attr_consent = attribution.get("consent")
            if attr_status not in ATTR_STATUSES:
                errors.append(f"{where}.attribution.status: must be one of {', '.join(ATTR_STATUSES)}")
            if attr_consent not in CONSENT_STATES:
                errors.append(f"{where}.attribution.consent: must be one of {', '.join(CONSENT_STATES)}")
            evidence = attribution.get("evidence")
            if not isinstance(evidence, list) or not (1 <= len(evidence) <= 12):
                errors.append(f"{where}.attribution.evidence: must be 1 to 12 non-empty evidence strings")
            else:
                for k, item in enumerate(evidence):
                    check_string(item, f"{where}.attribution.evidence[{k}]", errors, max_len=600)
            if "notes" in attribution:
                notes = attribution.get("notes")
                if not isinstance(notes, list) or len(notes) > 12:
                    errors.append(f"{where}.attribution.notes: must be an array of at most 12 strings")
                else:
                    for k, item in enumerate(notes):
                        check_string(item, f"{where}.attribution.notes[{k}]", errors, max_len=600)

        editorial = project.get("editorial")
        if check_keys(editorial, ("description", "technicalContext"), (), f"{where}.editorial", errors):
            assert isinstance(editorial, Mapping)
            check_string(editorial.get("description"), f"{where}.editorial.description", errors,
                         min_len=20, max_len=900, no_newlines=True)
            tech = editorial.get("technicalContext")
            if tech is not None:
                check_string(tech, f"{where}.editorial.technicalContext", errors, max_len=900, no_newlines=True)

        links = project.get("links")
        if check_keys(links, ("docs", "projectPage"), (), f"{where}.links", errors):
            assert isinstance(links, Mapping)
            for key in ("docs", "projectPage"):
                val = links.get(key)
                if val is not None:
                    check_string(val, f"{where}.links.{key}", errors, max_len=300, pattern=HTTPS_RE)
                    if not val.startswith("https://"):
                        errors.append(f"{where}.links.{key}: must be an absolute https:// URL or null")

        publication = project.get("publication")
        pub_status = None
        if check_keys(publication, ("status", "reasons"), (), f"{where}.publication", errors):
            assert isinstance(publication, Mapping)
            pub_status = publication.get("status")
            reasons = publication.get("reasons")
            if pub_status not in PUB_STATUSES:
                errors.append(f"{where}.publication.status: must be one of {', '.join(PUB_STATUSES)}")
            if not isinstance(reasons, list) or len(reasons) > 12:
                errors.append(f"{where}.publication.reasons: must be an array of at most 12 strings")
            else:
                for k, reason in enumerate(reasons):
                    check_string(reason, f"{where}.publication.reasons[{k}]", errors, max_len=600)
            if pub_status in ("held", "excluded") and not reasons:
                errors.append(f"{where}.publication.reasons: {pub_status} records require at least one explicit reason")
            if pub_status == "ready" and reasons:
                errors.append(f"{where}.publication.reasons: ready records must have no hold reasons")
            if pub_status == "excluded":
                if tier is not None or order is not None:
                    errors.append(f"{where}.publication.status: excluded records must have tier null and order null")
            if pub_status == "ready":
                if tier is None:
                    errors.append(f"{where}.tier: ready records must declare an editorial tier")
                if not isinstance(developers, list) or not developers:
                    errors.append(f"{where}.developers: ready records require at least one credited developer")
                if attr_status != "verified":
                    errors.append(f"{where}.publication.status: ready requires attribution.status 'verified' (got '{attr_status}')")
                if attr_consent not in ("not-required", "confirmed"):
                    errors.append(f"{where}.publication.status: ready requires attribution.consent 'not-required' or 'confirmed' (got '{attr_consent}')")
                owner_login = (repo.get("owner") if isinstance(repo, Mapping) else "") or ""
                non_owner = [d for d in (developers or []) if isinstance(d, Mapping)
                             and str(d.get("login", "")).lower() != owner_login.lower()]
                if non_owner and attr_consent != "confirmed":
                    errors.append(f"{where}.attribution.consent: ready records crediting non-owner developers require 'confirmed' consent")

    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the v2 DEV-VERN showcase catalog.")
    parser.add_argument("catalog", nargs="?", type=Path, default=Path("catalog/projects.json"))
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.catalog.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: could not read catalog {args.catalog}: {exc}", file=sys.stderr)
        return 1
    errors, warnings = validate_catalog_v2(data)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if errors:
        print(f"Catalog v2 validation failed with {len(errors)} problem(s):", file=sys.stderr)
        for problem in errors:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(f"Catalog v2 valid: {args.catalog} ({len(data.get('projects', []))} projects)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
