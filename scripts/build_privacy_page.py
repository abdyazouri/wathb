#!/usr/bin/env python3
"""Builds the landing site's privacy page and account-deletion page from Markdown.

    python3 scripts/build_privacy_page.py [path/to/policy.md]

Writes two pages (see docs/operations/privacy-page.md):
  site/privacy/index.html         from docs/privacy-policy.md (or the path given)
  site/delete-account/index.html  from docs/delete-account.md, whose lines "{{policy: <lead>}}" are
                                  replaced by the policy's bullet that starts with "- **<lead>**"

The text is copied word for word: only the Markdown is turned into HTML (headings, paragraphs,
lists, bold, links, e-mail links). The script then reads each page back and refuses to write it
unless its text matches the Markdown exactly. The only text added to the policy is one line after
its deletion section that links to the deletion page; the check accounts for exactly that line.
It also stops when the page already on the site has a later date than the Markdown: the page was
then edited by hand, and a rebuild would bring the old policy back.
Header, footer, styles and scripts are taken from site/index.html, so the pages always match the
home page and open in the same language as it; rebuild them after changing those.

Expected Markdown layout (both files):
    # <page title, used for the browser tab>
    ## <Arabic heading>  … Arabic text, sections as "## " …
    ---
    ## <English heading> … English text, sections as "### " …
Only Python's standard library is needed.
"""
import html
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "privacy-policy.md")
DELETION = os.path.join(ROOT, "docs", "delete-account.md")
HOME = os.path.join(ROOT, "site", "index.html")
ARABIC_RUN = re.compile(r"([؀-ۿ][؀-ۿ ←]*[؀-ۿ])")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")

# The policy's deletion section: its headings get these ids. #delete-account is the public anchor
# for both languages; the small script below scrolls to whichever heading is showing.
DELETE_IDS = {"الاحتفاظ وحذف الحساب": "delete-account", "Retention and account deletion": "delete-account-en"}
# The line added to the policy page after that section (not part of the policy's Markdown).
POLICY_TO_DELETION = {"ar": "طريقة حذف الحساب: [صفحة حذف الحساب](../delete-account/).",
                      "en": "How to delete your account: [Delete your account](../delete-account/)."}

home = open(HOME, encoding="utf-8").read()


def read_md(path):
    """Returns (tab title, Arabic Markdown, English Markdown)."""
    md = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    title_line, rest = md.split("\n", 1)
    if not title_line.startswith("# "):
        sys.exit(f"{path}: the first line must be the page title: '# …'")
    parts = rest.split("\n---\n")
    if len(parts) != 2:
        sys.exit(f"{path}: expected exactly one '---' line between the Arabic and the English text.")
    return title_line[2:].strip(), parts[0], parts[1]


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = LINK.sub(r'<a href="\2">\1</a>', text)
    return re.sub(r"\b([\w.+-]+@[\w-]+\.[\w.]+\w)\b", r'<a href="mailto:\1">\1</a>', text)


def to_html(src, ids=None):
    """Markdown → HTML. The first heading becomes the page's h1, the others h2 (with an id from ids)."""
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
            anchor = (ids or {}).get(heading.group(2))
            id_attr = f' id="{anchor}"' if anchor else ""
            out.append(f"<{tag}{id_attr}>{inline(heading.group(2))}</{tag}>")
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


def english(src, ids=None):
    return ARABIC_RUN.sub(r'<bdi dir="rtl">\1</bdi>', to_html(src, ids))  # Arabic phrases read right to left


def plain(md):
    """The Markdown's text without its markup, as the check compares it."""
    text = re.sub(r"^(#{2,3} |- |\d+\. )", "", md, flags=re.M).replace("**", "")
    return LINK.sub(r"\1", text)


def page_text(page):
    articles = "".join(re.findall(r"<article[^>]*>(.*?)</article>", page, re.S))
    return html.unescape(re.sub(r"<[^>]+>", "", articles))


def compact(text):
    return re.sub(r"\s+", "", text)


def between(start, end):
    i = home.index(start)
    return home[i:home.index(end, i) + len(end)]


