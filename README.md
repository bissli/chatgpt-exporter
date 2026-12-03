# chatgpt-exporter

Export a shared ChatGPT conversation to Markdown, plain text, or PDF -
**with the math intact**.

## Why the math matters

ChatGPT typesets formulas with KaTeX, which lays each one out as a tree
of positioned glyph spans marked `aria-hidden`. Anything that scrapes
text off the page (`innerText`, select-all-and-copy, most exporters)
reads that layout and returns soup like `eiπ+1=0`, or drops the formula
entirely.

The authored LaTeX is still there, in the `data-math-source` attribute
on each formula wrapper:

```html
<span role="math" data-math-source="\log(2L+\tau)," style="display: block;">
```

This package reads that attribute, so the export carries the source you
wrote, not a transcription of the rendering:

```markdown
The identity $e^{i\pi} + 1 = 0$ is famous.

$$
\int_0^1 x^2\,dx = \frac{1}{3}
$$
```

`aria-label` on a `role="math"` wrapper and a MathML
`annotation[encoding="application/x-tex"]` are read as fallbacks, for
builds that mark math up differently.

Text you typed yourself is passed through verbatim and never escaped, so
LaTeX you wrote by hand survives the round trip too.

## Why not just read the page once

The share page virtualizes its turn list: a turn scrolled out of view is
unmounted from the DOM. Reading the DOM once at the bottom returns only
the tail of the conversation - on the page this was built against, 7 of
19 messages. The exporter scrolls from the top in viewport-sized steps,
harvests at every step, and accumulates messages by id, keeping the
longest capture of each and ordering by turn number.

## Install

```bash
poetry install
poetry run playwright install chromium
```

Chromium is required: a share page is client rendered, so its HTML source
carries no messages.

## Use

```bash
chatgpt-exporter https://chatgpt.com/share/<id>
chatgpt-exporter https://chatgpt.com/share/<id> --format txt -o notes.txt
chatgpt-exporter https://chatgpt.com/share/<id> --format pdf
chatgpt-exporter https://chatgpt.com/share/<id> --math bracket -o -
```

| Option      | Effect                                                      |
| ----------- | ----------------------------------------------------------- |
| `--format`  | `md` (default), `txt`, or `pdf`                             |
| `--output`  | File path, or `-` for stdout; default is timestamped        |
| `--math`    | `dollar` -> `$x$` / `$$x$$`, `bracket` -> `\(x\)` / `\[x\]` |
| `--domain`  | Allowed host for the URL; repeatable, replaces the default  |
| `--timeout` | Seconds to wait for the page (default 60)                   |
| `--settle`  | Seconds to wait for typesetting (default 3)                 |
| `--headed`  | Show the browser window                                     |
| `--quiet`   | Suppress progress on stderr                                 |

No conversation URL is built into the package: the target is always an
argument. The hosts it may point at default to `chatgpt.com` and
`chat.openai.com`, replaceable with `--domain` or the comma-separated
`CHATGPT_EXPORTER_DOMAINS` environment variable. A host matches only as
that exact host or a subdomain of it, so `chatgpt.com.example.net` is
rejected.

## As an MCP server

`chatgpt-exporter-mcp` serves one tool over stdio,
`export_conversation(url, math='dollar')`, which returns the Markdown
export as text. This command registers the server with Claude Code:

```bash
claude mcp add --scope user chatgpt-exporter -- \
    poetry -C /path/to/chatgpt-exporter run chatgpt-exporter-mcp
```

The tool takes no domain argument. The server reads the allowlist from
`CHATGPT_EXPORTER_DOMAINS` in its own environment.

## As a library

```python
from datetime import datetime, timezone

from chatgpt_exporter import extract_conversation, render_markdown

messages = extract_conversation('https://chatgpt.com/share/<id>')
document = render_markdown(messages, url, datetime.now(timezone.utc))
```

`html_to_markdown(html)` is pure - no browser - so a saved fragment of
page HTML converts identically to a live one.

## Formats

`md` and `txt` carry identical message bodies and differ only in framing,
so a formula is the same LaTeX in both. `pdf` is a typeset view of that
same content with formulas shown as LaTeX source; typesetting them would
mean loading a math renderer over the network, which the exporter does
not do.

## Test

```bash
poetry run pytest
```

Browser-driven extraction is not covered by the suite - it needs a live
share page. Everything downstream of the DOM, math conversion included,
is covered without a browser.
