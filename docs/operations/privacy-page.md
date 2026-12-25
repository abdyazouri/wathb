# Privacy policy page (`/privacy`) and account-deletion page (`/delete-account`)

Both pages are built by one script from Markdown; never edit `site/privacy/index.html` or
`site/delete-account/index.html` by hand.

| Page | URL | Source |
|---|---|---|
| Privacy policy | https://wathb.quotefather.com/privacy/ | `docs/privacy-policy.md` |
| Delete your account | https://wathb.quotefather.com/delete-account/ | `docs/delete-account.md` + bullets from `docs/privacy-policy.md` |

## Rebuilding

```bash
python3 scripts/build_privacy_page.py
```

It writes both pages and checks that each page's text matches its Markdown exactly (otherwise it
writes nothing). Only Python's standard library is needed. Commit the Markdown and both HTML files and
push to `main`; GitHub Pages deploys `site/` in about a minute.

**Rebuild after any change to `docs/privacy-policy.md`, `docs/delete-account.md`, or the home page's
header, footer, styles or scripts** (`site/index.html`): both pages reuse those, taken at build time.
That includes the small script in the home page's head that picks the language, so all three pages open
in the same language for the same visitor. If the script stops with "site/index.html changed", update
the replacements in `build()` in `scripts/build_privacy_page.py`.

If it stops with "The policy on the site is dated …", the policy was edited in the HTML and the
Markdown is older. Copy the page's text into the Markdown first, or the rebuild would bring the old
policy back.

## Updating the policy

1. Edit `docs/privacy-policy.md`, and change the «آخر تحديث» / "Last updated" date in both languages.
2. Rebuild (above). The deletion page picks up the new wording of the bullets it copies.

Keep the Markdown's layout: line 1 `# <tab title>`, then the Arabic policy (`##` headings), a line with
`---`, then the English policy (`###` sections). Bold (`**…**`), links (`[text](url)`), bullet and
numbered lists, and e-mail addresses (made clickable) are supported.

The policy page gets two things that are not in the Markdown, both added by the script:

- **Anchor `#delete-account`.** The heading «الاحتفاظ وحذف الحساب» has `id="delete-account"` and
  "Retention and account deletion" has `id="delete-account-en"`. A small script on the page scrolls
  to whichever heading is showing, so https://wathb.quotefather.com/privacy/#delete-account works in
  both languages. If either heading is renamed, update `DELETE_IDS` in the script (it stops otherwise).
- **A link to the deletion page** after that section («طريقة حذف الحساب: صفحة حذف الحساب» /
  "How to delete your account: Delete your account"), set in `POLICY_TO_DELETION`. The text check
  leaves out exactly this line.

## The deletion page

This is the public account-deletion URL (for example for Google Play's data-deletion requirement).
`docs/delete-account.md` holds only its own short text: the title, the intro, the email alternative
(abd@quotefather.com, with the registered phone number; answered within 30 days) and the link to the
policy. The rules themselves are copied from the policy's deletion section, word for word, through
lines like:

```
{{policy: عند الحذف}}
```

Each such line is replaced by the one policy bullet in the same language that starts with
`- **عند الحذف**`. If there is not exactly one, the script stops and writes nothing, so a reworded or
renamed bullet in the policy cannot silently drop out of the deletion page; update the lead phrase in
`docs/delete-account.md` to match. The page currently copies «تحذف حسابك», «عند الحذف» and
«تبقى سجلات أيام العمل والأجور», and "Delete your account", "On deletion" and
"Work-day and wage records remain".

If the in-app path («حسابي ← حذف حسابي») or the email process changes, update the policy and/or
`docs/delete-account.md`, then rebuild.

## Footer

The home page footer links to both pages (`privacy/`, `delete-account/`). On the generated pages the
script rewrites those links to `../privacy/` / `../delete-account/`, and the link to the page itself
to `./` with `aria-current="page"`.

If the change is significant, the policy says users are told in the app. The app's own sign-up
consent text is separate (`backend/accounts/consent.py`); see the note in `docs/ROADMAP.md`.
