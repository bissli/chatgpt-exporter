"""Convert ChatGPT's rendered conversation HTML into Markdown.

A ChatGPT page ships already-rendered Markdown, so recovering source
Markdown means walking the DOM rather than reading text off it. Math is
why: KaTeX lays a formula out as a tree of positioned glyph spans marked
`aria-hidden`, so reading `innerText` yields soup such as `eiπ+1=0`, or
nothing at all, instead of the formula.

Notes
-----
- TeX comes from the `data-math-source` attribute ChatGPT puts on each
  formula wrapper - the author's own source, not a rendering of it.
  `aria-label` on a `role="math"` wrapper carries the same string and
  is read when the attribute is absent, and an MathML
  `annotation[encoding="application/x-tex"]` is read after that, for
  builds that typeset with MathML enabled.
- Every `aria-hidden` subtree is dropped, which removes the KaTeX glyph
  layout that would otherwise be transcribed as mangled text.
- Text inside a `whitespace-pre-*` element or a `data-user-message-copy`
  paragraph - how ChatGPT renders what the user typed - is emitted
  verbatim and never escaped, so LaTeX the user wrote by hand survives
  the round trip unmangled.
- A fenced code block is read from its `code` element only, never from
  the enclosing `pre`, whose subtree also holds the language label and
  the copy/edit toolbar.
"""
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

VOID_TAGS = frozenset({
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
    'meta', 'param', 'source', 'track', 'wbr',
    })

SKIPPED_TAGS = frozenset({
    'button', 'head', 'noscript', 'script', 'style', 'svg', 'template',
    })

BLOCK_TAGS = frozenset({
    'article', 'blockquote', 'div', 'dd', 'dl', 'dt', 'figcaption',
    'figure', 'footer', 'form', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'header', 'hr', 'li', 'main', 'ol', 'p', 'pre', 'section', 'table',
    'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'ul',
    })

HEADING_LEVELS = {'h1': 1, 'h2': 2, 'h3': 3, 'h4': 4, 'h5': 5, 'h6': 6}

TEX_ANNOTATION_ENCODING = 'application/x-tex'

MATH_SOURCE_ATTR = 'data-math-source'

MATH_ROLE = 'math'

MATH_CLASSES = frozenset({'katex', 'katex-display'})

CODE_LANGUAGE_ATTR = 'data-code-language'

REASONING_SUMMARY_ATTR = 'data-assistant-reasoning-summary'

USER_COPY_ATTR = 'data-user-message-copy'

MATH_RENDERED_ATTR = 'data-assistant-math-rendered'

COMPONENT_ATTR = 'data-d-component'

ESCAPE_PATTERN = re.compile(r'([\\`*_\[\]<$])')

BACKTICK_RUN_PATTERN = re.compile(r'`+')

BLANK_LINE_PATTERN = re.compile(r'\n{3,}')

WHITESPACE_RUN_PATTERN = re.compile(r'\s+')


@dataclass
class Node:
    """One element of the parsed HTML tree.

    Attributes
    ----------
    tag : str
        Lowercased tag name, or `#document` for the synthetic root.
    attrs : dict[str, str]
        Attribute names mapped to values; a valueless attribute maps to
        the empty string.
    children : list[Node | str]
        Child elements and text nodes, in document order.
    """

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list = field(default_factory=list)


@dataclass(frozen=True)
class MathDelimiters:
    """Delimiters wrapped around recovered TeX.

    Attributes
    ----------
    inline_open : str
        Opened before TeX that sits within a line of prose.
    inline_close : str
        Closed after inline TeX.
    display_open : str
        Opened before TeX that stands on its own lines.
    display_close : str
        Closed after display TeX.
    """

    inline_open: str
    inline_close: str
    display_open: str
    display_close: str


DOLLAR_MATH = MathDelimiters('$', '$', '$$', '$$')

BRACKET_MATH = MathDelimiters('\\(', '\\)', '\\[', '\\]')

MATH_STYLES = {'dollar': DOLLAR_MATH, 'bracket': BRACKET_MATH}


