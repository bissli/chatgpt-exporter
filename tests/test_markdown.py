"""Cover the HTML to Markdown conversion, math first.

`LIVE_*` fixtures are captured verbatim from a shared conversation and
carry the source in `data-math-source` with an `aria-hidden` glyph
layout beside it. The remaining fixtures reproduce the MathML shape,
which builds that typeset with MathML enabled emit instead.
"""
from chatgpt_exporter.markdown import BRACKET_MATH, html_to_markdown

LIVE_INLINE_MATH = r"""
<p data-start="1215" data-end="1276">For the <span data-start="1223"
data-end="1234" role="math" aria-label="[15,20]" data-math-source="[15,20]"
data-client-katex-layout=""><span class="katex"><span class="katex-html"
aria-hidden="true"><span class="base"><span class="strut"
style="height:1em;vertical-align:-0.25em;"></span><span class="mopen">[
</span><span class="mord">15</span><span class="mpunct">,</span><span
class="mord">20</span><span class="mclose">]</span></span></span></span>
</span> gap, every annual forward is collinear in</p>
"""

LIVE_DISPLAY_MATH = r"""
<span data-start="1278" data-end="1298" role="math"
aria-label="\log(2L+\tau)," data-math-source="\log(2L+\tau),"
data-client-katex-layout="" style="display: block;"><span
class="katex-display"><span class="katex"><span class="katex-html"
aria-hidden="true"><span class="base"><span class="mop">lo<span
style="margin-right:0.01389em;">g</span></span><span class="mopen">(</span>
<span class="mord">2</span><span class="mord mathnormal">L</span><span
class="mbin">+</span><span class="mord mathnormal">τ</span><span
class="mclose">)</span><span class="mpunct">,</span></span></span></span>
</span></span>
"""

LIVE_MATH_WITHOUT_SOURCE_ATTR = r"""
<p><span role="math" aria-label="\alpha^2"><span class="katex"><span
class="katex-html" aria-hidden="true"><span class="mord">GLYPHS</span>
</span></span></span></p>
"""

INLINE_MATH = r"""
<p>The identity <span class="katex"><span class="katex-mathml"><math
xmlns="http://www.w3.org/1998/Math/MathML"><semantics><mrow><msup><mi>e</mi>
<mrow><mi>i</mi><mi>&#960;</mi></mrow></msup><mo>+</mo><mn>1</mn><mo>=</mo>
<mn>0</mn></mrow><annotation encoding="application/x-tex">e^{i\pi} + 1 = 0
</annotation></semantics></math></span><span class="katex-html"
aria-hidden="true"><span class="base">e i π + 1 = 0</span></span></span>
is famous.</p>
"""

DISPLAY_MATH = r"""
<p>Then:</p>
<span class="katex-display"><span class="katex"><span class="katex-mathml">
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics>
<mrow><mi>x</mi></mrow><annotation encoding="application/x-tex">
\int_0^1 x^2\,dx = \frac{1}{3}</annotation></semantics></math></span>
<span class="katex-html" aria-hidden="true"><span class="base">JUNK</span>
</span></span></span>
<p>which follows.</p>
"""

UNANNOTATED_MATH = r"""
<p><span class="katex"><span class="katex-mathml"><math><semantics><mrow>
<mi>x</mi></mrow></semantics></math></span><span class="katex-html"
aria-hidden="true"><span>x</span><span>x</span></span></span></p>
"""

CODE_BLOCK = """
<pre><div class="contain-inline-size"><div class="flex items-center">python
<button class="flex gap-1">Copy code</button></div><div class="overflow-y-auto">
<code class="whitespace-pre! language-python">def area(r):
    return 3.14 * r ** 2
</code></div></div></pre>
"""

CODE_CARD = """
<div><p>Run:</p><span data-message-content-controls=""><button type="button"
aria-label="Copy code"><svg aria-hidden="true"></svg></button></span>
<div><span>bash</span></div><pre><code data-code-language="bash"><!--if-->git pull
git push<!--/if--></code></pre><p>Then check.</p></div>
"""

REASONING_SUMMARY = """
<div data-assistant-markdown-root=""><div aria-busy="false"><div
data-assistant-reasoning-summary="">Worked for 24s</div><p
data-d-component="text">The answer.</p></div></div>
"""

USER_COPY = r"""
<div data-user-message-bubble=""><p data-user-message-copy="">Prove $a_n$
and keep the *stars*.</p></div>
"""

RENDERED_MATH = r"""
<p>Euler gives <span data-assistant-math-rendered="inline"><span><span
class="katex"><math xmlns="http://www.w3.org/1998/Math/MathML"><semantics>
<mrow><msup><mi>e</mi><mrow><mi>i</mi><mi>&#960;</mi></mrow></msup></mrow>
<annotation encoding="application/x-tex">e^{i\pi}</annotation></semantics>
</math></span></span></span> and <span data-assistant-math-rendered="display"
><span><span class="katex-display"><span class="katex"><math display="block">
<semantics><mrow><mi>x</mi></mrow><annotation encoding="application/x-tex"
>\int_0^1 x\,dx</annotation></semantics></math></span></span></span></span>
follows.</p>
"""

