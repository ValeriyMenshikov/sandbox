"""Contract-comparison helper for `tests/contract/`.

Phase 1 scaffolding for phases 2-7: this module gives later work a single place to assert "does
this live response still match the recorded dm contract" without each phase reinventing diffing
and volatile-field handling.

`docs/contracts/` (the default fixture directory) does not exist yet -- Фаза 0's plan to capture
it from a running dm instance was superseded; contracts will instead be derived from the dm C#
source in later phases. This module is built and unit-tested against harness-example fixtures
under `tests/contract/fixtures/` (see that directory's `_label` field), not against real dm
responses.

Fixture file format (JSON)::

    {
        "_label": "free-form note; ignored by the loader",
        "status_code": 200,
        "headers": {"content-type": "application/json"},
        "body": {"...": "..."}
    }

Usage::

    from tests.contract.helper import assert_matches_fixture

    response = httpx.get(f"{base_url}/user/register", ...)
    assert_matches_fixture(
        response,
        "register/success.json",              # resolved under fixture_dir
        header_keys=["content-type"],
        normalize_paths=["id", "created_at", "items[].token"],
    )
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

#: Default root fixtures are resolved under when `assert_matches_fixture` is given a bare name.
#: Phases 2-7 populate this directory; nothing in this module needs to change when they do.
DEFAULT_FIXTURE_DIR = Path("docs/contracts")

_NORMALIZED_SENTINEL = "<normalized>"
_MISSING = object()


class ContractResponse(Protocol):
    """Minimal shape a caller's HTTP response object must satisfy.

    `httpx.Response` already satisfies this; the protocol exists so unit tests of this module
    can pass a lightweight fake instead of making a real request.
    """

    status_code: int
    headers: Mapping[str, str]

    def json(self) -> Any:
        """Return the parsed JSON body."""
        ...


@dataclass(frozen=True)
class Fixture:
    """A stored contract fixture: expected status, headers of interest, and JSON body."""

    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None

    @classmethod
    def load(cls, path: Path) -> Fixture:
        """Load a fixture from `path`. Unknown top-level keys (e.g. `_label`) are ignored."""
        raw = json.loads(path.read_text())
        return cls(
            status_code=raw["status_code"],
            headers=raw.get("headers", {}),
            body=raw.get("body"),
        )


class ContractMismatchError(AssertionError):
    """Raised by `assert_matches_fixture` when a response does not match its fixture.

    The message is a path-qualified, line-per-difference diff -- see module docstring for an
    example. Deliberately a plain `AssertionError` subclass so `pytest.raises(AssertionError)`
    also catches it.
    """


@dataclass(frozen=True)
class _Mismatch:
    path: str
    fixture_value: Any
    actual_value: Any
    note: str = ""


def assert_matches_fixture(
    response: ContractResponse,
    fixture: Path | str,
    *,
    fixture_dir: Path | str = DEFAULT_FIXTURE_DIR,
    header_keys: Sequence[str] = (),
    normalize_paths: Sequence[str] = (),
) -> None:
    """Assert `response` matches the stored fixture, ignoring caller-declared volatile fields.

    Args:
        response: an object exposing `.status_code`, `.headers`, `.json()` -- e.g. an
            `httpx.Response`.
        fixture: either a path to a fixture file, or a bare name resolved under `fixture_dir`
            (e.g. `"register/success.json"` -> `"<fixture_dir>/register/success.json"`).
        fixture_dir: root directory `fixture` is resolved under when it is not itself an
            existing file. Defaults to `docs/contracts`; point it at
            `tests/contract/fixtures` to test against this module's own harness examples.
        header_keys: header names to compare (case-insensitive). Headers not listed here are
            ignored entirely -- most (`date`, `content-length`, ...) are inherently volatile and
            were never meant to be part of a contract.
        normalize_paths: dotted/bracketed paths into the JSON body whose *values* are ignored
            during comparison, e.g. `("id", "user.token", "items[].created_at")`. Both the
            fixture body and the live body are masked at these paths before diffing, so
            ids/tokens/timestamps can differ between runs without failing the contract. A path
            that is absent on one side is simply left alone (its absence is still reported as a
            normal missing-field mismatch).

    Raises:
        ContractMismatchError: with one line per difference (status_code, `headers['x']`,
            `body.foo.bar`, `body.items[2].id`, missing/extra keys, list-length differences).
    """
    resolved = Path(fixture)
    if not resolved.is_file():
        resolved = Path(fixture_dir) / fixture
    stored = Fixture.load(resolved)

    mismatches = _collect_mismatches(stored, response, header_keys, normalize_paths)
    if mismatches:
        raise ContractMismatchError(_format_mismatches(resolved, mismatches))


def _collect_mismatches(
    stored: Fixture,
    response: ContractResponse,
    header_keys: Sequence[str],
    normalize_paths: Sequence[str],
) -> list[_Mismatch]:
    mismatches: list[_Mismatch] = []

    if stored.status_code != response.status_code:
        mismatches.append(_Mismatch("status_code", stored.status_code, response.status_code))

    fixture_headers = {key.lower(): value for key, value in stored.headers.items()}
    for key in header_keys:
        fixture_value = fixture_headers.get(key.lower(), _MISSING)
        actual_value = response.headers.get(key, _MISSING)
        if fixture_value != actual_value:
            mismatches.append(_Mismatch(f"headers[{key!r}]", fixture_value, actual_value))

    normalized_fixture_body = _normalize(stored.body, normalize_paths)
    normalized_live_body = _normalize(response.json(), normalize_paths)
    _diff_values(normalized_fixture_body, normalized_live_body, "body", mismatches)

    return mismatches


def _diff_values(fixture_value: Any, actual_value: Any, path: str, out: list[_Mismatch]) -> None:
    if isinstance(fixture_value, dict) and isinstance(actual_value, dict):
        fixture_keys = set(fixture_value)
        actual_keys = set(actual_value)
        for key in sorted(fixture_keys - actual_keys):
            out.append(_Mismatch(f"{path}.{key}", fixture_value[key], _MISSING, "missing in actual"))
        for key in sorted(actual_keys - fixture_keys):
            out.append(_Mismatch(f"{path}.{key}", _MISSING, actual_value[key], "missing in fixture"))
        for key in sorted(fixture_keys & actual_keys):
            _diff_values(fixture_value[key], actual_value[key], f"{path}.{key}", out)
    elif isinstance(fixture_value, list) and isinstance(actual_value, list):
        if len(fixture_value) != len(actual_value):
            out.append(
                _Mismatch(
                    path,
                    f"list of {len(fixture_value)}",
                    f"list of {len(actual_value)}",
                    "length differs",
                )
            )
        for index, (fixture_item, actual_item) in enumerate(zip(fixture_value, actual_value, strict=False)):
            _diff_values(fixture_item, actual_item, f"{path}[{index}]", out)
    elif fixture_value != actual_value:
        out.append(_Mismatch(path, fixture_value, actual_value))


def _render(value: Any) -> str:
    if value is _MISSING:
        return "<missing>"
    return repr(value)


def _format_mismatches(fixture_file: Path, mismatches: Sequence[_Mismatch]) -> str:
    lines = [f"Contract mismatch against fixture '{fixture_file}':"]
    for mismatch in mismatches:
        suffix = f" ({mismatch.note})" if mismatch.note else ""
        lines.append(
            f"  {mismatch.path}: fixture={_render(mismatch.fixture_value)} "
            f"actual={_render(mismatch.actual_value)}{suffix}"
        )
    return "\n".join(lines)


def _normalize(body: Any, paths: Sequence[str]) -> Any:
    result = copy.deepcopy(body)
    for path in paths:
        _mask_path(result, _tokenize(path))
    return result


def _tokenize(path: str) -> list[str]:
    """Split a normalize path into tokens: "items[].id" -> ["items", "[]", "id"]."""
    tokens: list[str] = []
    for part in path.split("."):
        while "[" in part:
            head, rest = part.split("[", 1)
            index, rest = rest.split("]", 1)
            if head:
                tokens.append(head)
            tokens.append(f"[{index}]")
            part = rest
        if part:
            tokens.append(part)
    return tokens


def _apply_token(container: Any, key: Any, rest: list[str]) -> None:
    if not rest:
        container[key] = _NORMALIZED_SENTINEL
    else:
        _mask_path(container[key], rest)


def _mask_path(node: Any, tokens: list[str]) -> None:
    if not tokens or node is None:
        return
    token, rest = tokens[0], tokens[1:]
    if token == "[]":
        if isinstance(node, list):
            for index in range(len(node)):
                _apply_token(node, index, rest)
        return
    if token.startswith("[") and token.endswith("]"):
        if isinstance(node, list):
            index = int(token[1:-1])
            if -len(node) <= index < len(node):
                _apply_token(node, index, rest)
        return
    if isinstance(node, dict) and token in node:
        _apply_token(node, token, rest)
