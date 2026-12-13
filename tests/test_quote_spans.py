"""Excerpts must come from the source, even when matching ignores typography."""

import pytest

from claimcite.text import quote_excerpt


@pytest.mark.parametrize(
    ("quote", "source", "expected"),
    [
        ("a direct quote", "Before a direct quote after", "a direct quote"),
        ("a direct quote", "Before A\n   direct quote after", "A direct quote"),
        (
            "降温应遵循先降温后转运的原则",
            "请降温应遵循 “先降温，后转运” 的原则。",
            "降温应遵循 “先降温，后转运” 的原则",
        ),
        ("P <= 0.05", "Result (P ≤ ０．０５) here", "P ≤ ０．０５"),
        ("weight 5%", "Weight ５％", None),
        ("5 mg", "５ mg", "５ mg"),
        ("Q", "one q", "q"),
        ("first…last", "A first example with a last part", "first…"),
        ("first...last", "last before first", None),
        ("5 mg", "15 mg", None),
        ("100 m", "100 mg per day", None),
        ("treated TB", "untreated TB", None),
        ("treated TB", "untreated TB but Treated TB", "Treated TB"),
        ("treated TB", "untreated TB but treated TB", "treated TB"),
        ("treated TB", "untreated TB and reTREATED TB", None),
        ("47", "Age group (47+)", None),
        ("35 cups", "3.5 cups", None),
        ("P > 0.001", "P < 0.001", None),
        ("…", "unrelated text", None),
        ("不存在", "an English source", None),
    ],
)
def test_quote_excerpt(quote, source, expected):
    assert quote_excerpt(quote, source) == expected


def test_excerpt_is_bounded_without_unquoted_context():
    quote = "a" * 200
    assert quote_excerpt(quote, f"before {quote} after") == "a" * 179 + "…"
