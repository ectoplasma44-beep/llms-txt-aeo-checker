#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
llms-txt-aeo-checker v1.0.0 - audit a site's AI-crawler readiness.

Checks for a given BASE URL (site root or a page inside it):
  1. robots.txt   - present (section-level, else origin-level), HTTP 200, has User-agent rules
  2. sitemap.xml  - present (Sitemap: line in robots.txt, else near the base), HTTP 200,
                    parses as <urlset> or <sitemapindex>
  3. llms.txt     - present (section-level, else origin-level), HTTP 200, non-empty,
                    looks structured (H1 heading and/or Markdown list of links)
  4. AI bots      - the 8 major AI crawlers in robots.txt: allowed / disallowed / unlisted
                    (GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended,
                     Applebot-Extended, CCBot, Bytespider)
  5. JSON-LD      - the target page embeds valid structured data (<script type="application/ld+json">)

Output: readable Markdown report and/or JSON, with a 0-100 score and blocking errors.
Stdlib only, no third-party deps.

Usage:
  python llms_aeo_checker.py https://example.com/            # text report to stdout
  python llms_aeo_checker.py https://example.com/page.html   # audited at the page's section root
  python llms_aeo_checker.py https://example.com --json out.json --md out.md
  python llms_aeo_checker.py https://example.com --timeout 10 --strict

Exit codes: 0 = report produced (use --strict to exit 2 when any check FAILs).

Deep-dive option (beyond this audit):
  EN:  full AI-visibility audit kit  ->  https://monindemnite.gumroad.com/l/ikfrid (EUR 29)
  FR:  kit d'auto-audit AEO complet  ->  https://monindemnite.gumroad.com/l/aeo-self-audit-kit (EUR 29)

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

USER_AGENT = ("llms-txt-aeo-checker/1.0.0 "
              "(+https://github.com/ectoplasma44-beep/llms-txt-aeo-checker)")

AI_BOTS = [
    "GPTBot",
    "OAI-SearchBot",
    "ClaudeBot",
    "PerplexityBot",
    "Google-Extended",
    "Applebot-Extended",
    "CCBot",
    "Bytespider",
]

SCORE_WEIGHTS = {"robots": 15, "sitemap": 10, "llms": 25, "jsonld": 20, "bots": 30}


def http_get(url, timeout=10, accept_html=False):
    """GET a URL. Returns (status, text, final_url). status is None on network error."""
    headers = {"User-Agent": USER_AGENT}
    if accept_html:
        headers["Accept"] = "text/html"
    req = urllib.request.Request(url, headers=headers)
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


def parse_robots_rules(text):
    """Parse robots.txt into per-agent lists of rules (disallow paths, lowercased)."""
    rules = {}
    agents = ["*"]
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"(?i)user-agent\s*:\s*(.+)$", line)
        if m:
            name = m.group(1).strip().lower()
            agents = rules.setdefault(name, []) and agents or agents
            agents = [name]
            rules.setdefault(name, [])
            continue
        m = re.match(r"(?i)disallow\s*:\s*(.*)$", line)
        if m and agents:
            path = m.group(1).strip()
            for a in agents:
                rules.setdefault(a, []).append(path)
    return rules


def agent_verdict(text, bot):
    """Return (verdict, detail) for one bot: allowed / blocked / unlisted."""
    rules = parse_robots_rules(text)
    bot_low = bot.lower()
    specific = rules.get(bot_low)
    wildcard = rules.get("*")
    if specific is not None:
        if any(p == "/" for p in specific):
            return "blocked", "explicitly disallowed for %s (Disallow: /)" % bot
        return "allowed", "explicit User-agent group for %s, root not disallowed" % bot
    if wildcard is not None and any(p == "/" for p in wildcard):
        return "blocked", "blocked via User-agent: * (Disallow: /)"
    if specific is None and wildcard is None:
        return "unlisted", "no robots.txt rule group mentions %s" % bot
    return "allowed", "no matching Disallow: / for %s" % bot


def check_robots(base, origin, timeout):
    status, text, used = fetch_first([base + "robots.txt", origin + "robots.txt"], timeout)
    if status != 200:
        return {"status": "FAIL", "detail": "robots.txt not reachable (HTTP %s)" % status,
                "url": used or None, "sitemaps": [], "text": ""}
    groups = len(re.findall(r"(?im)^\s*user-agent\s*:", text))
    if groups == 0:
        return {"status": "WARN", "detail": "robots.txt reachable but no User-agent rule found",
                "url": used, "sitemaps": [], "text": text}
    sitemaps = re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", text)
    return {"status": "PASS", "detail": "%d User-agent rule(s), %d Sitemap line(s)"
            % (groups, len(sitemaps)), "url": used, "sitemaps": sitemaps, "text": text}


