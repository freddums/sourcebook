# Sourcebook

Turns a C or C++ codebase into a book that explains how it works, function by function. Give it a link or a folder;
get an EPUB (light and dark), a one-file web page and linked Obsidian notes.

    sourcebook new https://github.com/benhoyt/inih     # designs the chapters, prints the outline and the price
    sourcebook make inih                               # writes, fact-checks and renders the book

Quoted code is copied from the source by line number, never retyped by a model. Every paragraph about a function is
checked against that function before it is kept.

## Setup

Needs Python 3.11+, git, [pandoc](https://pandoc.org/installing.html) 3+, and a [DeepInfra](https://deepinfra.com) API key.

    git clone https://github.com/freddums/sourcebook && cd sourcebook
    python3 -m venv .venv && source .venv/bin/activate
    pip install -e .
    cp .env.example .env                               # then paste your key into .env

## New book

`new` takes a git link, a GitHub or GitLab link to a folder inside a repo, or a path on your machine. It writes two files
you can edit before paying for any prose:

- `books/<name>/book.yaml`: title, chapters, folders to skip
- `books/<name>/plan.yaml`: which functions each chapter explains, their headings, and runners-up to swap in

`new --make` skips the pause and goes straight to a finished book. If a run stops halfway, run the same command again:
finished work is kept and not paid for twice.

Books land in `build/<name>/out/`. `make --vault PATH` also writes the notes into an Obsidian vault.

## Cost

Measured December 2026: about $0.04 per section, usually 4 sections per chapter, plus about $0.0002 per function for
labeling. A 28-function library cost under $0.50 and took under two minutes. `new` asks before spending over $1 on labeling.

## Know before you use it

- **Your code leaves your machine.** Function source goes to the model providers set in `sourcebook/defaults.yaml`.
- **Licences are yours to check.** Books quote the source, and the Obsidian notes contain whole functions. That is fine for
  most open source with attribution, and not for proprietary code you plan to share.
- **Read the intros and closings.** The fact check covers sections about a function; intros and closings get lighter checks.
- C and C++ only. Other languages are refused.
- `build/` is not in git. It holds your finished chapters: back it up.

`sourcebook --help` lists the single steps. Design notes: `SPEC.md`. Tests: `pip install -e '.[dev]' && pytest`.

## Licence and credit

[MIT](LICENSE), copyright Fred McCoy. Copies and modified versions of this software must keep the copyright notice.
Books carry a credit line on the last page (`credit` in `sourcebook/defaults.yaml`). Please keep it in books you publish.
