# Sourcebook

Source tree in; EPUB, HTML and Obsidian notes out. Replaces `shogo_parser.py`, `shogo_chapter_gen.py`, `shogo_epub.py`.
Started as a branch of `personal-wiki`; moved here 2026-12-28. `clients.py` is a copy of that project's `eval/clients.py`.

## What was wrong (measured 2026-12-28 on shogosrc)

| Old behavior | Effect | New behavior |
| --- | --- | --- |
| Parser capped at 200 files | 200 of 526 files, 1,008 of 3,146 functions seen | No cap: 3,778 functions |
| Subsystem = keyword substring | "Main" matches `ai`; 15/40 on a hand-labeled random sample | Decision model: mammoth-1 37/40, Nemotron 35/40 |
| Parser output unused by the writer | Chapters hand-written in Python | `plan.yaml`, generated then edited |
| Missing function replaced by a placeholder comment | 4 shipped sections had no source; 3 are the model telling the reader so | Unresolved function stops the plan |
| Headings and functions paired by position | All 5 `entities` headings off by one | Heading and function are one record |
| Writer retypes code in markdown | Needs verbatim check, fence balancing, heading stripping | Writer returns line numbers; code is copied from source |
| Truncated prose trimmed at build | Paid text lost silently | `length` finish = retry with a larger cap |
| API failure text returned as prose | Error string can reach the book | Failure raises; finished sections stay cached |
| No cache | Each fix cost a full paid rerun | Cached per call by input hash |
| One output per run | Obsidian/HTML impossible without rework | All formats from one structured draft |

## Flow

    extract -> classify -> plan -> (edit plan.yaml) -> write + gate -> render
    free       cheap       free     by hand            paid            free

One-way. Labels never read drafts. Renderers never call a model.
Rendering costs seconds, so every build writes all formats.

## Files

    sourcebook/
      clients.py    decision models; config.py reads keys from .env
      model.py      shared dataclasses, JSON I/O, paths, book config   (contract)
      extract.py    tree-sitter -> units.jsonl
      classify.py   decision model -> labels.jsonl; `evaluate()`
      plan.py       labels + pins -> plan.yaml
      write.py      LLM -> drafts/<chapter>.json
      gate.py       checks a drafted section
      legacy.py     old shogo_ch_*.md -> drafts (keeps prose already paid for)
      render.py     drafts -> epub (light, dark), html, obsidian
      assets.py     cover SVG, themes, CSS
      cli.py        `python -m sourcebook <step> --book shogo`
      books/<key>/  book.yaml (config), plan.yaml, labels_check.json (optional); shogo, cjson
      build/<key>/  gitignored: units, labels, cache, drafts, out/

`build/` holds third-party source and quotes from it. Never committed, never pushed.

## Labels (decision model, one request per function, all questions together)

subsystem (choice), role (choice), teach (score), period (noul). Defined in book.yaml, versioned.
State: name, file, class, called names, code (clipped). Functions under `min_loc` lines are not sent.
Confidence = P(chosen), via `clients.decide`. Row stores model, question version, unit hash; same key = skip.

## Plan

Pinned functions first, in order. Remaining slots filled by: subsystem match with confidence >= 0.5,
ranked by teach score, role `logic`/`messages` preferred, at most 2 per class, no function used twice.
Runners-up (best functions not used) are listed under `alternates` for hand swaps. Unresolved pin = error naming close matches.

## Writer

Section call input: numbered source, signatures of called functions that are in the repo, callers, chapter outline.
Output (JSON schema): `blocks: [{type: prose, text} | {type: code, start, end}]`. Line numbers only, never code.
Sections run in parallel. Intro and closing are written after, from the accepted sections.
The synthesis chapter is written last, from the other chapters' text.

## Gate

Hard checks: valid JSON; line ranges inside the unit, 1-3 lines, not blank; no headings, fences or bullets in prose;
prose ends on a sentence; backticked identifiers exist in the source tree.
Soft check: decision model answers "does the code shown prove any of this false?"; shown code, callers, callee signatures.
37/37 accurate paragraphs pass, 9/10 with one altered fact fail (small sample). Sections about a function only:
intros, closings and the synthesis chapter get the hard checks, so read those yourself, numbers above all.
A failed section is redrafted once with the reasons. Blocks still failing are dropped and logged.

## Render

One draft -> all formats.
- epub: light and dark. pandoc, chapters-only ToC, no highlighting, existing cover and CSS.
- html: one self-contained file, sidebar ToC, light/dark, links to section anchors.
- obsidian: index, one note per chapter, one per featured function, one per class; wikilinks from the call graph.
  Default target is `build/`. Writes to a vault only with `--vault PATH`, inside its own subfolder.

## Use

    .venv/bin/python -m sourcebook extract            # free
    .venv/bin/python -m sourcebook classify           # $0.27 for 2,609 functions, ~25 min (100k tokens/min cap); rerun to retry failures
    .venv/bin/python -m sourcebook evaluate           # vs labels_check.json
    .venv/bin/python -m sourcebook plan [--force]     # then edit plan.yaml: swap in alternates, fix headings
    .venv/bin/python -m sourcebook write --missing    # only planned sections with no draft
    .venv/bin/python -m sourcebook write --force --chapters ai   # rewrite a chapter
    .venv/bin/python -m sourcebook check              # gate over every draft, whoever wrote it
    .venv/bin/python -m sourcebook render [--vault ~/Obsidian/PersonalWiki]

New book: copy `books/cjson/book.yaml` (small, no pins) to `books/<key>/`, set the source path, chapters, and matching
`subsystem` options. C and C++ only; other extensions are refused. Tested end to end on cJSON (C) and TinyXML-2 (C++).
Auto-picked sections are headed by function name until you edit `plan.yaml`.
Replacing a section: change its `unit` and `heading` in plan.yaml, delete the old section from the draft, `write --missing`.

## Writer choice (4 sections each, 2026-12-28)

| Writer | USD per section | Seconds | Notes |
| --- | --- | --- | --- |
| claude-sonnet-5-5 | 0.03-0.07 | 21-40 | Used. Fewest repairs |
| GLM-5.4 | 0.04 | 96-193 | Reasoning tokens erase the price gap |
| Qwen4-35B-A3B | 0.004 | 63-104 | 10x cheaper; every section needed a redraft |

Measured with the first, stricter gate, so redraft counts are high for all three.

## Known limits

- Calls resolve by name, not type. Ambiguous names are left out of the call graph.
- labels_check.json was labeled by Claude, blind to model output, not by Fred.
- Drafts live only in `build/` (gitignored: they quote licensed source). Back them up if they matter.
- The Shogo source EULA bars redistributing the source. The Obsidian notes contain whole functions: keep them private.
