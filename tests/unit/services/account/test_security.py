from application.services.account.security import (
    decode_auth_token,
    encode_auth_token,
    hash_password,
    verify_password,
)


def test_hash_password_produces_a_verifiable_but_different_string() -> None:
    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed) is True


def test_verify_password_rejects_wrong_password() -> None:
    hashed = hash_password("correct horse battery staple")
    assert verify_password("wrong password", hashed) is False


def test_hash_password_is_salted_so_two_calls_differ() -> None:
    assert hash_password("same input") != hash_password("same input")


def test_auth_token_roundtrips_user_and_session_id() -> None:
    token = encode_auth_token(
        user_id="11111111-1111-1111-1111-111111111111",
        session_id="22222222-2222-2222-2222-222222222222",
    )
    decoded = decode_auth_token(token)
    assert decoded == (
        "11111111-1111-1111-1111-111111111111",
        "22222222-2222-2222-2222-222222222222",
    )


def test_decode_auth_token_returns_none_for_garbage() -> None:
    assert decode_auth_token("not-a-real-token") is None


def test_decode_auth_token_returns_none_for_tampered_token() -> None:
    token = encode_auth_token(user_id="a", session_id="b")
    tampered = token[:-4] + "abcd"
    assert decode_auth_token(tampered) is None
