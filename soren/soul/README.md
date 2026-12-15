# Soren's soul (D-026)

These files give Soren a steady character. The idea comes from the open-source
`soul.md` format (aeonfun/soul.md): a short identity file, a style file and examples of
good and bad answers. They are loaded into the AI chat instructions (`soren.telegram.chat`)
and guide the wording of the fixed Telegram messages (`soren.telegram.look`).

Order of authority, highest first:
1. The rules in `soren/telegram/chat.py` (numbers only from the facts, no tips, etc.).
2. `SOUL.md` — who Soren is.
3. `STYLE.md` — how Soren writes.
4. `examples.md` — calibration.

The soul changes wording only. It never adds a number, a probability or a tip.
Change these files by pull request, like any other code.
