"""Cover URL admission and domain resolution.

Browser-driven extraction itself is not covered here: it needs a live
share page, so `extract_conversation` is exercised by running the CLI
against a real URL.
"""
import pytest

from chatgpt_exporter.extract import DEFAULT_DOMAINS, DOMAINS_ENV_VAR
from chatgpt_exporter.extract import ExportError, messages_from_records
from chatgpt_exporter.extract import resolve_domains, validate_url


def record(key, role, turn, y, html):
    """Build one harvest record the way the page script reports it.
    """
    return {'key': key, 'role': role, 'turn': turn, 'y': y, 'html': html}


def test_lookalike_host_is_rejected():
    """Verify a domain must match as host or subdomain, not substring.

    Mutation: matching with 'domain in host' (what the JS original
        did), which admits chatgpt.com.attacker.example.
    Oracle: boundary pair straddling the suffix rule - one host that
        ends in the domain and one that merely contains it.
    """
    assert validate_url('https://chatgpt.com/share/x', DEFAULT_DOMAINS)
    with pytest.raises(ExportError):
        validate_url('https://chatgpt.com.attacker.example/share/x',
                     DEFAULT_DOMAINS)


def test_subdomain_of_an_allowed_domain_is_accepted():
    """Verify a real subdomain still passes the suffix rule.

    Mutation: comparing hosts with equality only, which rejects every
        subdomain ChatGPT serves shares from.
    Oracle: hand-picked subdomain of an allowed domain.
    """
    url = 'https://share.chatgpt.com/share/x'
    assert validate_url(url, DEFAULT_DOMAINS) == url


def test_non_http_schemes_are_rejected():
    """Verify only http(s) URLs reach the browser.

    Mutation: dropping the scheme check, which lets file:// and
        javascript: through to page.goto.
    Oracle: hand-picked scheme on an otherwise allowed host.
    """
    with pytest.raises(ExportError):
        validate_url('file://chatgpt.com/etc/passwd', DEFAULT_DOMAINS)


def test_domain_precedence_is_argument_then_env_then_default(monkeypatch):
    """Verify each domain source overrides the one below it.

    Mutation: reading the environment before the argument, or ignoring
        one source entirely.
    Oracle: three hand-set configurations, one per precedence level.
    """
    monkeypatch.setenv(DOMAINS_ENV_VAR, 'env.example, other.example')
    assert resolve_domains(['arg.example']) == ('arg.example',)
    assert resolve_domains() == ('env.example', 'other.example')
    monkeypatch.delenv(DOMAINS_ENV_VAR)
    assert resolve_domains() == DEFAULT_DOMAINS


def test_records_are_ordered_by_turn_not_by_harvest_order():
    """Verify a virtualized page's out-of-order harvest is resequenced.

    Mutation: keeping harvest order, or sorting by the document offset
        first - offsets are measured at different scroll positions, so
        they put turn 12 before turn 3 whenever the page grew between
        the two harvests.
    Oracle: hand-ordered turn numbers against deliberately misleading
        offsets.
    """
    harvested = [
        record('c', 'user', 12, 90.0, '<p>third</p>'),
        record('a', 'user', 3, 800.0, '<p>first</p>'),
        record('b', 'assistant', 4, 400.0, '<p>second</p>'),
        ]
    assert [message.content for message in messages_from_records(harvested)] == [
        'first', 'second', 'third']


def test_a_remounted_message_keeps_its_longest_capture():
    """Verify a mid-typeset capture never wins over the full one.

    Mutation: last write wins, or first write wins - either drops the
        complete body when the same turn is harvested twice while
        scrolling past it.
    Oracle: hand-built pair of captures for one key, short seen last.
    """
    harvested = [
        record('a', 'assistant', 1, 0.0, '<p>full body here</p>'),
        record('a', 'assistant', 1, 0.0, '<p>part</p>'),
        ]
    messages = messages_from_records(harvested)
    assert len(messages) == 1
    assert messages[0].content == 'full body here'


def test_records_without_a_turn_number_sort_after_numbered_ones():
    """Verify a missing turn number cannot reorder the conversation.

    Mutation: comparing None against int, which raises TypeError, or
        coercing None to 0, which hoists the record to the front.
    Oracle: hand-built mix of numbered and unnumbered records.
    """
    harvested = [
        record('b', 'user', None, 10.0, '<p>tail</p>'),
        record('a', 'user', 5, 900.0, '<p>head</p>'),
        ]
    assert [message.content for message in messages_from_records(harvested)] == [
        'head', 'tail']


def test_empty_bodies_are_dropped():
    """Verify a mounted but contentless element is not exported.

    Mutation: appending every record, which emits blank turns for the
        scaffolding elements a share page mounts around messages.
    Oracle: hand-built record whose HTML renders to nothing.
    """
    harvested = [
        record('a', 'user', 1, 0.0, '<div><svg><path d="M0"/></svg></div>'),
        record('b', 'user', 2, 1.0, '<p>kept</p>'),
        ]
    assert [message.content for message in messages_from_records(harvested)] == [
        'kept']


def test_blank_env_value_falls_back_to_the_default(monkeypatch):
    """Verify an empty override does not admit every host.

    Mutation: returning the parsed empty tuple, which makes the
        any() host test vacuously false and rejects everything - or,
        with an inverted guard, admits everything.
    Oracle: hand-set blank environment value.
    """
    monkeypatch.setenv(DOMAINS_ENV_VAR, ' , ')
    assert resolve_domains() == DEFAULT_DOMAINS
