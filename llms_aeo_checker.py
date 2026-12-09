#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
llms-txt-aeo-checker v1.0.0 - audit a site's AI-crawler readiness.

Checks for a given BASE URL (site root or a page inside it):
  1. robots.txt      - reachable (section-level, else origin-level), HTTP 200, User-agent rules
  2. AI bots policy  - explicit per-bot rules for 8 AI crawlers:
                       GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot,
                       Google-Extended, Applebot-Extended, CCBot, Bytespider
  3. sitemap.xml     - reachable (Sitemap: line in robots.txt, else near base), valid XML with <loc>
  4. llms.txt        - reachable, non-empty, structured (H1 and/or Markdown links)
  5. JSON-LD         - target page (or /index.html) has parseable structured data

Output: readable Markdown report and/or JSON, with a 0-100 score, a list of
blocking errors, and pointers to a deeper self-audit kit. Stdlib only.

Usage:
  python llms_aeo_checker.py https://example.com/            # text report to stdout
  python llms_aeo_checker.py https://example.com/page.html   # audited at the page's section root
  python llms_aeo_checker.py https://example.com --json out.json --md out.md
  python llms_aeo_checker.py https://example.com --timeout 10 --strict

Exit codes: 0 = report produced (use --strict to exit 2 when any check FAILs).

By AVE Ventures - https://github.com/ectoplasma44-beep/llms-txt-aeo-checker
License: MIT (see LICENSE).
"""
import argparse
import datetime
import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = ("llms-txt-aeo-checker/1.0 "
              "(+https://github.com/ectoplasma44-beep/llms-txt-aeo-checker)")

AI_BOTS = ["GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot",
           "Google-Extended", "Applebot-Extended", "CCBot", "Bytespider"]

KIT_URL_EN = "https://monindemnite.gumroad.com/l/ikfrid"
KIT_URL_FR = "https://monindemnite.gumroad.com/l/aeo-self-audit-kit"


def http_get(url, timeout=10):
    """GET a URL. Returns (status, text, final_url). status is None on network error."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(2_000_000)
            charset = resp.headers.get_content_charset() or "utf-8"
            try:
                text = raw.decode(charset, errors="replace")
            except LookupError:
                text = raw.decode("utf-8", errors="replace")
            return resp.status, text, resp.geturl()
    except urllib.error.HTTPError as exc:
        return exc.code, "", url
    except Exception:
        return None, "", url


def split_base(base_url):
    """Return (directory_url, origin_url) for a page or directory URL."""
    base = base_url.strip()
    if not re.match(r"^https?://", base):
        raise ValueError("URL must start with http:// or https://")
    from urllib.parse import urlsplit
    parts = urlsplit(base)
    path = parts.path or "/"
    if "." in path.rsplit("/", 1)[-1]:
        root = base[: base.rfind("/") + 1]  # page URL -> its directory
    else:
        root = base if path.endswith("/") else base + "/"
    origin = "%s://%s/" % (parts.scheme, parts.netloc)
    return root, origin


def fetch_first(candidates, timeout):
    """Try URLs in order; return (status, text, url) of the first that answers 200."""
    for url in candidates:
        status, text, final = http_get(url, timeout=timeout)
        if status == 200:
            return status, text, url
    last_status, last_url = None, candidates[-1] if candidates else ""
    for url in candidates:
        status, _text, final = http_get(url, timeout=timeout)
        if status is not None:
            return status, "", final if final else url
    return None, "", last_url


def check_robots(base, origin, timeout):
    status, text, used = fetch_first([base + "robots.txt", origin + "robots.txt"], timeout)
    if status != 200:
        return {"status": "FAIL", "detail": "robots.txt not reachable (HTTP %s)" % status,
                "url": used or None, "sitemaps": [], "bots": None}
    groups = len(re.findall(r"(?im)^\s*user-agent\s*:", text))
    sitemaps = re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", text)
    bots = check_bots(text)
    if groups == 0:
        return {"status": "FAIL", "detail": "robots.txt reachable but no User-agent rule found",
                "url": used, "sitemaps": sitemaps, "bots": bots}
    return {"status": "PASS", "detail": "%d User-agent rule(s), %d Sitemap line(s)"
            % (groups, len(sitemaps)), "url": used, "sitemaps": sitemaps, "bots": bots}


def parse_robot_sections(text):
    """Parse robots.txt into a list of sections: ({'agents': [..], 'disallow': [..], 'allow': [..]})."""
    sections, current = [], None
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip().lower()
        val = val.strip()
        if key == "user-agent":
            if current is None:
                current = {"agents": [], "disallow": [], "allow": []}
            current["agents"].append(val)
        elif key in ("disallow", "allow"):
            if current is None:
                continue
            current[key].append(val)
        else:
            # any other directive closes the agent block (best-effort)
            current = None
    return [s for s in sections if s]


