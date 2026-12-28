# Sourcebook

Turns a C or C++ source tree into a book: EPUB, HTML and Obsidian notes. Design, commands and limits: `SPEC.md`.

    python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
    .venv/bin/python -m sourcebook status --book shogo
    .venv/bin/python -m sourcebook render --book shogo     # -> sourcebook/build/shogo/out/

Needs pandoc and the two keys in `.env.example`. `sourcebook/build/` is not in git: back it up.
