# Sourcebook

**Point it at a C or C++ codebase. Get back a book that explains how the code works.**

You give Sourcebook a repo link or a folder. It plans the chapters, picks the functions worth explaining, writes about
them and checks the writing against the code. You get an EPUB (light and dark), a single-file web page and linked
Obsidian notes.

    sourcebook new https://github.com/benhoyt/inih     # plans the book, shows the outline and what it will cost
    sourcebook make inih                               # writes it, checks it, exports it

Here's a piece of what came out for [inih](https://github.com/benhoyt/inih), a small INI parser:

> ```c
>     while (*s && isspace((unsigned char)(*s)))
> ```
>
> Checking `*s` first means the loop halts at the terminating NUL, so a line made entirely of blanks yields a pointer to
> the end of the string and never reads past it. The cast to `unsigned char` before calling the standard isspace matters
> because plain `char` may be signed, and the C standard only defines the ctype functions for values that fit in
> `unsigned char` (or EOF).

## The problem

Code tells you what it does, one function at a time. It doesn't tell you where to start, what matters, or what you can
safely skip. API docs don't either: they list everything and rank nothing.

You can paste files into a chatbot and ask. That works for one function. For a whole codebase, you hit three walls:

1. **You have to know what to ask.** If you're new to the code, you don't.
2. **It won't all fit, and most of it isn't worth reading.** Shogo, a 1998 game, has 3,778 functions in its source. The
   book about it covers 66 sections.
3. **It sounds right even when it's wrong.** A confident explanation of code that doesn't exist reads just like a good one.

I hit that third one myself. Sourcebook started as a script for that one Shogo book, and the first version
wrote four sections without ever seeing the source. Three of them were the model politely declining to answer, printed in
the book as if they were chapters. Most of the design below exists so that can't happen quietly again.

## What it's good for

- **Getting into an unfamiliar codebase.** Read the main path in order before you open the editor.
- **Understanding a library you depend on.** Know what it does with your input, not only how to call it.
- **Studying well-known code.** LevelDB, an old game engine, that parser everyone uses. Read it on an e-reader, away from
  your desk.
- **Making sense of legacy code.** When the people who wrote it are gone, a guided tour beats a cold start.
- **Teaching.** You choose the functions and the order, and it drafts the walkthrough for you to edit.

**What it isn't for:** API reference, code review, finding bugs, or docs that must track every commit. It explains a
selection of the code at one point in time.

## Why a decision model, and not one LLM for everything?

Because there are two different jobs here, and only one of them is writing.

A **generative LLM** produces text. A **decision model** picks from answers you define and returns a score with each one.
It can't wander off topic or invent a new category, because it never writes a sentence.

| Job | What's needed | Who does it |
| --- | --- | --- |
| Which chapter does this function belong in? | One choice from a fixed list | Decision model |
| How much would a reader learn from it? | A score to rank by | Decision model |
| Does the code prove this paragraph wrong? | A score with a cutoff | Decision model |
| What should the chapters be? | Judgment and wording | Generative LLM |
| Explain this function to a person | Good prose | Generative LLM |

### The real benefit: a score that holds still

Sourcebook makes decisions with a cutoff. Above the line, a function can go in the book. Below it, it can't. That only
works if the score means the same thing each time you ask. If it moves, the same code gives you a different book on
Tuesday, and you can't tune the cutoff because you're chasing noise.

So I asked each model the same questions about the same functions, ten times over. I used 40 functions from Shogo, a messy
1998 game, and 40 from LevelDB, a tidy and well-known library:

| | Changed sides of a 0.7 cutoff, Shogo | Same, LevelDB | Typical swing, Shogo / LevelDB | Cost per 1,000 functions |
| --- | --- | --- | --- | --- |
| **Nemotron 3.5 Decision (the default)** | **4 of 40** | **2 of 40** | **0.01 / 0.001** | **$0.09-0.12** |
| Qwen4-35B-A3B, a small LLM | 24 of 40 | 6 of 40 | 0.24 / 0.06 | $0.16-0.28 |
| Same, with temperature set to 0 | 18 of 40 | 3 of 40 | 0.13 / 0.02 | $0.14-0.25 |
| Claude Sonnet 5.5, a large LLM | 3 of 40 | 0 of 40 | 0.00 / 0.000 | $5.38-5.60 |

On messy code, the small LLM couldn't hold a line. On tidy code, it nearly could, and the gap mostly closed. The large LLM
was steady on both, at around 50 times the price. The decision model was the cheapest and fastest on both, and steadier than
the small LLM on both. So the messier your code, the more this matters.

Steady doesn't mean right. On Shogo, the decision model got two of the 40 wrong all ten times. What steadiness gives you is a mistake
you can find, fix once and trust to stay fixed.

