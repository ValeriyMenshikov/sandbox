# Unified Sandbox — мастер-план рефакторинга

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> Это мастер-план из 8 фаз. Каждая фаза — отдельный подпроект: перед началом фазы для неё пишется детальный TDD-план (superpowers:writing-plans) в этой же директории, ссылка проставляется в таблицу фаз. Мастер-план фиксирует объём, контракты и границы фаз.

**Goal:** Один Python/FastAPI-проект `sandbox`, который полностью заменяет C#-платформу `dm` в объёме, нужном ученикам, и поднимается одним `docker-compose up`.

**Architecture:** Один образ приложения (FastAPI + gRPC-серверы), из которого compose запускает API и четыре консьюмера (mail, search-indexer, notifications, kafka-register). Бизнес-логика лежит в доменных сервисах; два HTTP-«фасада» (dm-совместимый `/v1/...` и sandbox-поверхность `/register`, `/account`, …) — тонкие адаптеры над одними и теми же сервисами, без прокси. Vue-фронтенд dm вендорится в репозиторий, страницы игр/сообществ заменяются заглушками.

**Tech Stack:** Python 3.11+, FastAPI, SQLAlchemy 2 (async) + asyncpg, Motor (Mongo), redis-py, aiokafka, aio-pika (RabbitMQ), opensearch-py, aiochclient (ClickHouse), aiosmtplib (mailhog), grpcio + grpcio-reflection, strawberry-graphql, loguru, uv. DI — библиотека [`nuke-di`](https://github.com/troyan-dy/nuke-di) с PyPI (см. Глобальные ограничения, ADR 0003).

**Пересмотр объёма 2026-11-30 (ADR 0004, имеет приоритет над остальным текстом):** sandbox эмулирует dm в объёме
account + forum, плюс собственные методы sandbox, вся инфраструктура (Kafka, RabbitMQ, хранилища) и фронтенд с заглушками.
Вычеркнуто: поиск (Фаза 5, gRPC :5052, `GET /v1/search`), GraphQL и gRPC `account.proto` :5055 (Фаза 6), community/users
сверх того, что нужно фронту. На sandbox-поверхности: `accountV1` — эмуляция dm account (бывш. `dm_api_account`),
`accountV2` — собственный account sandbox.

**Spec:** этот документ, разделы «Замороженные контракты» и «Целевая структура» (отдельного спека нет; вопросы объёма закрыты интервью с владельцем 2026-09-25, см. `docs/adr/0001-rewrite-dm-in-python.md`).

## Репозитории (абсолютные пути)

| Путь | Что это | Роль в плане |
|---|---|---|
| `/Users/vmenshikov/PycharmProjects/sandbox` | этот репозиторий, ветка `refactor/unified-sandbox` | здесь ведётся ВСЯ работа; все относительные пути в плане — от его корня |
| `/Users/vmenshikov/PycharmProjects/dm` | C#-платформа dm (compose в подкаталоге `DM/`) | только читать: источник контрактов, контроллеров, proto, миграций, шаблонов писем; поднимается локально в Фазе 0 для снятия фикстур; код НЕ менять |
| `/Users/vmenshikov/PycharmProjects/dm/DM/Web/DM.Web.Modern` | Vue-фронтенд dm | в Фазе 7 копируется в `frontend/` репозитория sandbox |
| `/Users/vmenshikov/PycharmProjects/dm/DM/Web/DM.Web.Grpc/protos` | `account.proto` dm | контракт gRPC-сервера Фазы 6 |
| [`troyan-dy/nuke-di`](https://github.com/troyan-dy/nuke-di) | DI-библиотека (`nuke-di` на PyPI, извлечена из `nuke/di`) | зависимость в `pyproject.toml` (`nuke-di[fastapi]`); вендорная копия `application/di/` удалена (ADR 0003) |

## Глобальные ограничения

- Все внешние URL/порты, перечисленные в «Замороженные контракты», сохраняются байт-в-байт: на них написаны тесты учеников и уроки.
- Схемы PG, топики Kafka, таблицы ClickHouse, ключи Redis текущего sandbox — фиксированы («на них завязаны уроки»). Менять имена/структуру нельзя без явного согласия владельца.
- Mongo, RabbitMQ, OpenSearch, Minio, Jaeger, mailhog, AKHQ остаются в стеке: проект учебный, разнообразие технологий — осознанное требование (ADR 0002), не «улучшать» консолидацией хранилищ.
- DI — только через `nuke-di` (ADR 0003): клиенты наследуют `nuke_di.Client` (все — синглтоны контейнера, `connect()`/`disconnect()`), резолв по type hints; роуты — `nuke_di.fastapi.ClientRouter` + `setup(main_app)`, под-приложения монтируются через `application.dependency.fastapi_di.mount`; консьюмеры — `@nuke_di.entrypoint`; в тестах `DI.mock`/`DI.override` до старта приложения. Модульных синглтонов `x = DI.resolve(X)` нет. FastAPI `Depends` для этого не использовать (кроме извлечения заголовков/query).
- Python ≥ 3.11, uv, ruff (line-length 120), mypy — конфигурация уже в репо, новый код обязан проходить `make lint` (или эквивалент).
- Язык кода/идентификаторов — английский; документация и тексты писем — русский (как в текущих уроках).
- Никаких вызовов старого dm: по завершении фазы прокси-клиент этой области (`application/clients/http/dm_api_account` и т.п.) удаляется.
- Данные не мигрируются: новый стек стартует с чистых баз + сид-данные (форумы, модераторы, тестовые пользователи) из миграций.
- Деплой делает владелец вручную (`docker compose up -d --build` на сервере), отдельного CI/CD в объёме плана нет.

## Замороженные контракты

Зафиксировано интервью 2026-09-25. Всё, чего нет в этом разделе, разрешено проектировать свободно.

### Порты (публичная поверхность единого compose)

| Порт | Сервис | Было в |
|---|---|---|
| 5050 | frontend (Vue) | dm |
| 5051 | HTTP API, dm-поверхность `/v1/...` + Swagger | dm |
| 8085 | HTTP API, sandbox-поверхность (`/register`, `/account`, …) | sandbox |
| 50051 | gRPC sandbox (account, account_proxy, kafka proto) | sandbox |
| 5432 PG · 27017 Mongo · 6379 Redis · 9092/19092 Kafka · 2181 ZK · 8086 AKHQ · 8123/9002 ClickHouse · 5672/15672 RabbitMQ · 9200/9600 OpenSearch · 5601 Dashboards · 1025/5025 mailhog · 9000/9001 Minio · 16686 Jaeger | инфраструктура | оба |

Порты 5051 и 8085 маппятся на **один и тот же контейнер** `api` (одно приложение, обе поверхности смонтированы в один root-app) — тогда старые URL обоих проектов бьются автоматически.

### HTTP dm-поверхность (`:5051`, envelope-формат ответов dm, заголовок `X-Dm-Auth-Token`)

Account/Login (полный контракт, большинство тестов учеников — здесь):

```
POST   /v1/account                    201 + Location     — регистрация
PUT    /v1/account/{token}                               — активация по токену из письма
GET    /v1/account                                       — текущий пользователь
POST   /v1/account/password                              — сброс пароля
PUT    /v1/account/password                              — смена пароля
PUT    /v1/account/email                                 — смена email
POST   /v1/account/login                                 — логин (выдаёт X-Dm-Auth-Token)
DELETE /v1/account/login                                 — логаут
DELETE /v1/account/login/all                             — логаут со всех устройств
```

Community (нужно фронту и части тестов):

```
GET    /v1/users            GET /v1/users/{login}
GET    /v1/users/{login}/details        PATCH /v1/users/{login}/details
```

Forum:

```
GET    /v1/fora                         GET  /v1/fora/{id}
GET    /v1/fora/{id}/moderators         GET  /v1/fora/{id}/topics
POST   /v1/fora/{id}/topics             DELETE /v1/fora/{id}/comments/unread
GET/PATCH/DELETE /v1/topics/{id}
POST/DELETE      /v1/topics/{id}/likes
GET/POST         /v1/topics/{id}/comments
DELETE           /v1/topics/{id}/comments/unread
GET/PATCH/DELETE /v1/forum/comments/{id}
POST/DELETE      /v1/forum/comments/{id}/likes
GET    /v1/search
```

GraphQL: эндпоинт dm с операциями областей Account и Login (мутации регистрации/логина) — снять точную схему в Фазе 0.

### HTTP sandbox-поверхность (`:8085`)

- `dm_api_account` → переименовывается в **`accountV1`** и реализует **полный** контракт account/login (те же методы, что dm-поверхность).
- Бывший собственный сервис `account` → переименовывается в **`accountV2`**.
- `dm_api_forum` → переименовывается в `forum`, эмуляция без прокси (то же правило, что account; подтверждено по аналогии — если владелец захочет оставить старое имя, это одна строка в APP_MAP).
- `register`, `users`, `auth`, `mail`, `admin`, `broker` — сохраняются с текущими путями и схемами (уроки завязаны).
- Прокси-доступ к письмам mailhog через sandbox API сохраняется (часть уроков ходит через него, часть — напрямую в `:5025`).

### Брокеры и хранилища

- **Kafka**: имена топиков регистрации и схемы сообщений — как сейчас в sandbox (снять список в Фазе 0 из `application/clients/brokers` и dependency.py).
- **RabbitMQ**: тесты учеников ходят в Management API (`:15672`) и читают сообщения; препод смотрит через UI. ⇒ **имена exchange/queue и JSON-тела сообщений — контракт.** В Фазе 0 снять фикстуры с живого dm (см. задачи). Очереди объявляются durable при старте приложения, чтобы существовали в Management API даже пустыми.
- **OpenSearch**: используется только через UI поиска ⇒ имена индексов и маппинги свободны, обязана работать выдача `/v1/search` и поисковая строка фронта.
- **PG/ClickHouse/Redis**: существующие схемы sandbox фиксированы. Новые таблицы (account, forum и пр.) — свободный дизайн.
- **Mongo**: остаётся; используем как dm — сессии/токены, нотификации, опросы (детали дизайна — фазы 2 и 7).
- **mailhog**: письмо активации обязано содержать ссылку/токен в формате, который парсят уроки (снять шаблон письма dm в Фазе 0).

### Фронтенд (`:5050`)

Вендорится копия `DM.Web.Modern` в `frontend/`. Обязаны работать: главная, регистрация, логин/логаут, профиль пользователя, форум (список форумов, топики, комментарии, лайки), поиск. Разделы игр (`gamingApi`) и сообществ (чаты/переписка/опросы из `communityApi`) — заглушки: страница-плейсхолдер «Раздел недоступен в учебной среде», роуты не удаляются. Хедер/layout не должен падать из-за отсутствующих нотификаций — эндпоинты, которые он зовёт, реализуются (Фаза 7).

## Целевая структура репозитория

Следует существующему стилю sandbox (`application/services/<name>/{app.py,service.py,repository/,schema.py}`).

```
sandbox/
├── docker-compose.yml            # ЕДИНСТВЕННЫЙ compose всего стека
├── Dockerfile                    # один образ: api + все консьюмеры (разные command)
├── frontend/                     # vendored DM.Web.Modern + заглушки + Dockerfile
├── docs/
│   ├── adr/
│   ├── contracts/                # артефакты Фазы 0: openapi-dm.json, rmq-fixtures/,
│   │                             #   mail-templates/, graphql-schema, kafka-topics.md
│   └── superpowers/plans/        # этот план + детальные планы фаз
├── application/
│   ├── main.py                   # root-app: обе поверхности, nuke_di.fastapi.setup + lifespan gRPC
│   ├── consumers/                # entrypoints: mail.py, search_indexer.py,
│   │                             #   notifications.py, kafka_register.py
│   ├── api/
│   │   ├── dm/                   # роутеры /v1/... (тонкие, envelope-сериализация)
│   │   └── graphql/              # strawberry-схема Account/Login
│   ├── grpc/                     # серверы: dm account.proto, search, sandbox protos
│   ├── services/                 # домены; существующие + новые:
│   │   ├── account/              # НОВЫЙ: нативный account/login/sessions (бывш. dm_api_account)
│   │   ├── accountv2/            # бывш. account (rename)
│   │   ├── forum/                # НОВЫЙ: fora/topics/comments/likes (бывш. dm_api_forum)
│   │   ├── community/            # НОВЫЙ: users, заглушки chat/messaging/polls
│   │   ├── search/               # НОВЫЙ: индексация + выдача
│   │   ├── notifications/        # НОВЫЙ: минимум для layout фронта
│   │   └── register/ users/ auth/ mail/ admin/ broker/   # как есть
│   ├── clients/                  # pg, mongo, redis, kafka, rabbitmq, ch, smtp, opensearch —
│   │                             #   все как di.Client с connect()/disconnect()
│   └── data_access/              # как есть
├── migrations/                   # pg/, ch/ (как есть) + новые pg-миграции + сид-данные
└── tests/
    ├── contract/                 # ответы нового API == фикстуры dm из Фазы 0
    ├── e2e/                      # курсовые сценарии — acceptance gate деплоя
    └── unit/
```

Прокси-слой `application/clients/http/dm_api_account`, `.../dm_api_forum`, `clients/grpc/account_proxy` удаляется по мере замены (фазы 2, 4).

## Фазы

Каждая фаза заканчивается работающим, протестированным состоянием ветки и коммитом-вехой. Детальный TDD-план фазы пишется непосредственно перед ней.

| # | Фаза | Детальный план |
|---|---|---|
| 0 | Заморозка контрактов (фикстуры с живого dm) | — (задачи ниже, план не нужен) |
| 1 | Скелет: DI, структура, единый compose, e2e-каркас | `2026-…-phase-1-skeleton.md` (написать) |
| 2 | Домен Account — готово: эмуляция dm (`:5051/v1/account*`, `accountV1`), письма, Kafka, `dm.events` | `2026-09-26-phase-2-account.md` |
| 3 | Community — в объёме фронта: `/v1/users*`, профиль и его настройки | — |
| 4 | Домен Forum — готово: `:5051/v1/fora*`, `/v1/topics*`, `/v1/forum/comments*`, `forum` на 8085; контракт `docs/contracts/forum.md` | — |
| 5 | ~~Search~~ — вычеркнуто (ADR 0004), во фронте заглушка | — |
| 6 | ~~GraphQL, gRPC :5055~~ — вычеркнуто (ADR 0004); dm account.proto отдаётся на :50051 как `account_proxy` поверх эмуляции | — |
| 7 | Фронтенд — готово: `frontend/` на 5050, nginx проксирует `/v1`; игры/чаты/опросы/отзывы — заглушки, хаб уведомлений не подключается; UI-тест `tests/e2e/test_frontend.py` | — |
| 8 | Приёмка и деплой | (задачи ниже) |

---

### Фаза 0: Заморозка контрактов

Цель: до того как написана первая строка нового кода, снять с **живого** dm (локально поднятого из `/Users/vmenshikov/PycharmProjects/dm/DM`) эталонные артефакты в `docs/contracts/`. Без них контрактные тесты фаз 2–7 писать не с чего.

**Files:** Create: `docs/contracts/{openapi-dm.json, graphql-schema.graphql, mail-templates/, rmq/, kafka-topics.md, envelopes.md}`

- [ ] **Поднять старый dm локально**: `cd /Users/vmenshikov/PycharmProjects/dm/DM && docker compose up -d --build` (+ бакет minio по README).
- [ ] **Снять OpenAPI**: `curl http://localhost:5051/swagger/v1/swagger.json > docs/contracts/openapi-dm.json` (проверить фактический путь свагера).
- [ ] **Снять GraphQL-схему** интроспекцией эндпоинта dm → `docs/contracts/graphql-schema.graphql`.
- [ ] **Прогнать вручную полный account-флоу** (регистрация → письмо → активация → логин → смена пароля/email → логаут) через curl, сохранить каждую пару запрос/ответ (заголовки + тело, включая ответы об ошибках: занятый логин, неверный пароль, просроченный токен) в `docs/contracts/envelopes.md`.
- [ ] **Снять шаблоны писем**: из mailhog API (`:5025/api/v2/messages`) сохранить сырые письма активации/сброса → `docs/contracts/mail-templates/`.
- [ ] **Снять RMQ-топологию**: `curl -u guest:guest http://localhost:15672/api/exchanges`, `/api/queues`, `/api/bindings` → `docs/contracts/rmq/topology.json`; для каждого события флоу (регистрация, активация, создание топика/коммента) выудить тело сообщения через Management API → `docs/contracts/rmq/messages/*.json`.
- [ ] **Зафиксировать Kafka-контракт sandbox**: выписать имена топиков и схемы сообщений из `application/clients/brokers` и `application/dependency/dependency.py` → `docs/contracts/kafka-topics.md`.
- [ ] **Зафиксировать список URL, которые дергает фронт**: выгрузить все пути из `DM.Web.Modern/src/api/requests/{accountApi,communityApi,forumApi}.ts` → дополнить `envelopes.md` (сверка с разделом контрактов; расхождения — чинить раздел).
- [ ] **Commit**: `docs: freeze dm wire contracts (phase 0)`.

### Фаза 1: Скелет

Цель: пустое, но живое приложение новой структуры + единый compose, в котором уже поднимается ВСЯ инфраструктура и текущий функционал sandbox продолжает работать.

Ключевые задачи (детализировать в плане фазы):

- [x] DI: ~~скопировать `nuke/di` → `application/di/`~~ — заменено зависимостью `nuke-di` (ADR 0003).
- [ ] Перевести существующие клиенты sandbox (redis, kafka, ch, pg, smtp) на протокол `di.Client` (connect/disconnect), собрать lifespan `main.py` через `DI`.
- [ ] Новый `docker-compose.yml`: вся инфраструктура из таблицы портов (PG+pg_hba из dm, Mongo, Redis, Kafka+ZK+AKHQ, ClickHouse, RMQ, OpenSearch+Dashboards, mailhog, Minio, Jaeger) + `api` + консьюмеры-плейсхолдеры + healthchecks и `depends_on: condition: service_healthy`. Больше никакой внешней сети `dm-full-app`.
- [ ] Каркас `tests/e2e/` (pytest + httpx против compose) и `tests/contract/` (хелпер сравнения ответа с фикстурой из `docs/contracts/`).
- [ ] Rename в APP_MAP: `account` → `accountV2` (пути `:8085/accountV2/...`), совместимость остальных путей проверить e2e-смоуком.
- [ ] Definition of done: `docker compose up -d --build` с нуля → `:8085` отвечает, все существующие сервисы sandbox работают (регистрация через Kafka-флоу проходит e2e), lint/mypy зелёные.

### Фаза 2: Домен Account (ядро — большинство тестов учеников)

- [ ] PG-миграции: users, activation/reset tokens; Mongo: сессии (как dm); письма: сервис → RMQ (exchange/queue из фикстур Фазы 0) → консьюмер `consumers/mail.py` → mailhog; Kafka-события регистрации — прежние топики.
- [ ] `services/account/`: register, activate, login/logout/logout-all, get-current, change password/email, reset password. Токен — `X-Dm-Auth-Token`, хранение сессий в Mongo, кэш в Redis.
- [ ] dm-поверхность `/v1/account*`, `/v1/account/login*` (фикстуры envelope!) + sandbox-поверхность `:8085/account/...` (бывш. dm_api_account, те же операции).
- [ ] Контрактные тесты против каждого файла `envelopes.md`; e2e: полный флоу с реальным письмом из mailhog (парсинг токена — тем же способом, что в уроках).
- [ ] Удалить `clients/http/dm_api_account` и прокси-роуты.
- [ ] DoD: курсовые тесты на account (репозиторий тестов владельца) зелёные против нового стека.

### Фаза 3: Community (users)

- [ ] `services/community/`: список пользователей (пагинация как в dm), карточка, details, PATCH details (авторизация по токену).
- [ ] `/v1/users*` по фикстурам; профиль во фронте работает.

### Фаза 4: Домен Forum

- [ ] PG-схема: fora, topics, comments, likes, unread; сид-данные форумов/модераторов (как в dm-миграциях).
- [ ] `services/forum/` + `/v1/fora*`, `/v1/topics*`, `/v1/forum/comments*` по фикстурам; события создания топика/коммента → RMQ (для поиска и нотификаций).
- [ ] sandbox-поверхность: `dm_api_forum` → `forum` (нативно); удалить прокси-клиент.
- [ ] DoD: форум полностью кликается во фронте (Фаза 7 её доустановит, здесь — контрактные тесты + e2e API).

### Фаза 5: Search

- [ ] `consumers/search_indexer.py`: RMQ → OpenSearch (индексы/маппинги — свободный дизайн); `GET /v1/search` по фикстуре ответа.
- [ ] gRPC search-сервер с reflection на `:5052` (контракт — proto из `DM.Services.Search.Consumer`).

### Фаза 6: GraphQL + gRPC account

- [ ] strawberry-схема по `docs/contracts/graphql-schema.graphql` (Account/Login), тот же сервисный слой.
- [ ] gRPC-сервер `account.proto` (из `DM.Web.Grpc/protos`) на `:5055`; sandbox-gRPC `:50051` — без изменений.

### Фаза 7: Фронтенд

- [ ] Скопировать `DM.Web.Modern` → `frontend/`, собрать образ из репо sandbox, `API_URL` — через env.
- [ ] Заглушки: роуты gaming/community-чатов → компонент-плейсхолдер; вычистить мёртвые вызовы `gamingApi` со страниц, которые остаются.
- [ ] `services/notifications/` + минимальные эндпоинты, которые зовёт layout (снять список из кода фронта), консьюмер `consumers/notifications.py` (RMQ → Mongo).
- [ ] DoD: смоук руками + Playwright-смоук: регистрация→письмо→активация→логин→создать топик→коммент→лайк→поиск→логаут.

### Фаза 8: Приёмка и деплой

- [ ] Прогнать ВЕСЬ репозиторий курсовых тестов владельца против нового compose; расхождения — чинить до зелёного.
- [ ] Сверка URL: скрипт проходит по списку замороженных портов/путей и проверяет доступность.
- [ ] Runbook деплоя: остановить оба старых compose → `docker compose up -d --build` нового → smoke. Откат: старые compose остаются на сервере нетронутыми N недель.
- [ ] Merge ветки по решению владельца; старый dm-репозиторий помечается archived в README.

## Review Focus

Пять классов входов, которые спека подразумевает, но по которым легче всего промахнуться; тест каждого пункта закреплён за фазой:

1. **Ошибочные ответы dm** (занятый логин при регистрации, неверный пароль, просроченный/битый токен активации): ученические тесты проверяют не только happy path — envelope ошибок должен совпадать с фикстурами. → контрактные тесты Фазы 2 обязаны включать все error-фикстуры `envelopes.md`.
2. **Инвалидация сессий**: после `DELETE /v1/account/login/all` старый токен обязан получать 401 на любом эндпоинте, включая форумные PATCH/POST. → e2e-тест Фазы 2.
3. **Пустые очереди RMQ**: тест ученика листает `/api/queues` до первого события — очереди должны существовать (durable, объявлены на старте), а не создаваться лениво первым сообщением. → тест Фазы 1 (после `up` очереди из `topology.json` видны в Management API).
4. **Пагинация форума**: фронт читает метаданные пагинации из envelope; расхождение формата ломает UI молча (пустые списки). → контрактный тест Фазы 4 на `GET /v1/fora/{id}/topics?number=2&size=...` сверяет блок paging с фикстурой.
5. **Формат письма активации**: уроки регексят ссылку/токен из HTML; «почти такое же» письмо ломает все потоки. → тест Фазы 2 сравнивает структуру письма с `mail-templates/` (ссылка активации — тот же паттерн URL).

## Открытые допущения (согласованы по умолчанию, владелец может поправить)

- `dm_api_forum` переименовывается в `forum` по аналогии с account.
- Minio и Jaeger остаются в compose как инфраструктура; загрузка файлов (`UserUploadController`) реализуется только если понадобится страницам профиля (решается в Фазе 7).
- Чаты/переписка/опросы/игры не реализуются вовсе (заглушки в UI, эндпоинтов нет).
