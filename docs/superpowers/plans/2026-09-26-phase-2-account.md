# Фаза 2: Домен Account — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `dm_api_account` HTTP proxy with a native, wire-compatible Account/Login domain — registration, activation, login/logout, password/email change, password reset — served on both the dm-compatible surface (`/v1/account*`, `/v1/account/login*`) and the sandbox surface (`:8085/account/...`), backed by Postgres (users/tokens), Mongo (sessions), and RabbitMQ (mail), with zero remaining dependency on the external C# dm server.

**Architecture:** One service package `application/services/account/` (repository → service → two routers: a root-mounted dm-surface router and an `APP_MAP`-mounted sandbox-surface app) sits behind `DI.inject`, following the pattern P1-2b established for `admin`/`users`/`broker`/`mail`. Two new infrastructure clients join the DI-managed set from Фаза 1: `MongoClient` (sessions) and `RabbitClient` (mail), both `Client` subclasses resolved once at module scope exactly like `PgClient`/`RedisClient`/`ClickHouseClient`. A new `consumers/mail.py` entrypoint (RabbitMQ → mailhog) parallels the existing Kafka registration consumers already running in `main.py`'s lifespan.

**Tech Stack:** Adds to Фаза 1's stack: `motor` (async Mongo driver), `aio-pika` (async RabbitMQ client), `aiosmtplib` (SMTP send to mailhog), `bcrypt` (password hashing), `cryptography` (Fernet, for the auth-token codec). Everything else — FastAPI, SQLAlchemy 2 async, DI, pytest — is already in place from Фаза 1.

