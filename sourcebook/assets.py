"""Cover, palettes and stylesheets, moved from shogo_epub.py. Cover text comes from book.yaml `cover`."""
from xml.sax.saxutils import escape


_COVER = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 800" width="600" height="800"
     font-family="'Courier New', Courier, monospace">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%"   stop-color="#070a0f"/>
      <stop offset="55%"  stop-color="#0a1622"/>
      <stop offset="100%" stop-color="#070d15"/>
    </linearGradient>
    <linearGradient id="cyan" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%"   stop-color="#00e0ff"/>
      <stop offset="100%" stop-color="#0a84ff"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%"   stop-color="#00e0ff" stop-opacity="0.5"/>
      <stop offset="100%" stop-color="#00e0ff" stop-opacity="0"/>
    </radialGradient>
    <filter id="soft"><feGaussianBlur stdDeviation="2.4"/></filter>
  </defs>

  <rect width="600" height="800" fill="url(#bg)"/>

  <!-- blueprint grid -->
  <g stroke="#12324a" stroke-width="0.5" opacity="0.5">
    <line x1="0" y1="120" x2="600" y2="120"/>
    <line x1="0" y1="240" x2="600" y2="240"/>
    <line x1="0" y1="480" x2="600" y2="480"/>
    <line x1="0" y1="600" x2="600" y2="600"/>
    <line x1="120" y1="0" x2="120" y2="800"/>
    <line x1="240" y1="0" x2="240" y2="800"/>
    <line x1="360" y1="0" x2="360" y2="800"/>
    <line x1="480" y1="0" x2="480" y2="800"/>
  </g>

  <!-- corner brackets -->
  <g stroke="#00aaff" stroke-width="1.5" fill="none" opacity="0.55">
    <path d="M34,34 L34,66 M34,34 L66,34"/>
    <path d="M566,34 L566,66 M566,34 L534,34"/>
    <path d="M34,766 L34,734 M34,766 L66,766"/>
    <path d="M566,766 L566,734 M566,766 L534,766"/>
  </g>

  <!-- ══ TOP: imprint wordmark ══ -->
  <g text-anchor="middle">
    <polygon points="300,30 313,38 313,54 300,62 287,54 287,38"
             fill="none" stroke="url(#cyan)" stroke-width="1.6"/>
    <circle cx="300" cy="46" r="3" fill="#00e0ff"/>
    <text x="300" y="92" fill="#e8f6ff" font-size="23" font-weight="bold" letter-spacing="9">READ-ONLY</text>
    <text x="300" y="110" fill="#4d7f9e" font-size="9" letter-spacing="4">STATIC-ANALYSIS BOOK PIPELINE</text>
  </g>

  <!-- ══ CENTER: emblem — parse-tree → visor → book lines ══ -->
  <g>
    <circle cx="300" cy="305" r="150" fill="url(#glow)"/>

    <!-- faint source behind the emblem -->
    <g fill="#1d5f86" opacity="0.22" font-size="8.5" text-anchor="middle">
      <text x="300" y="205">@CODE1@</text>
      <text x="300" y="408">@CODE2@</text>
    </g>

    <!-- hexagon frame -->
    <polygon points="300,160 429.9,232.5 429.9,377.5 300,450 170.1,377.5 170.1,232.5"
             fill="#0b1a2a" fill-opacity="0.55" stroke="url(#cyan)" stroke-width="2"/>

    <!-- parse tree (top half) -->
    <g stroke="#2f9fd0" stroke-width="1.1" opacity="0.85">
      <line x1="300" y1="196" x2="256" y2="232"/>
      <line x1="300" y1="196" x2="344" y2="232"/>
      <line x1="256" y1="232" x2="282" y2="270"/>
      <line x1="344" y1="232" x2="318" y2="270"/>
      <line x1="282" y1="270" x2="294" y2="292"/>
      <line x1="318" y1="270" x2="306" y2="292"/>
    </g>
    <g fill="#00e0ff">
      <circle cx="300" cy="196" r="3.4"/>
      <circle cx="256" cy="232" r="3"/>
      <circle cx="344" cy="232" r="3"/>
      <circle cx="282" cy="270" r="2.6"/>
      <circle cx="318" cy="270" r="2.6"/>
    </g>

    <!-- the visor — the seam between code and book -->
    <rect x="232" y="298" width="136" height="15" rx="7.5" fill="url(#cyan)" filter="url(#soft)"/>
    <rect x="234" y="300" width="132" height="11" rx="5.5" fill="url(#cyan)"/>
    <rect x="248" y="303" width="104" height="3" rx="1.5" fill="#eafaff" opacity="0.8"/>

    <!-- generated book lines (bottom half) -->
    <g fill="#3fa9d6" opacity="0.6">
      <rect x="250" y="336" width="100" height="3" rx="1.5"/>
      <rect x="250" y="349" width="86"  height="3" rx="1.5"/>
      <rect x="250" y="362" width="100" height="3" rx="1.5"/>
      <rect x="250" y="375" width="64"  height="3" rx="1.5"/>
    </g>
  </g>

  <!-- ══ pipeline motif: source → graph → book ══ -->
  <g>
    <text x="180" y="512" text-anchor="middle" fill="#bfe9ff" font-size="22" font-weight="bold">{ }</text>
    <path d="M226,506 L258,506 M251,501 L258,506 L251,511" stroke="#4d7f9e" stroke-width="1.4" fill="none"/>
    <g stroke="#7fd0ee" stroke-width="1.2" fill="#00e0ff">
      <line x1="292" y1="500" x2="308" y2="500"/>
      <line x1="292" y1="500" x2="300" y2="514"/>
      <line x1="308" y1="500" x2="300" y2="514"/>
      <circle cx="292" cy="500" r="2.6"/><circle cx="308" cy="500" r="2.6"/><circle cx="300" cy="514" r="2.6"/>
    </g>
    <path d="M342,506 L374,506 M367,501 L374,506 L367,511" stroke="#4d7f9e" stroke-width="1.4" fill="none"/>
    <g stroke="#bfe9ff" stroke-width="1.3" fill="none">
      <rect x="406" y="496" width="28" height="22" rx="2"/>
      <line x1="411" y1="503" x2="429" y2="503"/>
      <line x1="411" y1="508" x2="429" y2="508"/>
      <line x1="411" y1="513" x2="424" y2="513"/>
    </g>
    <text x="300" y="544" text-anchor="middle" fill="#4d7f9e" font-size="9.5" letter-spacing="4">SOURCE &#8594; GRAPH &#8594; NARRATIVE</text>
  </g>

  <!-- ══ title block (secondary to the brand) ══ -->
  <rect x="150" y="598" width="300" height="2" fill="url(#cyan)" opacity="0.85"/>
  <text x="300" y="650" text-anchor="middle" fill="#ffffff" font-size="@SIZE@" font-weight="bold" letter-spacing="3">@TITLE@</text>
  <text x="300" y="684" text-anchor="middle" fill="#7fb8d4" font-size="12.5">@TAGLINE@</text>

  <!-- footer -->
  <text x="300" y="760" text-anchor="middle" fill="#35617c" font-size="9.5" letter-spacing="1">@FOOTER@</text>