CITATION = """
<p>Read the guide. <span data-d-component="popover-trigger"><span
data-d-component="badge"><div data-d-component="row"><span
data-d-component="favicon"><img
src="https://www.google.com/s2/favicons?domain=https://docs.example.com&amp;sz=32"
></span></div><div data-d-component="row"><div data-d-component="row"><span
class="truncate"><span data-d-component="text">Example [Docs]</span></span>
</div><div data-d-component="row"><span data-d-component="text">+1</span>
</div></div></span></span> Then
run it.</p>
"""

USER_MESSAGE = r"""
<div class="whitespace-pre-wrap">Show that \(\frac{d}{dx}e^x = e^x\)
and keep the *stars*.</div>
"""


def test_live_inline_math_comes_from_the_source_attribute():
    """Verify inline math on a real page becomes its authored TeX.

    Mutation: looking only for a MathML annotation, which this build
        does not emit, so the formula converts to the empty string and
        the sentence silently loses it.
    Oracle: hand-computed sentence against DOM captured from a share
        page.
    """
    assert html_to_markdown(LIVE_INLINE_MATH) == (
        'For the $[15,20]$ gap, every annual forward is collinear in')


def test_live_display_math_is_detected_by_the_wrapper_style():
    """Verify a block formula is not demoted to inline.

    Mutation: testing only for the katex-display class or a MathML
        display attribute, missing the inline display:block that marks
        display mode on the wrapper this build emits.
    Oracle: hand-computed block against DOM captured from a share page.
    """
    assert html_to_markdown(LIVE_DISPLAY_MATH) == (
        '$$\n'
        r'\log(2L+\tau),'
        '\n$$')


def test_aria_label_stands_in_for_a_missing_source_attribute():
    """Verify the role="math" label is read when the attribute is gone.

    Mutation: reading data-math-source only, which drops the formula
        entirely; or falling through to the glyph layout, which emits
        'GLYPHS' instead of the TeX.
    Oracle: hand-computed TeX against the label the wrapper carries.
    """
    assert html_to_markdown(LIVE_MATH_WITHOUT_SOURCE_ATTR) == r'$\alpha^2$'


def test_inline_math_uses_the_tex_annotation():
    """Verify inline KaTeX becomes the annotated TeX between dollars.

    Mutation: reading the element's text (the aria-hidden glyph run)
        instead of the annotation, or emitting no delimiters.
    Oracle: hand-computed line for the DOM KaTeX emits for this formula.
    """
    assert html_to_markdown(INLINE_MATH) == (
        r'The identity $e^{i\pi} + 1 = 0$ is famous.')


def test_display_math_becomes_a_fenced_block_between_paragraphs():
    """Verify display KaTeX becomes $$ on its own lines, not inline $.

    Mutation: reusing the inline delimiters for display math, or
        folding the formula into the neighboring paragraph.
    Oracle: hand-computed three-block document.
    """
    assert html_to_markdown(DISPLAY_MATH) == (
        'Then:\n'
        '\n'
        '$$\n'
        r'\int_0^1 x^2\,dx = \frac{1}{3}'
        '\n'
        '$$\n'
        '\n'
        'which follows.')


def test_bracket_style_swaps_both_delimiter_pairs():
    """Verify --math bracket switches inline and display delimiters.

    Mutation: swapping only the inline pair, or ignoring the argument.
    Oracle: hand-computed LaTeX bracket forms.
    """
    inline = html_to_markdown(INLINE_MATH, math=BRACKET_MATH)
    display = html_to_markdown(DISPLAY_MATH, math=BRACKET_MATH)
    assert inline == r'The identity \(e^{i\pi} + 1 = 0\) is famous.'
    assert display.splitlines()[2:5] == [
        r'\[', r'\int_0^1 x^2\,dx = \frac{1}{3}', r'\]']


def test_math_without_an_annotation_drops_the_glyph_duplicate():
    """Verify the aria-hidden branch never reaches the fallback text.

    Mutation: dropping the aria-hidden test in is_skipped, which makes
        the KaTeX glyph tree double every unannotated formula.
    Oracle: hand-computed 'x' against the 'xxx' the doubled tree gives.
    """
    assert html_to_markdown(UNANNOTATED_MATH) == 'x'


def test_code_block_keeps_language_and_drops_the_toolbar():
    """Verify a fence is read from `code`, not from the whole `pre`.

    Mutation: taking the text of `pre`, which prepends the language
        label and the copy button to the snippet.
    Oracle: hand-computed fence for ChatGPT's code block markup.
    """
    assert html_to_markdown(CODE_BLOCK) == (
        '```python\n'
        'def area(r):\n'
        '    return 3.14 * r ** 2\n'
        '```')


