from application.settings import Settings


def build_activation_email(login: str, email: str, token: str) -> dict:
    link = f"{Settings().WEB_URL}activate/{token}"
    body = (
        f"<p>Добро пожаловать на DM.AM, {login}!</p>"
        f'<p>Для завершения регистрации перейдите по ссылке: <a href="{link}">{link}</a></p>'
    )
    return {"address": email, "subject": f"Добро пожаловать на DM.AM, {login}!", "body": body}


def build_reset_email(login: str, email: str, token: str) -> dict:
    link = f"{Settings().WEB_URL}password/{token}"
    body = (
        f"<p>Для {login} запрошен сброс пароля на DM.AM.</p>"
        f'<p>Перейдите по ссылке, чтобы задать новый пароль: <a href="{link}">{link}</a></p>'
    )
    return {
        "address": email,
        "subject": f"Подтверждение сброса пароля на DM.AM для {login}",
        "body": body,
    }
