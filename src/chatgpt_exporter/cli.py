"""Command line entry point for the conversation exporter.
"""
import argparse
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from chatgpt_exporter.extract import DEFAULT_DOMAINS, DOMAINS_ENV_VAR
from chatgpt_exporter.extract import ExportError, extract_conversation
from chatgpt_exporter.extract import resolve_domains, validate_url
from chatgpt_exporter.markdown import MATH_STYLES
from chatgpt_exporter.render import default_filename, render_markdown
from chatgpt_exporter.render import render_pdf, render_text

DESCRIPTION = """\
Export a shared ChatGPT conversation to Markdown, plain text, or PDF.

Formulas are recovered as the LaTeX ChatGPT was given, read from the
page's math source attributes, so math survives the export instead of
collapsing into the glyph soup a text scrape returns.
"""

EPILOG = f"""\
The conversation URL is always an argument; none is built in. Its host
must be one of {', '.join(DEFAULT_DOMAINS)}, which --domain or the
{DOMAINS_ENV_VAR} environment variable (comma separated) replaces.
"""

STDOUT_TARGET = '-'


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the `chatgpt-exporter` command.
    """
    parser = argparse.ArgumentParser(
        prog='chatgpt-exporter',
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        'url',
        help='URL of the shared conversation to export')
    parser.add_argument(
        '-f', '--format',
        choices=('md', 'txt', 'pdf'),
        default='md',
        help='output format (default: %(default)s)')
    parser.add_argument(
        '-o', '--output',
        help=f'output file, or {STDOUT_TARGET} for stdout '
             '(default: a timestamped file in the current directory)')
    parser.add_argument(
        '--math',
        choices=tuple(MATH_STYLES),
        default='dollar',
        help='math delimiters: dollar writes $x$ and $$x$$, bracket '
             'writes \\(x\\) and \\[x\\] (default: %(default)s)')
    parser.add_argument(
        '--domain',
        action='append',
        dest='domains',
        metavar='DOMAIN',
        help='allowed host for the URL; repeatable, replaces the default')
    parser.add_argument(
        '--timeout',
        type=float,
        default=60.0,
        help='seconds to wait for the page to load (default: %(default)s)')
    parser.add_argument(
        '--settle',
        type=float,
        default=3.0,
        help='seconds to wait for math typesetting after the first '
             'message appears (default: %(default)s)')
    parser.add_argument(
        '--headed',
        action='store_true',
        help='show the browser window instead of running headless')
    parser.add_argument(
        '-q', '--quiet',
        action='store_true',
        help='suppress progress output on stderr')
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one export and report the outcome.

    Parameters
    ----------
    argv : Sequence[str] | None, default None
        Command line arguments, `sys.argv[1:]` when omitted.

    Returns
    -------
    int
        0 on success, 1 when the export fails.

    Notes
    -----
    - Progress goes to stderr so that `--output -` leaves stdout
      carrying nothing but the document.
    """
    args = build_parser().parse_args(argv)

    def report(message: str) -> None:
        if not args.quiet:
            print(message, file=sys.stderr)

    exported_at = datetime.now(timezone.utc)
    try:
        # Notes:
        # - Validate before announcing progress, so a rejected URL
        #   fails immediately instead of behind a loading message.
        validate_url(args.url, resolve_domains(args.domains))
        report('Loading conversation...')
        messages = extract_conversation(
            args.url,
            domains=args.domains,
            math=MATH_STYLES[args.math],
            timeout=args.timeout,
            settle=args.settle,
            headless=not args.headed)
        report(f'Extracted {len(messages)} messages')
        if args.format == 'pdf':
            payload = render_pdf(messages, args.url, exported_at,
                                 headless=not args.headed)
        elif args.format == 'txt':
            payload = render_text(messages, args.url, exported_at).encode()
        else:
            payload = render_markdown(messages, args.url, exported_at).encode()
    except ExportError as error:
        print(f'error: {error}', file=sys.stderr)
        return 1

    target = args.output or default_filename(args.format, exported_at)
    if target == STDOUT_TARGET:
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()
        return 0
    path = Path(target)
    path.write_bytes(payload)
    report(f'Wrote {path} ({len(payload)} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
