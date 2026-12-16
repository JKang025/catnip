"""Require a reason on type suppressions, including those in tests."""

import re
import tokenize
from pathlib import Path

import pytest

IGNORE = re.compile(r"#\s*(?:type:\s*ignore|pyrefly:\s*ignore|pyre-(?:ignore|fixme))\b")
JUSTIFIED = re.compile(r"\[[\w,-]+\]\s+#\s+\S")


def _unexplained(comment: str) -> bool:
    match = IGNORE.search(comment)
    return match is not None and not JUSTIFIED.match(comment, match.end())


@pytest.mark.parametrize(
    "comment",
    [
        "# type: ignore",
        "# pyrefly: ignore[bad-assignment]",
        "# type: ignore # Missing diagnostic code",
        "# pyre-fixme[7] # ",
    ],
)
def test_requires_code_and_reason(comment: str) -> None:
    assert _unexplained(comment)
    assert not _unexplained("# pyrefly: ignore[explicit-any] # Untyped vendor API")


def test_suppressions_are_explained() -> None:
    root = Path(__file__).resolve().parents[2]
    violations = []
    for path in root.rglob("*.py"):
        with tokenize.open(path) as stream:
            for token in tokenize.generate_tokens(stream.readline):
                if token.type == tokenize.COMMENT and _unexplained(token.string):
                    violations.append(f"{path.relative_to(root)}:{token.start[0]}")
    assert not violations, f"Add a diagnostic code and a reason at {violations}"
