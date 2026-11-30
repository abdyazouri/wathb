# Privacy policy page (`/privacy`)

The policy lives in **`docs/privacy-policy.md`** (Arabic first, then English). The page
https://wathb.quotefather.com/privacy is built from it; never edit `site/privacy/index.html` by hand.

## Updating the policy

1. Edit `docs/privacy-policy.md`, and change the «آخر تحديث» / "Last updated" date in both languages.
2. Build the page:
   ```bash
   python3 scripts/build_privacy_page.py
   ```
   It writes `site/privacy/index.html` and checks that the page's text matches the Markdown exactly
   (otherwise it writes nothing). Only Python's standard library is needed.
3. Commit both files and push to `main`. GitHub Pages deploys `site/` in about a minute.

Keep the Markdown's layout: line 1 `# <tab title>`, then the Arabic policy (`##` headings), a line with
`---`, then the English policy (`###` sections). Bold (`**…**`), bullet and numbered lists, and e-mail
addresses (made clickable) are supported.

The page reuses the home page's header, footer, styles and script, taken from `site/index.html` at
build time. **After changing the home page's header or footer, rebuild the privacy page** so they stay
the same. If the script stops with "site/index.html changed", update the replacements at the end of
`scripts/build_privacy_page.py`.

If the change is significant, the policy says users are told in the app. The app's own sign-up
consent text is separate (`backend/accounts/consent.py`); see the note in `docs/ROADMAP.md`.
