# Контракт dm: поиск

Выведен из `Services/DM.Services.Search.Consumer` (консьюмер + gRPC), `Services/DM.Services.Search` (запрос и политика
доступа) и `Web/DM.Web.API/Controllers/v1/Common/SearchController.cs`. Проверяется `tests/e2e/test_search.py`
(нужен `docker compose --profile consumers up -d consumer-mail consumer-search-indexer`).

Код: `application/services/search/`, процесс `application/consumers/search_indexer.py`.

## HTTP

`GET /v1/search?query=&skip=&size=` (dm-поверхность `:5051`, тег `Search`), гость, без заголовков.

- Ответ `ListEnvelope<SearchResultEntity>`: `resources[] {id, type, foundTitle, originalTitle, foundText}`, `paging`.
- `type` — имя enum из gRPC-контракта в PascalCase (System.Text.Json пишет enum строкой): `ForumTopic`, `ForumComment`,
  `User` (`Game` и `Unknown` в эмуляции не встречаются: игры заглушены).
- Строки не `null`: пустые поля — `""`. `foundTitle`/`foundText` содержат подсветку `<mark>…</mark>`.
- Как в `SearchController.cs`: читаются `skip` (по умолчанию 0) и `size` (по умолчанию 10); `number` принимается, но
  игнорируется; `paging = PagingResult.Create(total, skip + 1, size)`. Пустой/пробельный `query` — пустой список.
- dm вызывает gRPC консьюмера (`SearchServiceConfiguration.GrpcEndpoint`, `appsettings.json`: `http://localhost:5052`).
  Здесь роут вызывает тот же `SearchService` внутри процесса `api`, без gRPC-хопа; `api` ходит в OpenSearch сам
  (`OPENSEARCH_HOST`/`OPENSEARCH_PORT`, по умолчанию `opensearch:9200`).

## gRPC `:5052`

`application/clients/grpc/protos/search/search.proto` скопирован из `Protos/search.proto` без изменений: пакета нет,
сервис `SearchEngine`, метод `Search(SearchRequest) returns (SearchResponse)`
(`query`, `searchAcross[]`, `skip`, `size` -> `total`, `entities[] {id, type, foundTitle, originalTitle, foundText}`).
Сгенерированный код — `application/clients/grpc/search/`. Включён reflection (как `MapGrpcReflectionService`).
Сервер живёт в процессе консьюмера (`SearchGrpcServer`, порт хоста `5052`), как в dm.

Личность вызывающего: `IdentityInterceptor.cs` всегда ставит `Identity.Guest()`, токен не передаётся и не проверяется —
поэтому `AccountService.authenticate` здесь не нужен; поиск всегда идёт с ролями гостя (`[0]`).

## Консьюмер

`SearchEngineConsumer.cs`: очередь `dm.search-engine` (durable, не exclusive, без auto-delete, без аргументов), биндинги
на `dm.events` (topic, durable): `community.user.activated`, `forum.comment.{created,changed,deleted}`,
`forum.topic.{created,changed,deleted}`; без `basic_qos` (Unmanaged). Успех — ack, исключение — nack без requeue.
Тело `{"type": int, "entityId": guid}`. Индексаторы (`Implementation/Indexing/Indexers`):

| Событие | Действие |
|---|---|
| `ActivatedUser` (2) | документ `User`: `title = Login`, `text = Name` |
| `NewForumTopic` (101) | документ топика: `parentEntityId = id`, `title`, `text`, роли из `Fora.ViewPolicy` |
| `ChangedForumTopic` (102) | `update_by_query` ролей у всех документов с этим родителем + переиндексация топика |
| `DeletedForumTopic` (103) | `delete_by_query` по `parentEntityId` (топик и его комментарии) |
| `New/ChangedForumComment` (111/112) | документ комментария: `parentEntityId = id топика`, `text`, роли форума |
| `DeletedForumComment` (113) | удаление по `_id` |

`text` топика и комментария — это HTML, а не BB-код: dm индексирует `bbParser.Parse(text).ToHtml()`
(здесь `bbtext.render(text, None)`). Нет сущности в БД — `FirstAsync` кидает, сообщение уходит в nack.
Роли (`ForumAccessPolicyExtension.cs`): флаг `Guest` -> роли `0, 1`; `NannyModerator` -> `4`; `ForumModerator` -> `8`;
`SeniorModerator` -> `16`; `Administrator` -> `2` (флаг `RegularModerator` не читается — как в dm).

## Индекс `dm_search`

Документ (`SearchEntity`, camelCase): `id` (он же `_id`), `parentEntityId` (для пользователя нулевой guid),
`entityType` (1 топик, 2 комментарий, 3 игра, 4 пользователь), `title`, `text`, `authorizedRoles[]`,
`authorizedUsers[]`, `unauthorizedUsers[]` (последние два эмуляция не пишет, как и dm). Маппинг `IndexingRepository.DeclareIndex`:
анализаторы `dm_analyzer` (`html_strip` + `standard` + `lowercase`, `stop`) для `text` и `dm_search_analyzer`.

## Запрос

`SearchEngineRepository.Search`: `bool.must` из
(`match text` fuzziness 1 boost 1 OR `match title` fuzziness 1 boost 3 OR `prefix title` boost 2),
`terms entityType` (если заданы типы) и фильтра доступа
`terms authorizedRoles ∈ роли вызывающего OR terms authorizedUsers = [userId] OR NOT terms unauthorizedUsers = [userId]`;
сортировка по `_score`, highlight `title`/`text` с `<mark>`, `from = skip`, `size = size`; из `_source` исключены роли и списки
пользователей. `foundTitle` — первый фрагмент подсветки или `title`; `foundText` — фрагменты через `<br />` или `text`.

## Отличия от dm

- Индекс создаётся при старте консьюмера сразу с маппингом (dm при старте создаёт пустой индекс, из-за чего
  `DeclareIndex` потом не срабатывает и анализаторы не применяются); `standard` token filter не используется — его нет в OpenSearch.
- Третья ветка фильтра доступа (`NOT unauthorizedUsers`) истинна для любого документа без этого поля, поэтому, как и в dm,
  роли на практике не ограничивают выдачу; так находятся пользователи (у них нет ролей). Воспроизведено намеренно.
- Поиск по ещё не созданному индексу возвращает пустой результат (dm отвечает 500).
- Отрицательные `skip`/`size` обрезаются до 0; `size = 0` даёт пустой список с `total`.
