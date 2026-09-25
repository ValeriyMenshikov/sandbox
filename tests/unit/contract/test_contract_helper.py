"""Unit tests for `tests/contract/helper.py`, the contract-comparison helper phases 2-7 will use.

Exercised entirely against the harness-example fixture at
`tests/contract/fixtures/example_ping.json` (see that file's `_label` -- it is not a real dm
contract) and an in-memory fake response. Needs no infrastructure: no network, no compose stack.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tests.contract.helper import ContractMismatchError, assert_matches_fixture

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "contract" / "fixtures"


class FakeResponse:
    """Minimal stand-in for `httpx.Response`, satisfying `ContractResponse`."""

    def __init__(self, status_code: int, headers: Mapping[str, str], body: Any) -> None:
        self.status_code = status_code
        self.headers = headers
        self._body = body

    def json(self) -> Any:
        return self._body


def _matching_body() -> dict[str, Any]:
    """A body that matches `example_ping.json` field-for-field."""
    return {
        "id": "11111111-1111-1111-1111-111111111111",
        "name": "harness-example",
        "created_at": "2020-01-01T00:00:00Z",
        "items": [
            {"id": "item-1", "value": 1},
            {"id": "item-2", "value": 2},
        ],
    }


def test_matching_response_passes() -> None:
    response = FakeResponse(200, {"content-type": "application/json"}, _matching_body())

    assert_matches_fixture(
        response,
        "example_ping.json",
        fixture_dir=FIXTURE_DIR,
        header_keys=["content-type"],
    )


def test_changed_value_fails_and_message_names_the_path() -> None:
    body = _matching_body()
    body["name"] = "something-else"
    response = FakeResponse(200, {"content-type": "application/json"}, body)

    with pytest.raises(ContractMismatchError) as exc_info:
        assert_matches_fixture(response, "example_ping.json", fixture_dir=FIXTURE_DIR)

    message = str(exc_info.value)
    assert "body.name" in message
    assert "harness-example" in message
    assert "something-else" in message


def test_volatile_scalar_field_is_ignored_when_normalized() -> None:
    body = _matching_body()
    body["id"] = "22222222-2222-2222-2222-222222222222"
    body["created_at"] = "2026-09-25T12:00:00Z"
    response = FakeResponse(200, {"content-type": "application/json"}, body)

    assert_matches_fixture(
        response,
        "example_ping.json",
        fixture_dir=FIXTURE_DIR,
        normalize_paths=["id", "created_at"],
    )


def test_same_field_fails_when_not_declared_volatile() -> None:
    """A field that differs and was NOT listed in normalize_paths still fails the contract."""
    body = _matching_body()
    body["id"] = "22222222-2222-2222-2222-222222222222"
    response = FakeResponse(200, {"content-type": "application/json"}, body)

    with pytest.raises(ContractMismatchError) as exc_info:
        assert_matches_fixture(response, "example_ping.json", fixture_dir=FIXTURE_DIR)

    assert "body.id" in str(exc_info.value)


def test_wildcard_path_normalizes_every_list_item() -> None:
    body = _matching_body()
    body["items"][0]["id"] = "changed-item-id"
    body["items"][1]["id"] = "another-changed-id"
    response = FakeResponse(200, {"content-type": "application/json"}, body)

    assert_matches_fixture(
        response,
        "example_ping.json",
        fixture_dir=FIXTURE_DIR,
        normalize_paths=["items[].id"],
    )


def test_wildcard_path_does_not_swallow_an_unnormalized_sibling_field() -> None:
    """A wildcard on `items[].id` must not mask any other field on those same list items.

    Masking is leaf-scoped (see `_apply_token`): only the exact trailing field named by the
    path is replaced, so a sibling field like `items[].value` that was NOT declared volatile
    still participates in the diff and a real change to it still fails the contract.
    """
    body = _matching_body()
    body["items"][0]["id"] = "changed-item-id"  # declared volatile below -- should be ignored
    body["items"][0]["value"] = 999  # NOT declared volatile -- must still be caught

    response = FakeResponse(200, {"content-type": "application/json"}, body)

    with pytest.raises(ContractMismatchError) as exc_info:
        assert_matches_fixture(
            response,
            "example_ping.json",
            fixture_dir=FIXTURE_DIR,
            normalize_paths=["items[].id"],
        )

    message = str(exc_info.value)
    assert "body.items[0].value" in message
    assert "body.items[0].id" not in message


def test_missing_header_of_interest_fails() -> None:
    response = FakeResponse(200, {}, _matching_body())

    with pytest.raises(ContractMismatchError) as exc_info:
        assert_matches_fixture(
            response,
            "example_ping.json",
            fixture_dir=FIXTURE_DIR,
            header_keys=["content-type"],
        )

    assert "headers['content-type']" in str(exc_info.value)


def test_status_code_mismatch_is_reported() -> None:
    response = FakeResponse(500, {}, _matching_body())

    with pytest.raises(ContractMismatchError) as exc_info:
        assert_matches_fixture(response, "example_ping.json", fixture_dir=FIXTURE_DIR)

    assert "status_code: fixture=200 actual=500" in str(exc_info.value)


def test_missing_body_key_is_reported_as_missing_in_actual() -> None:
    body = _matching_body()
    del body["name"]
    response = FakeResponse(200, {}, body)

    with pytest.raises(ContractMismatchError) as exc_info:
        assert_matches_fixture(response, "example_ping.json", fixture_dir=FIXTURE_DIR)

    assert "body.name: fixture='harness-example' actual=<missing> (missing in actual)" in str(exc_info.value)


def test_specific_index_normalize_syntax_is_rejected_not_silently_ignored() -> None:
    """Only the `[]` "every item" wildcard is supported; `items[0].id` is not.

    A caller writing that likely means "just this one element" and, before this check existed,
    would have silently gotten no masking at all rather than an error -- worse than not
    supporting the feature.
    """
    response = FakeResponse(200, {"content-type": "application/json"}, _matching_body())

    with pytest.raises(ValueError, match=r"only the '\[\]' wildcard is supported"):
        assert_matches_fixture(
            response,
            "example_ping.json",
            fixture_dir=FIXTURE_DIR,
            normalize_paths=["items[0].id"],
        )
