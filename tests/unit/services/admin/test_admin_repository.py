"""AdminRepository.create_readonly_user: pin the literal SQL CREATE USER renders to.

CREATE USER is a PostgreSQL *utility* statement -- its grammar requires string literals
after PASSWORD/VALID UNTIL and it cannot take bind parameters at all, and this repo's
`postgresql+asyncpg` dialect always uses the extended query protocol, so nothing gets
inlined for us. A prior revision of this method used `.bindparams()` here, which
compiled to `CREATE USER "bob" WITH PASSWORD $1::VARCHAR VALID UNTIL $2::VARCHAR` -- a
syntax error at Parse time on every single request to
`POST /admin/postgres/users/readonly`.

This test compiles the exact statement `create_readonly_user` builds under the real
asyncpg dialect (no database needed) and asserts it contains no bind-parameter
placeholder, so a regression to `.bindparams()` here fails the suite instead of only
failing in production.
"""

import asyncio
from datetime import datetime
from typing import Any

from sqlalchemy import TextClause
from sqlalchemy.dialects.postgresql.asyncpg import dialect as asyncpg_dialect
from sqlalchemy.sql.base import Executable

from application.services.admin.repository.admin_repository import AdminRepository


class _CapturingRepository(AdminRepository):
    """An AdminRepository whose execute() records statements instead of hitting a DB."""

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
    # create_readonly_user only ever passes text() clauses to execute(); the cast just
    # tells mypy what compile() needs (Executable itself doesn't declare it).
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
    """Defence-in-depth: the ''-doubling escape still applies.

    This applies even though the primary guard against SQL-literal breakout is
    CreateReadOnlyUserRequest's field validator (application/services/admin/schema.py),
    which rejects quotes/backslashes with a 422 before this repository method is ever
    called.
    """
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