</svg>
"""


def cover_svg(cfg: dict) -> str:
    """The cover with this book's words. The title shrinks to fit one line."""
    c, title = cfg.get("cover") or {}, cfg["title"].upper()
    code = [*c.get("code", []), "", ""]
    size = min(37, round((540 / len(title) - 3) / 0.6, 1))  # monospace: 0.6em per character + 3px spacing
    out = _COVER.replace("@SIZE@", str(max(size, 9)))
    for mark, text in {"@TITLE@": title, "@TAGLINE@": c.get("tagline", ""), "@FOOTER@": c.get("footer", ""),
                       "@CODE1@": code[0], "@CODE2@": code[1]}.items():
        out = out.replace(mark, escape(text))
    return out

THEMES = {
    # light — default, e-ink optimized
    "light": {
        "paper":      "#fbfaf7",  # warm near-white page
        "ink":        "#1c1c1a",  # body text
        "ink_soft":   "#57554d",  # subtitles / secondary
        "muted":      "#8a887e",  # kicker labels
        "blue":       "#1f4e6b",  # accents, rules, section labels
        "blue_dark":  "#16303f",  # chapter titles
        "link":       "#2f6b8f",
        "code_bg":    "#f1f4f6",  # code card fill (pale, not grey box)
        "code_bd":    "#e2e7ea",
        "code_ink":   "#17272f",
        "chip_bg":    "#eef1f3",  # inline-code pill
    },
    # dark — for reading apps (phone/desktop/OLED). Not recommended on e-ink.
    "dark": {
        "paper":      "#14181d",
        "ink":        "#e6e4dd",
        "ink_soft":   "#a9a69c",
        "muted":      "#8a887e",
        "blue":       "#7fb2d4",
        "blue_dark":  "#cfe4f2",
        "link":       "#8fc3e6",
        "code_bg":    "#1b2027",
        "code_bd":    "#2a323b",
        "code_ink":   "#d7e2ea",
        "chip_bg":    "#232a31",
    },
}

