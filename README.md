# llms-txt-aeo-checker (v1.0.0)

Tiny, dependency-free Python checker that audits whether a site is readable by AI
assistants: **robots.txt**, the **policy for 8 known AI crawlers**, **sitemap.xml**,
**llms.txt** and **JSON-LD** structured data - with a 0-100 score.

AI assistants (ChatGPT, Perplexity, Claude, Gemini...) increasingly read, cite and
summarize web content directly. The first step of "Answer Engine Optimization" (AEO)
is not a trick - it is making sure machines can actually fetch and understand your
site. This tool checks the five things that matter, in one command.

## What it checks

| Check | Verdict logic |
|---|---|
| `robots.txt` | reachable at the section base (falls back to origin root), HTTP 200, has `User-agent` rules; collects `Sitemap:` lines |
| AI bots policy | explicit per-bot rules for GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended, Applebot-Extended, CCBot, Bytespider (`allowed` / `disallowed` / `not mentioned`) |
| `sitemap.xml` | from robots.txt `Sitemap:` lines when available, else near the base; valid XML `<urlset>`/`<sitemapindex>` with `<loc>` entries |
| `llms.txt` | reachable, HTTP 200, non-empty, structured (H1 heading and/or Markdown links) |
| `json-ld` | target page (or `index.html`) has parseable `application/ld+json` blocks |

Each verdict is `PASS` / `WARN` / `FAIL` with a plain-English detail and the exact
URL that answered, so a FAIL tells you precisely what is missing and where.
The report ends with a **score /100** and a list of **blocking errors**.
Score weights: robots 15 + AI-bots policy 20 + sitemap 15 + llms.txt 20 + JSON-LD 10
+ completeness 20.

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

## Real examples

Output of real runs (2026-12-09, UTC):

```
# AI-crawler readiness report

- Target: https://ectoplasma44-beep.github.io/ave-site/etre-cite-par-chatgpt.html
- Score: 74/100

| Check      | Verdict | Detail                                    | URL used                                              |
|------------|---------|-------------------------------------------|-------------------------------------------------------|
| robots.txt | PASS    | 1 User-agent rule(s), 1 Sitemap line(s)   | .../ave-site/robots.txt                               |
| sitemap.xml| PASS    | valid <urlset> with 12 <loc> entr(y|ies)  | .../ave-site/sitemap.xml                              |
| llms.txt   | PASS    | 2145 chars, H1=yes, 9 Markdown link(s)    | .../ave-site/llms.txt                                 |
| json-ld    | WARN    | page reachable but no ld+json block found | .../ave-site/etre-cite-par-chatgpt.html               |
```

A site with none of the files scores 4/100 with 4 blocking errors
(`examples/report-example.md`); a real-world site without llms.txt scored 19/100
(`examples/report-python.md`). Full machine-readable outputs: [`examples/`](examples/).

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
