"""Pull a shared ChatGPT conversation out of a live page.

The conversation is read from the rendered DOM through a headless
Chromium instance, because a share page is client rendered and its HTML
source carries no messages.

Notes
-----
- No conversation URL appears in this package. The target is always a
  caller argument; the domains it is checked against are a default that
  `--domain` or `CHATGPT_EXPORTER_DOMAINS` replaces.
- A host matches a domain only as that exact host or a subdomain of it,
  so a lookalike such as `chatgpt.com.example.net` is rejected.
- The page virtualizes its turn list: a turn scrolled out of view is
  unmounted from the DOM. Messages are therefore harvested at every
  scroll step and accumulated by id, because reading the DOM once at
  the bottom returns only the tail of the conversation.
"""
import os
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from chatgpt_exporter.markdown import DOLLAR_MATH, MathDelimiters
from chatgpt_exporter.markdown import html_to_markdown
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

DEFAULT_DOMAINS = ('chatgpt.com', 'chat.openai.com')

DOMAINS_ENV_VAR = 'CHATGPT_EXPORTER_DOMAINS'

ROLE_SELECTOR = '[data-message-author-role], [data-message-role]'

TURN_SELECTOR = '[data-testid^="conversation-turn-"]'

MESSAGE_SELECTOR = f'{ROLE_SELECTOR}, {TURN_SELECTOR}'

BODY_SELECTOR = (
    '.markdown, [class*="prose"], [class*="whitespace-pre"], '
    '[data-assistant-markdown-root], [data-user-message-bubble]')

MAX_SCROLL_STEPS = 400

SCROLL_SETTLE_MS = 250

QUIET_STEPS_AT_BOTTOM = 2

BODY_QUIET_SECONDS = 3.0

BODY_POLL_MS = 250

BODY_SIZE_SCRIPT = """
(selector) => Array.from(document.querySelectorAll(selector))
    .reduce((total, node) => total + node.innerHTML.length, 0)
"""

HARVEST_SCRIPT = """
(args) => {
    let nodes = Array.from(document.querySelectorAll(args.role));
    if (!nodes.length) {
        nodes = Array.from(document.querySelectorAll(args.turn));
        }
    const records = [];
    for (const node of nodes) {
        const holder = node.matches(args.role)
            ? node : node.querySelector(args.role);
        const role = holder
            ? holder.getAttribute('data-message-author-role')
                || holder.getAttribute('data-message-role')
            : 'unknown';
        const scope = holder || node;
        const turn = node.closest(args.turn);
        const label = turn ? turn.getAttribute('data-testid') || '' : '';
        const digits = label.replace(/\\D+/g, '');
        const body = scope.querySelector(args.body) || scope;
        const html = body.innerHTML;
        const key = scope.getAttribute('data-message-id') || scope.id
            || ('turn-' + digits + '-' + role);
        if (key in args.known && html.length <= args.known[key]) {
            continue;
            }
        records.push({
            key: key,
            role: role || 'unknown',
            turn: digits ? parseInt(digits, 10) : null,
            y: scope.getBoundingClientRect().top + window.scrollY,
            html: html,
            });
        }
    return records;
    }
"""

SCROLL_SCRIPT = """
(mode) => {
    let target = document.scrollingElement || document.documentElement;
    const first = document.querySelector(
        '[data-message-author-role], [data-message-role]');
    for (let node = first; node && node !== document.body;
         node = node.parentElement) {
        const overflow = getComputedStyle(node).overflowY;
        if ((overflow === 'auto' || overflow === 'scroll')
            && node.scrollHeight > node.clientHeight + 50) {
            target = node;
            break;
            }
        }
    if (mode === 'top') {
        target.scrollTop = 0;
        }
    else {
        target.scrollTop += Math.max(200, target.clientHeight * 0.8);
        }
    return {
        top: target.scrollTop,
        height: target.scrollHeight,
        client: target.clientHeight,
        };
    }
"""


class ExportError(Exception):
    """Raised when a conversation cannot be read or is not exportable.
    """


@dataclass(frozen=True)
class Message:
    """One turn of a conversation.

    Attributes
    ----------
    role : str
        Author role as ChatGPT labels it, e.g. `user` or `assistant`.
    content : str
        Message body already converted to Markdown, formulas included.
    """

    role: str
    content: str


def resolve_domains(overrides: Sequence[str] | None = None) -> tuple[str, ...]:
    """Decide which domains a conversation URL may point at.

    Parameters
    ----------
    overrides : Sequence[str] | None, default None
        Domains supplied by the caller; wins over every other source.

    Returns
    -------
    tuple[str, ...]
        Lowercased domains, in precedence order: caller overrides, then
        `CHATGPT_EXPORTER_DOMAINS` as a comma separated list, then
        `DEFAULT_DOMAINS`.
    """
    candidates = list(overrides or ())
    if not candidates:
        candidates = os.environ.get(DOMAINS_ENV_VAR, '').split(',')
    cleaned = tuple(item.strip().lower() for item in candidates if item.strip())
    return cleaned or DEFAULT_DOMAINS


def validate_url(url: str, domains: Sequence[str]) -> str:
    """Check that a URL is an http(s) address on an allowed domain.

    Parameters
    ----------
    url : str
        Conversation URL as given by the caller.
    domains : Sequence[str]
        Domains the URL's host must equal or be a subdomain of.

    Returns
    -------
    str
        The URL unchanged, once accepted.

    Raises
    ------
    ExportError
        If the URL is unparseable, is not http(s), or its host is
        outside `domains`.
    """
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
        raise ExportError(f'Not an http(s) URL: {url!r}')
    host = parsed.hostname.lower()
    allowed = [domain.lower() for domain in domains]
    if not any(host == domain or host.endswith(f'.{domain}')
               for domain in allowed):
        raise ExportError(
            f'Host {host!r} is not one of {", ".join(allowed)}. '
            f'Set {DOMAINS_ENV_VAR}, or pass --domain on the command '
            'line, to allow it.')
    return url.strip()


