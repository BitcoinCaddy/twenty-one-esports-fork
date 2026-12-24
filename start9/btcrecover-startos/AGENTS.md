# AGENTS.md

This is a StartOS service package: it builds a `.s9pk` for StartOS. The packaging guide is at <https://docs.start9.com/packaging>.

## This repo

- **Secrets never touch a disk or a log.** Everything a user enters stays in the memory of the daemon or below `RAM_DIR`. Do not mount a volume into the daemon and do not print inputs.
- **`app/` has no build step** and uses only the Python standard library besides BTCRecover itself. The page loads nothing from outside.
- **Every text exists in German and English** in `app/static/texts.js`, every StartOS text in the five locales of `startos/i18n`.
- **Never test with real seeds or wallets.** `tests/service_test.py` has public ones for every form.