# Second accent, used in diagrams.
WARM = {"light": "#a8481c", "dark": "#e0986c"}

_SERIF = "Georgia, 'Bookerly', 'Times New Roman', serif"
_MONO = "'SF Mono', 'DejaVu Sans Mono', 'Courier New', Courier, monospace"

CSS_TEMPLATE = """\
/* Reader stylesheet ({theme_name} theme) */

body {{
  font-family: {serif};
  font-size: 1em;
  line-height: 1.62;
  margin: 0 1.4em;
  color: {ink};
  background: {paper};
}}

/* Chapter opener */
h1 {{
  font-family: {serif};
  font-size: 1.95em;
  font-weight: 700;
  line-height: 1.15;
  color: {blue_dark};
  margin: 0 0 0.15em;
  padding: 0;
  border: none;
  page-break-before: always;
}}
/* thin accent rule under the chapter title (generated, not a border) */
h1 + hr {{
  width: 3.2em; height: 3px;
  background: {blue}; border: none; border-radius: 2px;
  margin: 0.6em 0 1.4em;
}}

/* Section label — muted mono, like the inspo's "Cabin controls" header */
h2 {{
  font-family: {mono};
  font-size: 0.8em;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: {blue};
  margin: 2.2em 0 0.1em;
  padding: 0;
  border: none;
}}

h3 {{
  font-family: {mono};
  font-size: 0.95em;
  font-weight: 700;
  color: {ink};
  margin-top: 1.4em;
}}

/* The function name under a section label */
.sub {{
  font-family: {mono};
  font-size: 0.82em;
  color: {ink_soft};
  font-style: normal;
}}
h2 + p {{ margin-top: 0.2em; }}

p {{
  margin: 0 0 1.0em;
  text-align: left;          /* ragged-right reads better on e-ink than justified */
  orphans: 2; widows: 2;
}}

/* Code CARD — one clean card, short snippet, left accent rule, NO per-line boxes */
pre {{
  font-family: {mono};
  font-size: 0.8em;
  line-height: 1.5;
  color: {code_ink};
  background: {code_bg};
  border: 1px solid {code_bd};
  border-left: 3px solid {blue};
  border-radius: 10px;
  padding: 0.85em 1em;
  margin: 1.05em 0 1.2em;
  white-space: pre-wrap;
  word-wrap: break-word;
  overflow-wrap: break-word;
  -webkit-hyphens: none; hyphens: none;
  page-break-inside: avoid;
}}
pre code {{ background: none; padding: 0; font-size: 1em; color: {code_ink}; }}

/* Inline code — subtle pill, not a heavy box */
code {{
  font-family: {mono};
  font-size: 0.86em;
  background: {chip_bg};
  color: {code_ink};
  padding: 0.06em 0.36em;
  border-radius: 5px;
}}

hr {{
  border: none;
  border-top: 1px solid {code_bd};
  margin: 1.8em 0;
}}

a {{ color: {link}; text-decoration: none; }}

/* Chapter art and diagram */
.art, .diagram {{ margin: 1.4em 0 1.8em; page-break-inside: avoid; }}
.art pre {{
  font-size: 0.62em; line-height: 1.2; white-space: pre; color: inherit;
  background: none; border: none; border-radius: 0; padding: 0; margin: 0 0 0.6em;
}}
.art pre code {{ color: inherit; background: none; }}
.diagram img {{ max-width: 100%; height: auto; }}
.art p + p, .art pre + p, .diagram p + p {{ font-size: 0.85em; font-style: italic; color: {ink_soft}; }}

/* Cover / title page */
.cover {{ text-align: center; page-break-after: always; }}
.title-page {{ text-align: center; margin-top: 3.5em; page-break-after: always; }}

/* Subtitle on the title page — plain italic, no bar */
h1 + p {{
  font-family: {serif};
  font-size: 1.1em;
  color: {ink_soft};
  font-style: italic;
  margin-top: 0.5em;
}}
"""
HTML_CSS = """\
:root {
  --paper: %(l_paper)s; --ink: %(l_ink)s; --ink-soft: %(l_ink_soft)s; --muted: %(l_muted)s;
  --accent: %(l_blue)s; --accent-dark: %(l_blue_dark)s; --link: %(l_link)s;
  --code-bg: %(l_code_bg)s; --code-bd: %(l_code_bd)s; --code-ink: %(l_code_ink)s; --chip: %(l_chip_bg)s; --warm: %(l_warm)s;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --paper: %(d_paper)s; --ink: %(d_ink)s; --ink-soft: %(d_ink_soft)s; --muted: %(d_muted)s;
    --accent: %(d_blue)s; --accent-dark: %(d_blue_dark)s; --link: %(d_link)s;
    --code-bg: %(d_code_bg)s; --code-bd: %(d_code_bd)s; --code-ink: %(d_code_ink)s; --chip: %(d_chip_bg)s; --warm: %(d_warm)s;
  }
}
:root[data-theme="dark"] {
  --paper: %(d_paper)s; --ink: %(d_ink)s; --ink-soft: %(d_ink_soft)s; --muted: %(d_muted)s;
  --accent: %(d_blue)s; --accent-dark: %(d_blue_dark)s; --link: %(d_link)s;
  --code-bg: %(d_code_bg)s; --code-bd: %(d_code_bd)s; --code-ink: %(d_code_ink)s; --chip: %(d_chip_bg)s; --warm: %(d_warm)s;
}
* { box-sizing: border-box; }
html { scroll-padding-top: 1rem; }
body { margin: 0; background: var(--paper); color: var(--ink); font-family: %(serif)s; line-height: 1.62; overflow-wrap: break-word; }
a { color: var(--link); }
a:focus-visible, button:focus-visible, summary:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; border-radius: 3px; }
nav.toc { padding: 0.8rem 1rem; border-bottom: 1px solid var(--code-bd); font-size: 0.92rem; }
nav.toc summary { cursor: pointer; font-family: %(mono)s; font-weight: 700; }
nav.toc ol, nav.toc ul { list-style: none; margin: 0.4rem 0 0; padding: 0; }
nav.toc ul { padding-left: 1rem; font-size: 0.9em; }
nav.toc li { margin: 0.25rem 0; }
nav.toc a { text-decoration: none; }
nav.toc a:hover { text-decoration: underline; }
.bar { display: flex; justify-content: flex-end; padding: 0.5rem 1rem 0; }
#sb-theme { font-family: %(mono)s; font-size: 0.8rem; color: var(--ink); background: var(--code-bg); border: 1px solid var(--code-bd); border-radius: 6px; padding: 0.3rem 0.7rem; cursor: pointer; }
main { padding: 0 1rem 4rem; max-width: 68ch; margin: 0 auto; }
header.book { margin: 1.5rem 0 2rem; }
header.book h1 { font-size: 2.1rem; }
header.book p { margin: 0.4rem 0 0; color: var(--ink-soft); font-style: italic; }
article.chapter { margin-top: 3.5rem; }
h1 { font-size: 1.85rem; line-height: 1.18; color: var(--accent-dark); margin: 0 0 0.2em; }
h1 + hr { width: 3.2em; height: 3px; background: var(--accent); border: none; border-radius: 2px; margin: 0.6em 0 1.4em; }
h2 { font-family: %(mono)s; font-size: 0.8rem; letter-spacing: 0.14em; text-transform: uppercase; color: var(--accent); margin: 2.4em 0 0.1em; }
.sub { font-family: %(mono)s; font-size: 0.82em; color: var(--ink-soft); }
h2 + p { margin-top: 0.2em; }
p { margin: 0 0 1em; }
hr { border: none; border-top: 1px solid var(--code-bd); margin: 1.8em 0; }
code { font-family: %(mono)s; font-size: 0.86em; background: var(--chip); color: var(--code-ink); padding: 0.06em 0.36em; border-radius: 5px; }
.art, .diagram { margin: 1.6em 0 2em; }
.art pre { font-size: min(0.85rem, 2.5vw); line-height: 1.2; color: inherit; background: none; border: none; border-radius: 0; padding: 0; margin: 0 0 0.6em; }
.art pre code { color: inherit; background: none; }
.diagram svg { display: block; max-width: 100%%; height: auto; }
.art pre + p, .diagram svg + p, .diagram p + p { font-size: 0.88em; font-style: italic; color: var(--ink-soft); margin-top: 0.5em; }
figure.code { margin: 1.05em 0 1.2em; }
figure.code figcaption { font-family: %(mono)s; font-size: 0.7rem; color: var(--muted); margin: 0 0 0.25em 0.2em; }
pre { font-family: %(mono)s; font-size: 0.8rem; line-height: 1.5; color: var(--code-ink); background: var(--code-bg); border: 1px solid var(--code-bd); border-left: 3px solid var(--accent); border-radius: 10px; padding: 0.85em 1em; margin: 1.05em 0 1.2em; overflow-x: auto; max-width: 100%%; tab-size: 4; }
figure.code pre { margin: 0; }
pre code { background: none; padding: 0; font-size: 1em; }
@media (min-width: 62rem) {
  body { display: grid; grid-template-columns: 19rem minmax(0, 1fr); }
  nav.toc { grid-row: 1 / span 2; position: sticky; top: 0; height: 100vh; overflow-y: auto; border-bottom: none; border-right: 1px solid var(--code-bd); padding: 1.2rem; }
  nav.toc summary { display: none; }
  .bar { grid-column: 2; }
  main { grid-column: 2; width: 100%%; }
}
@media print {
  nav.toc, .bar { display: none; }
  body { background: #fff; color: #000; }
  pre { white-space: pre-wrap; overflow: visible; }
  article.chapter { break-before: page; }
}
"""