**Spec:** `docs/superpowers/plans/2026-09-25-unified-sandbox-master-plan.md` (sections «Замороженные контракты», «Целевая структура», Фаза 2's bullet list) + the C# reference implementation at `/Users/vmenshikov/PycharmProjects/dm/DM` (`Web/DM.Web.API/Controllers/v1/Account/{AccountController,LoginController}.cs` and the service layer they call into — see "Reference facts" below for the exact extracted contract, since `docs/contracts/` was never populated: the project's Фаза 0 contract-capture step was superseded by the owner, who directed that contracts be derived from the C# source directly rather than a live-dm capture).

## Global Constraints

- DI only via `application/di/` (frozen nuke port): every service/repository/client that needs DI resolution subclasses `Client` (singleton, e.g. infra clients) or `NotSingletonClient` (per-request, e.g. services/repositories), resolved by type hints, injected via `@fastapi_inject` (the shim in `application/dependency/fastapi_di.py` — use this, not raw `DI.inject`, for every route handler; see its docstring for why). `Depends` is only for header/query extraction.
- All frozen external URLs/ports/schemas (see "Замороженные контракты" in the master plan) are preserved byte-for-byte — the dm-surface envelope format, `X-Dm-Auth-Token` header name, RMQ exchange/queue names, are load-bearing on student lessons.
- Postgres schemas, Kafka topics, ClickHouse tables, Redis keys already in sandbox are frozen; the `Users`/`Tokens` tables this phase creates are NEW (dm-compatible, not sandbox's pre-existing schema) and free to design, **except** they must match the column shapes already declared in `application/clients/db/pg/dm/orm_models.py`'s `User`/`Token` classes — those models already exist (reverse-engineered from the C# schema) and this phase's migration creates the tables they describe; it does not redesign them.
- No data migration: the new stack starts from clean databases. This means byte-compatibility with dm's actual password hash algorithm (SHA-256 + salt, no work factor) and TripleDES-encrypted auth token is **not required** — this plan uses `bcrypt` for password hashing and `Fernet` (AES-128-CBC + HMAC, authenticated) for the auth token, both stronger and simpler than dm's originals, since no existing dm-issued credential or token ever needs to validate against the new stack.
- Python ≥ 3.11, poetry, ruff (line-length 120), mypy — `make lint` must stay green after every task.
- Code/identifiers in English; docstrings/comments may be Russian where the existing codebase already does this (e.g. FastAPI route `summary=`/`description=` strings, matching dm's Russian-language API descriptions visible in the existing `accountv2`/`dm_api_account` routers).
- `application/services/accountv2/` (the renamed pre-existing sandbox account implementation) is **not** touched by this phase — it is a separate, older service kept for backward compatibility with lessons that already point at `/accountV2/...`. Do not reuse its code, do not rename it, do not delete it.

## Reference facts extracted from the C# source (binding on this plan's tasks)

Full detail lives inline in each task below, but the shared facts every task depends on:

**Routes** (`AccountController` base `v1/account`, `LoginController` base `v1/account/login`):
| Method | Path | Success | Notes |
|---|---|---|---|
| POST | `/v1/account` | 201, empty body, `Location` header | Register |
| PUT | `/v1/account/{token}` | 200, `Envelope<User>` | Activate — no auth-token header set |
| GET | `/v1/account` | 200, `Envelope<User>` | Requires auth. **Simplification, see note below.** |
| POST | `/v1/account/password` | 200, `Envelope<User>` (metadata: `{email: obfuscated}`) | Reset-password request |
| PUT | `/v1/account/password` | 200, `Envelope<User>` | Change password (token OR authenticated) |
| PUT | `/v1/account/email` | 200, `Envelope<User>` | Change email — flips `Activated` back to `false` |
| POST | `/v1/account/login` | 200, `Envelope<User>` + `X-Dm-Auth-Token` header | Login |
| DELETE | `/v1/account/login` | 204 | Logout (current session only) |
| DELETE | `/v1/account/login/all` | 204 | Logout all other sessions |

**Envelope shape** (success): `{"resource": {...}, "metadata": null | {...}}`.

**Error shape** (ASP.NET Core RFC7807, this is what lessons actually assert against — NOT the Swagger-doc `GeneralError`/`BadRequestError` DTOs):
- Field validation failures → `ValidationProblemDetails`: `{"type": "...", "title": "One or more validation errors occurred.", "status": 400, "errors": {"<field>": ["<message>"]}, "traceId": "..."}`. Message values are exactly one of the literal strings `Empty`, `Short`, `Long`, `Taken`, `Invalid` (matching the field that failed).
- Everything else (login errors, activation-token errors, unauthenticated) → plain `ProblemDetails`: `{"type": "...", "title": "...", "status": <code>, "detail": "<message>", "traceId": "..."}`.
- Login-specific errors are non-standard: `WrongLogin`/`WrongPassword` both key their single-field validation error under `"login"` (not `"password"`) inside a `ValidationProblemDetails`-shaped 400.

**Validation rules** (FluentValidation-equivalent, reproduce exactly):
- Registration: `login` — required, 2–60 chars, must be free (case-insensitive). `email` — required, ≤100 chars, valid email, must be free (case-insensitive). `password` — required, ≥6 chars.
- Password reset request: `login` must resolve to an existing user; `email` must case-insensitively equal that user's real email — both failures surface as `Invalid`, indistinguishable in error shape.
- Change password (token flow): `token` required, must be a live `PasswordChange`-type token created within the last 1 day.
- Change password (authenticated flow): `old_password` required and must match; requires authentication (unauthenticated → `Invalid` on `old_password`, not 401).
- Change password (either flow): `new_password` required, ≥6 chars.
- Change email: `login` must resolve to a user; `password` must match that user's stored hash; `email` required, valid format — no uniqueness check against other users on this path.

**Token semantics:**
- Activation token: valid for 2 days from creation, keyed by `type=Activation`. Expired or nonexistent → `410 Gone`, detail `"Activation token is invalid! Address the technical support for further assistance"`. **This project's implementation does check `is_removed`** (dm's doesn't — a deliberate, disclosed improvement, not a bug to replicate; document this divergence in the activate task).
- Password-reset token: valid for 1 day, keyed by `type=PasswordChange`. Same is_removed-check improvement applies.
- Neither token type invalidates prior same-type tokens on reissue — multiple valid tokens can coexist (replicate this; it's how dm behaves and nothing depends on preventing it).

**Auth/session:**
- `X-Dm-Auth-Token` request/response header carries an opaque token. This plan's implementation: `Fernet.encrypt(json.dumps({"user_id": ..., "session_id": ...}).encode())`, base64 already built into Fernet's own token format. Decrypt failure (forged/garbled token) → treat identically to "not authenticated."
- Sessions live in Mongo, collection `UserSessions`, one document per user: `{"_id": <user_id str>, "sessions": [{"id": <session_id str>, "expiration_date": <datetime>, "persistent": bool, "invisible": bool}]}`.
- Session lifetime: 30 days if `remember_me`/persistent, else 1 day. Non-persistent sessions within 20 minutes of expiry get their expiry pushed forward by 20 minutes on each authenticated request (sliding expiration) — persistent sessions are not refreshed.
- Logout = remove only the current session from the array. Logout-all = remove every session except the current one.
- Activation's silent "log the just-activated user in" does not set the response header (matches dm) — it creates an `invisible=true` session server-side (used so `GET /v1/account` immediately after activation could theoretically work via a follow-up login, but the activation response itself carries no token) — **this plan does not implement the invisible-session mechanism**; it's dead weight with no observable lesson-facing behavior since no token is ever handed back from `PUT /v1/account/{token}`. Document this scoping decision in the activate task.

**Mail (RabbitMQ):**
- Exchange `dm.mail.sending` (all account emails published here, routing key `""`/empty).
- Queue `dm.mail.sender`, bound to `dm.mail.sending` with routing key `#`, dead-letter exchange `dm.mail.unsent`. **Declared durable at application startup** (master plan Review Focus item 3: queues must exist and be visible in the Management API even before the first message, not created lazily).
- Message body: `{"address": "<to-email>", "subject": "<subject>", "body": "<html-or-text>"}`.
- Activation email subject: `Добро пожаловать на DM.AM, {login}!`; link pattern `{WEB_URL}activate/{token}`.
- Password-reset email subject: `Подтверждение сброса пароля на DM.AM для {login}`; link pattern `{WEB_URL}password/{token}`.
- Email-change re-activation reuses the activation subject/link pattern.

**Kafka:** registration continues to publish to the existing `register-events`/`register-events-errors` topics (`Settings.KAFKA_REGISTER_TOPIC`/`KAFKA_REGISTER_TOPIC_ERROR`, already wired) — this phase changes *what* `RegisterService` calls on success (the new native `AccountService.register()` instead of the external HTTP proxy), not the Kafka topic names or message shapes.

**Not in scope for this phase** (explicitly descoped, do not implement): dm's generic domain-event bus (`dm.events` exchange, `community.user.registered`/`community.user.activated` routing keys) — the master plan's Фаза 2 bullet list does not mention it and nothing later in the plan consumes it; TripleDES/SHA-256 byte-compatible crypto (see Global Constraints); the `invisible` session flag; GraphQL/gRPC Account operations (Фаза 6).

**Disclosed simplification — response body richness (found and ruled on during Task 12's pre-dispatch
review, applies retroactively to Tasks 9-11's already-approved `User`/`UserEnvelope` schema too):**
dm's real `Envelope<User>`/`Envelope<UserDetails>` response DTOs (`Web/DM.Web.API/Dto/Users/{User,UserDetails}.cs`)
carry a full community-profile shape — `login`, `roles` (list), `mediumPictureUrl`, `smallPictureUrl`,
`status`, `rating` (nested `{enabled, quality, quantity}`), `online`, `name`, `location`, `registration`,
and (`UserDetails` only) `icq`, `skype`, `originalPictureUrl`, `info`, `settings` — assembled by a
`UserReadingService` that projects across the full community/profile domain. **This plan's `User`
schema (`user_id`, `login`, `email`, `activated`) is a deliberate simplification**, not a byte-faithful
port of that DTO: it exposes exactly the fields this phase's own flows need to prove correct
(identity + activation state), not the full profile. Building the real shape is feasible without new
tables (every field maps onto an existing `Users` column already migrated in Task 2 — `Status`, `Name`,
`Location`, `Icq`, `Skype`, `*PictureUrl`, `RatingDisabled`/`Quality/QuantityRating`, `LastVisitDate`,
`RegistrationDate`, `Role`) but assembling and mapping it is a `UserReadingService`-shaped capability
that doesn't exist anywhere in this codebase yet and isn't what Фаза 2's bullet list (auth/session/
account-lifecycle flows) is about. **`GET /v1/account` therefore also returns the same simplified
`UserEnvelope`/`User` shape as every other endpoint in this table, not a separate richer
`UserDetails`** — the `UserDetails` schema class (added in Task 10, never wired to a route since) stays
unused scaffolding for whenever a later phase builds real profile-reading. If Task 14's contract tests
turn up lesson/student assertions on the missing profile fields, that is the signal to revisit this
ruling — not something to guess around now.

**Wire-casing fact, verified against the real ASP.NET Core config
(`Web/DM.Web.API/Configuration/JsonConfiguration.cs:26`:
`JsonSerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.CamelCase`) and against this repo's own
pre-existing generated client models (`application/clients/http/dm_api_account/models/api_models.py`,
which already aliases e.g. `remember_me: bool = Field(alias="rememberMe")`):** every JSON field name on
the wire is camelCase, not snake_case. Every pydantic model in `application/services/account/schema.py`
that has a multi-word field name (`remember_me`, `old_password`, `new_password`, `user_id`) MUST alias
to its camelCase form with `populate_by_name=True` (so existing Python-side keyword construction in
already-approved `service.py` code keeps working unchanged) and every route that returns a pydantic
model directly must serialize `by_alias=True` (FastAPI's `response_model_by_alias` default is already
`True`, so declaring an explicit `response_model=` on each route is enough — do not rely on FastAPI's
un-annotated-return-type fallback path, which does not reliably apply aliasing).

## Review Focus

1. **Login error envelope oddity**: both `WrongLogin` and `WrongPassword` key their error under `"login"`, not `"password"` — a lesson checking `errors.password` for a wrong-password case will find nothing there; the field really is `"login"` for both. → contract test in Task 12 must assert the exact key, not just the status code.
2. **Activation/reset token confusion is easy to get backwards**: activation tokens fail with `410 Gone` + a specific detail string; password-reset token failures fail as a `400` `ValidationProblemDetails` under the `"token"` field — these are two different HTTP statuses for a conceptually similar "bad token" condition. → Tasks 9 and 11 each need their own exact-status test; do not let one task's test double as proof for the other.
3. **Change-password's `login` field is silently ignored** (dead weight inherited from dm — `UserPasswordChange` never carries it): a lesson that sends a mismatched `login` alongside a valid token/old_password will still succeed. → Task 11's test must include a case with a deliberately wrong `login` value in the request body to prove it has no effect, so a future refactor doesn't "fix" this into a behavior change.
4. **Sliding session expiration only applies to non-persistent sessions**: a `remember_me=true` login's session never gets refreshed early — a lesson testing "my persistent session survives many requests over days" is relying on the 30-day window itself, not refresh logic. → Task 10's session repository tests must cover both branches (persistent: no refresh attempted; non-persistent near expiry: refreshed) so the two are not accidentally conflated into one code path that always refreshes.
5. **RabbitMQ queue must exist and be durable before any message is ever published** (master plan's own Review Focus item 3, restated here because Task 7 is where it's actually implemented): a lesson polling `/api/queues` right after `docker compose up` — before any user ever registers — must already see `dm.mail.sender`. → Task 7's own test asserts the queue is visible via the Management HTTP API immediately after the RabbitClient's `connect()` runs, with zero messages published.

---

## File Structure

```
application/
├── clients/
│   ├── db/
│   │   └── mongo/
│   │       └── access.py          # NEW — MongoClient(Client), motor-backed
│   └── brokers/
│       └── rabbit/
│           ├── producer.py        # REPLACES the empty stub — RabbitClient(Client), aio-pika
│           └── consumer.py        # NEW — mail-queue consume loop, used by consumers/mail.py
├── consumers/
│   └── mail.py                    # NEW — entrypoint: consume dm.mail.sender → aiosmtplib → mailhog
├── services/
│   └── account/                   # NEW — native Account/Login domain (replaces dm_api_account)
│       ├── __init__.py
│       ├── schema.py               # Pydantic request/response models (Registration, LoginCredentials, ...)
│       ├── security.py             # password hashing (bcrypt) + auth-token codec (Fernet) — pure, no I/O
│       ├── exceptions.py           # domain exceptions (LoginTaken, EmailTaken, WrongCredentials, TokenInvalid, ...)
│       ├── repository/
│       │   ├── account_repository.py   # Users/Tokens PG access (NotSingletonClient)
│       │   └── session_repository.py   # UserSessions Mongo access (NotSingletonClient)
│       ├── mail.py                  # builds MailMessage payloads (subject/body/link) for register/reset/email-change
│       ├── service.py               # AccountService(NotSingletonClient) — the 9 operations
│       ├── dm_app.py                # root-mounted dm-surface router: /v1/account*, /v1/account/login*
│       └── app.py                   # APP_MAP-mounted sandbox-surface app: :8085/account/...
migrations/
└── pg/
    └── 01_create_account_tables.py  # NEW — creates Users + Tokens via existing SQLAlchemy models
tests/
├── unit/services/account/           # unit tests per task below
├── contract/fixtures/account/       # NEW fixtures derived from the C# source facts above
└── e2e/test_account_flow.py         # NEW — full register→activate→login→...→logout-all e2e
docs/contracts/
└── envelopes-account.md             # NEW — the fixture document contract tests assert against
```

`application/services/dm_api_account/` and `application/clients/http/dm_api_account/` are **deleted** in Task 16, once the native implementation's contract tests pass.

---

### Task 1: Dependencies and settings

**Files:**
- Modify: `pyproject.toml` (add `motor`, `aio-pika`, `aiosmtplib`, `bcrypt`, `cryptography`)
- Modify: `application/settings.py`
- Modify: `docker-compose.yml` (the `api` service's `environment:` block, plus a new `FERNET_KEY`/`WEB_URL` entry)

**Interfaces:**
- Produces: `Settings.MONGO_HOST`, `MONGO_PORT`, `MONGO_DB`, `RABBIT_HOST`, `RABBIT_PORT`, `RABBIT_USER`, `RABBIT_PASSWORD`, `WEB_URL`, `FERNET_KEY` — every later task reads these, not `BASE_HOST`.

- [ ] **Step 1: Add the new dependencies**

```bash
poetry add motor aio-pika aiosmtplib bcrypt cryptography
```

- [ ] **Step 2: Run the unit suite to confirm nothing broke from the dependency add**

Run: `poetry run pytest tests/unit -q`
Expected: still all passing (count as of the end of Фаза 1), zero infrastructure required.

- [ ] **Step 3: Add settings fields**

In `application/settings.py`, inside `class Settings(BaseSettings)`, add (matching the existing style — plain fields, no `BASE_HOST` involvement for anything new):

```python
    MONGO_HOST: str = "mongo"
    MONGO_PORT: int = 27017
    MONGO_DB: str = "sandbox"

    RABBIT_HOST: str = "rabbitmq"
    RABBIT_PORT: int = 5672
    RABBIT_USER: str = "guest"
    RABBIT_PASSWORD: str = "guest"

    WEB_URL: str = "http://localhost:5050/"

    # Fernet key for the account auth-token codec. This MUST be a real generated key in any
    # shared/deployed environment (`Fernet.generate_key()`), not this literal placeholder --
    # override via the FERNET_KEY env var. A fixed dev-only default keeps local `docker compose up`
    # working without extra setup; it is NOT a secret worth protecting in this teaching sandbox
    # (no real user data), but it is NOT safe to reuse across separate real deployments either.
    FERNET_KEY: str = "K2qx1GBaM6LfYXfbiu1OmwWqVYRuvEMEhfXek8wNIvY="

    @property
    def mongo_url(self) -> str:
        return f"mongodb://{self.MONGO_HOST}:{self.MONGO_PORT}/"

    @property
    def rabbit_url(self) -> str:
        return f"amqp://{self.RABBIT_USER}:{self.RABBIT_PASSWORD}@{self.RABBIT_HOST}:{self.RABBIT_PORT}/"
```

- [ ] **Step 4: Wire the same values into `docker-compose.yml`'s `api` service environment**

Add to the existing `environment:` list on the `api` service (alongside `DB_HOST`, `CH_HOST`, etc.):

```yaml
      - MONGO_HOST=mongo
      - RABBIT_HOST=rabbitmq
```

(Ports/user/password/DB names already match the new defaults above, so no further overrides are needed — only the hostnames, following the exact pattern every other infra client override already uses.)

- [ ] **Step 5: Verify compose still parses and the api container still boots**

Run: `docker compose config -q && echo OK`
Expected: `OK`, no YAML/schema errors.

- [ ] **Step 6: Run `make lint`**

Run: `make lint`
Expected: clean (ruff check, ruff format --check, mypy).

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml poetry.lock application/settings.py docker-compose.yml
git commit -m "feat(account): add mongo/rabbit/crypto dependencies and settings"
```

---

### Task 2: PG migration — Users + Tokens tables

**Files:**
- Create: `migrations/pg/01_create_account_tables.py`
- Modify: `docker-compose.yml` (the `migration` service's `command:`)
- Test: manual verification via psql (see Step 4) — this is infrastructure setup, not unit-testable logic; there's no function here to unit test, only a script whose effect is checked by inspection, matching the existing `migrations/ch/01_create_tables.py`'s own precedent (it has no `tests/unit` counterpart either).

**Interfaces:**
- Consumes: `application.clients.db.pg.dm.orm_models.User`, `.Token` (already exist), `application.data_access.pg.access.PgClient`.
- Produces: `Users` and `Tokens` tables existing in the `dm3.5` database — every later PG-touching task depends on this.

- [ ] **Step 1: Write the migration script**

```python
# migrations/pg/01_create_account_tables.py
import asyncio
import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from application.clients.db.pg.dm.orm_models import Token, User
from application.data_access.pg.access import PgClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 10
RETRY_DELAY_SECONDS = 3.0


async def _wait_for_postgres(client: PgClient) -> None:
    """Same rationale as migrations/ch/01_create_tables.py's _wait_for_clickhouse: the
    healthcheck and this script both race the same readiness window."""
    last_error: Optional[Exception] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with client.session() as session:
                await session.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            last_error = exc
            logger.warning("Postgres not ready yet (attempt %s/%s): %s", attempt, MAX_ATTEMPTS, exc)
            await asyncio.sleep(RETRY_DELAY_SECONDS)
    raise RuntimeError(f"Postgres did not become ready after {MAX_ATTEMPTS} attempts") from last_error


async def main() -> None:
    client = PgClient()
    await client.connect()
    try:
        await _wait_for_postgres(client)
        assert client.engine is not None
        async with client.engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: User.metadata.create_all(
                    sync_conn, tables=[User.__table__, Token.__table__], checkfirst=True
                )
            )
        logger.info("Users and Tokens tables ready.")
    finally:
        await client.disconnect()


asyncio.run(main())
```

- [ ] **Step 2: Wire it into the migration service's command**

In `docker-compose.yml`, the `migration` service currently runs only the ClickHouse script. Change its `command:` to run both, in sequence, failing closed if either fails:

```yaml
    command: ["sh", "-c", "poetry run python migrations/ch/01_create_tables.py && poetry run python migrations/pg/01_create_account_tables.py"]
```

Confirm the `migration` service's `depends_on` already includes `postgres: condition: service_healthy` (it does, from Фаза 1 — added in anticipation of this exact task) — no change needed there.

- [ ] **Step 3: Cold-start the stack and confirm the tables exist**

```bash
docker compose down -v
docker compose up -d --build
docker compose logs migration    # confirm "Users and Tokens tables ready." appears, migration exits 0
docker exec sandbox-postgres psql -U postgres -d dm3.5 -c '\d "Users"'
docker exec sandbox-postgres psql -U postgres -d dm3.5 -c '\d "Tokens"'
```

Expected: both `\d` commands print the exact column lists from `orm_models.py`'s `User`/`Token` classes; `Tokens.UserId` shows as a foreign key to `Users`.

- [ ] **Step 4: Teardown**

```bash
docker compose down
```

- [ ] **Step 5: `make lint`**

Run: `make lint`

- [ ] **Step 6: Commit**

```bash
git add migrations/pg/01_create_account_tables.py docker-compose.yml
git commit -m "feat(account): create Users and Tokens tables on migration"
```

---

### Task 3: MongoClient — DI-managed session storage

**Files:**
- Create: `application/clients/db/mongo/__init__.py`, `application/clients/db/mongo/access.py`
- Test: `tests/unit/clients/test_mongo_client.py`

**Interfaces:**
- Produces: `MongoClient(Client)` with `.database` (a `motor.motor_asyncio.AsyncIOMotorDatabase`), following the exact shape of `PgClient`/`RedisClient`: `connect()` builds the client from `Settings()`, `disconnect()` closes it, resolved once via `mongo_client = DI.resolve(MongoClient)` at module scope.
- Consumes: `application.di.types.Client`, `application.settings.Settings`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/clients/test_mongo_client.py
import asyncio
from unittest.mock import AsyncMock, patch

from application.clients.db.mongo.access import MongoClient


def test_mongo_client_connect_builds_database_from_settings() -> None:
    async def _run() -> None:
        client = MongoClient()
        assert client.database is None
        await client.connect()
        try:
            assert client.database is not None
            assert client.database.name == "sandbox"
        finally:
            await client.disconnect()
            assert client.database is None

    asyncio.run(_run())


def test_mongo_client_disconnect_before_connect_is_a_noop() -> None:
    async def _run() -> None:
        client = MongoClient()
        await client.disconnect()  # must not raise
        assert client.database is None

    asyncio.run(_run())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run pytest tests/unit/clients/test_mongo_client.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'application.clients.db.mongo'`

- [ ] **Step 3: Write the implementation**

```python
# application/clients/db/mongo/access.py
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from application.di import DI
from application.di.types import Client
from application.settings import Settings


class MongoClient(Client):
    """Singleton wrapping the motor async Mongo client/database handle.

    Motor's client already owns a connection pool meant to be shared across the app's lifetime,
    matching the same singleton-Client rationale as PgClient/RedisClient/ClickHouseClient.
    """

    def __init__(self) -> None:
        self._client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None

    async def connect(self) -> None:
        settings = Settings()
        self._client = AsyncIOMotorClient(settings.mongo_url)
        self.database = self._client[settings.MONGO_DB]

    async def disconnect(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None
        self.database = None


mongo_client = DI.resolve(MongoClient)
```

```python
# application/clients/db/mongo/__init__.py
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run pytest tests/unit/clients/test_mongo_client.py -v`
Expected: PASS — this test needs a real reachable Mongo (it calls `connect()` for real, matching the existing `test_pg_client.py`/`test_redis_client.py` precedent of connecting against the live compose stack's infra during the unit run). If the compose stack is not up, bring it up first: `docker compose up -d mongo` is sufficient for this one test (no need for the full stack).

- [ ] **Step 5: Register `MongoClient` for lifespan connect/disconnect**

`application/main.py`'s `DI.connect()`/`DI.disconnect()` calls already sweep up every `Client` resolved at import time via `DI.connect_clients` — since `mongo_client = DI.resolve(MongoClient)` runs at import of `application.clients.db.mongo.access`, it's picked up automatically once something imports that module (Task 4's `SessionRepository` will). No `main.py` change is needed; confirm this by checking `application/di/core.py`'s `resolve()` behavior (it already appends every resolved `Client` to `self.connect_clients` — see Фаза 1's P1-2 report for the mechanism if you want the detailed trace).

- [ ] **Step 6: `make lint`**

Run: `make lint`

- [ ] **Step 7: Commit**

```bash
git add application/clients/db/mongo tests/unit/clients/test_mongo_client.py
git commit -m "feat(account): add MongoClient DI wrapper"
```

---

### Task 4: Session repository (Mongo `UserSessions`)

**Files:**
- Create: `application/services/account/repository/session_repository.py`
- Test: `tests/unit/services/account/test_session_repository.py`

**Interfaces:**
- Consumes: `application.clients.db.mongo.access.MongoClient`.
- Produces: `SessionRepository(NotSingletonClient)` with methods `add_session(user_id, session_id, expiration_date, persistent, invisible=False) -> None`, `remove_session(user_id, session_id) -> None`, `remove_sessions_except(user_id, keep_session_id) -> None`, `find_session(user_id, session_id) -> Optional[SessionDocument]`, `refresh_session_if_near_expiry(user_id, session_id, near_expiry_window, new_expiration) -> None`. Task 6 (login/logout/get-current) is the consumer of every one of these.

- [ ] **Step 1: Write the failing tests** (each against the real compose Mongo — `docker compose up -d mongo` first; clean up each test's own document by user_id so tests don't interfere with each other)

```python
# tests/unit/services/account/test_session_repository.py
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from application.clients.db.mongo.access import MongoClient
from application.services.account.repository.session_repository import SessionRepository


def _run(coro):
    return asyncio.run(coro)


def test_add_and_find_session() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            user_id, session_id = str(uuid.uuid4()), str(uuid.uuid4())
            expiration = datetime.now(timezone.utc) + timedelta(days=1)

            await repo.add_session(user_id, session_id, expiration, persistent=False)
            found = await repo.find_session(user_id, session_id)

            assert found is not None
            assert found["id"] == session_id
            assert found["persistent"] is False
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())


def test_remove_session_removes_only_that_one() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            user_id = str(uuid.uuid4())
            keep_id, drop_id = str(uuid.uuid4()), str(uuid.uuid4())
            expiration = datetime.now(timezone.utc) + timedelta(days=1)
            await repo.add_session(user_id, keep_id, expiration, persistent=True)
            await repo.add_session(user_id, drop_id, expiration, persistent=True)

            await repo.remove_session(user_id, drop_id)

            assert await repo.find_session(user_id, drop_id) is None
            assert await repo.find_session(user_id, keep_id) is not None
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())


def test_remove_sessions_except_keeps_only_the_named_one() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            user_id = str(uuid.uuid4())
            keep_id = str(uuid.uuid4())
            other_ids = [str(uuid.uuid4()) for _ in range(2)]
            expiration = datetime.now(timezone.utc) + timedelta(days=1)
            for sid in [keep_id, *other_ids]:
                await repo.add_session(user_id, sid, expiration, persistent=False)

            await repo.remove_sessions_except(user_id, keep_id)

            assert await repo.find_session(user_id, keep_id) is not None
            for sid in other_ids:
                assert await repo.find_session(user_id, sid) is None
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())


def test_refresh_session_if_near_expiry_only_refreshes_non_persistent_within_window() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            now = datetime.now(timezone.utc)

            non_persistent_id = str(uuid.uuid4())
            user_a = str(uuid.uuid4())
            near_expiry = now + timedelta(minutes=5)  # inside the 20-minute window
            await repo.add_session(user_a, non_persistent_id, near_expiry, persistent=False)
            new_expiry = now + timedelta(minutes=20)
            await repo.refresh_session_if_near_expiry(
                user_a, non_persistent_id, near_expiry_window=timedelta(minutes=20), new_expiration=new_expiry
            )
            refreshed = await repo.find_session(user_a, non_persistent_id)
            assert refreshed is not None
            assert refreshed["expiration_date"] > near_expiry  # Review Focus item 4: must have moved

            persistent_id = str(uuid.uuid4())
            user_b = str(uuid.uuid4())
            await repo.add_session(user_b, persistent_id, near_expiry, persistent=True)
            await repo.refresh_session_if_near_expiry(
                user_b, persistent_id, near_expiry_window=timedelta(minutes=20), new_expiration=new_expiry
            )
            untouched = await repo.find_session(user_b, persistent_id)
            assert untouched is not None
            assert untouched["expiration_date"] == near_expiry  # Review Focus item 4: must NOT have moved
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose up -d mongo && poetry run pytest tests/unit/services/account/test_session_repository.py -v`
Expected: FAIL — module doesn't exist yet.

- [ ] **Step 3: Write the implementation**

```python
# application/services/account/repository/session_repository.py
from datetime import datetime, timedelta, timezone
from typing import Optional, TypedDict

from application.clients.db.mongo.access import MongoClient
from application.di.types import NotSingletonClient

COLLECTION_NAME = "user_sessions"


class SessionDocument(TypedDict):
    id: str
    expiration_date: datetime
    persistent: bool
    invisible: bool


class SessionRepository(NotSingletonClient):
    """Mongo-backed session storage, one document per user (`_id` = user_id string), an
    array of session sub-documents -- mirrors dm's `UserSessions` collection shape, using
    snake_case field names since this is a fresh collection with no legacy readers."""

    def __init__(self, mongo_client: MongoClient) -> None:
        self._mongo_client = mongo_client

    @property
    def _collection(self):  # type: ignore[no-untyped-def]
        assert self._mongo_client.database is not None, "MongoClient is not connected"
        return self._mongo_client.database[COLLECTION_NAME]

    async def add_session(
        self,
        user_id: str,
        session_id: str,
        expiration_date: datetime,
        persistent: bool,
        invisible: bool = False,
    ) -> None:
        doc: SessionDocument = {
            "id": session_id,
            "expiration_date": expiration_date,
            "persistent": persistent,
            "invisible": invisible,
        }
        await self._collection.update_one(
            {"_id": user_id},
            {"$push": {"sessions": doc}},
            upsert=True,
        )

    async def find_session(self, user_id: str, session_id: str) -> Optional[SessionDocument]:
        user_doc = await self._collection.find_one(
            {"_id": user_id, "sessions.id": session_id},
            {"sessions.$": 1},
        )
        if user_doc is None or not user_doc.get("sessions"):
            return None
        session = user_doc["sessions"][0]
        # motor/pymongo decode BSON datetimes as naive by default (CodecOptions.tz_aware is
        # False), even though every datetime this app ever writes here is a UTC instant.
        # Normalize on the way out: without this, comparing the returned value against a
        # `datetime.now(timezone.utc)`-built value either raises `TypeError: can't compare
        # offset-naive and offset-aware datetimes` (for `<`/`>`) or silently always evaluates
        # to False (for `==`) -- neither is what any caller wants.
        if session["expiration_date"].tzinfo is None:
            session["expiration_date"] = session["expiration_date"].replace(tzinfo=timezone.utc)
        return session

    async def remove_session(self, user_id: str, session_id: str) -> None:
        await self._collection.update_one(
            {"_id": user_id},
            {"$pull": {"sessions": {"id": session_id}}},
        )

    async def remove_sessions_except(self, user_id: str, keep_session_id: str) -> None:
        await self._collection.update_one(
            {"_id": user_id},
            {"$pull": {"sessions": {"id": {"$ne": keep_session_id}}}},
        )

    async def refresh_session_if_near_expiry(
        self,
        user_id: str,
        session_id: str,
        near_expiry_window: timedelta,
        new_expiration: datetime,
    ) -> None:
        session = await self.find_session(user_id, session_id)
        if session is None or session["persistent"]:
            return  # Review Focus item 4: persistent sessions are never refreshed early
        if session["expiration_date"] - datetime.now(timezone.utc) > near_expiry_window:
            return  # not near expiry yet
        await self._collection.update_one(
            {"_id": user_id, "sessions.id": session_id},
            {"$set": {"sessions.$.expiration_date": new_expiration}},
        )
```

```python
# application/services/account/repository/__init__.py
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_session_repository.py -v`
Expected: PASS — all 4 tests.

- [ ] **Step 5: `make lint`**

Run: `make lint`

- [ ] **Step 6: Teardown**

```bash
docker compose down
```

- [ ] **Step 7: Commit**

```bash
git add application/services/account tests/unit/services/account/test_session_repository.py
git commit -m "feat(account): add Mongo-backed session repository"
```

---

### Task 5: Security module — password hashing + auth-token codec

**Files:**
- Create: `application/services/account/security.py`
- Test: `tests/unit/services/account/test_security.py`

**Interfaces:**
- Produces: `hash_password(password: str) -> str`, `verify_password(password: str, password_hash: str) -> bool`, `encode_auth_token(user_id: str, session_id: str) -> str`, `decode_auth_token(token: str) -> Optional[tuple[str, str]]` (returns `None` on any decrypt/parse failure — callers treat that as "not authenticated," never raise).
- Pure functions, zero I/O, zero DI dependency — the only task in this plan with no compose/infra requirement to test.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/services/account/test_security.py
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
    token = encode_auth_token(user_id="11111111-1111-1111-1111-111111111111", session_id="22222222-2222-2222-2222-222222222222")
    decoded = decode_auth_token(token)
    assert decoded == ("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222")


def test_decode_auth_token_returns_none_for_garbage() -> None:
    assert decode_auth_token("not-a-real-token") is None


def test_decode_auth_token_returns_none_for_tampered_token() -> None:
    token = encode_auth_token(user_id="a", session_id="b")
    tampered = token[:-4] + "abcd"
    assert decode_auth_token(tampered) is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `poetry run pytest tests/unit/services/account/test_security.py -v`
Expected: FAIL — module doesn't exist.

- [ ] **Step 3: Write the implementation**

```python
# application/services/account/security.py
import json
from typing import Optional

import bcrypt
from cryptography.fernet import Fernet, InvalidToken

from application.settings import Settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def _fernet() -> Fernet:
    return Fernet(Settings().FERNET_KEY.encode("utf-8"))


def encode_auth_token(user_id: str, session_id: str) -> str:
    payload = json.dumps({"user_id": user_id, "session_id": session_id}).encode("utf-8")
    return _fernet().encrypt(payload).decode("utf-8")


def decode_auth_token(token: str) -> Optional[tuple[str, str]]:
    try:
        payload = _fernet().decrypt(token.encode("utf-8"))
        data = json.loads(payload)
        return data["user_id"], data["session_id"]
    except (InvalidToken, ValueError, KeyError, TypeError):
        return None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_security.py -v`
Expected: PASS — all 6 tests, no infrastructure needed.

- [ ] **Step 5: `make lint`**

Run: `make lint`

- [ ] **Step 6: Commit**

```bash
git add application/services/account/security.py tests/unit/services/account/test_security.py
git commit -m "feat(account): add password hashing and auth-token codec"
```

---

### Task 6: Account repository (Postgres — Users + Tokens)

**Files:**
- Create: `application/services/account/repository/account_repository.py`
- Test: `tests/unit/services/account/test_account_repository.py`

**Interfaces:**
- Consumes: `application.data_access.pg.access.PgClient`, `application.clients.db.pg.dm.orm_models.{User, Token}`.
- Produces: `AccountRepository(NotSingletonClient)` with: `create_user(login, email, password_hash, salt="") -> User` (returns the ORM instance with `user_id` populated), `get_by_login(login) -> Optional[User]`, `get_by_email(email) -> Optional[User]`, `get_by_id(user_id) -> Optional[User]`, `login_taken(login) -> bool`, `email_taken(email) -> bool`, `mark_activated(user_id) -> None`, `set_email_and_deactivate(user_id, email) -> None`, `set_password(user_id, password_hash) -> None`, `create_token(user_id, token_type) -> Token`, `find_valid_token(token_id, token_type, created_since) -> Optional[Token]`, `mark_token_removed(token_id) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/services/account/test_account_repository.py
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from application.data_access.pg.access import PgClient
from application.services.account.repository.account_repository import AccountRepository

TokenType_ACTIVATION = 0
TokenType_PASSWORD_CHANGE = 1


def _run(coro):
    return asyncio.run(coro)


def _repo() -> AccountRepository:
    return AccountRepository(pg_client=PgClient())


def test_create_and_get_user_by_login_and_email() -> None:
    async def _body() -> None:
        repo = _repo()
        login, email = f"user-{uuid.uuid4()}", f"{uuid.uuid4()}@example.invalid"
        created = await repo.create_user(login=login, email=email, password_hash="hashed")

        assert created.UserId is not None
        by_login = await repo.get_by_login(login)
        by_email = await repo.get_by_email(email)
        assert by_login is not None and by_login.UserId == created.UserId
        assert by_email is not None and by_email.UserId == created.UserId

    _run(_body())


def test_login_and_email_taken_are_case_insensitive() -> None:
    async def _body() -> None:
        repo = _repo()
        login, email = f"CaseUser-{uuid.uuid4()}", f"Case-{uuid.uuid4()}@Example.invalid"
        await repo.create_user(login=login, email=email, password_hash="hashed")

        assert await repo.login_taken(login.lower()) is True
        assert await repo.login_taken(login.upper()) is True
        assert await repo.email_taken(email.lower()) is True
        assert await repo.login_taken(f"free-{uuid.uuid4()}") is False

    _run(_body())


def test_mark_activated_flips_the_flag() -> None:
    async def _body() -> None:
        repo = _repo()
        user = await repo.create_user(
            login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
        )
        assert user.Activated is False

        await repo.mark_activated(user.UserId)

        refreshed = await repo.get_by_id(user.UserId)
        assert refreshed is not None and refreshed.Activated is True

    _run(_body())


def test_set_email_and_deactivate() -> None:
    async def _body() -> None:
        repo = _repo()
        user = await repo.create_user(
            login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
        )
        await repo.mark_activated(user.UserId)
        new_email = f"new-{uuid.uuid4()}@example.invalid"

        await repo.set_email_and_deactivate(user.UserId, new_email)

        refreshed = await repo.get_by_id(user.UserId)
        assert refreshed is not None
        assert refreshed.Email == new_email
        assert refreshed.Activated is False  # matches dm: email change forces re-activation

    _run(_body())


def test_create_token_and_find_valid_token_respects_type_and_expiry() -> None:
    async def _body() -> None:
        repo = _repo()
        user = await repo.create_user(
            login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
        )

        token = await repo.create_token(user.UserId, token_type=TokenType_ACTIVATION)
        found = await repo.find_valid_token(
            token.TokenId, token_type=TokenType_ACTIVATION, created_since=datetime.now(timezone.utc) - timedelta(days=2)
        )
        assert found is not None and found.TokenId == token.TokenId

        wrong_type = await repo.find_valid_token(
            token.TokenId, token_type=TokenType_PASSWORD_CHANGE, created_since=datetime.now(timezone.utc) - timedelta(days=2)
        )
        assert wrong_type is None

        too_old = await repo.find_valid_token(
            token.TokenId, token_type=TokenType_ACTIVATION, created_since=datetime.now(timezone.utc) + timedelta(days=1)
        )
        assert too_old is None

    _run(_body())


def test_mark_token_removed_excludes_it_from_find_valid_token() -> None:
    async def _body() -> None:
        repo = _repo()
        user = await repo.create_user(
            login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
        )
        token = await repo.create_token(user.UserId, token_type=TokenType_ACTIVATION)

        await repo.mark_token_removed(token.TokenId)

        found = await repo.find_valid_token(
            token.TokenId, token_type=TokenType_ACTIVATION, created_since=datetime.now(timezone.utc) - timedelta(days=2)
        )
        assert found is None  # deliberate improvement over dm's activation flow — see Task 9

    _run(_body())
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose up -d postgres && poetry run pytest tests/unit/services/account/test_account_repository.py -v`
Expected: FAIL — module doesn't exist. (Requires Task 2's migration to have run at least once against this Postgres instance — run `poetry run python migrations/pg/01_create_account_tables.py` locally first if the tables don't exist yet.)

- [ ] **Step 3: Write the implementation**

```python
# application/services/account/repository/account_repository.py
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import func, select

from application.clients.db.pg.dm.orm_models import Token, User
from application.data_access.pg.access import PgClient
from application.di.types import NotSingletonClient


class AccountRepository(NotSingletonClient):
    def __init__(self, pg_client: PgClient) -> None:
        self._pg_client = pg_client

    async def create_user(self, login: str, email: str, password_hash: str, salt: str = "") -> User:
        user = User(
            UserId=uuid.uuid4(),
            Login=login,
            Email=email,
            PasswordHash=password_hash,
            Salt=salt,
            RegistrationDate=func.now(),
            Role=0,
            AccessPolicy=0,
            RatingDisabled=False,
            QualityRating=0,
            QuantityRating=0,
            Activated=False,
            CanMerge=False,
            IsRemoved=False,
        )
        async with self._pg_client.session() as session:
            session.add(user)
            await session.commit()
            await session.refresh(user)
        return user

    async def get_by_login(self, login: str) -> Optional[User]:
        async with self._pg_client.session() as session:
            result = await session.execute(select(User).where(func.lower(User.Login) == login.lower()))
            return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> Optional[User]:
        async with self._pg_client.session() as session:
            result = await session.execute(select(User).where(func.lower(User.Email) == email.lower()))
            return result.scalar_one_or_none()

    async def get_by_id(self, user_id: uuid.UUID) -> Optional[User]:
        async with self._pg_client.session() as session:
            result = await session.execute(select(User).where(User.UserId == user_id))
            return result.scalar_one_or_none()

    async def login_taken(self, login: str) -> bool:
        return await self.get_by_login(login) is not None

    async def email_taken(self, email: str) -> bool:
        return await self.get_by_email(email) is not None

    async def mark_activated(self, user_id: uuid.UUID) -> None:
        user = await self.get_by_id(user_id)
        assert user is not None
        async with self._pg_client.session() as session:
            user.Activated = True
            session.add(user)
            await session.commit()

    async def set_email_and_deactivate(self, user_id: uuid.UUID, email: str) -> None:
        user = await self.get_by_id(user_id)
        assert user is not None
        async with self._pg_client.session() as session:
            user.Email = email
            user.Activated = False
            session.add(user)
            await session.commit()

    async def set_password(self, user_id: uuid.UUID, password_hash: str) -> None:
        user = await self.get_by_id(user_id)
        assert user is not None
        async with self._pg_client.session() as session:
            user.PasswordHash = password_hash
            session.add(user)
            await session.commit()

    async def create_token(self, user_id: uuid.UUID, token_type: int) -> Token:
        token = Token(
            TokenId=uuid.uuid4(),
            UserId=user_id,
            CreateDate=func.now(),
            Type=token_type,
            IsRemoved=False,
        )
        async with self._pg_client.session() as session:
            session.add(token)
            await session.commit()
            await session.refresh(token)
        return token

    async def find_valid_token(
        self, token_id: uuid.UUID, token_type: int, created_since: datetime
    ) -> Optional[Token]:
        async with self._pg_client.session() as session:
            result = await session.execute(
                select(Token).where(
                    Token.TokenId == token_id,
                    Token.Type == token_type,
                    Token.CreateDate > created_since,
                    Token.IsRemoved.is_(False),
                )
            )
            return result.scalar_one_or_none()

    async def mark_token_removed(self, token_id: uuid.UUID) -> None:
        async with self._pg_client.session() as session:
            result = await session.execute(select(Token).where(Token.TokenId == token_id))
            token = result.scalar_one_or_none()
            if token is not None:
                token.IsRemoved = True
                session.add(token)
                await session.commit()
```

Note: `orm_models.py`'s column attributes use the C#-original PascalCase names (`UserId`, `Login`,
`PasswordHash`, etc., not `user_id`/`login`/`password_hash`) — this was flagged as the single
highest-risk item in this plan, and the code above has **already been corrected against the real
`application/clients/db/pg/dm/orm_models.py` source** (verified directly, not guessed) before
dispatch, precisely to remove that risk rather than pass it on. Implement it exactly as written
above; no further attribute-name substitution is needed.

- [ ] **Step 4: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_account_repository.py -v`
Expected: PASS — all 6 tests.

- [ ] **Step 5: `make lint`**

Run: `make lint`

- [ ] **Step 6: Teardown**

```bash
docker compose down
```

- [ ] **Step 7: Commit**

```bash
git add application/services/account/repository/account_repository.py tests/unit/services/account/test_account_repository.py
git commit -m "feat(account): add Postgres-backed account repository"
```

---

### Task 7: RabbitMQ client + durable mail topology + mail message builder

**Files:**
- Modify: `application/clients/brokers/rabbit/producer.py` (currently an empty stub)
- Create: `application/clients/brokers/rabbit/consumer.py`
- Create: `application/services/account/mail.py`
- Test: `tests/unit/clients/test_rabbit_client.py`, `tests/unit/services/account/test_mail.py`

**Interfaces:**
- Produces: `RabbitClient(Client)` with `.connection`, `.channel` (aio-pika), `connect()` declares the exchange/queue/DLX topology **durable** (Review Focus item 5), `publish(exchange_name, routing_key, body: dict) -> None`. Also `application.services.account.mail.build_activation_email(login, email, token) -> dict`, `build_reset_email(login, email, token) -> dict` — pure functions returning the RMQ message body shape.
- Consumes: `application.settings.Settings`.

- [ ] **Step 1: Write the failing RabbitClient test**

```python
# tests/unit/clients/test_rabbit_client.py
import asyncio

import httpx

from application.clients.brokers.rabbit.producer import RabbitClient


def test_connect_declares_durable_mail_topology_visible_in_management_api() -> None:
    async def _body() -> None:
        client = RabbitClient()
        await client.connect()
        try:
            pass  # connecting alone must be enough to create the topology -- Review Focus item 5
        finally:
            await client.disconnect()

    asyncio.run(_body())

    # Verify via the Management HTTP API (:15672), not just "no exception" -- the actual
    # observable property a lesson polling /api/queues would see.
    response = httpx.get(
        "http://localhost:15672/api/queues/%2f/dm.mail.sender", auth=("guest", "guest"), timeout=5
    )
    assert response.status_code == 200
    body = response.json()
    assert body["durable"] is True
    assert body["messages"] == 0  # exists and empty -- not lazily created by a message


def test_publish_lands_the_exact_message_body_on_the_queue() -> None:
    async def _body() -> None:
        client = RabbitClient()
        await client.connect()
        try:
            await client.publish("dm.mail.sending", "", {"address": "a@b.invalid", "subject": "S", "body": "B"})
        finally:
            await client.disconnect()

    asyncio.run(_body())

    # `ack_requeue_false`, not `_true`: this must genuinely consume the message, not peek-and-
    # put-back. `dm.mail.sender` is durable and nothing else drains it during unit tests, so a
    # requeued message would sit there forever, breaking the *other* test in this file
    # (`test_connect_declares_durable_mail_topology_visible_in_management_api`'s `messages == 0`
    # assertion) on every subsequent run against the same RabbitMQ instance.
    response = httpx.get(
        "http://localhost:15672/api/queues/%2f/dm.mail.sender/get",
        auth=("guest", "guest"),
        json={"count": 1, "ackmode": "ack_requeue_false", "encoding": "auto"},
        timeout=5,
    )
    assert response.status_code == 200
    messages = response.json()
    assert len(messages) == 1
    import json as jsonlib

    payload = jsonlib.loads(messages[0]["payload"])
    assert payload == {"address": "a@b.invalid", "subject": "S", "body": "B"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose up -d rabbitmq && poetry run pytest tests/unit/clients/test_rabbit_client.py -v`
Expected: FAIL — `RabbitClient` still an empty stub / doesn't exist yet.

- [ ] **Step 3: Write the RabbitClient implementation**

```python
# application/clients/brokers/rabbit/producer.py
import json
from typing import Optional

import aio_pika
from aio_pika import ExchangeType

from application.di import DI
from application.di.types import Client
from application.settings import Settings

MAIL_EXCHANGE = "dm.mail.sending"
MAIL_QUEUE = "dm.mail.sender"
MAIL_DEAD_LETTER_EXCHANGE = "dm.mail.unsent"


class RabbitClient(Client):
    """Singleton wrapping an aio-pika connection/channel.

    `connect()` also declares the mail topology as DURABLE, so it exists (empty) the moment
    the app boots -- Review Focus item 5: a lesson polling the Management API for
    `dm.mail.sender` before any user ever registers must already see it.
    """

    def __init__(self) -> None:
        self.connection: Optional[aio_pika.abc.AbstractRobustConnection] = None
        self.channel: Optional[aio_pika.abc.AbstractChannel] = None

    async def connect(self) -> None:
        settings = Settings()
        self.connection = await aio_pika.connect_robust(settings.rabbit_url)
        self.channel = await self.connection.channel()

        dead_letter_exchange = await self.channel.declare_exchange(
            MAIL_DEAD_LETTER_EXCHANGE, ExchangeType.FANOUT, durable=True
        )
        mail_exchange = await self.channel.declare_exchange(MAIL_EXCHANGE, ExchangeType.TOPIC, durable=True)
        mail_queue = await self.channel.declare_queue(
            MAIL_QUEUE,
            durable=True,
            arguments={"x-dead-letter-exchange": dead_letter_exchange.name},
        )
        await mail_queue.bind(mail_exchange, routing_key="#")

    async def disconnect(self) -> None:
        if self.connection is not None:
            await self.connection.close()
        self.connection = None
        self.channel = None

    async def publish(self, exchange_name: str, routing_key: str, body: dict) -> None:
        assert self.channel is not None, "RabbitClient is not connected; DI.connect() must run first"
        exchange = await self.channel.get_exchange(exchange_name)
        await exchange.publish(
            aio_pika.Message(body=json.dumps(body).encode("utf-8")),
            routing_key=routing_key,
        )


rabbit_client = DI.resolve(RabbitClient)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/clients/test_rabbit_client.py -v`
Expected: PASS — both tests.

- [ ] **Step 5: Write the failing mail-message-builder test**

```python
# tests/unit/services/account/test_mail.py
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
```

- [ ] **Step 6: Run test to verify it fails**

Run: `poetry run pytest tests/unit/services/account/test_mail.py -v`
Expected: FAIL — module doesn't exist.

- [ ] **Step 7: Write the mail message builder**

```python
# application/services/account/mail.py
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
```

- [ ] **Step 8: Run test to verify it passes**

Run: `poetry run pytest tests/unit/services/account/test_mail.py -v`
Expected: PASS.

- [ ] **Step 9: `make lint`**

Run: `make lint`

- [ ] **Step 10: Teardown**

```bash
docker compose down
```

- [ ] **Step 11: Commit**

```bash
git add application/clients/brokers/rabbit application/services/account/mail.py tests/unit/clients/test_rabbit_client.py tests/unit/services/account/test_mail.py
git commit -m "feat(account): add RabbitMQ client with durable mail topology"
```

---

### Task 8: `consumers/mail.py` — RabbitMQ → mailhog entrypoint

**Files:**
- Create: `application/consumers/mail.py`
- Modify: `docker-compose.yml` (flip the `consumer-mail` placeholder from a comment-only entry to a real `command:`, still under the `consumers` profile established in Фаза 1)
- Test: `tests/e2e/test_mail_consumer.py` (this genuinely needs the live compose stack — mailhog delivery is an integration property, not a unit-testable one; mark it `@pytest.mark.e2e` per the P1-4 harness convention)

**Interfaces:**
- Consumes: `RabbitClient`, `aiosmtplib`.
- Produces: a long-running consumer process that, for every message on `dm.mail.sender`, sends it via SMTP to the `mailhog` container and acks.

- [ ] **Step 1: Write the failing e2e test**

```python
# tests/e2e/test_mail_consumer.py
import json

import httpx
import pytest

pytestmark = pytest.mark.e2e


def test_message_on_mail_queue_arrives_in_mailhog(e2e_stack_ready) -> None:
    publish_response = httpx.post(
        "http://localhost:15672/api/exchanges/%2f/dm.mail.sending/publish",
        auth=("guest", "guest"),
        json={
            "properties": {},
            "routing_key": "",
            "payload": json.dumps(
                {"address": "consumer-smoketest@example.invalid", "subject": "e2e subject", "body": "e2e body"}
            ),
            "payload_encoding": "string",
        },
        timeout=5,
    )
    assert publish_response.status_code == 200

    import time

    deadline = time.monotonic() + 10
    found = False
    while time.monotonic() < deadline:
        messages = httpx.get("http://localhost:5025/api/v2/messages", timeout=5).json()
        found = any(
            m["Content"]["Headers"].get("Subject", [""])[0] == "e2e subject" for m in messages.get("items", [])
        )
        if found:
            break
        time.sleep(0.5)

    assert found, "consumer did not deliver the RMQ message to mailhog within 10s"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose up -d rabbitmq mailhog && poetry run pytest tests/e2e/test_mail_consumer.py -m e2e -v`
Expected: FAIL — no consumer running yet, message never reaches mailhog (test times out after 10s).

- [ ] **Step 3: Write the consumer implementation**

```python
# application/clients/brokers/rabbit/consumer.py
import asyncio
import json
import logging
from typing import Awaitable, Callable

import aio_pika

from application.clients.brokers.rabbit.producer import MAIL_QUEUE, RabbitClient

logger = logging.getLogger(__name__)


async def consume_queue(rabbit_client: RabbitClient, queue_name: str, handler: Callable[[dict], Awaitable[None]]) -> None:
    assert rabbit_client.channel is not None, "RabbitClient is not connected"
    queue = await rabbit_client.channel.get_queue(queue_name)
    async with queue.iterator() as queue_iter:
        async for message in queue_iter:
            async with message.process():
                body = json.loads(message.body.decode("utf-8"))
                await handler(body)


async def consume_mail_queue(rabbit_client: RabbitClient, handler: Callable[[dict], Awaitable[None]]) -> None:
    await consume_queue(rabbit_client, MAIL_QUEUE, handler)
```

```python
# application/consumers/__init__.py
```

```python
# application/consumers/mail.py
import asyncio
import logging

import aiosmtplib
from email.message import EmailMessage

from application.clients.brokers.rabbit.consumer import consume_mail_queue
from application.clients.brokers.rabbit.producer import RabbitClient
from application.settings import Settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _send(body: dict) -> None:
    settings = Settings()
    message = EmailMessage()
    message["From"] = settings.MAIL_FROM
    message["To"] = body["address"]
    message["Subject"] = body["subject"]
    message.set_content(body["body"], subtype="html")

    await aiosmtplib.send(
        message,
        hostname=settings.SMTP_HOST,
        port=settings.SMTP_PORT,
    )
    logger.info("Sent mail to %s: %s", body["address"], body["subject"])


async def main() -> None:
    client = RabbitClient()
    await client.connect()
    try:
        await consume_mail_queue(client, _send)
    finally:
        await client.disconnect()


asyncio.run(main())
```

Note: `Settings.SMTP_HOST`/`SMTP_PORT` already exist from Фаза 1 and already default to the compose `mailhog` service via `docker-compose.yml`'s existing `SMTP_HOST=mailhog` override — no new settings needed for the SMTP send side.

- [ ] **Step 4: Confirm the compose `consumer-mail` service's command — already correct, verify don't "fix" it**

**Controller note, corrected before dispatch:** the plan originally described `consumer-mail` as a
"comment-only placeholder" needing its `command:` set for the first time. That is stale — Фаза 1
already wired a real command here, anticipating this exact task:

```yaml
  consumer-mail:
    container_name: 'sandbox-consumer-mail'
    build: .
    profiles: ["consumers"]
    command: ["poetry", "run", "python", "-m", "application.consumers.mail"]
    environment:
      - SMTP_HOST=mailhog
    depends_on:
      rabbitmq:
        condition: service_healthy
      mailhog:
        condition: service_started
```

This `-m application.consumers.mail` **module invocation** (not a direct file path) is the same
pattern the already-working `consumer-kafka-register` service uses, and it's the correct choice: a
direct `python application/consumers/mail.py` invocation would put the script's own directory on
`sys.path[0]` rather than the project root, risking `ModuleNotFoundError` on the `from
application....` absolute imports this module needs. **Do not change this line** — just confirm
`application.consumers.mail` (the module path) now resolves to the file Step 3 creates, which it
will once `application/consumers/__init__.py` exists (see Step 3's addition above).

`SMTP_HOST=mailhog` is already set. `RABBIT_HOST` needs no override here — unlike `DB_HOST`/`CH_HOST`
(which default to the external `BASE_HOST` IP and must always be overridden per-service, as Task 2
discovered the hard way), `Settings.RABBIT_HOST` already defaults to `"rabbitmq"`
(`application/settings.py`), matching this compose network's service name directly. Adding an
explicit `RABBIT_HOST=rabbitmq` line anyway, purely for consistency with how every other consumer
service in this file explicitly states every setting it depends on, is a reasonable, low-risk
addition — your call, note whichever way you go and why.

Leave the `profiles: ["consumers"]` gating exactly as Фаза 1 set it up — this consumer, like the
Kafka registration ones, should be startable on demand for real deployment, but P1-6's incident is a
fresh reminder that Фаза 2 must NOT add this consumer to `main.py`'s always-on in-process set the way
the Kafka registration consumers are — mail delivery has no equivalent "must run inside `api`" reason
the way Kafka registration historically did, and keeping it profile-gated is strictly safer.

- [ ] **Step 5: Run the e2e test against the real consumer**

```bash
docker compose up -d rabbitmq mailhog
docker compose --profile consumers up -d consumer-mail
poetry run pytest tests/e2e/test_mail_consumer.py -m e2e -v
docker compose down
```

Expected: PASS.

- [ ] **Step 6: `make lint`**

Run: `make lint`

- [ ] **Step 7: Commit**

```bash
git add application/clients/brokers/rabbit/consumer.py application/consumers/mail.py docker-compose.yml tests/e2e/test_mail_consumer.py
git commit -m "feat(account): implement the mail consumer (RabbitMQ to mailhog)"
```

---

### Task 9: AccountService — register + activate

**Files:**
- Create: `application/services/account/exceptions.py`, `application/services/account/schema.py` (partial — grow across Tasks 9-11), `application/services/account/service.py` (partial)
- Test: `tests/unit/services/account/test_service_register.py`, `tests/unit/services/account/test_service_activate.py`

**Interfaces:**
- Consumes: `AccountRepository`, `RabbitClient` (via `application.services.account.mail`), `application.clients.brokers.kafka.producer.KafkaProducer` (already exists), `application.services.account.security.hash_password`.
- Produces: `AccountService(NotSingletonClient)` with `async def register(self, registration: Registration) -> None` and `async def activate(self, token: str) -> UserEnvelope`. Raises `LoginTakenError`, `EmailTakenError`, `ActivationTokenInvalidError` for the two HTTP routers (Tasks 12/13) to translate into the exact status codes from the Reference Facts table.

- [ ] **Step 1: Write the exceptions and the request/response schema needed for this task**

```python
# application/services/account/exceptions.py
class AccountError(Exception):
    """Base for every domain error this service raises."""


class ValidationFailedError(AccountError):
    """One or more fields failed validation. `errors` matches the dm-surface's
    `{field: [message, ...]}` shape exactly."""

    def __init__(self, errors: dict[str, list[str]]) -> None:
        self.errors = errors
        super().__init__(str(errors))


class ActivationTokenInvalidError(AccountError):
    """Token doesn't exist, is expired, or was already used -- all three are
    indistinguishable on the wire, matching dm (410 Gone)."""


class WrongCredentialsError(AccountError):
    """Wrong login, wrong password, or account not in a loginable state.
    `field` and `message` match dm's exact wire shape (see Task 10)."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(message)


class ForbiddenError(AccountError):
    """Account exists but is banned/inactive/removed -- 403, not a validation error."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class UnauthenticatedError(AccountError):
    """No valid session for this request -- 401."""
```

```python
# application/services/account/schema.py
from pydantic import BaseModel


class Registration(BaseModel):
    login: str
    email: str
    password: str


class User(BaseModel):
    user_id: str
    login: str
    email: str
    activated: bool


class UserEnvelope(BaseModel):
    resource: User
    metadata: dict | None = None
```

- [ ] **Step 2: Write the failing register tests**

```python
# tests/unit/services/account/test_service_register.py
import asyncio
from unittest.mock import AsyncMock

import pytest

from application.services.account.exceptions import ValidationFailedError
from application.services.account.repository.account_repository import AccountRepository
from application.services.account.schema import Registration
from application.services.account.service import AccountService


def _service(account_repository: AsyncMock, rabbit_client: AsyncMock, kafka_producer: AsyncMock) -> AccountService:
    return AccountService(
        account_repository=account_repository, rabbit_client=rabbit_client, kafka_producer=kafka_producer
    )


def test_register_rejects_too_short_login() -> None:
    repo = AsyncMock(spec=AccountRepository)
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="a", email="a@b.invalid", password="longenough")))

    assert excinfo.value.errors == {"login": ["Short"]}


def test_register_rejects_too_short_password() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = False
    repo.email_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="validlogin", email="a@b.invalid", password="short")))

    assert excinfo.value.errors == {"password": ["Short"]}


def test_register_rejects_taken_login() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = True
    repo.email_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="takenlogin", email="a@b.invalid", password="longenough")))

    assert excinfo.value.errors == {"login": ["Taken"]}


def test_register_rejects_invalid_email_format() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="validlogin", email="not-an-email", password="longenough")))

    assert excinfo.value.errors == {"email": ["Invalid"]}


def test_register_success_creates_user_publishes_mail_and_kafka_event() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = False
    repo.email_taken.return_value = False
    created_user = AsyncMock()
    created_user.UserId = "11111111-1111-1111-1111-111111111111"
    repo.create_user.return_value = created_user
    token = AsyncMock()
    token.TokenId = "22222222-2222-2222-2222-222222222222"
    repo.create_token.return_value = token
    rabbit = AsyncMock()
    kafka = AsyncMock()
    service = _service(repo, rabbit, kafka)

    asyncio.run(service.register(Registration(login="validlogin", email="valid@example.invalid", password="longenough")))

    repo.create_user.assert_awaited_once()
    repo.create_token.assert_awaited_once()
    rabbit.publish.assert_awaited_once()
    exchange_name, routing_key, body = rabbit.publish.call_args.args
    assert exchange_name == "dm.mail.sending"
    assert body["address"] == "valid@example.invalid"
    assert "activate/22222222-2222-2222-2222-222222222222" in body["body"]
    kafka.send.assert_awaited_once()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `poetry run pytest tests/unit/services/account/test_service_register.py -v`
Expected: FAIL — `application.services.account.service` doesn't exist.

- [ ] **Step 4: Write the register + activate implementation**

```python
# application/services/account/service.py
import uuid
from datetime import datetime, timedelta, timezone

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.brokers.rabbit.producer import RabbitClient
from application.di.types import NotSingletonClient
from application.services.account import mail
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ValidationFailedError,
)
from application.services.account.repository.account_repository import AccountRepository
from application.services.account.schema import Registration, User, UserEnvelope
from application.services.account.security import hash_password

TOKEN_TYPE_ACTIVATION = 0
TOKEN_TYPE_PASSWORD_CHANGE = 1

_EMPTY = "Empty"
_SHORT = "Short"
_LONG = "Long"
_TAKEN = "Taken"
_INVALID = "Invalid"


def _is_valid_email(value: str) -> bool:
    # Deliberately simple: dm's own validator is FluentValidation's built-in `.EmailAddress()`,
    # which is itself just a permissive regex, not a full RFC-5322 parser. Matching "permissive"
    # matters more here than matching exactly which edge cases it accepts.
    return "@" in value and "." in value.split("@")[-1] and not value.startswith("@")


class AccountService(NotSingletonClient):
    def __init__(
        self,
        account_repository: AccountRepository,
        rabbit_client: RabbitClient,
        kafka_producer: KafkaProducer,
    ) -> None:
        self._account_repository = account_repository
        self._rabbit_client = rabbit_client
        self._kafka_producer = kafka_producer

    async def register(self, registration: Registration) -> None:
        errors: dict[str, list[str]] = {}

        if not registration.login:
            errors["login"] = [_EMPTY]
        elif len(registration.login) < 2:
            errors["login"] = [_SHORT]
        elif len(registration.login) > 60:
            errors["login"] = [_LONG]
        elif await self._account_repository.login_taken(registration.login):
            errors["login"] = [_TAKEN]

        if not registration.email:
            errors.setdefault("email", []).append(_EMPTY)
        elif len(registration.email) > 100:
            errors.setdefault("email", []).append(_LONG)
        elif not _is_valid_email(registration.email):
            errors.setdefault("email", []).append(_INVALID)
        elif await self._account_repository.email_taken(registration.email):
            errors.setdefault("email", []).append(_TAKEN)

        if not registration.password:
            errors.setdefault("password", []).append(_EMPTY)
        elif len(registration.password) < 6:
            errors.setdefault("password", []).append(_SHORT)

        if errors:
            raise ValidationFailedError(errors)

        user = await self._account_repository.create_user(
            login=registration.login,
            email=registration.email,
            password_hash=hash_password(registration.password),
        )
        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_ACTIVATION)

        await self._rabbit_client.publish(
            "dm.mail.sending",
            "",
            mail.build_activation_email(registration.login, registration.email, str(token.TokenId)),
        )
        await self._kafka_producer.send(
            topic="register-events",
            message={"login": registration.login, "email": registration.email},
        )

    async def activate(self, token: str) -> UserEnvelope:
        try:
            token_uuid = uuid.UUID(token)
        except ValueError as exc:
            raise ActivationTokenInvalidError() from exc

        found = await self._account_repository.find_valid_token(
            token_uuid,
            token_type=TOKEN_TYPE_ACTIVATION,
            created_since=datetime.now(timezone.utc) - timedelta(days=2),
        )
        if found is None:
            raise ActivationTokenInvalidError()

        await self._account_repository.mark_activated(found.UserId)
        await self._account_repository.mark_token_removed(found.TokenId)

        user = await self._account_repository.get_by_id(found.UserId)
        assert user is not None
        return UserEnvelope(
            resource=User(user_id=str(user.UserId), login=user.Login, email=user.Email, activated=user.Activated)
        )
```

Note: `User`/`Token` attribute names above (`.UserId`, `.Login`, `.Email`, `.Activated`, `.TokenId`) are the
real C#-original PascalCase column-attribute names from `application/clients/db/pg/dm/orm_models.py` —
verified directly against that file before dispatch (same risk class flagged and eliminated for Task 6).
Implement exactly as written; no attribute-name guessing needed.

- [ ] **Step 5: Write the failing activate tests**

```python
# tests/unit/services/account/test_service_activate.py
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from application.services.account.exceptions import ActivationTokenInvalidError
from application.services.account.service import AccountService


def _service(account_repository: AsyncMock) -> AccountService:
    return AccountService(account_repository=account_repository, rabbit_client=AsyncMock(), kafka_producer=AsyncMock())


def test_activate_with_nonexistent_token_raises_gone_equivalent() -> None:
    repo = AsyncMock()
    repo.find_valid_token.return_value = None
    service = _service(repo)

    with pytest.raises(ActivationTokenInvalidError):
        asyncio.run(service.activate(str(uuid.uuid4())))


def test_activate_with_garbage_token_string_raises_gone_equivalent() -> None:
    service = _service(AsyncMock())

    with pytest.raises(ActivationTokenInvalidError):
        asyncio.run(service.activate("not-a-guid-at-all"))


def test_activate_success_marks_user_activated_and_token_removed() -> None:
    repo = AsyncMock()
    token = AsyncMock()
    token.TokenId = uuid.uuid4()
    token.UserId = uuid.uuid4()
    repo.find_valid_token.return_value = token
    activated_user = AsyncMock()
    activated_user.UserId = token.UserId
    activated_user.Login = "alice"
    activated_user.Email = "alice@example.invalid"
    activated_user.Activated = True
    repo.get_by_id.return_value = activated_user
    service = _service(repo)

    envelope = asyncio.run(service.activate(str(uuid.uuid4())))

    repo.mark_activated.assert_awaited_once_with(token.UserId)
    repo.mark_token_removed.assert_awaited_once_with(token.TokenId)
    assert envelope.resource.activated is True
```

- [ ] **Step 6: Run all this task's tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_service_register.py tests/unit/services/account/test_service_activate.py -v`
Expected: PASS — all tests, no infrastructure needed (everything is `AsyncMock`-based).

- [ ] **Step 7: `make lint`**

Run: `make lint`

- [ ] **Step 8: Commit**

```bash
git add application/services/account/{exceptions.py,schema.py,service.py} tests/unit/services/account/test_service_register.py tests/unit/services/account/test_service_activate.py
git commit -m "feat(account): implement register and activate"
```

---

### Task 10: AccountService — login, logout, logout-all, get-current

**Files:**
- Modify: `application/services/account/schema.py` (add `LoginCredentials`, `UserDetails`)
- Modify: `application/services/account/exceptions.py` (already has `WrongCredentialsError`/`ForbiddenError`/`UnauthenticatedError` from Task 9)
- Modify: `application/services/account/service.py`
- Test: `tests/unit/services/account/test_service_login.py`

**Interfaces:**
- Consumes: `SessionRepository` (Task 4), `security.verify_password`/`encode_auth_token`/`decode_auth_token` (Task 5).
- Produces: `AccountService.login(credentials) -> tuple[UserEnvelope, str]` (the `str` is the auth token to set as the response header), `.logout(auth_token) -> None`, `.logout_all(auth_token) -> None`, `.get_current(auth_token) -> UserEnvelope`.

- [ ] **Step 1: Extend the schema**

```python
# application/services/account/schema.py — add to the existing file
class LoginCredentials(BaseModel):
    login: str
    password: str
    remember_me: bool = False


class UserDetails(BaseModel):
    user_id: str
    login: str
    email: str
    activated: bool
```

- [ ] **Step 2: Write the failing login/logout/get-current tests**

```python
# tests/unit/services/account/test_service_login.py
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from application.services.account.exceptions import ForbiddenError, UnauthenticatedError, WrongCredentialsError
from application.services.account.service import AccountService


def _service(account_repository=None, session_repository=None) -> AccountService:
    return AccountService(
        account_repository=account_repository or AsyncMock(),
        rabbit_client=AsyncMock(),
        kafka_producer=AsyncMock(),
        session_repository=session_repository or AsyncMock(),
    )


def test_login_with_unknown_login_raises_wrong_credentials_keyed_under_login() -> None:
    repo = AsyncMock()
    repo.get_by_login.return_value = None
    service = _service(account_repository=repo)

    with pytest.raises(WrongCredentialsError) as excinfo:
        asyncio.run(service.login_credentials_check("nouser", "whatever"))

    assert excinfo.value.field == "login"  # Review Focus item 1: NOT "password", even conceptually


def test_login_with_wrong_password_also_keys_error_under_login() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.PasswordHash = "$2b$fakevalidbcrypthashshapexxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    user.Activated = True
    user.IsRemoved = False
    user.AccessPolicy = 0
    repo.get_by_login.return_value = user
    service = _service(account_repository=repo)

    with patch("application.services.account.service.verify_password", return_value=False):
        with pytest.raises(WrongCredentialsError) as excinfo:
            asyncio.run(service.login_credentials_check("realuser", "wrongpass"))

    assert excinfo.value.field == "login"  # Review Focus item 1


def test_login_inactive_user_raises_forbidden_not_wrong_credentials() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.Activated = False
    user.IsRemoved = False
    user.AccessPolicy = 0
    repo.get_by_login.return_value = user
    service = _service(account_repository=repo)

    with pytest.raises(ForbiddenError) as excinfo:
        asyncio.run(service.login_credentials_check("inactiveuser", "whatever"))

    assert "inactive" in excinfo.value.detail.lower()


def test_login_banned_user_raises_forbidden_not_wrong_credentials() -> None:
    # dm's AccessPolicy is a [Flags] enum; FullBan = 1 << 2 = 4, NOT 1 -- verified against the
    # real C# source (Services/DM.Services.Core/Dto/Enums/AccessPolicy.cs) before dispatch,
    # since a wrong bit value here would silently let banned users log in.
    repo = AsyncMock()
    user = AsyncMock()
    user.Activated = True
    user.IsRemoved = False
    user.AccessPolicy = 4
    repo.get_by_login.return_value = user
    service = _service(account_repository=repo)

    with pytest.raises(ForbiddenError) as excinfo:
        asyncio.run(service.login_credentials_check("banneduser", "whatever"))

    assert "banned" in excinfo.value.detail.lower()


def test_login_success_creates_persistent_session_when_remember_me() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = "11111111-1111-1111-1111-111111111111"
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    user.IsRemoved = False
    user.AccessPolicy = 0
    repo.get_by_login.return_value = user
    sessions = AsyncMock()
    from application.services.account.schema import LoginCredentials

    service = _service(account_repository=repo, session_repository=sessions)

    with patch("application.services.account.service.verify_password", return_value=True):
        envelope, token = asyncio.run(
            service.login(LoginCredentials(login="alice", password="correct", remember_me=True))
        )

    sessions.add_session.assert_awaited_once()
    _, kwargs = sessions.add_session.call_args
    assert kwargs.get("persistent") is True or sessions.add_session.call_args.args[3] is True
    assert token  # a non-empty auth token was returned to become the response header


def test_logout_removes_only_current_session() -> None:
    sessions = AsyncMock()
    service = _service(session_repository=sessions)

    with patch(
        "application.services.account.service.decode_auth_token",
        return_value=("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"),
    ):
        asyncio.run(service.logout("some-token"))

    sessions.remove_session.assert_awaited_once_with(
        "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
    )


def test_logout_with_undecodable_token_raises_unauthenticated() -> None:
    service = _service()

    with patch("application.services.account.service.decode_auth_token", return_value=None):
        with pytest.raises(UnauthenticatedError):
            asyncio.run(service.logout("garbage"))


def test_get_current_returns_envelope_for_valid_session() -> None:
    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) + timedelta(hours=1),
        "persistent": False,
        "invisible": False,
    }
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = user_id
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    service = _service(account_repository=repo, session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        envelope = asyncio.run(service.get_current("some-token"))

    assert envelope.resource.login == "alice"
    sessions.find_session.assert_awaited_once_with(user_id, session_id)


def test_logout_all_removes_every_session_except_current() -> None:
    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) + timedelta(hours=1),
        "persistent": False,
        "invisible": False,
    }
    service = _service(session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        asyncio.run(service.logout_all("some-token"))

    sessions.remove_sessions_except.assert_awaited_once_with(user_id, session_id)


def test_require_session_rejects_and_removes_expired_non_persistent_session() -> None:
    # Matches dm's AuthenticationService.Authenticate(authToken): a non-persistent session past
    # its ExpirationDate is dead, not merely "not found yet" -- it must be rejected AND cleaned
    # up, not left to rot in Mongo forever.
    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) - timedelta(minutes=1),
        "persistent": False,
        "invisible": False,
    }
    service = _service(session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        with pytest.raises(UnauthenticatedError):
            asyncio.run(service.get_current("some-token"))

    sessions.remove_session.assert_awaited_once_with(user_id, session_id)
    sessions.refresh_session_if_near_expiry.assert_not_awaited()


def test_require_session_refresh_extends_from_session_expiration_not_now() -> None:
    # dm's sliding refresh is `session.ExpirationDate + sessionRefreshDelta` (extend the
    # existing expiry by 20 minutes), NOT "now + a fresh 1-day window" -- verified against
    # AuthenticationService.cs:116-120. Getting this wrong would grant every near-expiry
    # request a full new day instead of a modest 20-minute nudge.
    from application.services.account.service import SLIDING_REFRESH_WINDOW

    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    old_expiration = datetime.now(timezone.utc) + timedelta(minutes=5)  # inside the 20-min window
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": old_expiration,
        "persistent": False,
        "invisible": False,
    }
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = user_id
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    service = _service(account_repository=repo, session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        asyncio.run(service.get_current("some-token"))

    sessions.refresh_session_if_near_expiry.assert_awaited_once_with(
        user_id,
        session_id,
        near_expiry_window=SLIDING_REFRESH_WINDOW,
        new_expiration=old_expiration + SLIDING_REFRESH_WINDOW,
    )
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `poetry run pytest tests/unit/services/account/test_service_login.py -v`
Expected: FAIL — `AccountService` doesn't accept `session_repository` yet / the methods don't exist.

- [ ] **Step 4: Extend the service implementation**

```python
# application/services/account/service.py — extend the existing AccountService

# add these imports at the top of the file
import uuid as _uuid
from datetime import datetime, timedelta, timezone

from application.services.account.exceptions import (
    ForbiddenError,
    UnauthenticatedError,
    WrongCredentialsError,
)
from application.services.account.repository.session_repository import SessionRepository
from application.services.account.schema import LoginCredentials, UserDetails
from application.services.account.security import decode_auth_token, encode_auth_token, verify_password

PERSISTENT_SESSION_LIFETIME = timedelta(days=30)
NON_PERSISTENT_SESSION_LIFETIME = timedelta(days=1)
SLIDING_REFRESH_WINDOW = timedelta(minutes=20)

ACCESS_POLICY_FULL_BAN = 1 << 2  # matches dm's AccessPolicy.FullBan flag value exactly (verified
# against Services/DM.Services.Core/Dto/Enums/AccessPolicy.cs: NotSpecified=0, DemocraticBan=1<<0,
# FullBan=1<<2, ChatBan=1<<3, RestrictContentEditing=1<<4 -- NOT a sequential 1,2,3,4 assignment)


class AccountService(NotSingletonClient):
    def __init__(
        self,
        account_repository: AccountRepository,
        rabbit_client: RabbitClient,
        kafka_producer: KafkaProducer,
        session_repository: SessionRepository,
    ) -> None:
        self._account_repository = account_repository
        self._rabbit_client = rabbit_client
        self._kafka_producer = kafka_producer
        self._session_repository = session_repository

    # ... register/activate from Task 9 stay as they are ...

    async def login_credentials_check(self, login: str, password: str):
        """Raises WrongCredentialsError/ForbiddenError; returns the matched user on success.
        Split out from `login()` so it's independently testable against the exact dm error
        ordering: not-found -> inactive -> removed -> banned -> wrong-password."""
        user = await self._account_repository.get_by_login(login)
        if user is None:
            raise WrongCredentialsError(field="login", message="There are no users found with this login. Maybe there was a typo?")
        if not user.Activated:
            raise ForbiddenError("User is inactive. Address the technical support for more details")
        if user.IsRemoved:
            raise ForbiddenError("User is removed. Address the technical support for more details")
        if user.AccessPolicy & ACCESS_POLICY_FULL_BAN:
            raise ForbiddenError("User is banned. Address the technical support for more details")
        if not verify_password(password, user.PasswordHash):
            raise WrongCredentialsError(field="login", message="The password is incorrect. Did you forget to switch the keyboard?")
        return user

    async def login(self, credentials: LoginCredentials) -> tuple[UserEnvelope, str]:
        user = await self.login_credentials_check(credentials.login, credentials.password)

        session_id = str(_uuid.uuid4())
        lifetime = PERSISTENT_SESSION_LIFETIME if credentials.remember_me else NON_PERSISTENT_SESSION_LIFETIME
        expiration = datetime.now(timezone.utc) + lifetime
        await self._session_repository.add_session(
            str(user.UserId), session_id, expiration, persistent=credentials.remember_me
        )

        token = encode_auth_token(str(user.UserId), session_id)
        envelope = UserEnvelope(
            resource=User(user_id=str(user.UserId), login=user.Login, email=user.Email, activated=user.Activated)
        )
        return envelope, token

    async def _require_session(self, auth_token: str) -> tuple[str, str]:
        decoded = decode_auth_token(auth_token)
        if decoded is None:
            raise UnauthenticatedError()
        user_id, session_id = decoded
        session = await self._session_repository.find_session(user_id, session_id)
        if session is None:
            raise UnauthenticatedError()

        if not session["persistent"] and session["expiration_date"] < datetime.now(timezone.utc):
            # Matches dm's AuthenticationService.Authenticate(authToken): a non-persistent
            # session past its ExpirationDate is dead, not just "not found yet" -- reject it
            # AND clean it up rather than leaving it to rot in Mongo forever.
            await self._session_repository.remove_session(user_id, session_id)
            raise UnauthenticatedError()

        await self._session_repository.refresh_session_if_near_expiry(
            user_id,
            session_id,
            near_expiry_window=SLIDING_REFRESH_WINDOW,
            # Extend from the session's OWN expiration, not from "now" -- dm's sliding refresh
            # is `session.ExpirationDate + sessionRefreshDelta` (AuthenticationService.cs:120),
            # a 20-minute nudge, not a fresh full-length window.
            new_expiration=session["expiration_date"] + SLIDING_REFRESH_WINDOW,
        )
        return user_id, session_id

    async def logout(self, auth_token: str) -> None:
        decoded = decode_auth_token(auth_token)
        if decoded is None:
            raise UnauthenticatedError()
        user_id, session_id = decoded
        await self._session_repository.remove_session(user_id, session_id)

    async def logout_all(self, auth_token: str) -> None:
        user_id, session_id = await self._require_session(auth_token)
        await self._session_repository.remove_sessions_except(user_id, session_id)

    async def get_current(self, auth_token: str) -> UserEnvelope:
        user_id, _ = await self._require_session(auth_token)
        user = await self._account_repository.get_by_id(_uuid.UUID(user_id))
        assert user is not None
        return UserEnvelope(
            resource=User(user_id=str(user.UserId), login=user.Login, email=user.Email, activated=user.Activated)
        )
```

Note: `User` attribute names above (`.UserId`, `.Login`, `.Email`, `.Activated`, `.IsRemoved`,
`.AccessPolicy`, `.PasswordHash`) are the real PascalCase column-attribute names from
`application/clients/db/pg/dm/orm_models.py`, verified directly before dispatch (same convention
as Tasks 6/9). `ACCESS_POLICY_FULL_BAN`'s value and the `_require_session` expiry/refresh logic
were both cross-checked line-by-line against the real C# source
(`DM/Services/DM.Services.Authentication/Implementation/AuthenticationService.cs` and
`DM/Web/DM.Web.API/Services/Users/LoginApiService.cs`) before dispatch — implement exactly as
written, do not "simplify" the expiry/refresh branch back to the single early-return version.

- [ ] **Step 5: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_service_login.py -v`
Expected: PASS — all tests, no infrastructure needed.

- [ ] **Step 6: `make lint`**

Run: `make lint`

- [ ] **Step 7: Commit**

```bash
git add application/services/account/{schema.py,service.py} tests/unit/services/account/test_service_login.py
git commit -m "feat(account): implement login, logout, logout-all, get-current"
```

---

### Task 11: AccountService — change-password, change-email, reset-password

**Files:**
- Modify: `application/services/account/schema.py`, `application/services/account/service.py`
- Test: `tests/unit/services/account/test_service_password_email.py`

**Interfaces:**
- Produces: `AccountService.reset_password(request: ResetPasswordRequest) -> UserEnvelope` (metadata carries an obfuscated email, byte-matching dm's `Obfuscate()`), `.change_password_by_token(request: ChangePasswordRequest) -> UserEnvelope` (unauthenticated, via the token from a reset email — touches no sessions), `.change_password_authenticated(auth_token: str, request: ChangePasswordRequest) -> UserEnvelope` (logged-in old-password flow — logs out every other session), `.change_email(login, password, email) -> UserEnvelope`.

- [ ] **Step 1: Extend the schema**

```python
# application/services/account/schema.py — add
class ResetPasswordRequest(BaseModel):
    login: str
    email: str


class ChangePasswordRequest(BaseModel):
    login: str
    token: str | None = None
    old_password: str | None = None
    new_password: str
```

- [ ] **Step 2: Write the failing tests**

```python
# tests/unit/services/account/test_service_password_email.py
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from application.services.account.exceptions import UnauthenticatedError, ValidationFailedError
from application.services.account.schema import ChangePasswordRequest, ResetPasswordRequest
from application.services.account.service import AccountService


def _service(account_repository=None) -> AccountService:
    return AccountService(
        account_repository=account_repository or AsyncMock(),
        rabbit_client=AsyncMock(),
        kafka_producer=AsyncMock(),
        session_repository=AsyncMock(),
    )


def test_reset_password_with_unknown_login_fails_invalid() -> None:
    repo = AsyncMock()
    repo.get_by_login.return_value = None
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.reset_password(ResetPasswordRequest(login="nouser", email="a@b.invalid")))

    assert excinfo.value.errors == {"login": ["Invalid"]}


def test_reset_password_with_mismatched_email_fails_invalid_on_email_field() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.Email = "real@example.invalid"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.reset_password(ResetPasswordRequest(login="realuser", email="wrong@example.invalid")))

    assert excinfo.value.errors == {"email": ["Invalid"]}


def test_reset_password_success_returns_obfuscated_email_in_metadata() -> None:
    # Exact expected value cross-checked against dm's real `Obfuscate()` extension method
    # (Services/DM.Services.Mail.Sender/AddressObfuscationExtensions.cs): it crops EACH `@`-part
    # (not just the local part) to `firstTwoChars + ".." + lastChar`, then rejoins with `@`.
    # "realuser@example.invalid" -> "re..r@ex..d". A naive asterisk-based scheme that only masks
    # the local part (leaving the domain fully visible) does NOT match this.
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = uuid.uuid4()
    user.Login = "realuser"
    user.Email = "realuser@example.invalid"
    user.Activated = True
    repo.get_by_login.return_value = user
    token = AsyncMock()
    token.TokenId = uuid.uuid4()
    repo.create_token.return_value = token
    service = _service(repo)

    envelope = asyncio.run(service.reset_password(ResetPasswordRequest(login="realuser", email="realuser@example.invalid")))

    assert envelope.metadata == {"email": "re..r@ex..d"}


def test_change_password_ignores_login_field_entirely() -> None:
    """Review Focus item 3: `login` is dead weight inherited from dm -- a wrong value here
    must not cause a failure or affect which user gets changed. Also verifies the authenticated
    flow logs out every OTHER session (dm's PasswordChangeService.Change() always calls
    `authenticationService.LogoutElsewhere()`, which for an authenticated request keeps only the
    current session -- see AuthenticationService.cs:153-163)."""
    user_id = str(uuid.uuid4())
    session_id = str(uuid.uuid4())
    repo = AsyncMock()
    user = AsyncMock()
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_id.return_value = user
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) + timedelta(hours=1),
        "persistent": False,
        "invisible": False,
    }
    service = AccountService(
        account_repository=repo, rabbit_client=AsyncMock(), kafka_producer=AsyncMock(), session_repository=sessions
    )

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        with patch("application.services.account.service.verify_password", return_value=True):
            asyncio.run(
                service.change_password_authenticated(
                    auth_token="some-token",
                    request=ChangePasswordRequest(
                        login="totally-wrong-login-value", old_password="correct", new_password="newlongpass"
                    ),
                )
            )
    # no exception raised despite the bogus `login` field -- that alone proves it was ignored
    sessions.remove_sessions_except.assert_awaited_once_with(user_id, session_id)


def test_change_password_token_flow_requires_a_live_password_reset_token() -> None:
    repo = AsyncMock()
    repo.find_valid_token.return_value = None
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(
            service.change_password_by_token(
                ChangePasswordRequest(login="x", token=str(uuid.uuid4()), new_password="newlongpass")
            )
        )

    assert excinfo.value.errors == {"token": ["Invalid"]}


def test_change_password_by_token_does_not_touch_sessions() -> None:
    # Matches dm exactly: PasswordChangeService.Change()'s `LogoutElsewhere()` call is a no-op
    # for the token flow, because that request has no authenticated `identityProvider.Current`
    # session to speak of (AuthenticationService.cs:153-163 -- `identity.User is null` for an
    # unauthenticated request, so the method returns without calling `RemoveSessionsExcept`).
    # Only the authenticated old-password flow (tested above) actually has a "current session" to
    # keep, so only that flow may call `remove_sessions_except`.
    repo = AsyncMock()
    token = AsyncMock()
    token.UserId = uuid.uuid4()
    token.TokenId = uuid.uuid4()
    repo.find_valid_token.return_value = token
    user = AsyncMock()
    user.UserId = token.UserId
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    sessions = AsyncMock()
    service = AccountService(
        account_repository=repo, rabbit_client=AsyncMock(), kafka_producer=AsyncMock(), session_repository=sessions
    )

    asyncio.run(
        service.change_password_by_token(
            ChangePasswordRequest(login="x", token=str(uuid.uuid4()), new_password="newlongpass")
        )
    )

    sessions.remove_sessions_except.assert_not_awaited()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `poetry run pytest tests/unit/services/account/test_service_password_email.py -v`
Expected: FAIL — methods don't exist yet.

- [ ] **Step 4: Implement the three flows**

```python
# application/services/account/service.py — extend further

TOKEN_TYPE_PASSWORD_CHANGE = 1


def _crop_middle(part: str) -> str:
    first = part[:2]
    last = part[-1] if part else ""
    return f"{first}..{last}"


def _obfuscate_email(email: str) -> str:
    # Byte-for-byte port of dm's `Obfuscate()` extension method
    # (Services/DM.Services.Mail.Sender/AddressObfuscationExtensions.cs): crops EACH `@`-part
    # (local AND domain) to `firstTwoChars + ".." + lastChar`. "a@b.com" -> "a..a@b..m". This is
    # NOT the same as only masking the local part -- the domain gets cropped too.
    return "@".join(_crop_middle(part) for part in email.split("@"))


class AccountService(NotSingletonClient):
    # ... everything from Tasks 9-10 stays ...

    async def reset_password(self, request: "ResetPasswordRequest") -> UserEnvelope:
        if not request.login:
            raise ValidationFailedError({"login": ["Empty"]})
        user = await self._account_repository.get_by_login(request.login)
        if user is None:
            raise ValidationFailedError({"login": ["Invalid"]})
        if not request.email:
            raise ValidationFailedError({"email": ["Empty"]})
        if request.email.lower() != user.Email.lower():
            raise ValidationFailedError({"email": ["Invalid"]})

        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_PASSWORD_CHANGE)
        await self._rabbit_client.publish(
            "dm.mail.sending", "", mail.build_reset_email(user.Login, user.Email, str(token.TokenId))
        )
        return UserEnvelope(
            resource=User(user_id=str(user.UserId), login=user.Login, email=user.Email, activated=user.Activated),
            metadata={"email": _obfuscate_email(user.Email)},
        )

    async def change_password_by_token(self, request: "ChangePasswordRequest") -> UserEnvelope:
        # Deliberately does NOT touch `self._session_repository` -- see Review Focus note below.
        if not request.token:
            raise ValidationFailedError({"token": ["Empty"]})
        try:
            token_uuid = uuid.UUID(request.token)
        except ValueError:
            raise ValidationFailedError({"token": ["Invalid"]})
        if not request.new_password or len(request.new_password) < 6:
            raise ValidationFailedError({"new_password": ["Empty" if not request.new_password else "Short"]})

        found = await self._account_repository.find_valid_token(
            token_uuid, token_type=TOKEN_TYPE_PASSWORD_CHANGE,
            created_since=datetime.now(timezone.utc) - timedelta(days=1),
        )
        if found is None:
            raise ValidationFailedError({"token": ["Invalid"]})

        await self._account_repository.set_password(found.UserId, hash_password(request.new_password))
        await self._account_repository.mark_token_removed(found.TokenId)

        user = await self._account_repository.get_by_id(found.UserId)
        assert user is not None
        return UserEnvelope(
            resource=User(user_id=str(user.UserId), login=user.Login, email=user.Email, activated=user.Activated)
        )

    async def change_password_authenticated(self, auth_token: str, request: "ChangePasswordRequest") -> UserEnvelope:
        # `request.login` is intentionally never read -- Review Focus item 3.
        if not request.old_password:
            raise ValidationFailedError({"old_password": ["Empty"]})
        if not request.new_password or len(request.new_password) < 6:
            raise ValidationFailedError({"new_password": ["Empty" if not request.new_password else "Short"]})

        user_id, session_id = await self._require_session(auth_token)
        user = await self._account_repository.get_by_id(uuid.UUID(user_id))
        assert user is not None
        if not verify_password(request.old_password, user.PasswordHash):
            raise ValidationFailedError({"old_password": ["Invalid"]})

        await self._account_repository.set_password(user.UserId, hash_password(request.new_password))
        # Matches dm: PasswordChangeService.Change() always calls
        # `authenticationService.LogoutElsewhere()` -- for an AUTHENTICATED request this keeps
        # only the current session and removes every other one (AuthenticationService.cs:153-163).
        # The unauthenticated token-reset flow above deliberately does NOT do this (see its note).
        await self._session_repository.remove_sessions_except(user_id, session_id)
        return UserEnvelope(
            resource=User(user_id=str(user.UserId), login=user.Login, email=user.Email, activated=user.Activated)
        )

    async def change_email(self, login: str, password: str, new_email: str) -> UserEnvelope:
        if not login:
            raise ValidationFailedError({"login": ["Empty"]})
        user = await self._account_repository.get_by_login(login)
        if user is None:
            raise ValidationFailedError({"login": ["Invalid"]})
        if not password:
            raise ValidationFailedError({"password": ["Empty"]})
        if not verify_password(password, user.PasswordHash):
            raise ValidationFailedError({"password": ["Invalid"]})
        if not new_email:
            raise ValidationFailedError({"email": ["Empty"]})
        if not _is_valid_email(new_email):
            raise ValidationFailedError({"email": ["Invalid"]})

        await self._account_repository.set_email_and_deactivate(user.UserId, new_email)
        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_ACTIVATION)
        await self._rabbit_client.publish(
            "dm.mail.sending", "", mail.build_activation_email(user.Login, new_email, str(token.TokenId))
        )

        refreshed = await self._account_repository.get_by_id(user.UserId)
        assert refreshed is not None
        return UserEnvelope(
            resource=User(
                user_id=str(refreshed.UserId), login=refreshed.Login, email=refreshed.Email, activated=refreshed.Activated
            )
        )
```

**Two deliberate corrections versus an earlier plan draft, cross-checked line-by-line against the
real C# source before dispatch (do not "simplify" either back):**
1. `_obfuscate_email`/`_crop_middle` above is a byte-for-byte port of dm's actual `Obfuscate()`
   extension method (`Services/DM.Services.Mail.Sender/AddressObfuscationExtensions.cs`) — it crops
   BOTH the local part and the domain, not just the local part.
2. Session invalidation on password change is split correctly between the two flows:
   `change_password_by_token` (unauthenticated, via a password-reset token in the body) touches
   `self._session_repository` NOT AT ALL, while `change_password_authenticated` (the logged-in
   old-password flow) calls `remove_sessions_except(user_id, session_id)` to log out every OTHER
   session. This mirrors dm's `PasswordChangeService.Change()`, which always calls
   `authenticationService.LogoutElsewhere()` — but that method is a no-op unless there is a
   currently-authenticated `identityProvider.Current` session to keep
   (`AuthenticationService.cs:153-163`), which is only ever true for the authenticated flow.
   `change_password_authenticated`'s signature therefore takes `auth_token: str` (not a bare
   `current_user_id`), so it can call the same `_require_session()` helper Task 10 already built to
   obtain both the user id AND the current session id to keep.

- [ ] **Step 5: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_service_password_email.py -v`
Expected: PASS — all tests.

- [ ] **Step 6: `make lint`**

Run: `make lint`

- [ ] **Step 7: Commit**

```bash
git add application/services/account/{schema.py,service.py} tests/unit/services/account/test_service_password_email.py
git commit -m "feat(account): implement reset-password, change-password, change-email"
```

---

### Task 12: dm-surface HTTP router (`/v1/account*`, `/v1/account/login*`)

**Files:**
- Create: `application/services/account/dm_app.py`
- Modify: `application/main.py` (include the new router directly on `main_app`, not via `APP_MAP` — this is the bare-prefix dm surface, distinct from the sandbox-surface sub-app in Task 13); `application/services/account/schema.py` (add `ChangeEmailRequest`, add camelCase aliasing to `User`/`UserDetails`/`LoginCredentials`/`ChangePasswordRequest` — see Step 3)
- Create: `tests/unit/services/account/conftest.py` (DI-reset autouse fixture — see Step 1)
- Test: `tests/unit/services/account/test_dm_app.py`

**Interfaces:**
- Consumes: `AccountService` via `@fastapi_inject`.
- Produces: every route from the Reference Facts table, each translating `AccountService`'s domain exceptions into the exact status code + body shape.

- [ ] **Step 1: Add the DI-reset fixture, then write the failing tests**

**Controller note, added before dispatch:** `DI.mock(cls, new)` (`application/di/core.py:125`) is
`self.clients.setdefault(cls, new)` — a `setdefault`, not an overwrite. `DI` is a module-level
singleton, so calling `DI.mock(AccountService, fresh_fake)` in a SECOND test function will silently
be a no-op if the FIRST test's mock is still registered from a prior test in the same process —
every test after the first would silently run against the first test's stale mock instead of its
own. `tests/unit/di/conftest.py` already has an autouse `DI.flush()`-before/after fixture for
exactly this reason, but that conftest is scoped only to `tests/unit/di/` — it does NOT reach
`tests/unit/services/account/`. Add a sibling fixture first, since this task is the first one in
this directory to use `DI.mock`:

```python
# tests/unit/services/account/conftest.py
from typing import Iterator

import pytest

from application.di import DI


@pytest.fixture(autouse=True)
def _reset_di() -> Iterator[None]:
    """Same as tests/unit/di/conftest.py's fixture -- that one is scoped to tests/unit/di/ only
    and does not reach this directory. `DI.mock` is a `setdefault`, so without a reset between
    tests, only the first test in this file to call `DI.mock(AccountService, ...)` would actually
    register its fake; every later test would silently keep reusing the first test's mock."""
    DI.flush()
    yield
    DI.flush()
```

Then write the failing router tests, using FastAPI's `TestClient` against a real app instance with
`AccountService` swapped for a controllable fake via `DI.mock(AccountService, fake_service_instance)`
before constructing the app (this app uses `DI.inject`/`fastapi_inject`, not `Depends`, so there is
no `app.dependency_overrides`-equivalent to reach for instead):

```python
# tests/unit/services/account/test_dm_app.py
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService


def _client_with_fake_service() -> tuple[TestClient, AsyncMock]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    from application.services.account.dm_app import dm_router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(dm_router)
    return TestClient(app), fake_service


def test_register_success_returns_201_with_location_header_and_empty_body() -> None:
    client, service = _client_with_fake_service()
    service.register.return_value = None

    response = client.post("/v1/account", json={"login": "alice", "email": "alice@example.invalid", "password": "longenough"})

    assert response.status_code == 201
    assert "Location" in response.headers
    assert response.content in (b"", b"null")


def test_register_validation_failure_returns_400_validation_problem_details() -> None:
    client, service = _client_with_fake_service()
    service.register.side_effect = ValidationFailedError({"login": ["Taken"]})

    response = client.post("/v1/account", json={"login": "taken", "email": "a@b.invalid", "password": "longenough"})

    assert response.status_code == 400
    body = response.json()
    assert body["errors"] == {"login": ["Taken"]}


def test_activate_invalid_token_returns_410() -> None:
    client, service = _client_with_fake_service()
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/v1/account/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 410
    assert "Activation token is invalid" in response.json()["detail"]


def test_login_wrong_password_returns_400_keyed_under_login_field() -> None:
    client, service = _client_with_fake_service()
    service.login.side_effect = WrongCredentialsError(field="login", message="The password is incorrect. Did you forget to switch the keyboard?")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "wrong", "remember_me": False})

    assert response.status_code == 400
    assert response.json()["errors"] == {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}


def test_login_inactive_user_returns_403() -> None:
    client, service = _client_with_fake_service()
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "x", "remember_me": False})

    assert response.status_code == 403


def test_login_success_sets_x_dm_auth_token_header() -> None:
    # Also proves the camelCase wire contract both ways (Reference Facts' "Wire-casing fact"):
    # the request body below uses `rememberMe` (not `remember_me`) as a real client would send,
    # and the response body is asserted to come back with `userId` (not `user_id`).
    client, service = _client_with_fake_service()
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "correct", "rememberMe": True})

    assert response.status_code == 200
    assert response.headers["X-Dm-Auth-Token"] == "the-real-token"
    assert response.json()["resource"]["userId"] == "u1"


def test_logout_without_valid_session_returns_401() -> None:
    client, service = _client_with_fake_service()
    service.logout.side_effect = UnauthenticatedError()

    response = client.delete("/v1/account/login", headers={"X-Dm-Auth-Token": "garbage"})

    assert response.status_code == 401


def test_logout_success_returns_204() -> None:
    client, service = _client_with_fake_service()
    service.logout.return_value = None

    response = client.delete("/v1/account/login", headers={"X-Dm-Auth-Token": "valid"})

    assert response.status_code == 204
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `poetry run pytest tests/unit/services/account/test_dm_app.py -v`
Expected: FAIL — `application.services.account.dm_app` doesn't exist.

- [ ] **Step 3: Write the router**

```python
# application/services/account/dm_app.py
from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from typing import Annotated, Optional

from application.dependency.fastapi_di import fastapi_inject
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
    UserEnvelope,
)
from application.services.account.service import AccountService

AUTH_TOKEN_HEADER = "X-Dm-Auth-Token"

dm_router = APIRouter(tags=["Account", "Login"])


def _validation_problem(errors: dict[str, list[str]]) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
            "title": "One or more validation errors occurred.",
            "status": 400,
            "errors": errors,
        },
    )


def _problem(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"type": "about:blank", "title": detail, "status": status_code, "detail": detail})


@dm_router.post("/v1/account", status_code=status.HTTP_201_CREATED)
@fastapi_inject
async def register(registration: Registration, account_service: AccountService, response: Response) -> Response:
    try:
        await account_service.register(registration)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    response.headers["Location"] = f"/v1/users/{registration.login}"
    return Response(status_code=201)


@dm_router.put("/v1/account/{token}", response_model=UserEnvelope)
@fastapi_inject
async def activate(token: str, account_service: AccountService):
    try:
        envelope = await account_service.activate(token)
    except ActivationTokenInvalidError:
        return _problem(410, "Activation token is invalid! Address the technical support for further assistance")
    return envelope


@dm_router.get("/v1/account", response_model=UserEnvelope)
@fastapi_inject
async def get_current(account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        return await account_service.get_current(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")


@dm_router.post("/v1/account/password", response_model=UserEnvelope)
@fastapi_inject
async def reset_password(request: ResetPasswordRequest, account_service: AccountService):
    try:
        return await account_service.reset_password(request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@dm_router.put("/v1/account/password", response_model=UserEnvelope)
@fastapi_inject
async def change_password(request: ChangePasswordRequest, account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    try:
        if request.token:
            return await account_service.change_password_by_token(request)
        if x_dm_auth_token is None:
            raise ValidationFailedError({"old_password": ["Invalid"]})
        return await account_service.change_password_authenticated(x_dm_auth_token, request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    except UnauthenticatedError:
        return _validation_problem({"old_password": ["Invalid"]})


@dm_router.put("/v1/account/email", response_model=UserEnvelope)
@fastapi_inject
async def change_email(request: ChangeEmailRequest, account_service: AccountService):
    try:
        return await account_service.change_email(request.login, request.password, request.email)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@dm_router.post("/v1/account/login", response_model=UserEnvelope)
@fastapi_inject
async def login(credentials: LoginCredentials, account_service: AccountService, response: Response):
    try:
        envelope, token = await account_service.login(credentials)
    except WrongCredentialsError as exc:
        return _validation_problem({exc.field: [exc.message]})
    except ForbiddenError as exc:
        return _problem(403, exc.detail)
    response.headers[AUTH_TOKEN_HEADER] = token
    return envelope


@dm_router.delete("/v1/account/login", status_code=204)
@fastapi_inject
async def logout(account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        await account_service.logout(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")
    return Response(status_code=204)


@dm_router.delete("/v1/account/login/all", status_code=204)
@fastapi_inject
async def logout_all(account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        await account_service.logout_all(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")
    return Response(status_code=204)
```

**Controller note, corrected before dispatch:** an earlier plan draft had `change_password` reaching
into `account_service._require_session(...)` directly (a private method) to resolve a bare `user_id`,
then calling `change_password_authenticated(user_id, request)`. That's now stale: Task 11's actual,
already-approved `change_password_authenticated` signature is
`(self, auth_token: str, request: ChangePasswordRequest)` — it calls `_require_session` internally
itself (needing both the `user_id` *and* the current `session_id`, to keep the current session while
logging out every other one). The router above has already been corrected to just forward
`x_dm_auth_token` straight through; do not reintroduce a call into `_require_session` from this
router, there is no longer any reason to reach for it.

Add `ChangeEmailRequest` to `schema.py` (`login: str`, `password: str`, `email: str`) as part of
Step 3, along with the camelCase aliasing described in the "Wire-casing fact" note under Reference
Facts above. Concretely, `schema.py` needs these changes (additive on top of what Tasks 9-11 already
built — `populate_by_name=True` means every existing `User(user_id=..., ...)`/`LoginCredentials(...)`
construction call in the already-approved `service.py` keeps working unchanged, since it still
accepts the plain field name as a kwarg):

```python
# application/services/account/schema.py -- add this import, then apply per model below
from pydantic import BaseModel, ConfigDict, Field


class User(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    user_id: str = Field(alias="userId")
    login: str
    email: str
    activated: bool


class LoginCredentials(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    login: str
    password: str
    remember_me: bool = Field(False, alias="rememberMe")


class UserDetails(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    user_id: str = Field(alias="userId")
    login: str
    email: str
    activated: bool


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    login: str
    token: str | None = None
    old_password: str | None = Field(None, alias="oldPassword")
    new_password: str = Field(alias="newPassword")


class ChangeEmailRequest(BaseModel):
    login: str
    password: str
    email: str
```

`Registration`, `UserEnvelope`, `ResetPasswordRequest`, and the new `ChangeEmailRequest` need no
aliasing — none of their fields contain an underscore, so the snake_case and camelCase spellings are
identical already.

- [ ] **Step 4: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_dm_app.py -v`
Expected: PASS — all tests, no infrastructure needed (fully mocked `AccountService` via `DI.mock`).

- [ ] **Step 5: Mount the router directly on `main_app`**

In `application/main.py`, after `main_app = FastAPI(lifespan=lifespan)` and before/after the existing `APP_MAP` mounting loop, add:

```python
from application.services.account.dm_app import dm_router
main_app.include_router(dm_router)
```

- [ ] **Step 6: `make lint`**

Run: `make lint`

- [ ] **Step 7: Commit**

```bash
git add application/services/account/dm_app.py application/services/account/schema.py application/main.py tests/unit/services/account/test_dm_app.py tests/unit/services/account/conftest.py
git commit -m "feat(account): add dm-surface HTTP router (/v1/account*)"
```

---

### Task 13: Sandbox-surface app (`:8085/account/...`) — replaces `dm_api_account`'s APP_MAP slot

**Files:**
- Create: `application/services/account/app.py`
- Modify: `application/__init__.py` (APP_MAP: replace the `dm_api_account` entry with this new `account` app — do NOT delete `dm_api_account`'s files yet, that's Task 16, once contract tests below are green); `tests/unit/test_app_map.py` (the P1-5 pinning test — see Step 6)
- Test: `tests/unit/services/account/test_sandbox_app.py`

**Interfaces:**
- Same `AccountService`, thin wrapper reusing `dm_router`'s handler bodies is tempting but **do not share the router object directly** between the two mounts — FastAPI's route registration is mount-path-sensitive and FastAPI's own `/docs`/OpenAPI generation gets confused by including the identical `APIRouter` instance under two different apps. Build a second, near-identical router here; the duplication is the plan's own file-structure trade-off (two thin, easy-to-audit surface files reusing one shared, fully-tested service layer) rather than one clever-but-fragile shared router.

- [ ] **Step 1: Write the failing test** (same shape as Task 12's, just against the sandbox-prefix paths — write at minimum the register/login happy-path pair to prove the mount works; do not re-derive the full validation matrix here, that's already locked in by Task 12's tests against the identical service layer)

```python
# tests/unit/services/account/test_sandbox_app.py
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService


def test_sandbox_surface_register_and_login_are_reachable() -> None:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    from application.services.account.app import app as account_app

    client = TestClient(account_app)

    fake_service.register.return_value = None
    register_response = client.post("/account", json={"login": "alice", "email": "a@b.invalid", "password": "longenough"})
    assert register_response.status_code == 201

    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    fake_service.login.return_value = (envelope, "tok")
    login_response = client.post("/account/login", json={"login": "alice", "password": "x", "remember_me": False})
    assert login_response.status_code == 200
    assert login_response.headers["X-Dm-Auth-Token"] == "tok"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run pytest tests/unit/services/account/test_sandbox_app.py -v`
Expected: FAIL — module doesn't exist.

- [ ] **Step 3: Write the sandbox-surface app**

Copy `dm_app.py`'s router bodies into a new `APIRouter(prefix="/account")` (note: the sandbox surface's own path convention already puts everything under `/account` via the `APP_MAP` mount + this router's own paths being relative — e.g. the dm-surface's `/v1/account` becomes just `POST /account` here, `/v1/account/login` becomes `POST /account/login`, etc. — same handler logic, shorter paths since the `/v1` and duplicate `/account` segments were dm-specific URL conventions):

```python
# application/services/account/app.py
from fastapi import APIRouter, FastAPI, Header, Response, status
from typing import Annotated, Optional

from application.dependency.fastapi_di import fastapi_inject
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
    UserEnvelope,
)
from application.services.account.service import AccountService
from application.services.account.dm_app import AUTH_TOKEN_HEADER, _problem, _validation_problem

app = FastAPI(title="Account API (native)")
router = APIRouter(tags=["Account"])


@router.post("/account", status_code=status.HTTP_201_CREATED)
@fastapi_inject
async def register(registration: Registration, account_service: AccountService, response: Response) -> Response:
    try:
        await account_service.register(registration)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    # Same header-merging trap Task 12 hit: return the *injected* `response` with an explicit
    # `.status_code`, not a fresh `Response(...)` -- a returned `Response` instance bypasses
    # FastAPI's header-merge/decorator-status_code path entirely (see dm_app.py's register()).
    response.status_code = status.HTTP_201_CREATED
    return response


@router.put("/account/{token}", response_model=UserEnvelope)
@fastapi_inject
async def activate(token: str, account_service: AccountService):
    try:
        return await account_service.activate(token)
    except ActivationTokenInvalidError:
        return _problem(410, "Activation token is invalid! Address the technical support for further assistance")


@router.get("/account", response_model=UserEnvelope)
@fastapi_inject
async def get_current(account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        return await account_service.get_current(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")


@router.post("/account/password", response_model=UserEnvelope)
@fastapi_inject
async def reset_password(request: ResetPasswordRequest, account_service: AccountService):
    try:
        return await account_service.reset_password(request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@router.put("/account/password", response_model=UserEnvelope)
@fastapi_inject
async def change_password(request: ChangePasswordRequest, account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    try:
        if request.token:
            return await account_service.change_password_by_token(request)
        if x_dm_auth_token is None:
            raise ValidationFailedError({"old_password": ["Invalid"]})
        return await account_service.change_password_authenticated(x_dm_auth_token, request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    except UnauthenticatedError:
        return _validation_problem({"old_password": ["Invalid"]})


@router.put("/account/email", response_model=UserEnvelope)
@fastapi_inject
async def change_email(request: ChangeEmailRequest, account_service: AccountService):
    try:
        return await account_service.change_email(request.login, request.password, request.email)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@router.post("/account/login", response_model=UserEnvelope)
@fastapi_inject
async def login(credentials: LoginCredentials, account_service: AccountService, response: Response):
    try:
        envelope, token = await account_service.login(credentials)
    except WrongCredentialsError as exc:
        return _validation_problem({exc.field: [exc.message]})
    except ForbiddenError as exc:
        return _problem(403, exc.detail)
    response.headers[AUTH_TOKEN_HEADER] = token
    return envelope


@router.delete("/account/login", status_code=204)
@fastapi_inject
async def logout(account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        await account_service.logout(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")
    return Response(status_code=204)


@router.delete("/account/login/all", status_code=204)
@fastapi_inject
async def logout_all(account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None):
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        await account_service.logout_all(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")
    return Response(status_code=204)


app.include_router(router)
```

Note the reuse of `dm_app._problem`/`_validation_problem`/`AUTH_TOKEN_HEADER` as shared helpers (not full route duplication) — only the route bodies themselves are duplicated per the file-structure trade-off explained above; move `_problem`/`_validation_problem`/`AUTH_TOKEN_HEADER` into a small shared `application/services/account/envelopes.py` instead of importing "private" `_`-prefixed names across modules if that reads better once you're actually implementing this — either is acceptable, prefer whichever keeps `ruff`'s private-import warnings (if any) clean.

**Controller note, corrected before dispatch:** this draft was written before Task 12 was actually
implemented and reviewed, and had copy-pasted two bugs Task 12's review caught and fixed there —
both are already fixed in the code above, don't reintroduce them:
1. `change_password` used to reach into a private `account_service._require_session(...)` to
   resolve a bare `user_id`, then call `change_password_authenticated(user_id, request)` — stale
   against Task 11's actual signature `change_password_authenticated(auth_token, request)`. Fixed
   to forward `x_dm_auth_token` straight through, same as `dm_app.py`.
2. `response_model=UserEnvelope` is now declared on every route returning `UserEnvelope`, needed
   for the camelCase wire aliasing (`schema.py`, added in Task 12) to actually apply to this
   surface's responses too — a lesson hitting `:8085/account/...` needs the same `userId`/
   `rememberMe` casing as `:8080/v1/account*`, it's the same wire contract from two mount points.
3. `register()`'s handler also needs Task 12's `response.status_code = status.HTTP_201_CREATED;
   return response` fix (return the injected `Response`, not a fresh one) — already applied above.
   This surface doesn't set a `Location` header (dm's `sandbox` surface isn't part of that
   contract), but the 201-status-gets-silently-dropped half of the bug applies here identically.

- [ ] **Step 4: Swap the APP_MAP entry**

**Controller note, corrected before dispatch:** read the real current `application/__init__.py`
before editing — it's exactly this (Фаза 1's P1-5 already renamed the old service to `accountV2`,
freeing `account` for this task):

```python
from application.services.register.app import app as register_app
from application.services.users.app import app as user_app
from application.services.auth.app import app as auth_app
from application.services.mail.app import app as mail_app
from application.services.accountv2.app import app as accountv2_app
from application.services.broker.app import app as broker_app
from application.services.admin.app import app as admin_app
from application.services.dm_api_account.app import app as dm_api_account
from application.services.dm_api_forum.app import app as dm_api_forum
from application.logger import LOGGER

APP_MAP = {
    "register": register_app,
    "users": user_app,
    "auth": auth_app,
    "mail": mail_app,
    "accountV2": accountv2_app,
    "broker": broker_app,
    "admin": admin_app,
    "dm_api_account": dm_api_account,
    "dm_api_forum": dm_api_forum,
}
```

Replace the `dm_api_account` import line AND its `APP_MAP` entry with the native app — remove the
import line entirely rather than leaving it dangling: an import bound to a name that's never used
afterward (since it would no longer appear in `APP_MAP`) is exactly what ruff's F401 flags, and
`application/services/dm_api_account/`'s actual source files stay completely untouched either way
(that directory isn't touched until Task 16 deletes it), so removing this one import line here
loses nothing:

```python
from application.services.account.app import app as account_app
# ... (dm_api_account import line removed)

APP_MAP = {
    "register": register_app,
    "users": user_app,
    "auth": auth_app,
    "mail": mail_app,
    "accountV2": accountv2_app,
    "broker": broker_app,
    "admin": admin_app,
    "account": account_app,
    "dm_api_forum": dm_api_forum,
}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `poetry run pytest tests/unit/services/account/test_sandbox_app.py -v`
Expected: PASS.

- [ ] **Step 6: Update the `test_app_map.py` pinning test, then run the full unit suite**

**Controller note, corrected before dispatch:** the P1-5-era pinning test at
`tests/unit/test_app_map.py` currently reads (verified against the real file):

```python
EXPECTED_APP_MAP_KEYS = {
    "register", "users", "auth", "mail", "accountV2", "broker", "admin",
    "dm_api_account", "dm_api_forum",
}


def test_app_map_account_key_was_freed_for_phase_2() -> None:
    """`account` is deliberately absent: Фаза 2 reclaims it for the native dm-equivalent."""
    assert "account" not in APP_MAP


def test_app_map_dm_prefixes_were_not_renamed_ahead_of_their_phase() -> None:
    """`dm_api_account` (Фаза 2) and `dm_api_forum` (Фаза 4) rename later -- not here."""
    assert "dm_api_account" in APP_MAP
    assert "dm_api_forum" in APP_MAP
```

This task is precisely the phase-2 rename that test's own docstrings describe as still-pending —
update it to describe the NEW state rather than leaving stale assertions for a future task to
trip over. Replace the whole file's key set and the two now-inverted assertions:

```python
# tests/unit/test_app_map.py -- update in place
EXPECTED_APP_MAP_KEYS = {
    "register", "users", "auth", "mail", "accountV2", "broker", "admin",
    "account", "dm_api_forum",
}


def test_app_map_account_key_now_serves_the_native_implementation() -> None:
    """Фаза 2 Task 13 reclaimed `account` for the native dm-equivalent app."""
    assert "account" in APP_MAP
    assert "dm_api_account" not in APP_MAP


def test_app_map_dm_forum_prefix_was_not_renamed_ahead_of_its_phase() -> None:
    """`dm_api_forum` (Фаза 4) renames later -- not here."""
    assert "dm_api_forum" in APP_MAP
```

Also update the module's top docstring (references "Фаза 2" as a future event; make it past-tense
now that this task lands it) and keep `test_app_map_keys_are_pinned` as-is (it just diffs
`EXPECTED_APP_MAP_KEYS` against the real map, no key-set-specific text to update there).

Run: `poetry run pytest tests/unit -q`
Expected: all passing.

- [ ] **Step 7: `make lint`**

Run: `make lint`

- [ ] **Step 8: Commit**

```bash
git add application/services/account/app.py application/__init__.py tests/unit/services/account/test_sandbox_app.py tests/unit/test_app_map.py
git commit -m "feat(account): mount native account app at sandbox surface, replacing dm_api_account"
```

---

### Task 14: Contract fixtures + contract tests

**Files:**
- Create: `docs/contracts/envelopes-account.md`
- Create: `tests/contract/fixtures/account/{register_login_taken.json, register_email_taken.json, register_login_short.json, register_password_short.json, activate_success.json, activate_invalid_token.json, login_success.json, login_wrong_login.json, login_wrong_password.json, login_inactive.json, change_password_bad_token.json}` (11 fixtures — `register_success` is deliberately NOT a fixture, see Step 2's note)
- Create: `tests/unit/contract/conftest.py` (DI-reset autouse fixture, same reasoning as Task 12's — see Step 3)
- Test: `tests/unit/contract/test_account_contracts.py` (uses the `tests/contract/helper.py` built in Фаза 1's P1-4)

**Interfaces:**
- Consumes: `tests.contract.helper.assert_matches_fixture` (P1-4).
- Produces: a fixture per documented dm response shape, each asserted against a `TestClient` call into the Task 12 dm-surface router, `AccountService` swapped for a controlled fake exactly like Task 12/13's tests.

**Controller ruling, made before dispatch:** the brief text you may see elsewhere suggesting testing
against the *real* `AccountService` with live Postgres/Mongo/Rabbit is **not what this task should
do** — every other task in this phase (9 through 13) validates business logic against a fully
mocked `AccountService`, and Task 15's End-to-end flow test already owns the live-stack,
real-infra integration proof. Duplicating that here would need `normalize_paths` to mask every
dynamically-generated UUID/token/timestamp a real service call produces, for zero additional
coverage this phase doesn't already get elsewhere. Mock `AccountService` and pin every mock's
return value to a **fixed literal** matching the fixture exactly (e.g. `user_id="11111111-1111-
1111-1111-111111111111"`, token `"the-real-token"`) — this sidesteps `normalize_paths` entirely for
every fixture in this task, since the test fully controls what the "server" returns.

- [ ] **Step 1: Write the fixture document**

**Controller note, corrected before dispatch:** the router's own `_validation_problem`/`_problem`
helpers (`application/services/account/dm_app.py`, built in Task 12) emit a FULL envelope on every
error — `{"type": ..., "title": ..., "status": <code>, "errors": {...}}` for validation failures,
`{"type": "about:blank", "title": "<detail>", "status": <code>, "detail": "<detail>"}` for
everything else (note `title` and `detail` are the SAME string in that helper — not a typo to
"fix"). `assert_matches_fixture` does a strict, symmetric key diff (it reports both
missing-in-actual AND missing-in-fixture as mismatches — see `tests/contract/helper.py`'s
`_diff_values`), so a fixture that only specifies `{"errors": {...}}}` would fail against the real
router output, which also carries `type`/`title`/`status`. Every fixture body below has already
been corrected to the full shape.

```markdown
# docs/contracts/envelopes-account.md

Frozen dm-surface Account/Login contract, derived directly from the C# reference source
(`/Users/vmenshikov/PycharmProjects/dm/DM/Web/DM.Web.API/Controllers/v1/Account/{AccountController,LoginController}.cs`
and the service layer behind them), per the project's Фаза 0 pivot: contracts are derived from
source rather than captured from a live dm instance. See Фаза 2's plan document
(`docs/superpowers/plans/2026-09-26-phase-2-account.md`, "Reference facts") for the full extraction
with file:line citations.

Every case below has a corresponding JSON fixture under `tests/contract/fixtures/account/`, except
`register`'s success case (201, genuinely empty body -- there is no JSON to diff, so it is proven
by a plain status/header assertion in the test file instead of a fixture; see Step 3).

Validation failures share one envelope shape: `{"type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
"title": "One or more validation errors occurred.", "status": 400, "errors": {"<field>": ["<msg>"]}}`.
Every other error shares: `{"type": "about:blank", "title": "<detail>", "status": <code>, "detail":
"<detail>"}` (`title` == `detail`, verbatim, both fields).

## Register — POST /v1/account

- Success: 201, empty body, `Location` header present. Proven directly in the test file, no fixture.
- Login taken: 400, `errors: {"login": ["Taken"]}`. Fixture: `register_login_taken.json`.
- Email taken: 400, `errors: {"email": ["Taken"]}`. Fixture: `register_email_taken.json`.
- Login too short (<2 chars): 400, `errors: {"login": ["Short"]}`. Fixture: `register_login_short.json`.
- Password too short (<6 chars): 400, `errors: {"password": ["Short"]}`. Fixture: `register_password_short.json`.

## Activate — PUT /v1/account/{token}

- Success: 200, `{"resource": {"userId": ..., "login": ..., "email": ..., "activated": true}, "metadata": null}`. Fixture: `activate_success.json`.
- Invalid/expired/nonexistent token: 410, `detail: "Activation token is invalid! Address the technical support for further assistance"`. Fixture: `activate_invalid_token.json`. (Review Focus item 2: this is 410, NOT 400.)

## Login — POST /v1/account/login

- Success: 200, `{"resource": {...}}`, header `X-Dm-Auth-Token` present. Fixture: `login_success.json`.
- Wrong login: 400, `errors: {"login": ["There are no users found with this login. Maybe there was a typo?"]}`. Fixture: `login_wrong_login.json`.
- Wrong password: 400, `errors: {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}` — **note the key is `login`, not `password`** (Review Focus item 1). Fixture: `login_wrong_password.json`.
- Inactive user: 403, `detail: "User is inactive. Address the technical support for more details"`. Fixture: `login_inactive.json`.

## Change password — PUT /v1/account/password

- Token-flow, expired/invalid token: 400, `errors: {"token": ["Invalid"]}`. Fixture: `change_password_bad_token.json`. (Review Focus item 2: this is 400, NOT 410 — unlike activation.)
```

- [ ] **Step 2: Write the 11 fixture files**

```json
// tests/contract/fixtures/account/register_login_taken.json
{
  "_label": "dm POST /v1/account login-taken response, derived from C# source, not a live capture",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"login": ["Taken"]}
  }
}
```

```json
// tests/contract/fixtures/account/register_email_taken.json
{
  "_label": "dm POST /v1/account email-taken response, derived from C# source, not a live capture",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"email": ["Taken"]}
  }
}
```

```json
// tests/contract/fixtures/account/register_login_short.json
{
  "_label": "dm POST /v1/account login-too-short response, derived from C# source, not a live capture",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"login": ["Short"]}
  }
}
```

```json
// tests/contract/fixtures/account/register_password_short.json
{
  "_label": "dm POST /v1/account password-too-short response, derived from C# source, not a live capture",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"password": ["Short"]}
  }
}
```

```json
// tests/contract/fixtures/account/activate_success.json
{
  "_label": "dm PUT /v1/account/{token} success response, derived from C# source, not a live capture",
  "status_code": 200,
  "body": {
    "resource": {
      "userId": "11111111-1111-1111-1111-111111111111",
      "login": "alice",
      "email": "alice@example.invalid",
      "activated": true
    },
    "metadata": null
  }
}
```

```json
// tests/contract/fixtures/account/activate_invalid_token.json
{
  "_label": "dm PUT /v1/account/{token} invalid-token response, derived from C# source (AccountController.cs:60-66, ActivationService.cs:35-50)",
  "status_code": 410,
  "body": {
    "type": "about:blank",
    "title": "Activation token is invalid! Address the technical support for further assistance",
    "status": 410,
    "detail": "Activation token is invalid! Address the technical support for further assistance"
  }
}
```

```json
// tests/contract/fixtures/account/login_success.json
{
  "_label": "dm POST /v1/account/login success response, derived from C# source, not a live capture",
  "status_code": 200,
  "headers": {"x-dm-auth-token": "the-real-token"},
  "body": {
    "resource": {
      "userId": "11111111-1111-1111-1111-111111111111",
      "login": "alice",
      "email": "alice@example.invalid",
      "activated": true
    },
    "metadata": null
  }
}
```

```json
// tests/contract/fixtures/account/login_wrong_login.json
{
  "_label": "dm POST /v1/account/login wrong-login response, derived from C# source (LoginApiService.cs:49-55)",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"login": ["There are no users found with this login. Maybe there was a typo?"]}
  }
}
```

```json
// tests/contract/fixtures/account/login_wrong_password.json
{
  "_label": "dm /v1/account/login wrong-password response, derived from C# source (LoginApiService.cs:56-62), not a live capture",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}
  }
}
```

```json
// tests/contract/fixtures/account/login_inactive.json
{
  "_label": "dm POST /v1/account/login inactive-user response, derived from C# source (LoginApiService.cs:63-69)",
  "status_code": 403,
  "body": {
    "type": "about:blank",
    "title": "User is inactive. Address the technical support for more details",
    "status": 403,
    "detail": "User is inactive. Address the technical support for more details"
  }
}
```

```json
// tests/contract/fixtures/account/change_password_bad_token.json
{
  "_label": "dm PUT /v1/account/password bad-token response, derived from C# source (UserPasswordChangeValidator.cs), not a live capture",
  "status_code": 400,
  "body": {
    "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    "title": "One or more validation errors occurred.",
    "status": 400,
    "errors": {"token": ["Invalid"]}
  }
}
```

- [ ] **Step 3: Write the failing contract test**

```python
# tests/unit/contract/conftest.py
from typing import Iterator

import pytest

from application.di import DI


@pytest.fixture(autouse=True)
def _reset_di() -> Iterator[None]:
    """Same reasoning as tests/unit/services/account/conftest.py (Task 12): `DI.mock` is a
    `setdefault`, not an overwrite, and this directory is not covered by that other conftest
    (pytest conftest scoping is directory-tree-based)."""
    DI.flush()
    yield
    DI.flush()
```

```python
# tests/unit/contract/test_account_contracts.py
import sys
import uuid
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService
from tests.contract.helper import assert_matches_fixture

FIXTURE_DIR = "tests/contract/fixtures"
FIXED_USER_ID = "11111111-1111-1111-1111-111111111111"


def _client() -> tuple[TestClient, AsyncMock]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    # `@fastapi_inject` resolves `AccountService` eagerly at import/decoration time (see
    # application/dependency/fastapi_di.py's module docstring) -- without forcing a fresh import
    # here, every test after the first in this file would silently reuse the FIRST test's
    # already-decorated, already-mock-bound handlers instead of this test's own fake_service.
    # Same fix as tests/unit/services/account/test_dm_app.py (Task 12).
    sys.modules.pop("application.services.account.dm_app", None)
    from application.services.account.dm_app import dm_router

    app = FastAPI()
    app.include_router(dm_router)
    return TestClient(app), fake_service


def test_register_success_is_201_with_empty_body_and_location_header() -> None:
    # Not a fixture: a genuinely empty 201 body has no JSON for assert_matches_fixture to diff
    # (calling .json() on it raises) -- proven directly instead.
    client, service = _client()
    service.register.return_value = None

    response = client.post("/v1/account", json={"login": "alice", "email": "a@b.invalid", "password": "longenough"})

    assert response.status_code == 201
    assert response.content == b""
    assert "Location" in response.headers


def test_register_login_taken_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"login": ["Taken"]})

    response = client.post("/v1/account", json={"login": "taken", "email": "a@b.invalid", "password": "longenough"})

    assert_matches_fixture(response, "account/register_login_taken.json", fixture_dir=FIXTURE_DIR)


def test_register_email_taken_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"email": ["Taken"]})

    response = client.post("/v1/account", json={"login": "alice", "email": "taken@b.invalid", "password": "longenough"})

    assert_matches_fixture(response, "account/register_email_taken.json", fixture_dir=FIXTURE_DIR)


def test_register_login_short_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"login": ["Short"]})

    response = client.post("/v1/account", json={"login": "a", "email": "a@b.invalid", "password": "longenough"})

    assert_matches_fixture(response, "account/register_login_short.json", fixture_dir=FIXTURE_DIR)


def test_register_password_short_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"password": ["Short"]})

    response = client.post("/v1/account", json={"login": "alice", "email": "a@b.invalid", "password": "short"})

    assert_matches_fixture(response, "account/register_password_short.json", fixture_dir=FIXTURE_DIR)


def test_activate_success_matches_fixture() -> None:
    client, service = _client()
    service.activate.return_value = UserEnvelope(
        resource=User(user_id=FIXED_USER_ID, login="alice", email="alice@example.invalid", activated=True)
    )

    response = client.put(f"/v1/account/{uuid.uuid4()}")

    assert_matches_fixture(response, "account/activate_success.json", fixture_dir=FIXTURE_DIR)


def test_activate_invalid_token_matches_fixture() -> None:
    client, service = _client()
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/v1/account/00000000-0000-0000-0000-000000000000")

    assert_matches_fixture(response, "account/activate_invalid_token.json", fixture_dir=FIXTURE_DIR)


def test_login_success_matches_fixture() -> None:
    client, service = _client()
    envelope = UserEnvelope(
        resource=User(user_id=FIXED_USER_ID, login="alice", email="alice@example.invalid", activated=True)
    )
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "correct", "rememberMe": False})

    assert_matches_fixture(
        response, "account/login_success.json", fixture_dir=FIXTURE_DIR, header_keys=["x-dm-auth-token"]
    )


def test_login_wrong_login_matches_fixture() -> None:
    client, service = _client()
    service.login.side_effect = WrongCredentialsError(
        field="login", message="There are no users found with this login. Maybe there was a typo?"
    )

    response = client.post("/v1/account/login", json={"login": "nouser", "password": "x", "rememberMe": False})

    assert_matches_fixture(response, "account/login_wrong_login.json", fixture_dir=FIXTURE_DIR)


def test_login_wrong_password_matches_fixture() -> None:
    client, service = _client()
    service.login.side_effect = WrongCredentialsError(
        field="login", message="The password is incorrect. Did you forget to switch the keyboard?"
    )

    response = client.post("/v1/account/login", json={"login": "alice", "password": "wrong", "rememberMe": False})

    assert_matches_fixture(response, "account/login_wrong_password.json", fixture_dir=FIXTURE_DIR)


def test_login_inactive_matches_fixture() -> None:
    client, service = _client()
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "x", "rememberMe": False})

    assert_matches_fixture(response, "account/login_inactive.json", fixture_dir=FIXTURE_DIR)


def test_change_password_bad_token_matches_fixture() -> None:
    client, service = _client()
    service.change_password_by_token.side_effect = ValidationFailedError({"token": ["Invalid"]})

    response = client.put("/v1/account/password", json={"login": "x", "token": str(uuid.uuid4()), "newPassword": "newlongpass"})

    assert_matches_fixture(response, "account/change_password_bad_token.json", fixture_dir=FIXTURE_DIR)
```

- [ ] **Step 4: Run test to verify it fails, then run again after fixtures+test are complete to verify PASS**

Run: `poetry run pytest tests/unit/contract/test_account_contracts.py -v`
Expected: PASS once every fixture file and test function exists and matches Task 12's router's real output — if a mismatch surfaces here, it means Task 12's implementation and this task's fixture disagree; fix whichever one is wrong relative to the C# source facts (usually the implementation, since the fixture is meant to be the source of truth, but double check against the Reference Facts section above in case the fixture itself has a typo).

- [ ] **Step 5: `make lint`**

Run: `make lint`

- [ ] **Step 6: Commit**

```bash
git add docs/contracts/envelopes-account.md tests/contract/fixtures/account tests/unit/contract/test_account_contracts.py tests/unit/contract/conftest.py
git commit -m "test(account): add contract fixtures and tests for the dm-surface envelope"
```

---

### Task 15: End-to-end flow test

**Files:**
- Create: `tests/e2e/test_account_flow.py`

**Interfaces:**
- Consumes: the full live compose stack (`tests/e2e/conftest.py`'s readiness fixture from Фаза 1), mailhog's HTTP API for activation-link parsing.

- [ ] **Step 1: Write the e2e test**

```python
# tests/e2e/test_account_flow.py
import re
import time

import httpx
import pytest

pytestmark = pytest.mark.e2e

BASE = "http://localhost:8085"


def _parse_activation_token(email_body: str) -> str:
    match = re.search(r"activate/([0-9a-fA-F-]{36})", email_body)
    assert match is not None, "activation email did not contain the expected link pattern"
    return match.group(1)


def test_full_account_flow(e2e_stack_ready) -> None:
    login, password, email = "e2e-flow-user", "e2eFlowPass123", "e2e-flow-user@example.invalid"

    register_response = httpx.post(f"{BASE}/account", json={"login": login, "email": email, "password": password}, timeout=5)
    assert register_response.status_code == 201

    deadline = time.monotonic() + 10
    token = None
    while time.monotonic() < deadline and token is None:
        messages = httpx.get("http://localhost:5025/api/v2/messages", timeout=5).json()
        for item in messages.get("items", []):
            if email in item["Content"]["Headers"].get("To", [""])[0]:
                token = _parse_activation_token(item["Content"]["Body"])
                break
        if token is None:
            time.sleep(0.5)
    assert token is not None, "activation email never arrived in mailhog"

    activate_response = httpx.put(f"{BASE}/account/{token}", timeout=5)
    assert activate_response.status_code == 200

    login_response = httpx.post(f"{BASE}/account/login", json={"login": login, "password": password, "remember_me": False}, timeout=5)
    assert login_response.status_code == 200
    auth_token = login_response.headers["X-Dm-Auth-Token"]

    change_password_response = httpx.put(
        f"{BASE}/account/password",
        json={"login": login, "old_password": password, "new_password": "e2eNewPass456"},
        headers={"X-Dm-Auth-Token": auth_token},
        timeout=5,
    )
    assert change_password_response.status_code == 200

    logout_response = httpx.request("DELETE", f"{BASE}/account/login", headers={"X-Dm-Auth-Token": auth_token}, timeout=5)
    assert logout_response.status_code == 204

    relogin_response = httpx.post(
        f"{BASE}/account/login", json={"login": login, "password": "e2eNewPass456", "remember_me": False}, timeout=5
    )
    assert relogin_response.status_code == 200

    logout_all_response = httpx.request(
        "DELETE", f"{BASE}/account/login/all", headers={"X-Dm-Auth-Token": relogin_response.headers["X-Dm-Auth-Token"]}, timeout=5
    )
    assert logout_all_response.status_code == 204
```

- [ ] **Step 2: Run against the live stack**

```bash
docker compose down -v
docker compose up -d --build
docker compose --profile consumers up -d consumer-mail
poetry run pytest tests/e2e/test_account_flow.py -m e2e -v
docker compose down
```

Expected: PASS.

- [ ] **Step 3: `make lint`**

Run: `make lint`

- [ ] **Step 4: Commit**

```bash
git add tests/e2e/test_account_flow.py
git commit -m "test(account): add full e2e register-to-logout-all flow"
```

---

### Task 16: Delete the `dm_api_account` proxy

**Files:**
- Delete: `application/services/dm_api_account/` only — see the corrected scope note below
- Modify: `application/dependency/dependency.py` (narrowly: only `get_register_service`'s own signature and `get_kafka_register_consumer`/`get_kafka_retry_register_consumer`'s construction of it — see Step 3)
- Modify: `application/services/register/service.py` (swap its `account_api: AccountApi` dependency for the new native `AccountService`)
- Do NOT modify `application/services/register/app.py` or `application/services/auth/app.py` in this task — see the corrected scope note below (that really is Task 17's job, not "now unblocked")

**Interfaces:**
- `RegisterService.register()` now calls `AccountService.register()` directly instead of an HTTP round-trip for the PRIMARY `POST /user/register` path — this removes the P1-6 incident's root cause from that specific path. It does NOT remove every remaining live call to `185.185.143.231` in the app — see the corrected scope note.

**Controller note, corrected before dispatch — this task's scope is substantially narrower than the
draft above once you trace the actual import graph (verified directly, not assumed):**

1. **`application/clients/http/dm_api_account/` (the client/models library) must NOT be deleted in
   this task.** Only `application/services/dm_api_account/` (the FastAPI proxy APP that mounted
   `/v1/account*` routes forwarding to the external server) is safe to delete. The client library
   underneath it is still a real, load-bearing dependency of THREE things this task does not touch:
   - `application/services/accountv2/{service.py,app.py,repository/account_cache.py}` — a
     completely separate, pre-existing legacy sandbox feature (mounted at `/accountV2`, renamed
     from `account` in Фаза 1's P1-5) that imports `AccountApi`, `UserDetailsEnvelope`,
     `UserEnvelope`, `ChangeEmail`, `ChangePassword`, `ResetPassword` directly from this library for
     its own, unrelated real functionality (`get_info`, `reset_password`, `change_password`,
     `change_email`, `delete_account` — all of which make their own live HTTP calls to
     `settings.HTTP_API_ACCOUNT`, independently of anything this phase has touched). `accountv2` is
     out of scope for Фаза 2 entirely; breaking its imports would be a real regression in unrelated,
     currently-working code, not a cleanup.
   - `application/services/register/app.py`'s `activate` handler (`account_api: AccountApi =
     Depends(get_http_account_api)`) and `application/services/auth/app.py`'s `auth`/`logout`/
     `logout_all` handlers (`login_api: LoginApi = Depends(get_http_login_api)`) — both explicitly
     deferred to Task 17 ("Complete the DI.inject migration for register and auth"), not this one.
     Deleting the client library now would break imports Task 17 hasn't gotten to yet.
   - `application/clients/brokers/kafka/consumer.py`'s `KafkaRegisterConsumer.registration_consume()`,
     which deserializes each Kafka message via `Registration.model_validate(message.value)` using
     this library's `Registration` model — the same type `register/app.py`'s `register()` handler
     receives from FastAPI's body-parsing, so `RegisterService.register()`'s parameter type (see
     Step 2) must stay compatible with it too.

   (A prior scan of this task claimed a plain `grep -rln "dm_api_account"` would only surface
   `dependency.py`, `register/{app,service}.py`, `auth/app.py`, and possibly `application/__init__.py`
   — that undercounted the real blast radius by six files. The corrected Step 1 below lists what
   the grep actually returns.)

2. **The "double Kafka publish" this task's draft warned about does not exist in the current code**
   — verified by reading the real `application/services/register/service.py` directly: its `else`
   (success) branch only calls `register_analytics.set_event(...)`, no `kafka_producer.send(...)`.
   Step 2 below does not need to delete anything for this reason; do not go looking for a redundant
   publish call that isn't there. (There IS a separate, pre-existing design quirk where
   `register/app.py`'s OTHER route, `POST /user/async-register`, publishes directly to
   `register-events` itself, which — once `consumer-kafka-register` picks it up and calls the new
   `AccountService.register()`, which republishes to `register-events` on its own success — means a
   message from that specific endpoint gets processed twice. This is pre-existing behavior of that
   alternate endpoint, not something this task's changes introduce, and `register/app.py` is out of
   scope for this task per point 1 above. Do not fix it here; just don't be surprised by it.)

3. **This task does not eliminate every live call to the external server** — only the primary
   `POST /user/register` → `RegisterService.register()` path. `register/app.py`'s `activate`,
   `auth/app.py`'s three routes, and all of `accountv2` still call out to
   `settings.HTTP_API_ACCOUNT`/`HTTP_API_LOGIN` today, unaffected by this task, and are explicitly
   not this task's job to fix (Task 17 covers register/auth; `accountv2` isn't covered by this
   phase's plan at all). Worth knowing, not worth scope-creeping over.

- [ ] **Step 1: Confirm what actually still imports the proxy vs. the client library**

```bash
grep -rln "dm_api_account\|clients.http.dm_api_account" application tests --include="*.py" | grep -v __pycache__
```

Expected output (verified against the real tree before this task was dispatched):
`application/clients/brokers/kafka/consumer.py`, `application/clients/http/dm_api_account/*`
(the library's own internal files), `application/clients/http/mailhog/apis/mailhog_api.py`
(false positive — only mentions "dm_api_account" in a docstring, no import), `application/dependency/dependency.py`,
`application/consumers/kafka_register.py` (false positive — comment only), `application/services/auth/app.py`,
`application/services/dm_api_account/app.py` (the thing being deleted),
`application/services/accountv2/{service.py,app.py,repository/account_cache.py}`,
`application/services/register/{app.py,service.py}`, `tests/unit/test_app_map.py` (already fully
updated by Task 13 — see Step 5's note). If anything ELSE shows up beyond this list, stop and
investigate before deleting anything.

- [ ] **Step 2: Update `RegisterService` to call the native service**

```python
# application/services/register/service.py — replace the account_api dependency
import dataclasses
import json

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.http.dm_api_account.models.api_models import Registration as DmRegistration
from application.logger import LOGGER
from application.services.account.exceptions import ValidationFailedError
from application.services.account.schema import Registration as AccountRegistration
from application.services.account.service import AccountService
from application.services.register.exceptions import RegistrationError
from application.services.register.repository.register_analytics import RegisterAnalytics


@dataclasses.dataclass
class RegisterService:
    account_service: AccountService
    register_analytics: RegisterAnalytics
    kafka_producer: KafkaProducer

    async def register(self, registration: DmRegistration) -> None:
        try:
            await self.account_service.register(
                AccountRegistration(login=registration.login, email=registration.email, password=registration.password)
            )
        except ValidationFailedError as e:
            LOGGER.warning(f"Error while registration: {e.errors}")
            message = {
                "input_data": json.loads(registration.model_dump_json()),
                "error_message": e.errors,
                "error_type": "validation",
            }
            await self.register_analytics.set_event(
                request_data=registration.json(), status_code=400, error_message=json.dumps(e.errors)
            )
            await self.kafka_producer.send(topic="register-events-errors", message=message)
            raise RegistrationError(message=json.dumps(e.errors)) from e
        except Exception as e:
            message = {
                "input_data": json.loads(registration.model_dump_json()),
                "error_message": str(e),
                "error_type": "unknown",
            }
            await self.kafka_producer.send(topic="register-events-errors", message=message)
        else:
            await self.register_analytics.set_event(request_data=registration.json(), status_code=201, error_message="")
```

**Two corrections versus the original draft, both verified against real downstream code:**

1. `registration`'s parameter type is `DmRegistration` (the OLD `application.clients.http.dm_api_account.models.api_models.Registration`, aliased), NOT left unannotated and NOT the new native `Registration`. Both real callers — `register/app.py`'s `register()` route handler (receives it from FastAPI body-parsing, typed via that same OLD import) and `KafkaRegisterConsumer.registration_consume()` (`Registration.model_validate(message.value)`, same OLD import) — still pass this type; neither caller is being touched by this task. Leaving the parameter unannotated would also fail this project's `disallow_untyped_defs` mypy setting.
2. `raise RegistrationError(message=json.dumps(e.errors))`, NOT `message=str(e.errors)`. `register/app.py`'s existing `except RegistrationError as e: raise HTTPException(..., detail=json.loads(e.message))` parses `.message` as JSON — `str(e.errors)` on a dict produces Python repr syntax (single-quoted), which `json.loads` cannot parse and would raise `JSONDecodeError` on every validation failure. `json.dumps(e.errors)` produces real JSON text, matching what `e.response.text` used to provide when `account_api` made a real HTTP call. This is a real bug in the original draft, not a stylistic choice — verify it by re-running `register/app.py`'s existing tests (if any exercise this path) after making the change.

There is no double-Kafka-publish to resolve in this method — see the corrected scope note above the steps; the original draft's claim about one existing in this file was inaccurate. Nothing further to delete here.

- [ ] **Step 3: Update `dependency.py`**

**Corrected scope**: do NOT remove `get_http_account_api`/`get_http_login_api`/`get_account_api` or
their `AccountApi`/`LoginApi` imports — `register/app.py`'s `activate` handler and all of
`auth/app.py` still call them directly and are not touched until Task 17. The only real changes
here are to `get_register_service` (its own signature) and the two places that construct a
`RegisterService` manually outside of FastAPI's `Depends()` graph
(`get_kafka_register_consumer`/`get_kafka_retry_register_consumer`, used by
`application/consumers/kafka_register.py`):

```python
# application/dependency/dependency.py — add near the other get_*_service factories
from application.services.account.service import AccountService


async def get_account_service_for_register() -> AccountService:
    """`AccountService` is a `NotSingletonClient` DI type, normally resolved via `fastapi_inject`/
    `DI.inject` inside the account app's own router -- this factory exists so the OLD
    `Depends()`-based `register`/`auth` services (not yet migrated, Task 17) and the plain
    async factory functions below can obtain one too, via the same underlying `DI.resolve()`
    every other `NotSingletonClient` construction in this codebase already goes through."""
    return DI.resolve(AccountService)


async def get_register_service(
    kafka_producer: Annotated[KafkaProducer, Depends(get_kafka_producer)],
    account_service: AccountService = Depends(get_account_service_for_register),  # noqa: B008
    register_analytics: RegisterAnalytics = Depends(register_analytics_repository),  # noqa: B008
) -> RegisterService:
    return RegisterService(
        account_service=account_service, register_analytics=register_analytics, kafka_producer=kafka_producer
    )


async def get_kafka_register_consumer() -> KafkaRegisterConsumer:
    settings = get_settings()
    ch = await get_ch_client()
    kafka_producer = await get_kafka_producer(settings=settings)
    account_service = await get_account_service_for_register()
    register_analitycs = await register_analytics_repository(ch_connection=ch, settings=settings)
    register_service = await get_register_service(
        account_service=account_service, register_analytics=register_analitycs, kafka_producer=kafka_producer
    )
    return KafkaRegisterConsumer(
        register_service=register_service,
        consumer=AIOKafkaConsumer(
            settings.KAFKA_REGISTER_TOPIC,
            bootstrap_servers=settings.KAFKA_URL,
            value_deserializer=lambda message: json.loads(message.decode("utf-8")),
            group_id="register-events-job",
        ),
    )


# get_kafka_retry_register_consumer follows the identical pattern -- same account_service swap,
# same call shape, only the topic/group_id differ (see the existing function for those).
```

Import `DI` from `application.di` at the top of the file if it isn't already (check first — several
other functions in this file may already need it). Leave `get_http_account_api`/`get_http_login_api`/
`get_account_api`, their imports, and every other factory function in this file untouched.

- [ ] **Step 4: Delete only the proxy app package**

```bash
git rm -r application/services/dm_api_account
```

Do NOT run `git rm -r application/clients/http/dm_api_account` — see the corrected scope note above;
that library is still depended on by `accountv2`, `register/app.py`'s `activate` handler,
`auth/app.py`, and `application/clients/brokers/kafka/consumer.py`.

- [ ] **Step 5: `test_app_map.py` — nothing to do here**

Task 13 already fully updated `tests/unit/test_app_map.py` (removed the `dm_api_account` key, added
`account`, updated both assertion functions and the module docstring) when it swapped the `APP_MAP`
entry. Confirm this by reading the current file — there is no `dm_api_account` key left in
`EXPECTED_APP_MAP_KEYS` to remove. No edit needed in this task.

- [ ] **Step 6: Run the full unit suite**

Run: `poetry run pytest tests/unit -q`
Expected: all passing. `application/services/dm_api_account/` no longer exists;
`application/clients/http/dm_api_account/` still does (deliberately) and is still referenced by
`accountv2`/`register/app.py`/`auth/app.py`/`kafka/consumer.py`, none of which changed in this task.

- [ ] **Step 7: Cold-start and confirm `:8085/dm_api_account/...` now 404s and `:8085/account/...` still works**

```bash
docker compose down -v && docker compose up -d --build
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8085/dm_api_account/v1/account   # expect 404
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8085/account/docs                # expect 200
docker compose down
```

- [ ] **Step 8: `make lint`**

Run: `make lint`

- [ ] **Step 9: Commit**

```bash
git add -u
git add application/services/register application/dependency/dependency.py tests/unit/test_app_map.py
git commit -m "refactor(account): delete dm_api_account proxy, wire register through native AccountService"
```

---

### Task 17: Complete the DI.inject migration for `register` and `auth`

**Files:**
- Modify: `application/services/register/app.py`, `application/services/auth/app.py`

**Interfaces:**
- Consumes: `AccountService`, `LoginService`-equivalent-via-`AccountService` (auth's routes are login/logout wrappers — check whether `auth/app.py`'s routes map 1:1 onto `AccountService.login`/`.logout`/`.logout_all`, since `auth` was historically a thin pass-through to `LoginApi`).

- [ ] **Step 1: Confirm the blocking dependency is gone**

```bash
grep -n "Depends" application/services/register/app.py application/services/auth/app.py
```

Both files' remaining `Depends` usages (if any survive for header/query extraction, which is the one allowed exception) should be the only ones left.

- [ ] **Step 2: Migrate `register/app.py`'s route(s) from `Depends(get_register_service)` to `@fastapi_inject`**, matching the exact pattern P1-2b established for `admin`/`users`/`broker`/`mail` (`application/dependency/fastapi_di.py`'s `fastapi_inject`, plain type hint instead of `Depends(...)`).

- [ ] **Step 3: Migrate `auth/app.py`'s routes similarly**, replacing its `Depends(get_http_login_api)`-based wiring with `AccountService`'s `login`/`logout`/`logout_all` methods directly (this route file's own request/response shape may already differ from the dm-surface's — read it fully before rewriting, and preserve its existing external contract exactly; only the internal wiring mechanism changes, not the route's own paths/shapes, since `auth`'s paths are frozen per the master plan's Global Constraints — `register, users, auth, mail, admin, broker` keep their current paths).

- [ ] **Step 4: Run the full unit + e2e suites**

Run: `poetry run pytest tests/unit -q && poetry run pytest tests/e2e -m e2e -v` (the latter against a live stack)

- [ ] **Step 5: `make lint`**

Run: `make lint`

- [ ] **Step 6: Commit**

```bash
git add application/services/register/app.py application/services/auth/app.py
git commit -m "refactor(account): complete DI.inject migration for register and auth"
```

---

### Task 18: Definition of Done

**Files:** none created — this is a verification-only task, matching Фаза 1's P1-6 in shape.

- [ ] **Step 1: Locate the owner's course test repository**

The master plan's Фаза 2 DoD line reads: «курсовые тесты на account (репозиторий тестов владельца) зелёные против нового стека» — this plan has no path to that repository anywhere in the codebase or prior session history. **This is an open dependency on the owner, not something this task can resolve by searching harder.** Before attempting this DoD check, get the repository location (path or URL) from the owner. If it cannot be obtained, report this task as BLOCKED with that single missing fact, having completed every other check below first so the report is maximally useful once the repository is available.

- [ ] **Step 2: Cold start, full e2e, lint — same shape as Фаза 1's P1-6**

```bash
docker compose down -v
docker compose up -d --build
poetry run pytest tests/e2e -m e2e -v
make lint
docker compose down
```

- [ ] **Step 3: Run the owner's course test repository against the live stack** (once its location is known)

- [ ] **Step 4: Report results**

Same evidence-first reporting discipline as Фаза 1's P1-6: verbatim output for every check, any gap disclosed plainly rather than smoothed over.

---

## Self-Review Notes

**Spec coverage:** every Фаза 2 plan bullet from the master plan maps to a task above — PG migrations (Task 2), Mongo sessions (Tasks 3-4), mail RMQ→consumer (Tasks 7-8), Kafka registration continuity (Task 9, Task 16), native `services/account/` with all 9 operations (Tasks 9-11), both HTTP surfaces (Tasks 12-13), contract tests (Task 14), full e2e (Task 15), proxy deletion (Task 16), DoD (Task 18). The DI.inject completion (Task 17) is not a literal plan bullet but closes the Global Constraint gap P1-2b deliberately deferred to this phase, matching that task's own explicit reasoning.

**Type consistency:** `AccountService`'s constructor signature grows across Tasks 9→10→11 (`account_repository`, `rabbit_client`, `kafka_producer` → `+ session_repository`) — every task after Task 10 assumes all four constructor args exist; Task 9's own tests (written before Task 10 lands) construct it with only three. This is intentional TDD sequencing, not an inconsistency, but the implementer of Task 10 must update Task 9's test constructions (`_service()` helper) to pass a `session_repository` mock too, or Task 9's tests will start failing once Task 10's constructor signature change lands — call this out explicitly if picking these tasks up out of order.

**Review Focus:** all five items above are each pinned by a specific task's test (Task 12 for item 1, Tasks 9+11 for item 2, Task 11 for item 3, Task 4 for item 4, Task 7 for item 5) — none are unowned.

**Known plan risk, flagged rather than hidden:** every ORM attribute name (`User.user_id` vs. the real `User.UserId`, etc.) used in code snippets throughout Tasks 6/9/10/11 is written in idiomatic snake_case as a **stand-in** — the plan repeatedly flags that the implementer must substitute the real PascalCase attribute names from `application/clients/db/pg/dm/orm_models.py` before running any of this code. This was a deliberate choice to keep the plan's snippets readable, at the cost of every PG-touching task needing one careful read-and-substitute pass before its tests can pass. This is the single most likely place for a fresh implementer to lose time to `AttributeError`s — flag it prominently in each affected task's dispatch brief when this plan is executed.