class _TreeBuilder(HTMLParser):
    """Build a `Node` tree from an HTML fragment.

    Notes
    -----
    - Unclosed and mismatched tags are tolerated: an end tag with no
      open counterpart is ignored, and an end tag that skips levels
      closes everything it encloses. ChatGPT's DOM is well formed, but
      `inner_html` of a partially rendered turn need not be.
    """

    def __init__(self) -> None:
        """Start with an empty synthetic root as the only open element.
        """
        super().__init__(convert_charrefs=True)
        self.root = Node('#document')
        self._open = [self.root]

    def handle_starttag(self, tag: str, attrs: list) -> None:
        """Append an element and open it unless the tag is void.
        """
        node = Node(tag, {name: value or '' for name, value in attrs})
        self._open[-1].children.append(node)
        if tag not in VOID_TAGS:
            self._open.append(node)

    def handle_endtag(self, tag: str) -> None:
        """Close the innermost matching element, ignoring strays.
        """
        for index in range(len(self._open) - 1, 0, -1):
            if self._open[index].tag == tag:
                del self._open[index:]
                return

    def handle_data(self, data: str) -> None:
        """Append a text node to the innermost open element.
        """
        self._open[-1].children.append(data)


class _Converter:
    """Render a parsed ChatGPT DOM subtree as Markdown.
    """

    def __init__(self, math: MathDelimiters) -> None:
        """Bind the delimiters used for every formula in this pass.
        """
        self.math = math

    def convert(self, node: Node) -> str:
        """Render a whole subtree, normalizing blank-line runs.
        """
        rendered = self.render_children(node)
        return BLANK_LINE_PATTERN.sub('\n\n', rendered).strip()

    def render_children(self, node: Node, *, pre: bool = False,
                        tight: bool = False) -> str:
        """Render child nodes, separating blocks by a blank line.

        Parameters
        ----------
        node : Node
            Element whose children are rendered; the element's own
            markup is the caller's responsibility.
        pre : bool, default False
            Emit text verbatim rather than collapsing whitespace and
            escaping Markdown punctuation.
        tight : bool, default False
            Attach a nested list to the text above it with a single
            newline, which is what keeps list items from going loose.

        Returns
        -------
        str
            Markdown for the children, with no leading or trailing
            blank lines.
        """
        chunks: list[tuple[str, str]] = []
        inline: list[str] = []
        for child in node.children:
            if isinstance(child, str):
                inline.append(self.render_text(child, pre=pre))
                continue
            if self.is_skipped(child):
                continue
            if not self.is_block(child):
                inline.append(self.render_inline(child, pre=pre))
                continue
            if inline:
                chunks.append(('inline', ''.join(inline)))
                inline = []
            kind = 'list' if child.tag in {'ol', 'ul'} else 'block'
            chunks.append((kind, self.render_block(child, pre=pre)))
        if inline:
            chunks.append(('inline', ''.join(inline)))
        rendered = ''
        for kind, text in chunks:
            text = text if pre else text.strip()
            if not text.strip():
                continue
            if rendered:
                rendered += '\n' if tight and kind == 'list' else '\n\n'
            rendered += text
        return rendered

    def render_block(self, node: Node, *, pre: bool) -> str:
        """Render one block-level element.
        """
        if self.is_math(node):
            return self.render_math(node, display=True)
        if node.tag == 'pre':
            return self.render_code_block(node)
        if node.tag in HEADING_LEVELS:
            heading = self.render_children(node, pre=pre).strip()
            marker = '#' * HEADING_LEVELS[node.tag]
            return f'{marker} {heading}' if heading else ''
        if node.tag in {'ol', 'ul'}:
            return self.render_list(node, ordered=node.tag == 'ol')
        if node.tag == 'blockquote':
            body = self.render_children(node, pre=pre).strip()
            lines = [f'> {line}'.rstrip() for line in body.split('\n')]
            return '\n'.join(lines)
        if node.tag == 'hr':
            return '---'
        if node.tag == 'table':
            return self.render_table(node)
        # A code card holds its language label beside the `pre`,
        # where the label would render as a paragraph above the
        # fence.
        labels = set()
        for child in self.child_tags(node, 'pre'):
            code = self.find_tag(child, 'code')
            if code is not None and code.attrs.get(CODE_LANGUAGE_ATTR):
                labels.add(code.attrs[CODE_LANGUAGE_ATTR].lower())
        if labels:
            kept = [
                child for child in node.children
                if not isinstance(child, Node) or child.tag == 'pre'
                or self.node_text(child).strip().lower() not in labels
                ]
            node = Node(node.tag, node.attrs, kept)
        return self.render_children(node, pre=pre or self.is_verbatim(node))

    def render_inline(self, node: Node, *, pre: bool) -> str:
        """Render one inline element.
        """
        if self.is_math(node):
            return self.render_math(node, display=False)
        if node.tag == 'code':
            return self.render_code_span(node)
        if node.tag == 'br':
            return '\n' if pre else '  \n'
        if node.tag == 'a':
            return self.render_link(node, pre=pre)
        if node.attrs.get(COMPONENT_ATTR) == 'badge':
            return self.render_citation(node)
        if node.tag == 'img':
            alt = node.attrs.get('alt', '').strip()
            source = node.attrs.get('src', '').strip()
            return f'![{alt}]({source})' if source else alt
        if node.tag in {'strong', 'b'}:
            return self.render_wrapped(node, '**', pre=pre)
        if node.tag in {'em', 'i'}:
            return self.render_wrapped(node, '*', pre=pre)
        if node.tag in {'del', 's', 'strike'}:
            return self.render_wrapped(node, '~~', pre=pre)
        return self.render_children(node, pre=pre or self.is_verbatim(node))

    def render_text(self, text: str, *, pre: bool) -> str:
        """Render a text node, collapsing and escaping outside `pre`.

        Parameters
        ----------
        text : str
            Raw text node content, character references already
            resolved by the parser.
        pre : bool
            Verbatim mode: whitespace is preserved and no escape is
            applied, so hand-typed LaTeX keeps its backslashes.

        Returns
        -------
        str
            Markdown-safe text.

        Notes
        -----
        - `$` is escaped along with the usual Markdown punctuation:
          leaving it bare lets two unrelated dollar signs in prose pair
          up into a bogus formula once the export is rendered.
        """
        if pre:
            return text
        return ESCAPE_PATTERN.sub(r'\\\1', WHITESPACE_RUN_PATTERN.sub(' ', text))

    def render_math(self, node: Node, *, display: bool) -> str:
        """Render a KaTeX or MathML element as delimited TeX.

        Parameters
        ----------
        node : Node
            A `.katex` / `.katex-display` wrapper or a bare `math`
            element.
        display : bool
            Wrap the formula in display delimiters on its own lines
            rather than inline delimiters.

        Returns
        -------
        str
            Delimited TeX, or - when no TeX annotation survives in the
            DOM - the element's accessible text with no delimiters,
            since wrapping non-TeX in math delimiters would render as
            an error rather than as the formula.
        """
        tex = self.find_tex(node)
        if tex is None:
            return self.node_text(node).strip()
        tex = tex.strip()
        if display:
            return f'{self.math.display_open}\n{tex}\n{self.math.display_close}'
        return f'{self.math.inline_open}{tex}{self.math.inline_close}'

    def render_code_block(self, node: Node) -> str:
        """Render a `pre` element as a fenced code block.

        Parameters
        ----------
        node : Node
            The `pre` element, whose subtree in ChatGPT's DOM also
            holds a language label and a copy/edit toolbar.

        Returns
        -------
        str
            A fenced block tagged with the inner `code` element's
            `data-code-language` attribute or `language-*` class, if any.
        """
        # Notes:
        # - Read the `code` element, not the `pre`: the sibling markup
        #   inside `pre` renders as the toolbar and would otherwise be
        #   captured as the first lines of the snippet.
        code = self.find_tag(node, 'code')
        source = self.node_text(code if code is not None else node)
        source = source.strip('\n')
        language = ''
        if code is not None:
            language = code.attrs.get(CODE_LANGUAGE_ATTR, '')
        if code is not None and not language:
            for name in self.classes(code):
                if name.startswith('language-'):
                    language = name[len('language-'):]
                    break
        runs = BACKTICK_RUN_PATTERN.findall(source)
        fence = '`' * max(3, max((len(run) for run in runs), default=0) + 1)
        return f'{fence}{language}\n{source}\n{fence}'

    def render_code_span(self, node: Node) -> str:
        """Render an inline `code` element, padding around backticks.
        """
        source = self.node_text(node)
        if not source.strip():
            return ''
        runs = BACKTICK_RUN_PATTERN.findall(source)
        ticks = '`' * (max((len(run) for run in runs), default=0) + 1)
        pad = ' ' if source.startswith('`') or source.endswith('`') else ''
        return f'{ticks}{pad}{source}{pad}{ticks}'

    def render_list(self, node: Node, *, ordered: bool) -> str:
        """Render `ol` / `ul`, indenting each item's continuation lines.
        """
        start = 1
        if ordered and node.attrs.get('start', '').isdigit():
            start = int(node.attrs['start'])
        items = []
        for offset, child in enumerate(self.child_tags(node, 'li')):
            marker = f'{start + offset}. ' if ordered else '- '
            body = self.render_children(child, tight=True).strip()
            if not body:
                continue
            first, *rest = body.split('\n')
            indent = ' ' * len(marker)
            lines = [marker + first]
            lines.extend(f'{indent}{line}'.rstrip() for line in rest)
            items.append('\n'.join(lines))
        return '\n'.join(items)

    def render_table(self, node: Node) -> str:
        """Render a `table` element as a GitHub pipe table.
        """
        rows = []
        for row in self.find_all_tags(node, 'tr'):
            cells = [
                self.render_cell(cell)
                for cell in row.children
                if isinstance(cell, Node) and cell.tag in {'td', 'th'}
                ]
            if cells:
                rows.append(cells)
        if not rows:
            return ''
        width = max(len(row) for row in rows)
        lines = []
        for index, row in enumerate(rows):
            padded = row + [''] * (width - len(row))
            lines.append('| ' + ' | '.join(padded) + ' |')
            if index == 0:
                lines.append('| ' + ' | '.join(['---'] * width) + ' |')
        return '\n'.join(lines)

    def render_cell(self, node: Node) -> str:
        """Render one table cell, flattened onto a single line.
        """
        text = self.render_children(node).strip()
        return text.replace('|', '\\|').replace('\n', ' ')

    def render_link(self, node: Node, *, pre: bool) -> str:
        """Render an anchor, angle-bracketing an awkward target.
        """
        text = self.render_children(node, pre=pre).strip()
        href = node.attrs.get('href', '').strip()
        if not href:
            return text
        if not text:
            return f'<{href}>'
        if any(char in href for char in ' ()<>'):
            return f'[{text}](<{href}>)'
        return f'[{text}]({href})'

    def render_citation(self, node: Node) -> str:
        """Render a source badge as a parenthesized link to its site.

        Parameters
        ----------
        node : Node
            A `data-d-component="badge"` element: a favicon, the source
            title, and an optional `+N` count of further sources.

        Returns
        -------
        str
            `([title](site) +N)`, or `(title +N)` when the favicon names
            no site; empty when the badge holds no text.
        """
        texts = []
        pending = list(node.children)
        while pending:
            child = pending.pop(0)
            if not isinstance(child, Node) or self.is_skipped(child):
                continue
            if child.attrs.get(COMPONENT_ATTR) == 'text':
                texts.append(self.node_text(child).strip())
            else:
                pending[:0] = child.children
        texts = [text for text in texts if text]
        if not texts:
            return ''
        title = ESCAPE_PATTERN.sub(r'\\\1', texts[0])
        # The badge holds no source URL until its popover opens, so the
        # favicon request's domain parameter stands in for it.
        site = ''
        favicon = self.find_tag(node, 'img')
        if favicon is not None:
            query = parse_qs(urlsplit(favicon.attrs.get('src', '')).query)
            site = query.get('domain', [''])[0]
        label = f'[{title}]({site})' if site else title
        return '(' + ' '.join([label, *texts[1:]]) + ')'

    def render_wrapped(self, node: Node, marker: str, *, pre: bool) -> str:
        """Wrap rendered children in an emphasis marker.

        Notes
        -----
        - Surrounding whitespace is moved outside the marker: Markdown
          does not open emphasis on `** bold**`.
        """
        inner = self.render_children(node, pre=pre)
        stripped = inner.strip()
        if not stripped:
            return inner
        leading = ' ' if inner[:1].isspace() else ''
        trailing = ' ' if inner[-1:].isspace() else ''
        return f'{leading}{marker}{stripped}{marker}{trailing}'

    def node_text(self, node: Node) -> str:
        """Concatenate visible text, verbatim and unescaped.
        """
        parts = []
        for child in node.children:
            if isinstance(child, str):
                parts.append(child)
            elif not self.is_skipped(child):
                parts.append(self.node_text(child))
        return ''.join(parts)

    def find_tex(self, node: Node) -> str | None:
        """Return a formula's TeX source, from the best available slot.

        Parameters
        ----------
        node : Node
            A formula wrapper, or an ancestor of one.

        Returns
        -------
        str | None
            The authored TeX, or None when this build of the page kept
            no source for the formula.

        Notes
        -----
        - Order matters: `data-math-source` is what ChatGPT authored,
          `aria-label` repeats it, and the MathML annotation appears
          only in builds that typeset with MathML enabled. Reading the
          glyph layout is never an option - it is a rendering, not a
          source.
        """
        source = node.attrs.get(MATH_SOURCE_ATTR)
        if source is None and node.attrs.get('role') == MATH_ROLE:
            source = node.attrs.get('aria-label')
        if source:
            return source
        if node.tag == 'annotation':
            if node.attrs.get('encoding') == TEX_ANNOTATION_ENCODING:
                return self.node_text(node)
        for child in node.children:
            if isinstance(child, Node):
                found = self.find_tex(child)
                if found is not None:
                    return found
        return None

    def find_tag(self, node: Node, tag: str) -> Node | None:
        """Return the first descendant with the given tag.
        """
        for child in node.children:
            if not isinstance(child, Node):
                continue
            if child.tag == tag:
                return child
            found = self.find_tag(child, tag)
            if found is not None:
                return found
        return None

    def find_all_tags(self, node: Node, tag: str) -> list:
        """Return every descendant with the given tag, in order.
        """
        found = []
        for child in node.children:
            if not isinstance(child, Node):
                continue
            if child.tag == tag:
                found.append(child)
            else:
                found.extend(self.find_all_tags(child, tag))
        return found

    def child_tags(self, node: Node, tag: str) -> list:
        """Return direct children with the given tag.
        """
        return [
            child for child in node.children
            if isinstance(child, Node) and child.tag == tag
            ]

    def classes(self, node: Node) -> list:
        """Return the element's CSS class tokens.
        """
        return node.attrs.get('class', '').split()

    def is_skipped(self, node: Node) -> bool:
        """Report whether the element contributes no readable content.

        Notes
        -----
        - `aria-hidden` is what removes KaTeX's duplicate glyph tree,
          so dropping this test doubles every formula that falls back
          to text.
        """
        if node.tag in SKIPPED_TAGS:
            return True
        if REASONING_SUMMARY_ATTR in node.attrs:
            return True
        return node.attrs.get('aria-hidden') == 'true'

    def is_math(self, node: Node) -> bool:
        """Report whether the element is a rendered formula.
        """
        if MATH_SOURCE_ATTR in node.attrs:
            return True
        if MATH_RENDERED_ATTR in node.attrs:
            return True
        if node.attrs.get('role') == MATH_ROLE:
            return True
        if node.tag == 'math':
            return True
        return bool(MATH_CLASSES.intersection(self.classes(node)))

    def is_display_math(self, node: Node) -> bool:
        """Report whether a formula stands on its own lines.

        Notes
        -----
        - Display mode is marked three different ways across builds:
          an inline `display: block` on the wrapper, the KaTeX
          `katex-display` class on a descendant, or `display="block"`
          on a MathML root. Missing any one of them silently demotes a
          displayed equation into the middle of a paragraph.
        """
        if 'katex-display' in self.classes(node):
            return True
        if node.tag == 'math':
            return node.attrs.get('display') == 'block'
        if 'display:block' in node.attrs.get('style', '').replace(' ', ''):
            return True
        return self.has_display_marker(node)

    def has_display_marker(self, node: Node) -> bool:
        """Report whether a descendant marks the formula as displayed.
        """
        for child in node.children:
            if not isinstance(child, Node):
                continue
            if 'katex-display' in self.classes(child):
                return True
            if child.tag == 'math' and child.attrs.get('display') == 'block':
                return True
            if self.has_display_marker(child):
                return True
        return False

    def is_verbatim(self, node: Node) -> bool:
        """Report whether the element preserves the text as typed.
        """
        if USER_COPY_ATTR in node.attrs:
            return True
        return any(name.startswith('whitespace-pre')
                   for name in self.classes(node))

    def is_block(self, node: Node) -> bool:
        """Report whether the element starts a new Markdown block.
        """
        if self.is_math(node):
            return self.is_display_math(node)
        return node.tag in BLOCK_TAGS


def html_to_markdown(html: str, math: MathDelimiters = DOLLAR_MATH) -> str:
    """Convert one ChatGPT message's HTML into Markdown.

    Parameters
    ----------
    html : str
        Inner HTML of a message body as rendered by ChatGPT.
    math : MathDelimiters, default DOLLAR_MATH
        Delimiters wrapped around each recovered formula.

    Returns
    -------
    str
        Markdown with LaTeX restored from the KaTeX annotations, no
        leading or trailing blank lines.

    Notes
    -----
    - Conversion is pure: it needs no browser, so a saved fragment of
      page HTML round trips identically to a live one.
    """
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return _Converter(math).convert(builder.root)
