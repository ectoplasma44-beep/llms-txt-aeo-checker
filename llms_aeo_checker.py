#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
llms-txt-aeo-checker - audit a site's basic AI-crawler readiness.

Checks for a given BASE URL (site root or a page inside it):
  1. robots.txt   - present (section-level, else origin-level), HTTP 200, has User-agent rules
  2. sitemap.xml  - present (Sitemap: line in robots.txt, else near the base), HTTP 200,
                    parses as <urlset> or <sitemapindex>
  3. llms.txt     - present (section-level, else origin-level), HTTP 200, non-empty,
                    looks structured (H1 heading and/or Markdown list of links)

Output: readable Markdown report and/or JSON. Stdlib only, no third-party deps.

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
import urllib.robotparser
import xml.etree.ElementTree as ET

USER_AGENT = ("llms-txt-aeo-checker/1.0 "
              "(+https://github.com/ectoplasma44-beep/llms-txt-aeo-checker)")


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
    root = base if base.endswith("/") else base[: base.rfind("/") + 1]
    origin = re.match(r"^(https?://[^/]+/)", root).group(1)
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
                "url": used or None, "sitemaps": []}
    groups = len(re.findall(r"(?im)^\s*user-agent\s*:", text))
    if groups == 0:
        return {"status": "WARN", "detail": "robots.txt reachable but no User-agent rule found",
                "url": used, "sitemaps": []}
    sitemaps = re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", text)
    return {"status": "PASS", "detail": "%d User-agent rule(s), %d Sitemap line(s)"
            % (groups, len(sitemaps)), "url": used, "sitemaps": sitemaps}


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


def run_check(base_url, timeout):
    base, origin = split_base(base_url)
    robots = check_robots(base, origin, timeout)
    sitemap = check_sitemap(robots, base, origin, timeout)
    llms = check_llms(base, origin, timeout)
    passed = sum(1 for c in (robots, sitemap, llms) if c["status"] == "PASS")
    warned = sum(1 for c in (robots, sitemap, llms) if c["status"] == "WARN")
    return {
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": base_url,
        "section_base": base,
        "origin": origin,
        "checks": {"robots.txt": robots, "sitemap.xml": sitemap, "llms.txt": llms},
        "score": "%d/3 PASS%s" % (passed, (" (+%d WARN)" % warned) if warned else ""),
    }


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
        url = "`%s`" % c["url"] if c.get("url") else "n/a"
        lines.append("| %s | %s | %s | %s |" % (name, c["status"], c["detail"], url))
    lines += ["", "Scope: presence / HTTP 200 / basic structure only - not a full SEO audit.",
              "Generated by llms-txt-aeo-checker (AVE Ventures)."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check robots.txt / sitemap.xml / llms.txt readiness")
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
    if args.strict and "FAIL" in str([c["status"] for c in report["checks"].values()]):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