style = between("<style>", "</style>").replace("</style>", """
/* =========================================================
   PRIVACY POLICY / ACCOUNT DELETION
   ========================================================= */
.policy{background:var(--surface);padding-block:3.5rem 4.5rem}
.policy-body{max-width:760px}
.policy h1{font-size:clamp(1.6rem,3.6vw,2.3rem);font-weight:700;line-height:1.25;margin:0 0 .4rem;color:var(--fg)}
.policy-date{font-size:.85rem;color:var(--teal);font-weight:600;margin:0 0 1.8rem}
.policy h2{font-size:1.15rem;font-weight:700;color:var(--teal-text);margin:2.2rem 0 .7rem;
  padding-block-start:1.4rem;border-block-start:1px solid var(--border);scroll-margin-top:6.5rem}
.policy p{margin:0 0 .9rem;font-size:.97rem;line-height:1.8;color:var(--fg)}
.policy ul,.policy ol{margin:0 0 .9rem;padding-inline-start:1.4rem}
.policy ul{list-style:disc}
.policy ol{list-style:decimal}
html[lang="ar"] .policy ol{list-style:arabic-indic}
.policy li{margin-block:.35rem;font-size:.97rem;line-height:1.8;color:var(--fg)}
.policy li::marker{color:var(--teal)}
.policy strong{color:var(--teal-text)}
.policy a{color:var(--teal-text);text-underline-offset:2px}
.policy bdi{white-space:nowrap}  /* a short Arabic phrase in the English text never breaks mid-phrase */
</style>""")
header = between('<a class="skip"', "</header>")
footer = between("<!-- ═══════════════════════ FOOTER", "</footer>")
# The home page has two scripts: a small one in its head that picks the language before the first
# paint, and the page's own script at the end. These pages need both.
lang_script = between("<script>", "</script>")
script = home[home.rindex("<script>"):home.rindex("</script>") + len("</script>")]
if "documentElement.lang" not in lang_script or "function applyLang" not in script or lang_script == script:
    sys.exit("site/index.html changed: its language script (in the head) or its own script (at the end) "
             "was not found; update this script.")

ANCHOR_SCRIPT = """<script>
/* #delete-account is the deletion section's link in both languages: the Arabic heading carries the id,
   and when the page shows English, the English heading (#delete-account-en) is scrolled to instead. */
(function(){
  function go(){
    if(location.hash!=='#delete-account' && location.hash!=='#delete-account-en') return;
    var el = document.getElementById(document.documentElement.lang==='en' ? 'delete-account-en' : 'delete-account');
    if(el) el.scrollIntoView();
  }
  window.addEventListener('load', go);
  window.addEventListener('hashchange', go);
  document.querySelectorAll('.lang-btn').forEach(function(btn){ btn.addEventListener('click', go); });
})();
</script>
"""


def build(slug, title, description, source, ar_html, en_html, extra_script=""):
    page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="description" content="{html.escape(description)}">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:type" content="website">
<meta property="og:locale" content="ar_PS">
<meta property="og:locale:alternate" content="en_US">
<link rel="icon" href="../assets/brand/favicon.ico" sizes="any">
<link rel="icon" href="../assets/brand/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="../assets/brand/apple-touch-icon.png">
<link rel="manifest" href="../assets/brand/site.webmanifest">
<meta name="theme-color" content="#006D6B">
{lang_script}
<link rel="stylesheet" href="../assets/fonts/fonts.css">
<title>{html.escape(title)}</title>
{style}
</head>
<body>

{header}

<!-- ═══════════════════════ MAIN ═══════════════════════════ -->
<!-- Generated by scripts/build_privacy_page.py from {source}. Edit the Markdown, not this file. -->
<main id="main">
<section class="policy" aria-labelledby="policy-h">
  <div class="container policy-body">
    <article class="ar" lang="ar" dir="rtl">
{ar_html.replace("<h1>", '<h1 id="policy-h">', 1)}
    </article>
    <article class="en" lang="en" dir="ltr">
{en_html}
    </article>
  </div>
</section>
</main>

{footer}

