"""Assemble extracted messages into an exportable document.

Notes
-----
- Markdown and text carry the same message bodies; they differ only in
  how the header and the speaker labels are marked up, so a formula is
  identical LaTeX in both.
- PDF is a typeset view of that same Markdown, not a second rendering
  path: formulas appear as their LaTeX source, since typesetting them
  would mean loading a math renderer from the network.
"""
import html
from collections.abc import Sequence
from datetime import datetime

from chatgpt_exporter.extract import ExportError, Message
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

SPEAKERS = {'user': 'User', 'assistant': 'Assistant'}

RULE_WIDTH = 80

PDF_MARGIN = {'top': '20mm', 'right': '15mm', 'bottom': '20mm', 'left': '15mm'}

PDF_STYLE = """
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial,
        sans-serif;
    max-width: 800px;
    margin: 40px auto;
    padding: 20px;
    line-height: 1.6;
    color: #1a1a1a;
}
h1 { font-size: 24px; margin-bottom: 20px;
     border-bottom: 2px solid #e5e5e5; padding-bottom: 10px; }
.meta { font-size: 12px; color: #666; margin-bottom: 30px; }
.message { margin-bottom: 30px; padding: 15px; border-radius: 8px; }
.user { background: #f3f4f6; }
.assistant { background: #ffffff; border: 1px solid #e5e5e5; }
.speaker { font-weight: 600; margin-bottom: 10px; font-size: 14px; }
.content { white-space: pre-wrap; font-size: 13px;
           font-family: 'SFMono-Regular', Menlo, Consolas, monospace; }
"""


def speaker_label(role: str) -> str:
    """Return the display name for an author role.
    """
    return SPEAKERS.get(role, role.replace('_', ' ').capitalize())


def render_markdown(messages: Sequence[Message], url: str,
                    exported_at: datetime) -> str:
    """Assemble messages into a Markdown document.

    Parameters
    ----------
    messages : Sequence[Message]
        Conversation turns, already converted to Markdown.
    url : str
        Conversation URL, recorded in the header.
    exported_at : datetime
        Export timestamp, recorded in the header.

    Returns
    -------
    str
        A document ending in a trailing newline.
    """
    lines = [
        '# ChatGPT Conversation Export',
        '',
        f'**Exported:** {exported_at.isoformat()}  ',
        f'**URL:** {url}  ',
        f'**Messages:** {len(messages)}',
        '',
        '---',
        '',
        ]
    for message in messages:
        lines.extend([
            f'**{speaker_label(message.role)}:**',
            '',
            message.content,
            '',
            '---',
            '',
            ])
    return '\n'.join(lines).rstrip('\n') + '\n'


def render_text(messages: Sequence[Message], url: str,
                exported_at: datetime) -> str:
    """Assemble messages into a plain text document.

    Parameters
    ----------
    messages : Sequence[Message]
        Conversation turns, already converted to Markdown.
    url : str
        Conversation URL, recorded in the header.
    exported_at : datetime
        Export timestamp, recorded in the header.

    Returns
    -------
    str
        A document ending in a trailing newline; formulas keep their
        LaTeX delimiters, which is the only way math survives as text.
    """
    lines = [
        'ChatGPT Conversation Export',
        f'Exported: {exported_at.isoformat()}',
        f'URL: {url}',
        f'Messages: {len(messages)}',
        '',
        '=' * RULE_WIDTH,
        '',
        ]
    for message in messages:
        lines.extend((f'{speaker_label(message.role)}:', '', message.content, '', '-' * RULE_WIDTH, ''))
    return '\n'.join(lines).rstrip('\n') + '\n'


def render_pdf(messages: Sequence[Message], url: str, exported_at: datetime, *,
               headless: bool = True) -> bytes:
    """Typeset messages as a PDF through headless Chromium.

    Parameters
    ----------
    messages : Sequence[Message]
        Conversation turns, already converted to Markdown.
    url : str
        Conversation URL, recorded in the header.
    exported_at : datetime
        Export timestamp, recorded in the header.
    headless : bool, default True
        Run Chromium without a visible window.

    Returns
    -------
    bytes
        A4 PDF bytes.

    Raises
    ------
    ExportError
        If Chromium is unavailable or fails to produce the document.

    Notes
    -----
    - Message bodies are HTML escaped and laid out `pre-wrap`, so a
      formula shows as its LaTeX source rather than being typeset; the
      page loads nothing over the network.
    """
    blocks = []
    for message in messages:
        role = 'user' if message.role == 'user' else 'assistant'
        blocks.append(
            f'<div class="message {role}">'
            f'<div class="speaker">{html.escape(speaker_label(message.role))}'
            '</div>'
            f'<div class="content">{html.escape(message.content)}</div>'
            '</div>')
    document = (
        '<!DOCTYPE html><html><head><meta charset="UTF-8">'
        f'<style>{PDF_STYLE}</style></head><body>'
        '<h1>ChatGPT Conversation Export</h1>'
        '<div class="meta">'
        f'<div>Exported: {html.escape(exported_at.isoformat())}</div>'
        f'<div>URL: {html.escape(url)}</div>'
        f'<div>Messages: {len(messages)}</div>'
        '</div>'
        f'{"".join(blocks)}'
        '</body></html>')
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=headless)
            try:
                page = browser.new_page()
                page.set_content(document, wait_until='load')
                return page.pdf(format='A4', margin=PDF_MARGIN,
                                print_background=True)
            finally:
                browser.close()
    except PlaywrightError as error:
        if "Executable doesn't exist" in str(error):
            raise ExportError(
                'Chromium is not installed for Playwright. '
                'Run: playwright install chromium') from error
        raise ExportError(f'Failed to render PDF: {error}') from error


def default_filename(export_format: str, exported_at: datetime) -> str:
    """Build a timestamped output filename for an export format.
    """
    stamp = exported_at.strftime('%Y%m%d-%H%M%S')
    return f'chatgpt-export-{stamp}.{export_format}'
