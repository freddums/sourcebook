# Design

## Flow

    new:   fetch -> extract -> design chapters -> classify -> plan
    make:  write + gate -> art -> check -> render

Between the two, a person can edit `book.yaml` and `plan.yaml`. One-way: labels never read drafts, renderers never call a model.

## Files

    sourcebook/
      defaults.yaml  settings every book shares; book.yaml overrides them key by key
      fetch.py       link or path -> source tree. Clones shallow; never builds or runs anything
      extract.py     tree-sitter -> units.jsonl (functions, line ranges, call graph)
      design.py      model proposes chapters; later picks, orders and heads sections from a shortlist
      classify.py    decision model -> labels.jsonl
      plan.py        labels + pins -> plan.yaml
      write.py       model -> drafts/<chapter>.json
      gate.py        checks a drafted section; `check` runs it over every draft
      figures.py     diagrams from the source (no model); ASCII chapter art from the writer model
      render.py      drafts -> epub, html, obsidian
      assets.py      cover, themes, CSS
      clients.py     decision models; config.py reads keys from .env
      model.py       records, paths, settings
    books/<name>/    book.yaml, plan.yaml, labels_check.json (optional)
    build/<name>/    gitignored: src, units, labels, cache, drafts, out/

`SOURCEBOOK_HOME` moves `books/` and `build/` elsewhere.

## Decisions

- **Chapters.** The designer sees file names, function names and the README, not code, so it returns scopes only. An early
  hand-written brief said "398-line class"; the writer repeated it as fact and it was wrong.
- **Labels.** One request per function: subsystem (one option per chapter, from its `covers` line), role, teaching value.
  Reference sample of 40 Shogo functions: mammoth-1 37, Nemotron 35, the old keyword rule 15. Generative LLMs, same input,
  mean of ten runs: Qwen4-35B-A3B 38.3, claude-sonnet-5-5 39.0, mammoth-1 37.0, Nemotron 35.3; no gap is significant.
  Steadiness, 160 fresh functions x 5 runs, crossings of 0.5 / 0.7 on Shogo: mammoth-1 3 / 1, Nemotron 15 / 14, Qwen4 17 / 77. Nemotron is the default:
  close enough, fastest and cheapest, needs one key, and is not capped at 100k tokens per minute. The sample was labeled by Claude, blind to model output.
- **Plan.** Pins first, else subsystem match at confidence >= 0.5, ranked by teaching value. The model chooses from picks plus
  alternates. An invalid answer falls back to the ranking.
- **Writer returns line numbers, not code.** Quotes cannot be wrong, and there are no fences or headings to repair.
- **Hard checks.** Line ranges inside the function, 1-3 lines; no lists, headings or fences in prose; complete sentences;
  backticked names exist in the source.
- **Fact check.** A decision model is asked whether the code, callers or callee signatures prove any of the paragraph false.
  On a small sample 37/37 accurate paragraphs passed and 9/10 with one altered fact failed. Asking "is it consistent with the
  code?" instead rejected sound paragraphs for mentioning callers.
- **Repair.** A failed section is redrafted once with the reasons; blocks still failing are dropped and logged in the draft.
- **Pictures.** An image model would invent details, so diagrams are drawn from the call graph and shared values. A chapter with
  fewer than 3 links gets none. Changes made through pointers, references or macros are not seen as changes. Art is checked for
  size, ASCII, and names or numbers absent from the chapter; one redraw, then none. Whether it looks right is not checked.
- **Cache.** Every writer call is stored by input hash. Reruns are free.

## Writer choice (4 sections each, December 2026)

| Writer | USD per section | Seconds | Notes |
| --- | --- | --- | --- |
| claude-sonnet-5-5 | 0.03-0.07 | 21-40 | Default. Fewest repairs |
| GLM-5.4 | 0.04 | 96-193 | Reasoning tokens erase the price gap |
| Qwen4-35B-A3B | 0.004 | 63-104 | 10x cheaper; every section needed a redraft |

Set `models.writer` in book.yaml to change it.

## Hand control

- Pin functions: `pins: [{heading, unit}]` under a chapter in book.yaml. See `books/shogo`.
- Swap a section: edit `unit` and `heading` in plan.yaml, delete the old section from the draft, `write <name> --missing`.
- Rewrite a chapter: `write <name> --force --chapters KEY`.
- Closing essay without code: a chapter with `synthesis: true` and `sections: [{heading, brief}]`. See `books/shogo`.

## Limits

- Calls resolve by name, not type. Ambiguous names are left out of the call graph.
- Intros, closings and synthesis chapters get the hard checks only.
- Links: the branch in a folder link cannot contain a slash.