def test_verbatim_user_text_is_neither_escaped_nor_collapsed():
    r"""Verify hand-typed LaTeX in a user turn survives untouched.

    Mutation: running the escape pass over whitespace-pre-wrap text,
        which turns \\( into \\\\( and *stars* into \\*stars\\*.
    Oracle: the fixture's own source text, compared verbatim.
    """
    assert html_to_markdown(USER_MESSAGE) == (
        r'Show that \(\frac{d}{dx}e^x = e^x\)' '\nand keep the *stars*.')


def test_dollar_signs_in_prose_are_escaped():
    """Verify prose dollars cannot pair into a bogus formula.

    Mutation: dropping $ from the escape set, which makes '$5 and $6'
        render as math spanning the words between them.
    Oracle: hand-computed escaped line.
    """
    assert html_to_markdown('<p>It costs $5, not $6.</p>') == (
        r'It costs \$5, not \$6.')


def test_nested_list_items_are_indented_under_their_parent():
    """Verify nesting depth survives as Markdown indentation.

    Mutation: rendering nested items flat, or indenting by a fixed
        amount that does not match the parent marker width.
    Oracle: hand-computed list block.
    """
    html = ('<ol start="2"><li>outer'
            '<ul><li>inner</li></ul></li><li>next</li></ol>')
    assert html_to_markdown(html) == (
        '2. outer\n'
        '   - inner\n'
        '3. next')


def test_table_becomes_a_pipe_table_with_a_header_rule():
    """Verify a rendered table converts to GitHub table syntax.

    Mutation: omitting the --- separator row, or emitting it after
        every row instead of only after the header.
    Oracle: hand-computed three-line table.
    """
    html = ('<table><thead><tr><th>n</th><th>n squared</th></tr></thead>'
            '<tbody><tr><td>2</td><td>4</td></tr></tbody></table>')
    assert html_to_markdown(html) == (
        '| n | n squared |\n'
        '| --- | --- |\n'
        '| 2 | 4 |')


def test_inline_markup_and_links_round_trip():
    """Verify emphasis, code spans, and links keep their Markdown form.

    Mutation: dropping the whitespace shuffle in render_wrapped, which
        emits '** bold**' and stops the emphasis from opening.
    Oracle: hand-computed line.
    """
    html = ('<p>Use <strong> bold</strong> and <code>x = 1</code> '
            'per <a href="https://example.org/a">the guide</a>.</p>')
    assert html_to_markdown(html) == (
        'Use **bold** and `x = 1` per [the guide](https://example.org/a).')


def test_code_card_drops_only_the_label_beside_pre():
    """Verify a code card loses its label and keeps its other content.

    Mutation: keeping the label sibling, which emits 'bash' as a
        paragraph above the fence; ignoring data-code-language, which
        leaves the fence untagged; or returning the fence alone, which
        drops the paragraphs around it.
    Oracle: hand-computed Markdown for the card markup.
    """
    assert html_to_markdown(CODE_CARD) == (
        'Run:\n\n```bash\ngit pull\ngit push\n```\n\nThen check.')


def test_reasoning_summary_is_dropped():
    """Verify the 'Worked for' reasoning line stays out of the answer.

    Mutation: removing the reasoning-summary test from is_skipped.
    Oracle: the fixture's one prose paragraph.
    """
    assert html_to_markdown(REASONING_SUMMARY) == 'The answer.'


def test_user_copy_paragraph_is_verbatim():
    """Verify a user-copy paragraph is neither escaped nor collapsed.

    Mutation: dropping the attribute from is_verbatim, which escapes
        $ and * and folds the line break into a space.
    Oracle: the fixture's own source text, compared verbatim.
    """
    assert html_to_markdown(USER_COPY) == (
        'Prove $a_n$\nand keep the *stars*.')


def test_rendered_math_wrapper_keeps_display_math_on_its_own_lines():
    """Verify KaTeX MathML inside the new math wrapper keeps its TeX.

    Mutation: dropping the data-assistant-math-rendered test from
        is_math, which glues the displayed integral into the sentence.
    Oracle: hand-computed Markdown; KaTeX's MathML output carries the
        source in an application/x-tex annotation.
    """
    assert html_to_markdown(RENDERED_MATH) == (
        'Euler gives $e^{i\\pi}$ and\n\n'
        '$$\n\\int_0^1 x\\,dx\n$$\n\n'
        'follows.')


def test_citation_badge_becomes_an_inline_link_to_its_site():
    """Verify a source badge renders inline as a link to its site.

    Mutation: rendering the badge's rows as blocks, which splits the
        sentence and emits a bare favicon image; searching only the
        badge's outer spans, which misses the wrapped title; or
        dropping the +N count of further sources.
    Oracle: hand-computed Markdown for the badge markup.
    """
    assert html_to_markdown(CITATION) == (
        'Read the guide. '
        '([Example \\[Docs\\]](https://docs.example.com) +1) Then run it.')
