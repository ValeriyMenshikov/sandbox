"""CREATE USER takes no bind parameters: the statement must render with literals under asyncpg."""

import asyncio
from datetime import datetime
from typing import Any

from sqlalchemy import TextClause
from sqlalchemy.dialects.postgresql.asyncpg import dialect as asyncpg_dialect
from sqlalchemy.sql.base import Executable

from application.services.admin.repository.admin_repository import AdminRepository


class _CapturingRepository(AdminRepository):
    """Records statements instead of executing them."""

    def __init__(self) -> None:
        self.statements: list[Executable] = []

    async def execute(self, query: Executable, autocommit: bool = True) -> Any:
        self.statements.append(query)
        return None


def test_create_readonly_user_renders_no_bind_placeholders() -> None:
    repo = _CapturingRepository()

    async def _run() -> None:
        await repo.create_readonly_user(
            username="bob",
            password="hunter2",
            expiration_date=datetime(2026, 10, 25, 0, 0, 0),
        )

    asyncio.run(_run())

    assert repo.statements, "create_readonly_user did not call execute() at all"
    # Only text() clauses reach execute(); the cast is for mypy
    create_user_stmt = repo.statements[0]
    assert isinstance(create_user_stmt, TextClause)
    rendered = str(create_user_stmt.compile(dialect=asyncpg_dialect()))

    assert "CREATE USER" in rendered
    assert "$" not in rendered, (
        f"CREATE USER cannot accept bind placeholders (it's a utility statement); got: {rendered}"
    )
    assert "hunter2" in rendered, "password literal must be present in the rendered statement"
    assert '"bob"' in rendered, "username must be quoted as an identifier"


def test_create_readonly_user_escapes_single_quote_in_password() -> None:
    repo = _CapturingRepository()

    async def _run() -> None:
        await repo.create_readonly_user(
            username="bob",
            password="it's-a-trap",
            expiration_date=datetime(2026, 10, 25, 0, 0, 0),
        )

    asyncio.run(_run())

    create_user_stmt = repo.statements[0]
    assert isinstance(create_user_stmt, TextClause)
    rendered = str(create_user_stmt.compile(dialect=asyncpg_dialect()))
    assert "it''s-a-trap" in rendered
