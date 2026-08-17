"""Cover document assembly for the text-based formats.
"""
from datetime import datetime, timezone

from chatgpt_exporter.extract import Message
from chatgpt_exporter.render import default_filename, render_markdown
from chatgpt_exporter.render import render_text, speaker_label

EXPORTED_AT = datetime(2026, 8, 16, 21, 30, 45, tzinfo=timezone.utc)

MESSAGES = [
    Message('user', r'Integrate $x^2$.'),
    Message('assistant', '$$\n\\int x^2 dx = \\frac{x^3}{3}\n$$'),
    ]


def test_markdown_document_keeps_math_untouched():
    """Verify assembly never re-escapes or rewraps message bodies.

    Mutation: escaping message content while assembling, which turns
        $$ into \\$\\$ and breaks every formula in the export.
    Oracle: the message bodies themselves, compared as substrings.
    """
    document = render_markdown(MESSAGES, 'https://example.org/c', EXPORTED_AT)
    assert '$$\n\\int x^2 dx = \\frac{x^3}{3}\n$$' in document
    assert r'Integrate $x^2$.' in document


def test_markdown_header_records_url_count_and_timestamp():
    """Verify the header states what was exported and from where.

    Mutation: writing len(messages) - 1, or dropping the URL line.
    Oracle: hand-computed header lines for a two-message fixture.
    """
    document = render_markdown(MESSAGES, 'https://example.org/c', EXPORTED_AT)
    assert '**URL:** https://example.org/c' in document
    assert '**Messages:** 2' in document
    assert '**Exported:** 2026-08-16T21:30:45+00:00' in document


def test_every_message_is_labeled_and_separated():
    """Verify no turn is dropped or merged into its neighbor.

    Mutation: an off-by-one in the message loop, or omitting the rule
        between turns so two speakers run together.
    Oracle: hand-counted labels and separators for two messages.
    """
    document = render_markdown(MESSAGES, 'https://example.org/c', EXPORTED_AT)
    assert document.count('**User:**') == 1
    assert document.count('**Assistant:**') == 1
    assert document.count('\n---\n') == 3


def test_text_document_carries_the_same_bodies():
    """Verify the text format degrades framing only, never content.

    Mutation: stripping math delimiters for the text format, which
        loses the only marker that makes LaTeX recoverable.
    Oracle: the same message bodies used for the Markdown assertion.
    """
    document = render_text(MESSAGES, 'https://example.org/c', EXPORTED_AT)
    assert '$$\n\\int x^2 dx = \\frac{x^3}{3}\n$$' in document
    assert 'User:' in document and 'Assistant:' in document


def test_unknown_roles_keep_their_own_label():
    """Verify a non-user role is not silently relabeled Assistant.

    Mutation: mapping everything that is not 'user' to 'Assistant',
        which hides tool and system turns in the transcript.
    Oracle: hand-computed labels for the three role spellings.
    """
    assert speaker_label('user') == 'User'
    assert speaker_label('assistant') == 'Assistant'
    assert speaker_label('tool') == 'Tool'


def test_default_filename_is_timestamped_per_format():
    """Verify the extension follows the requested format.

    Mutation: hardcoding '.md', which names every PDF export .md.
    Oracle: hand-computed names for the export timestamp.
    """
    assert default_filename('md', EXPORTED_AT) == (
        'chatgpt-export-20260816-213045.md')
    assert default_filename('pdf', EXPORTED_AT) == (
        'chatgpt-export-20260816-213045.pdf')