def check_bots(robots, timeout):
    text = robots.get("text") or ""
    if not text:
        return {"status": "WARN",
                "detail": "bot audit skipped: robots.txt not readable",
                "bots": {}, "allowed": 0}
    bots, allowed = {}, 0
    for bot in AI_BOTS:
        verdict, detail = agent_verdict(text, bot)
        bots[bot] = {"verdict": verdict, "detail": detail}
        if verdict in ("allowed", "unlisted"):
            allowed += 1
    return {"status": "PASS" if allowed == len(AI_BOTS) else "WARN",
            "detail": "%d/%d AI crawlers not blocked" % (allowed, len(AI_BOTS)),
            "bots": bots, "allowed": allowed}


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
    return {"status": "PASS", "detail": "valid %s, %d <loc> entrie(s)" % (tag, n),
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


def check_jsonld(base, timeout):
    status, text, used = http_get(base, timeout=timeout, accept_html=True)
    if status != 200:
        return {"status": "WARN", "detail": "target page not reachable (HTTP %s)" % status,
                "url": used or base, "blocks": 0, "valid": 0}
    blocks = re.findall(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        text, re.S | re.I)
    if not blocks:
        return {"status": "WARN", "detail": "no JSON-LD block on the target page",
                "url": used, "blocks": 0, "valid": 0}
    valid = 0
    for raw in blocks:
        try:
            json.loads(raw.strip() or "{}")
            valid += 1
        except ValueError:
            pass
    if valid == 0:
        return {"status": "WARN", "detail": "%d JSON-LD block(s) found, none parse as valid JSON" % len(blocks),
                "url": used, "blocks": len(blocks), "valid": 0}
    detail = "%d JSON-LD block(s), %d valid" % (len(blocks), valid)
    return {"status": "PASS" if valid == len(blocks) else "WARN",
            "detail": detail, "url": used, "blocks": len(blocks), "valid": valid}


def status_points(c):
    return {"PASS": 1.0, "WARN": 0.5}.get(c["status"], 0.0)


def run_check(base_url, timeout):
    base, origin = split_base(base_url)
    robots = check_robots(base, origin, timeout)
    sitemap = check_sitemap(robots, base, origin, timeout)
    llms = check_llms(base, origin, timeout)
    jsonld = check_jsonld(base, timeout)
    bots = check_bots(robots, timeout)
    robots.pop("text", None)

    blocking = [name for name, c in
                (("robots.txt", robots), ("sitemap.xml", sitemap), ("llms.txt", llms))
                if c["status"] == "FAIL"]

    score = round(
        status_points(robots) * SCORE_WEIGHTS["robots"]
        + status_points(sitemap) * SCORE_WEIGHTS["sitemap"]
        + status_points(llms) * SCORE_WEIGHTS["llms"]
        + status_points(jsonld) * SCORE_WEIGHTS["jsonld"]
        + (bots["allowed"] / float(len(AI_BOTS))) * SCORE_WEIGHTS["bots"])

    return {
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": base_url,
        "section_base": base,
        "origin": origin,
        "checks": {"robots.txt": robots, "sitemap.xml": sitemap, "llms.txt": llms,
                   "json-ld": jsonld, "ai-bots": bots},
        "blocking_errors": blocking,
        "score": score,
        "score_max": 100,
    }


def to_markdown(report):
    lines = [
        "# AI-crawler readiness report (v1.0.0)",
        "",
        "- Target: `%s`" % report["target"],
        "- Checked (UTC): %s" % report["checked_at_utc"],
        "- Score: **%d/100**" % report["score"],
    ]
    if report["blocking_errors"]:
        lines.append("- **Blocking errors:** %s" % ", ".join(report["blocking_errors"]))
    lines += ["",
              "| Check | Verdict | Detail | URL used |",
              "|---|---|---|---|"]
    for name, c in report["checks"].items():
        url = "`%s`" % c["url"] if c.get("url") else "n/a"
        lines.append("| %s | %s | %s | %s |" % (name, c["status"], c["detail"], url))
    if report["checks"]["ai-bots"].get("bots"):
        lines += ["", "| AI crawler | Verdict | Detail |", "|---|---|---|"]
        for bot, b in report["checks"]["ai-bots"]["bots"].items():
            lines.append("| %s | %s | %s |" % (bot, b["verdict"], b["detail"]))
    lines += ["",
              "Scope: presence / HTTP 200 / basic structure / AI-bot access / JSON-LD - not a full SEO audit.",
              "Generated by [llms-txt-aeo-checker](https://github.com/ectoplasma44-beep/llms-txt-aeo-checker) (AVE Ventures).",
              "",
              "Go further: EN full audit kit https://monindemnite.gumroad.com/l/ikfrid (EUR 29) - FR kit complet https://monindemnite.gumroad.com/l/aeo-self-audit-kit (EUR 29)."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check robots.txt / sitemap.xml / llms.txt / AI-bots / JSON-LD readiness")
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
    if args.strict and report["blocking_errors"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