def build_css(theme_name: str = "light") -> str:
    """Stylesheet for a palette. The light sheet flips to dark under prefers-color-scheme."""
    if theme_name not in THEMES:
        theme_name = "light"
    css = CSS_TEMPLATE.format(theme_name=theme_name, serif=_SERIF, mono=_MONO, **THEMES[theme_name])
    if theme_name == "light":
        dark = THEMES["dark"]
        css += (
            "\n@media (prefers-color-scheme: dark) {\n"
            f"  body {{ background: {dark['paper']}; color: {dark['ink']}; }}\n"
            f"  h1 {{ color: {dark['blue_dark']}; }}\n"
            f"  h1 + hr, pre {{ border-left-color: {dark['blue']}; }}\n"
            f"  h2 {{ color: {dark['blue']}; }}\n"
            f"  .sub {{ color: {dark['ink_soft']}; }}\n"
            f"  pre {{ background: {dark['code_bg']}; border-color: {dark['code_bd']}; color: {dark['code_ink']}; }}\n"
            f"  code {{ background: {dark['chip_bg']}; color: {dark['code_ink']}; }}\n"
            f"  a {{ color: {dark['link']}; }}\n"
            "}\n"
        )
    return css


def html_css() -> str:
    """Web page stylesheet, same palette as THEMES."""
    vals = {"serif": _SERIF, "mono": _MONO, "l_warm": WARM["light"], "d_warm": WARM["dark"]}
    for k, v in THEMES["light"].items():
        vals["l_" + k] = v
    for k, v in THEMES["dark"].items():
        vals["d_" + k] = v
    return HTML_CSS % vals
