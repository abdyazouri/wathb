#!/usr/bin/env python3
"""Builds the landing site's privacy page, site/privacy/index.html, from the policy in Markdown.

    python3 scripts/build_privacy_page.py [path/to/policy.md]

The source defaults to docs/privacy-policy.md. See docs/operations/privacy-page.md.

The policy text is copied word for word: only the Markdown is turned into HTML (headings,
paragraphs, lists, bold, e-mail links). The script then reads the page back and refuses to keep it
unless its text matches the Markdown exactly. Header, footer, styles and script are taken from
site/index.html, so the page always matches the home page; rebuild it after changing those.

Expected Markdown layout:
    # <page title, used for the browser tab>
    ## <Arabic heading>  … Arabic policy, sections as "## " …
    ---
    ## <English heading> … English policy, sections as "### " …
Only Python's standard library is needed.
"""
import html
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "privacy-policy.md")
HOME = os.path.join(ROOT, "site", "index.html")
OUT = os.path.join(ROOT, "site", "privacy", "index.html")
ARABIC_RUN = re.compile(r"([؀-ۿ][؀-ۿ ←]*[؀-ۿ])")

md = open(SOURCE, encoding="utf-8").read().replace("\r\n", "\n")
home = open(HOME, encoding="utf-8").read()

title_line, rest = md.split("\n", 1)
if not title_line.startswith("# "):
    sys.exit("The first line must be the page title: '# …'")
doc_title = title_line[2:].strip()
parts = rest.split("\n---\n")
if len(parts) != 2:
    sys.exit("Expected exactly one '---' line between the Arabic and the English policy.")
ar_md, en_md = parts


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"\b([\w.+-]+@[\w-]+\.[\w.]+\w)\b", r'<a href="mailto:\1">\1</a>', text)


def to_html(src):
    """Markdown → HTML. The first heading becomes the page's h1, the others h2."""
    out, items, kind, first = [], [], None, True

    def flush():
        nonlocal items, kind
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{inline(i)}</li>" for i in items) + f"</{kind}>")
        items, kind = [], None

    for line in src.strip().split("\n"):
        line = line.rstrip()
        if not line:
            flush()
            continue
        heading = re.match(r"^(#{2,3}) (.+)$", line)
        if heading:
            flush()
            tag = "h1" if first else "h2"
            first = False
            out.append(f"<{tag}>{inline(heading.group(2))}</{tag}>")
            continue
        item = re.match(r"^(- |\d+\. )(.+)$", line)
        if item:
            k = "ul" if item.group(1) == "- " else "ol"
            if kind and kind != k:
                flush()
            kind = k
            items.append(item.group(2))
            continue
        flush()
        cls = ' class="policy-date"' if line.startswith(("آخر تحديث", "Last updated")) else ""
        out.append(f"<p{cls}>{inline(line)}</p>")
    flush()
    return "\n".join(out)


def between(start, end):
    i = home.index(start)
    return home[i:home.index(end, i) + len(end)]


style = between("<style>", "</style>").replace("</style>", """
/* =========================================================
   PRIVACY POLICY
   ========================================================= */
.policy{background:var(--surface);padding-block:3.5rem 4.5rem}
.policy-body{max-width:760px}
.policy h1{font-size:clamp(1.6rem,3.6vw,2.3rem);font-weight:700;line-height:1.25;margin:0 0 .4rem;color:var(--fg)}
.policy-date{font-size:.85rem;color:var(--teal);font-weight:600;margin:0 0 1.8rem}
.policy h2{font-size:1.15rem;font-weight:700;color:var(--teal-text);margin:2.2rem 0 .7rem;
  padding-block-start:1.4rem;border-block-start:1px solid var(--border)}
.policy p{margin:0 0 .9rem;font-size:.97rem;line-height:1.8;color:var(--fg)}
.policy ul,.policy ol{margin:0 0 .9rem;padding-inline-start:1.4rem}
.policy ul{list-style:disc}
.policy ol{list-style:decimal}
html[lang="ar"] .policy ol{list-style:arabic-indic}
.policy li{margin-block:.35rem;font-size:.97rem;line-height:1.8;color:var(--fg)}
.policy li::marker{color:var(--teal)}
.policy strong{color:var(--teal-text)}
.policy a{color:var(--teal-text);text-underline-offset:2px}
</style>""")
header = between('<a class="skip"', "</header>")
footer = between("<!-- ═══════════════════════ FOOTER", "</footer>")
script = between("<script>", "</script>")
ar_html = to_html(ar_md).replace("<h1>", '<h1 id="policy-h">', 1)
en_html = ARABIC_RUN.sub(r'<bdi dir="rtl">\1</bdi>', to_html(en_md))  # Arabic phrases read right to left

page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="description" content="سياسة الخصوصية لتطبيق وَثْب: ما نجمعه من بيانات، ولماذا، ومن يراه، وكيف تتحكم فيه. | Wathb privacy policy: what data we collect, why, who sees it, and how you control it.">
<meta property="og:title" content="{html.escape(doc_title)}">
<meta property="og:type" content="website">
<meta property="og:locale" content="ar_PS">
<meta property="og:locale:alternate" content="en_US">
<link rel="icon" href="../assets/brand/favicon.ico" sizes="any">
<link rel="icon" href="../assets/brand/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="../assets/brand/apple-touch-icon.png">
<link rel="manifest" href="../assets/brand/site.webmanifest">
<meta name="theme-color" content="#006D6B">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@300;400;600;700&family=IBM+Plex+Sans:ital,wght@0,300;0,400;0,600;0,700;1,400&display=swap">
<title>{html.escape(doc_title)}</title>
{style}
</head>
<body>

{header}

<!-- ═══════════════════════ MAIN ═══════════════════════════ -->
<!-- Generated by scripts/build_privacy_page.py from docs/privacy-policy.md. Edit the Markdown, not this file. -->
<main id="main">
<section class="policy" aria-labelledby="policy-h">
  <div class="container policy-body">
    <article class="ar" lang="ar" dir="rtl">
{ar_html}
    </article>
    <article class="en" lang="en" dir="ltr">
{en_html}
    </article>
  </div>
</section>
</main>

{footer}

{script}
</body>
</html>
"""
# Paths from /privacy/: assets one level up, the logo goes home, the footer link is this page.
for old, new in [('src="assets/', 'src="../assets/'),
                 ('<a class="site-logo" href="#"', '<a class="site-logo" href="../"'),
                 ('<a class="footer-logo" href="#"', '<a class="footer-logo" href="../"'),
                 ('<a class="footer-link" href="privacy/">', '<a class="footer-link" href="./" aria-current="page">')]:
    if old not in page:
        sys.exit(f"site/index.html changed: '{old}' not found; update this script.")
    page = page.replace(old, new)

# The page's text must be the Markdown's text, character for character (spacing aside).
md_text = re.sub(r"^(#{2,3} |- |\d+\. )", "", ar_md + "\n" + en_md, flags=re.M).replace("**", "")
page_text = html.unescape(re.sub(r"<[^>]+>", "", "".join(re.findall(r"<article[^>]*>(.*?)</article>", page, re.S))))
compact = re.sub(r"\s+", "", page_text)
if re.sub(r"\s+", "", md_text) != compact:
    sys.exit("The built page's text differs from the Markdown; nothing was written.")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    f.write(page)
print(f"Wrote {os.path.relpath(OUT, ROOT)} from {os.path.relpath(SOURCE, ROOT)}; "
      f"text matches the Markdown ({len(compact)} characters).")
