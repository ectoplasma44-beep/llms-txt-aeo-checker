# llms-txt-aeo-checker

Tiny, dependency-free Python checker that audits whether a site is readable by AI
assistants at the most basic level: **robots.txt**, **sitemap.xml** and **llms.txt**.

AI assistants (ChatGPT, Perplexity, Claude, Gemini...) increasingly read, cite and
summarize web content directly. The first step of "Answer Engine Optimization" (AEO)
is not a trick - it is making sure machines can actually fetch and understand your
site. This tool checks the three files that matter, in one command.

## What it checks

| File | Verdict logic |
|---|---|
| `robots.txt` | reachable at the section base (falls back to origin root), HTTP 200, has `User-agent` rules; also collects `Sitemap:` lines |
| `sitemap.xml` | from robots.txt `Sitemap:` lines when available, else near the base; valid XML `<urlset>`/`<sitemapindex>` with `<loc>` entries |
| `llms.txt` | reachable at the section base (falls back to origin root), HTTP 200, non-empty, structured (H1 heading and/or Markdown links) |

Each verdict is `PASS` / `WARN` / `FAIL` with a plain-English detail and the exact
URL that answered, so a FAIL tells you precisely what is missing and where.

## Usage

Python 3.9+ standard library only - nothing to install.

```bash
# audit a site root
python llms_aeo_checker.py https://example.com/

# audit a page inside a section of a larger site (files are searched near the page)
python llms_aeo_checker.py https://example.com/blog/some-post.html

# save JSON and Markdown reports to files
python llms_aeo_checker.py https://example.com --json report.json --md report.md

# non-zero exit code when a check FAILs (useful in CI)
python llms_aeo_checker.py https://example.com --strict
```


## v1.0.0 (2026-12-09)

- **AI-bot audit**: the 8 major AI crawlers in robots.txt (GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended, Applebot-Extended, CCBot, Bytespider) -> allowed / blocked / unlisted per bot.
- **JSON-LD check**: the target page must embed at least one valid `application/ld+json` block.
- **Score /100**: weighted (robots 15, sitemap 10, llms.txt 25, JSON-LD 20, bot access 30) + explicit blocking-errors list. `--strict` exits 2 when any blocking error exists.
## Real example

Output of a real run against our own documentation site (2026-12-09, UTC):

```
# AI-crawler readiness report

- Target: https://ectoplasma44-beep.github.io/ave-site/
- Score: 3/3 PASS

| Check       | Verdict | Detail                                    | URL used                                              |
|-------------|---------|-------------------------------------------|-------------------------------------------------------|
| robots.txt  | PASS    | 1 User-agent rule(s), 1 Sitemap line(s)   | https://ectoplasma44-beep.github.io/ave-site/robots.txt |
| sitemap.xml | PASS    | valid <urlset> with 11 <loc> entr(y|ies)  | https://ectoplasma44-beep.github.io/ave-site/sitemap.xml |
| llms.txt    | PASS    | 1651 chars, H1=yes, 7 Markdown link(s)    | https://ectoplasma44-beep.github.io/ave-site/llms.txt  |
```

Full machine-readable outputs: [`examples/report-ave-site.json`](examples/report-ave-site.json),
[`examples/report-ave-site.md`](examples/report-ave-site.md), and the same audit run on a
page URL instead of the root: [`examples/report-calculateur.json`](examples/report-calculateur.json).

## Honesty notes

- The scope is deliberately small: presence / HTTP 200 / basic structure. This is not
  a full SEO audit and it makes no ranking or traffic claim.
- The example above is a real run against our own public site, not a mock.
- The only network activity is plain HTTP GETs to the URL you pass and the candidate
  robots.txt / sitemap.xml / llms.txt files for it. No telemetry, no third-party calls.

## Why we built it

This is the open-source companion of our data-backed guide
["How to be cited by ChatGPT - 245 real answers analyzed"](https://ectoplasma44-beep.github.io/ave-site/etre-cite-par-chatgpt.html)
and other public resources from AVE Ventures' AEO research.

## Links (AVE Ventures)

Guides and free tools (public, no signup):

- Guide (EN): [How to be cited by ChatGPT - 245 real AI answers](https://ectoplasma44-beep.github.io/ave-site/etre-cite-par-chatgpt.html)
- Guide (FR): [Rupture de la periode d'essai - sources officielles](https://ectoplasma44-beep.github.io/ave-site/rupture-periode-essai-fr.html)
- Free tool (FR): [Calculateur de preavis de fin de periode d'essai](https://ectoplasma44-beep.github.io/ave-site/calculateur-preavis-fr.html)
- Pricing transparency (EN): [What an AI visibility audit costs](https://ectoplasma44-beep.github.io/ave-site/audit-visibilite-ia-prix.html)

If you prefer the done-for-you version (paid products, same site we publish these
guides on):

- [AI Visibility Benchmark by Category - EUR 29](https://monindemnite.gumroad.com/l/ikfrid)
- [AEO Self-Audit Kit (FR) - EUR 29](https://monindemnite.gumroad.com/l/aeo-self-audit-kit)

## License

[MIT](LICENSE) - (c) 2026 AVE Ventures

## Go further

- EN: **AI Visibility Benchmark by Category (v1)** - 245 real scored AI answers across engines, agency ranking, method chapter: https://monindemnite.gumroad.com/l/ikfrid (EUR 29)
- FR: **AEO Self-Audit Kit** - la methode complete d'auto-audit (25 questions, scoring, 13 correctifs): https://monindemnite.gumroad.com/l/aeo-self-audit-kit (EUR 29)