It's also fast, at about 0.3 seconds per function, so it can look at every function of six lines or more and save the
expensive prose for the ones that make the book. And the writer doesn't grade its own work: a separate model does the checking.

### What it doesn't buy you

So is it more accurate? **No.** I gave the same 40 Shogo functions, with the same questions, to two generative LLMs:

| Which chapter does this function belong in? | Right, out of 40 (average) | Cost per 1,000 functions | Typical wait per function |
| --- | --- | --- | --- |
| Keyword matching (the old way) | 15 | free | none |
| Nemotron 3.5 Decision (the default) | 35.3 | $0.12 | 0.3 s |
| Qwen4-35B-A3B, a small open LLM | 38.3 | $0.28 | 2 s |
| Claude Sonnet 5.5, a large LLM | 39.0 | $5.60 | 1.7 s |

Ten runs per model, December 2026. The LLMs got a few more right. The decision model was the fastest and cheapest, by a lot
against the large LLM and by a little against the small one. For sorting functions, close is good enough: you see the plan
and can fix it before paying for prose. If accuracy mattered more than speed here, a small LLM would be a fair choice.

All three were less confident when they were wrong, so a useful score isn't unique to decision models.

Two caveats. Accuracy is measured on 40 functions from one codebase, so a gap of a few answers could be luck. And the
reference answers came from Claude, not a human expert, which may favor the LLMs. I don't have reference answers for LevelDB
yet, so there's no accuracy figure for it.

The fact check is a separate test, and I've only run the decision model on it. It passed 37 of 37 accurate paragraphs and
caught 9 of 10 with one fact changed.

## Harder than it looked

- **Models misquote code.** So the writer never types any. It returns line numbers, and Sourcebook copies those lines from
  the source.
- **Small errors spread.** One of my chapter briefs mentioned a "398-line class". That was wrong, and the writer repeated it
  as fact. Briefs now describe scope only.
- **A strict fact check rejects good writing.** Asking "is this consistent with the code?" threw out sound paragraphs for
  mentioning a caller that wasn't shown. Asking "does the code prove this false?", with the callers included, fixed most
  of it.
- **Bad paragraphs need somewhere to go.** A failed section gets one rewrite. Whatever still fails is dropped and logged,
  because a shorter section is better than a wrong one.

## Get started

You need Python 3.11+, git, [pandoc](https://pandoc.org/installing.html) 3+ and a [DeepInfra](https://deepinfra.com) API
key. One key covers both kinds of model.

    git clone https://github.com/freddums/sourcebook && cd sourcebook
    python3 -m venv .venv && source .venv/bin/activate
    pip install -e .
    cp .env.example .env                               # then paste your key into .env

`new` takes a git link, a GitHub or GitLab link to a folder inside a repo, or a path on your machine. It stops at the
outline, before the expensive part, so you can change the plan:

- `books/<name>/book.yaml`: the title, the chapters, the files to skip
- `books/<name>/plan.yaml`: the functions in each chapter, plus runners-up you can swap in

Happy with it? Run `sourcebook make <name>`. Don't care? `new --make` goes straight through. If a run dies halfway, run the
same command again. Finished work is kept, and you don't pay for it twice.

Books land in `build/<name>/out/`. Add `--vault PATH` to `make` to put the notes in an Obsidian vault.

## What it costs

| Project | Size | Time | Cost |
| --- | --- | --- | --- |
| inih, finished book | 28 functions, 10 sections | under 2 minutes | under $0.50 |
| LevelDB, outline only | 1,425 functions, 36 sections | 36 seconds | about $1.62 more to write it |

Measured in December 2026 with the default models. `new` won't spend over $1 on labeling unless you pass `--yes`.

## Before you use it

- **C and C++ only, for now.** It refuses anything else.
- **Your code leaves your machine.** It goes to DeepInfra, and the default writer is an Anthropic model served through
  them. Don't point this at proprietary code unless you're allowed to send it to both.
- **Check the licence of whatever you feed it.** Books quote the source, and the Obsidian notes include whole functions.
- **It can still be wrong.** The fact check covers sections about a function. Intros and closings get lighter checks, so
  read those with more care.
- **Back up `build/`.** Your finished books live there, and git ignores it.

`sourcebook --help` lists every step. [SPEC.md](SPEC.md) has the design decisions. To run the tests:
`pip install -e '.[dev]' && pytest`.

## Licence and credit

[MIT](LICENSE), copyright Fred McCoy. Use it, change it, ship it, and keep the copyright notice. Books carry a small credit
line on the last page. You can turn it off, but I'd appreciate it if you left it in.
