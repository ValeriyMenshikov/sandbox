"""Compare an HTTP response with a contract fixture (JSON: `status_code`, `headers`, `body`; `_label` is ignored)."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

DEFAULT_FIXTURE_DIR = Path("docs/contracts")

_NORMALIZED_SENTINEL = "<normalized>"
_MISSING = object()


class ContractResponse(Protocol):
    """What the helper reads of a response; `httpx.Response` fits."""

    status_code: int

    # A property, not an attribute: `httpx.Headers` is a MutableMapping, and properties are checked covariantly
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
    """One line per difference."""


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
    """Assert `response` matches the fixture, a path under `fixture_dir` unless absolute.

    Only `header_keys` are compared (case-insensitive). `normalize_paths` mask volatile body values on both sides,
    e.g. `("id", "items[].token")`; `[]` means every list item.
    """
    fixture_path = Path(fixture)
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
    """Split `items[].id` into `items`, `[]`, `id`; only the `[]` wildcard, an index such as `[2]` raises."""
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