{script}
{extra_script}</body>
</html>
"""
    # Paths from /<slug>/: assets one level up, the logo and "Get the app" go to the home page, footer
    # links to the other page go up a level, and the footer link to this page points here.
    for old, new in [('src="assets/', 'src="../assets/'),
                     ('url(assets/', 'url(../assets/'),
                     ('<a class="site-logo" href="#"', '<a class="site-logo" href="../"'),
                     ('<a class="get-app" href="#app"', '<a class="get-app" href="../#app"'),
                     ('<a class="footer-logo" href="#"', '<a class="footer-logo" href="../"'),
                     *[(f'<a class="footer-link" href="{s}/">',
                        f'<a class="footer-link" href="./" aria-current="page">' if s == slug
                        else f'<a class="footer-link" href="../{s}/">')
                       for s in ("privacy", "delete-account")]]:
        if old not in page:
            sys.exit(f"site/index.html changed: '{old}' not found; update this script.")
        page = page.replace(old, new)
    return page


def write(slug, page, source, checked):
    out = os.path.join(ROOT, "site", slug, "index.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {os.path.relpath(out, ROOT)} from {source}; text matches the Markdown ({checked} characters).")


def rel(path):
    return os.path.relpath(path, ROOT)


def policy_date(text):
    """The date on the "Last updated: 21 December 2026." line, or None."""
    m = re.search(r"Last updated: (\d{1,2} \w+ \d{4})", text)
    return datetime.strptime(m.group(1), "%d %B %Y") if m else None


# ── /privacy/ ─────────────────────────────────────────────────────────────
policy_title, policy_ar, policy_en = read_md(POLICY)
published_path = os.path.join(ROOT, "site", "privacy", "index.html")
published = policy_date(open(published_path, encoding="utf-8").read()) if os.path.exists(published_path) else None
if published and (policy_date(policy_en) or datetime.min) < published:
    sys.exit(f"The policy on the site is dated {published:%d %B %Y}, later than {rel(POLICY)}. Bring the Markdown "
             "up to date with the page first; nothing was written.")
ar_html, en_html = to_html(policy_ar, DELETE_IDS), english(policy_en, DELETE_IDS)
added = {}
for lang, text in (("ar", ar_html), ("en", en_html)):
    anchor = DELETE_IDS["الاحتفاظ وحذف الحساب" if lang == "ar" else "Retention and account deletion"]
    start = text.find(f'<h2 id="{anchor}">')
    if start < 0:
        sys.exit(f"The policy's deletion heading (id {anchor}) was not found; update DELETE_IDS in this script.")
    end = text.find("<h2", start + 1)
    end = len(text) if end < 0 else end
    added[lang] = to_html("## x\n" + POLICY_TO_DELETION[lang]).split("\n", 1)[1] + "\n"
    text = text[:end] + added[lang] + text[end:]
    if lang == "ar":
        ar_html = text
    else:
        en_html = text
privacy = build("privacy", policy_title,
                "سياسة الخصوصية لتطبيق وَثْب: ما نجمعه من بيانات، ولماذا، ومن يراه، وكيف تتحكم فيه. "
                "| Wathb privacy policy: what data we collect, why, who sees it, and how you control it.",
                rel(POLICY), ar_html, en_html, ANCHOR_SCRIPT)

# The page's text must be the Markdown's text, character for character (spacing aside),
# once the one added line per language is taken out.
checked_page = privacy
for line in added.values():
    if checked_page.count(line) != 1:
        sys.exit("The line linking to the deletion page is not on the privacy page exactly once; nothing was written.")
    checked_page = checked_page.replace(line, "")
privacy_text = compact(page_text(checked_page))
if compact(plain(policy_ar + "\n" + policy_en)) != privacy_text:
    sys.exit("The built privacy page's text differs from the Markdown; nothing was written.")

# ── /delete-account/ ──────────────────────────────────────────────────────
deletion_title, deletion_ar, deletion_en = read_md(DELETION)


def from_policy(md, policy_md, which):
    """Replaces each "{{policy: <lead>}}" line with the policy bullet that starts "- **<lead>**", unchanged."""
    def pick(m):
        lead = m.group(1).strip()
        found = [l for l in policy_md.split("\n") if l.startswith(f"- **{lead}**")]
        if len(found) != 1:
            sys.exit(f"{rel(DELETION)}: the {which} policy has {len(found)} bullets starting "
                     f"'- **{lead}**' (need exactly 1); nothing was written.")
        return found[0]
    return re.sub(r"^\{\{policy:(.+?)\}\}$", pick, md, flags=re.M)


deletion_ar = from_policy(deletion_ar, policy_ar, "Arabic")
deletion_en = from_policy(deletion_en, policy_en, "English")
if "{{" in deletion_ar + deletion_en:
    sys.exit(f"{rel(DELETION)}: a '{{{{policy: …}}}}' line was not recognised; it must stand on its own line.")
deletion = build("delete-account", deletion_title,
                 "كيف تحذف حسابك في تطبيق وَثْب، وما يُحذف وما يبقى. "
                 "| How to delete your account in the Wathb app, and what is deleted and what is kept.",
                 f"{rel(DELETION)} and {rel(POLICY)}", to_html(deletion_ar), english(deletion_en))
deletion_text = compact(page_text(deletion))
if compact(plain(deletion_ar + "\n" + deletion_en)) != deletion_text:
    sys.exit("The built deletion page's text differs from the Markdown; nothing was written.")
# The copied bullets must read exactly as in the policy (they come from it, so this guards the build).
for bullet in re.findall(r"^- .+$", deletion_ar + "\n" + deletion_en, re.M):
    if bullet not in policy_ar + policy_en or compact(plain(bullet)) not in deletion_text:
        sys.exit("A copied policy bullet does not match the policy word for word; nothing was written.")

write("privacy", privacy, rel(POLICY), len(privacy_text))
write("delete-account", deletion, f"{rel(DELETION)} + {rel(POLICY)}", len(deletion_text))
