"""MCP server that exports a shared ChatGPT conversation as Markdown.
"""
from datetime import datetime, timezone
from typing import Literal

from chatgpt_exporter.extract import ExportError, extract_conversation
from chatgpt_exporter.markdown import MATH_STYLES
from chatgpt_exporter.render import render_markdown
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

server = MCPServer('chatgpt-exporter')


@server.tool(structured_output=False)
def export_conversation(
        url: str,
        math: Literal['dollar', 'bracket'] = 'dollar') -> str:
    r"""Export a shared ChatGPT conversation as Markdown with LaTeX intact.

    Parameters
    ----------
    url : str
        Share link, e.g. https://chatgpt.com/share/<id>. The host must be
        chatgpt.com or chat.openai.com, unless the server's
        CHATGPT_EXPORTER_DOMAINS environment variable replaces that list.
    math : {'dollar', 'bracket'}, default 'dollar'
        Formula delimiters: 'dollar' writes $x$ and $$x$$, 'bracket'
        writes \(x\) and \[x\].

    Returns
    -------
    str
        Markdown document: a header with the URL and message count, then
        each turn under its speaker label.

    Raises
    ------
    ToolError
        The URL is rejected, the share link is not found, the page times
        out or yields no messages, Chromium is not installed, or the
        browser fails.

    Examples
    --------
    >>> export_conversation('https://chatgpt.com/share/abc123')
    >>> export_conversation('https://chatgpt.com/share/abc123', 'bracket')
    """
    try:
        messages = extract_conversation(url, math=MATH_STYLES[math])
    except ExportError as error:
        raise ToolError(str(error)) from error
    return render_markdown(messages, url, datetime.now(timezone.utc))


def main() -> None:
    """Serve the exporter over stdio.
    """
    server.run()


if __name__ == '__main__':
    main()
