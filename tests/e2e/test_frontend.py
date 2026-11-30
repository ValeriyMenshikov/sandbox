"""The dm frontend on :5050 against the sandbox: sign in, open a forum, create a topic, comment, see the stubs.

Needs `uv run playwright install chromium` once, and `consumer-mail` (the user is activated through the mail).
"""

from collections.abc import Iterator

import pytest
from playwright.sync_api import Page, expect, sync_playwright

from tests.e2e.dm_helpers import active_user

pytestmark = pytest.mark.e2e

FRONT = "http://localhost:5050"


@pytest.fixture
def page(e2e_stack_ready: None) -> Iterator[Page]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        yield page
        browser.close()
        assert errors == []


def test_sign_in_create_a_topic_and_comment(page: Page) -> None:
    user = active_user("http://localhost:5051")

    page.goto(FRONT)
    page.locator("a", has_text="Вход").click()
    login_form = page.locator(".form").filter(has_text="Логин")
    login_form.locator("input[type=text]").fill(user.login)
    login_form.locator("input[type=password]").fill(user.password)
    page.get_by_role("button", name="Войти").click()
    expect(page.get_by_text(user.login).first).to_be_visible()

    page.goto(f"{FRONT}/forum/Общий")
    page.get_by_role("button", name="Создать тему").click()
    topic_form = page.locator(".form").filter(has_text="Название")
    topic_form.locator("input[type=text]").fill("Тема из UI-теста")
    topic_form.locator("textarea").fill("[b]Описание[/b]")
    page.get_by_role("button", name="Создать", exact=True).click()
    page.wait_for_url("**/topic/**")
    expect(page.locator("b", has_text="Описание")).to_be_visible()

    page.locator("form textarea").fill("Комментарий из UI-теста")
    page.get_by_role("button", name="Добавить").click()
    expect(page.get_by_text("Комментарий из UI-теста")).to_be_visible()


def test_games_show_the_stub(page: Page) -> None:
    page.goto(f"{FRONT}/games")
    expect(page.get_by_text("Раздел недоступен в учебной среде")).to_be_visible()
