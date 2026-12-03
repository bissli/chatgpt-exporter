import asyncio

from chatgpt_exporter.server import server
from mcp import Client


async def call_export(arguments):
    async with Client(server) as client:
        return await client.call_tool('export_conversation', arguments)


def test_rejected_url_reaches_client_as_tool_error(monkeypatch):
    """Verify an ExportError reaches the client with its own message.

    Mutation: dropping the ExportError -> ToolError conversion, which
        makes the SDK replace the message with a bare crash notice.
    Oracle: validate_url's message for a host off the allowlist.
    """
    monkeypatch.delenv('CHATGPT_EXPORTER_DOMAINS', raising=False)
    result = asyncio.run(call_export({'url': 'https://example.com/share/x'}))
    assert result.is_error
    assert "Host 'example.com' is not one of" in result.content[0].text


async def list_tool_schemas():
    async with Client(server) as client:
        return (await client.list_tools()).tools


def test_export_returns_markdown_once():
    """Verify the tool sends its Markdown as text only, with no copy.

    Mutation: dropping structured_output=False, which makes the SDK add
        a {"result": ...} schema and send the document a second time.
    Oracle: the MCP spec, where a tool with no outputSchema returns
        content alone.
    """
    tool = asyncio.run(list_tool_schemas())[0]
    assert tool.name == 'export_conversation'
    assert tool.output_schema is None