def check_bots(robots_text):
    """Per-bot verdict for the 8 known AI crawlers, from robots.txt text."""
    sections = parse_robot_sections(robots_text)
    # sections that apply to all crawlers
    global_sections = [s for s in sections if any(a == "*" for a in s["agents"])]
    result = {}
    for bot in AI_BOTS:
        explicit = [s for s in sections if any(a.lower() == bot.lower() for a in s["agents"])]
        if explicit:
            blocks = [s for s in explicit if s["disallow"]]
            opens = [s for s in explicit if s["disallow"] == [] or s["disallow"] == [""]]
            if blocks and not opens:
                result[bot] = "disallowed"
            elif opens:
                result[bot] = "allowed (explicit)"
            else:
                result[bot] = "explicit rules (mixed)"
        else:
            any_glob_disallow = any(s["disallow"] and any(d and d != "" for d in s["disallow"])
                                    for s in global_sections)
            result[bot] = "not mentioned%s" % (" (global rules apply)" if any_glob_disallow else "")
    return result


def check_sitemap(robots, base, origin, timeout):
    candidates = list(robots.get("sitemaps") or [])
    candidates += [base + "sitemap.xml", origin + "sitemap.xml"]
    seen, ordered = set(), []
    for url in candidates:
        if url and url not in seen:
            seen.add(url)
            ordered.append(url)
    status, text, used = fetch_first(ordered, timeout)
    if status != 200:
        return {"status": "FAIL", "detail": "sitemap.xml not reachable (HTTP %s)" % status,
                "url": used or None, "urls": 0}
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return {"status": "WARN", "detail": "reachable but not valid XML (%s)" % exc,
                "url": used, "urls": 0}
    tag = root.tag.rsplit("}", 1)[-1].lower()
    if tag not in ("urlset", "sitemapindex"):
        return {"status": "WARN", "detail": "reachable but unexpected root element <%s>" % tag,
                "url": used, "urls": 0}
    n = sum(1 for el in root.iter() if el.tag.rsplit("}", 1)[-1].lower() == "loc")
    if n == 0:
        return {"status": "WARN", "detail": "valid %s but 0 <loc> entries" % tag,
                "url": used, "urls": 0}
    return {"status": "PASS", "detail": "valid <%s> with %d <loc> entr(y|ies)" % (tag, n),
            "url": used, "urls": n}


def check_llms(base, origin, timeout):
    status, text, used = fetch_first([base + "llms.txt", origin + "llms.txt"], timeout)
    if status != 200:
        return {"status": "FAIL", "detail": "llms.txt not reachable (HTTP %s)" % status,
                "url": used or None, "bytes": 0}
    stripped = (text or "").strip()
    if len(stripped) < 10:
        return {"status": "WARN", "detail": "reachable but nearly empty (%d chars)" % len(stripped),
                "url": used, "bytes": len(stripped)}
    has_h1 = bool(re.search(r"(?m)^#\s+\S", stripped))
    links = len(re.findall(r"\[[^\]]+\]\((https?://[^)]+)\)", stripped))
    if not has_h1 and links == 0:
        return {"status": "WARN",
                "detail": "reachable (%d chars) but no H1 heading and no Markdown link found"
                          % len(stripped), "url": used, "bytes": len(stripped)}
    return {"status": "PASS", "detail": "%d chars, H1=%s, %d Markdown link(s)"
            % (len(stripped), "yes" if has_h1 else "no", links),
            "url": used, "bytes": len(stripped)}


def check_jsonld(base_url, base, origin, timeout):
    """Check the target page (or /index.html for a root) for parseable JSON-LD."""
    page = base_url if re.search(r"\.[a-z0-9]{2,8}(/[^\?]*)?$", base_url.rstrip("/")) \
        and not base_url.rstrip("/").endswith(base) else None
    candidates = []
    if page and re.search(r"\.[a-z0-9]{2,8}(/|$)", page.rstrip("/")):
        candidates.append(page)
    candidates += [base + "index.html", origin + "index.html"]
    for url in candidates:
        status, text, used = http_get(url, timeout=timeout)
        if status != 200:
            continue
        blocks = re.findall(r'<script[^>]+type\s*=\s*["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>',
                            text, re.I)
        parsed = 0
        for b in blocks:
            try:
                json.loads(b.strip())
                parsed += 1
            except Exception:
                pass
        if blocks:
            status_txt = "PASS" if parsed else "FAIL"
            return {"status": status_txt,
                    "detail": "%d JSON-LD block(s) found on %s, %d valid JSON"
                              % (len(blocks), url, parsed),
                    "url": used, "blocks": len(blocks), "valid": parsed}
        # first reachable page without JSON-LD
        return {"status": "WARN", "detail": "page reachable but no application/ld+json block found",
                "url": used, "blocks": 0, "valid": 0}
    return {"status": "WARN", "detail": "no HTML page reachable to check JSON-LD (index.html tried)",
            "url": None, "blocks": 0, "valid": 0}


