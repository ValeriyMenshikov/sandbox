from application.services.account.mail import build_activation_email, build_reset_email


def test_build_activation_email_shape_and_link() -> None:
    message = build_activation_email(login="alice", email="alice@example.invalid", token="tok-123")

    assert message["address"] == "alice@example.invalid"
    assert message["subject"] == "Добро пожаловать на DM.AM, alice!"
    assert "activate/tok-123" in message["body"]


def test_build_reset_email_shape_and_link() -> None:
    message = build_reset_email(login="bob", email="bob@example.invalid", token="tok-456")

    assert message["address"] == "bob@example.invalid"
    assert message["subject"] == "Подтверждение сброса пароля на DM.AM для bob"
    assert "password/tok-456" in message["body"]
