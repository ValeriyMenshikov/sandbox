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

    # Declared as a read-only `@property`, not a plain attribute: mypy checks plain Protocol
    # attributes invariantly, and `httpx.Response.headers` is an `httpx.Headers`
    # (a `MutableMapping[str, str]` subclass, not literally `Mapping[str, str]`) -- a plain
    # attribute here would make `httpx.Response` fail this Protocol despite the module docstring
    # above claiming it "already satisfies this". A `@property` member is checked covariantly,
    # so any `Mapping[str, str]`-compatible type (including `httpx.Headers`) actually matches.
    @property
    def headers(self) -> Mapping[str, str]:
        """Return the response headers."""
        ...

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
        fixture: a path (possibly with subdirectories, e.g. `"register/success.json"`) resolved
            under `fixture_dir`, unless it is itself absolute -- an absolute `fixture` is used
            as-is and `fixture_dir` is ignored. The decision is purely syntactic
            (`Path(fixture).is_absolute()`); it never touches the filesystem, so a same-named
            file that happens to sit in the process's CWD cannot change which fixture loads.
        fixture_dir: root directory `fixture` is resolved under (see above). Defaults to
            `docs/contracts`; point it at `tests/contract/fixtures` to test against this
            module's own harness examples.
        header_keys: header names to compare (case-insensitive). Headers not listed here are
            ignored entirely -- most (`date`, `content-length`, ...) are inherently volatile and
            were never meant to be part of a contract.
        normalize_paths: dotted/bracketed paths into the JSON body whose *values* are ignored
            during comparison, e.g. `("id", "user.token", "items[].created_at")`. `[]` masks that
            field on every element of a list; a bare field name masks only that field, so a
            wildcard on `items[].id` cannot swallow a sibling like `items[].value` -- masking is
            leaf-scoped (see `_apply_token`). Both the fixture body and the live body are masked
            at these paths before diffing, so ids/tokens/timestamps can differ between runs
            without failing the contract. A path that is absent on one side is simply left alone
            (its absence is still reported as a normal missing-field mismatch).

    Raises:
        ContractMismatchError: with one line per difference (status_code, `headers['x']`,
            `body.foo.bar`, `body.items[2].id`, missing/extra keys, list-length differences).
    """
    fixture_path = Path(fixture)
    # Syntactic check, not an I/O-based one: an `.is_file()` probe against the process CWD
    # would let a stray same-named file there silently short-circuit the fixture_dir lookup.
    # An absolute path is always used as-is; anything else (including a fixture_dir-relative
    # nested name like "register/success.json") is joined onto fixture_dir.
    resolved = fixture_path if fixture_path.is_absolute() else Path(fixture_dir) / fixture_path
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
    """Split a normalize path into tokens: "items[].id" -> ["items", "[]", "id"].

    Only the `[]` "every list item" wildcard is supported -- not a specific index like
    `items[2].id`. The brief's normalize-path examples only call for masking a field across a
    whole list; adding index syntax with no test asserting it actually works would be a worse
    gap than not having it, so an unrecognised bracket contents raises instead of silently
    doing nothing.
    """
    tokens: list[str] = []
    for part in path.split("."):
        while "[" in part:
            head, rest = part.split("[", 1)
            bracket, rest = rest.split("]", 1)
            if bracket:
                raise ValueError(f"normalize path {path!r}: only the '[]' wildcard is supported, not '[{bracket}]'")
            if head:
                tokens.append(head)
            tokens.append("[]")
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
    if isinstance(node, dict) and token in node:
        _apply_token(node, token, rest)
