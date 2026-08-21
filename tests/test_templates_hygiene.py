"""
Template hygiene checks.

These exist because the same mistake has now shipped to production twice, in
eight separate templates. A grep in CI is cheaper than another screenshot from
a villager.
"""

import pathlib
import re

import pytest

TEMPLATE_ROOT = pathlib.Path(__file__).resolve().parent.parent / "src" / "tollered"


def _templates():
    return sorted(TEMPLATE_ROOT.rglob("*.html"))


def test_there_are_templates_to_check():
    """Guard against the glob silently matching nothing."""
    assert len(_templates()) > 20


def test_no_multiline_hash_comments():
    """
    Django's {# #} comment is single-line only. Spread one over two lines and
    everything after the first line renders as page text — including any
    template tags inside it, which then execute. That is how a note about the
    CSRF token ended up issuing a cookie on every reading page, and how an
    explanation of the copy button ended up visible next to it.

    Use {% comment %}...{% endcomment %} for anything longer than one line.
    """
    offenders = []
    for path in _templates():
        for number, line in enumerate(path.read_text().split("\n"), 1):
            for match in re.finditer(r"\{#", line):
                if "#}" not in line[match.end() :]:
                    offenders.append(
                        "{}:{}: {}".format(
                            path.relative_to(TEMPLATE_ROOT), number, line.strip()[:70]
                        )
                    )
    assert not offenders, (
        "multi-line {# #} comments render as page text:\n" + "\n".join(offenders)
    )


def test_no_unclosed_comment_tags():
    """A {% comment %} without its endcomment swallows the rest of the file."""
    offenders = []
    for path in _templates():
        text = path.read_text()
        opened = len(re.findall(r"\{%\s*comment\s*%\}", text))
        closed = len(re.findall(r"\{%\s*endcomment\s*%\}", text))
        if opened != closed:
            offenders.append(
                "{}: {} comment, {} endcomment".format(
                    path.relative_to(TEMPLATE_ROOT), opened, closed
                )
            )
    assert not offenders, "\n".join(offenders)


@pytest.mark.parametrize(
    "pattern,reason",
    [
        (r"codeberg\.org/dukop", "links to upstream's repo, not ours"),
        (r"https?://dukop\.dk", "links to upstream's site"),
        (r"\bDuk Op\b", "upstream's brand name"),
    ],
)
def test_no_upstream_branding_in_templates(pattern, reason):
    offenders = []
    for path in _templates():
        for number, line in enumerate(path.read_text().split("\n"), 1):
            if re.search(pattern, line):
                offenders.append(
                    "{}:{}".format(path.relative_to(TEMPLATE_ROOT), number)
                )
    assert not offenders, "{}:\n{}".format(reason, "\n".join(offenders))