def score_report(report):
    """0-100 score. Blocking errors = FAILs. Weights: robots 15, bots 20, sitemap 15,
    llms 20, jsonld 10, structure bonus 20 (hosted in one place)."""
    s = 0
    blocking = []
    c = report["checks"]

    if c["robots.txt"]["status"] == "PASS":
        s += 15
    elif c["robots.txt"]["status"] == "WARN":
        s += 7
    else:
        blocking.append("robots.txt missing or unreachable")

    bots = c["ai-bots-policy"]["bots"]
    if bots is None:
        blocking.append("cannot evaluate AI bots policy (no robots.txt)")
    else:
        disallowed = sum(1 for v in bots.values() if str(v).startswith("disallowed"))
        # explicit policy on any bot = points; disallowing every AI bot also counts as a deliberate policy
        explicit = sum(1 for v in bots.values() if "explicit" in str(v))
        if explicit == 0 and disallowed == 0:
            pass  # silence: no points, not blocking
        s += 5 + round(15 * (explicit / len(AI_BOTS))) if (explicit or disallowed) else 0

    if c["sitemap.xml"]["status"] == "PASS":
        s += 15
    elif c["sitemap.xml"]["status"] == "WARN":
        s += 7
    else:
        blocking.append("sitemap.xml missing or invalid")

    if c["llms.txt"]["status"] == "PASS":
        s += 20
    elif c["llms.txt"]["status"] == "WARN":
        s += 10
    else:
        blocking.append("llms.txt missing")

    if c["json-ld"]["status"] == "PASS":
        s += 10
    elif c["json-ld"]["status"] == "WARN":
        s += 4
    else:
        blocking.append("no valid JSON-LD found on the audited page")

    # completeness bonus
    if not blocking:
        s += 20

    report["score_100"] = s
    report["blocking_errors"] = blocking
    report["blocking_count"] = len(blocking)
    return report


def run_check(base_url, timeout):
    base, origin = split_base(base_url)
    robots = check_robots(base, origin, timeout)
    sitemap = check_sitemap(robots, base, origin, timeout)
    llms = check_llms(base, origin, timeout)
    jsonld = check_jsonld(base_url, base, origin, timeout)
    report = {
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": base_url,
        "section_base": base,
        "origin": origin,
        "checks": {"robots.txt": robots, "ai-bots-policy": {"status": "INFO", "bots": robots["bots"]},
                   "sitemap.xml": sitemap, "llms.txt": llms, "json-ld": jsonld},
        "score": "%d/3 PASS" % sum(1 for c in (robots, sitemap, llms) if c["status"] == "PASS"),
    }
    report = score_report(report)
    report["score"] = "%d/100" % report["score_100"]
    return report


def to_markdown(report):
    lines = [
        "# AI-crawler readiness report",
        "",
        "- Target: `%s`" % report["target"],
        "- Checked (UTC): %s" % report["checked_at_utc"],
        "- Score: **%s**" % report["score"],
        "",
        "| Check | Verdict | Detail | URL used |",
        "|---|---|---|---|",
    ]
    for name, c in report["checks"].items():
        if name == "ai-bots-policy":
            continue
        url = "`%s`" % c["url"] if c.get("url") else "n/a"
        lines.append("| %s | %s | %s | %s |" % (name, c["status"], c["detail"], url))
    bots = report["checks"]["ai-bots-policy"]["bots"]
    if bots:
        lines += ["", "### AI bots policy (robots.txt)", "", "| Bot | Verdict |", "|---|---|"]
        for bot, verdict in bots.items():
            lines.append("| %s | %s |" % (bot, verdict))
    if report.get("blocking_errors"):
        lines += ["", "### Blocking errors", ""]
        lines += ["- %s" % b for b in report["blocking_errors"]]
    lines += ["", "Scope: presence / HTTP 200 / basic structure - not a full SEO audit.",
              "Score weights: robots 15 + AI-bots policy 20 + sitemap 15 + llms.txt 20 + JSON-LD 10 + completeness 20.",
              "",
              "Next step (en): want the full 25-question buyer-visibility audit instead of the mechanical check?",
              "[AEO Self-Audit Kit (EN)](%s) - 29 EUR." % KIT_URL_EN,
              "",
              "Etape suivante (fr): vous voulez l'audit complet en 25 questions acheteurs au lieu du controle mecanique?",
              "[Kit d'auto-audit AEO (FR)](%s) - 29 EUR." % KIT_URL_FR,
              "",
              "Generated by llms-txt-aeo-checker v1.0.0 (AVE Ventures)."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check robots.txt / AI bots / sitemap / llms.txt / JSON-LD readiness")
    ap.add_argument("url", help="site root or any page URL inside the section to audit")
    ap.add_argument("--json", dest="json_path", default=None, help="also write the JSON report here")
    ap.add_argument("--md", dest="md_path", default=None, help="also write the Markdown report here")
    ap.add_argument("--timeout", type=int, default=10, help="per-request timeout in seconds")
    ap.add_argument("--strict", action="store_true", help="exit 2 if any check FAILs")
    args = ap.parse_args(argv)

    try:
        report = run_check(args.url, timeout=args.timeout)
    except ValueError as exc:
        ap.error(str(exc))
        return 2

    text = to_markdown(report)
    print(text)
    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    if args.md_path:
        with open(args.md_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    if args.strict and report.get("blocking_count"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