def messages_from_records(records: Iterable[dict],
                          math: MathDelimiters = DOLLAR_MATH) -> list[Message]:
    """Order harvested DOM records and convert their bodies.

    Parameters
    ----------
    records : Iterable[dict]
        Harvest records carrying `key`, `role`, `turn`, `y`, and `html`.
        The same message may appear more than once, since a turn can be
        harvested at several scroll positions.
    math : MathDelimiters, default DOLLAR_MATH
        Delimiters wrapped around each recovered formula.

    Returns
    -------
    list[Message]
        One message per distinct key, in conversation order, with empty
        bodies dropped.

    Notes
    -----
    - Duplicates resolve to the longest HTML seen, because a turn that
      has only just mounted can be captured mid-typeset.
    - Turn number orders the result and the document offset only breaks
      ties: offsets are measured at different scroll positions, so they
      are comparable only among records with no turn number.
    """
    longest: dict[str, dict] = {}
    for record in records:
        seen = longest.get(record['key'])
        if seen is None or len(record['html']) > len(seen['html']):
            longest[record['key']] = record
    ordered = sorted(
        longest.values(),
        key=lambda record: (
            record['turn'] if record['turn'] is not None else float('inf'),
            record['y']))
    messages = []
    for record in ordered:
        content = html_to_markdown(record['html'], math=math)
        if content:
            messages.append(Message(record['role'] or 'unknown', content))
    return messages


def extract_conversation(url: str, *, domains: Sequence[str] | None = None,
                         math: MathDelimiters = DOLLAR_MATH,
                         timeout: float = 60.0, settle: float = 3.0,
                         headless: bool = True) -> list[Message]:
    """Load a shared conversation and return its messages as Markdown.

    Parameters
    ----------
    url : str
        Conversation URL to open.
    domains : Sequence[str] | None, default None
        Domain allowlist override, as per `resolve_domains`.
    math : MathDelimiters, default DOLLAR_MATH
        Delimiters wrapped around each recovered formula.
    timeout : float, default 60.0
        Seconds allowed for navigation, for the first message to appear,
        and for message bodies to stop changing.
    settle : float, default 3.0
        Seconds to wait after the first message appears, before waiting
        for message bodies to go 3s without changing.
    headless : bool, default True
        Run Chromium without a visible window.

    Returns
    -------
    list[Message]
        Messages in conversation order; empty bodies are dropped.

    Raises
    ------
    ExportError
        If the URL is rejected, the page answers 404, Chromium is
        missing, the page never renders a message, or the conversation
        reads as empty.
    """
    target = validate_url(url, resolve_domains(domains))
    timeout_ms = timeout * 1000
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=headless)
            try:
                page = browser.new_page()
                response = page.goto(
                    target,
                    wait_until='networkidle',
                    timeout=timeout_ms)
                if response is not None and response.status == 404:
                    raise ExportError(
                        'Conversation not found (HTTP 404). The share link '
                        'may be deleted or no longer shared.')
                page.wait_for_selector(MESSAGE_SELECTOR, timeout=timeout_ms)
                page.wait_for_timeout(settle * 1000)
                # Message bodies keep filling in for several seconds
                # after the first one appears.
                deadline = time.monotonic() + timeout
                size, changed_at = -1, time.monotonic()
                while time.monotonic() < deadline:
                    current = page.evaluate(BODY_SIZE_SCRIPT, MESSAGE_SELECTOR)
                    if current != size:
                        size, changed_at = current, time.monotonic()
                    elif time.monotonic() - changed_at >= BODY_QUIET_SECONDS:
                        break
                    page.wait_for_timeout(BODY_POLL_MS)
                page.evaluate(SCROLL_SCRIPT, 'top')
                page.wait_for_timeout(SCROLL_SETTLE_MS)
                # Notes:
                # - Harvest on every step and keep the longest HTML
                #   seen per message: a turn that scrolls out of view
                #   is unmounted, and one that has only just mounted
                #   can still be mid-typeset.
                # - The step is a fraction of the viewport rather than
                #   a jump to the bottom, so every turn passes through
                #   the viewport and gets a chance to mount.
                harvested: list[dict] = []
                known: dict[str, int] = {}
                quiet = 0
                for _ in range(MAX_SCROLL_STEPS):
                    records = page.evaluate(HARVEST_SCRIPT, {
                        'known': known,
                        'role': ROLE_SELECTOR,
                        'turn': TURN_SELECTOR,
                        'body': BODY_SELECTOR,
                        })
                    for record in records:
                        harvested.append(record)
                        known[record['key']] = len(record['html'])
                    position = page.evaluate(SCROLL_SCRIPT, 'down')
                    at_bottom = (position['top'] + position['client']
                                 >= position['height'] - 2)
                    quiet = quiet + 1 if at_bottom and not records else 0
                    if quiet >= QUIET_STEPS_AT_BOTTOM:
                        break
                    page.wait_for_timeout(SCROLL_SETTLE_MS)
                messages = messages_from_records(harvested, math)
            finally:
                browser.close()
    except PlaywrightTimeoutError as error:
        raise ExportError(
            f'Timed out loading the conversation after {timeout:g}s. '
            'The page may be private, deleted, or slow to render.') from error
    except PlaywrightError as error:
        if "Executable doesn't exist" in str(error):
            raise ExportError(
                'Chromium is not installed for Playwright. '
                'Run: playwright install chromium') from error
        raise ExportError(f'Browser failure: {error}') from error
    if not messages:
        raise ExportError('No messages found in the conversation.')
    return messages
