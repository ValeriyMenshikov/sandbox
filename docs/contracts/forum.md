# Контракт dm: форум

Выведен из `DM.Web.API/Controllers/v1/Fora` и `DM.Services.Forum`; общие форматы — `envelopes-account.md`.
Проверяется `tests/e2e/test_forum_flow.py` на обеих поверхностях (`:5051/v1/...`, `:8085/forum/v1/...`).

- `Forum {id, unreadTopicsCount}` — `id` это название форума. Форумы и их права — сид из миграций dm
  (`migrations/pg/01_create_tables.py`); гость видит форумы с `ViewPolicy & Guest`.
- `Topic {id, author, created, title, description, attached, closed, lastComment {created, author}, commentsCount,
  unreadCommentsCount, forum, likes}`; `Comment {id, author, created, updated, text, likes}`.
- `description` / `text` — BB-код; ответ рендерится по заголовку `X-Dm-Bb-Render-Mode` (`Html` по умолчанию, `Bb`, `Text`).

| Метод | Успех | Ошибки |
|---|---|---|
| `GET /v1/fora`, `GET /v1/fora/{id}` | 200 | 410 `Forum {id} not found` |
| `GET /v1/fora/{id}/moderators` | 200 `ListEnvelope<User>` | 410 |
| `GET /v1/fora/{id}/topics?attached&skip&number&size` | 200; `attached=true` — без `paging` | 410 |
| `POST /v1/fora/{id}/topics` | 201 `Envelope<Topic>`, `Location` | 400 `Title` Empty/Long(>130), 401, 403, 410 |
| `DELETE /v1/fora/{id}/comments/unread` | 204 | 401, 410 |
| `GET/PATCH/DELETE /v1/topics/{id}` | 200 / 200 / 204 | 401, 403, 410 `Topic not found` |
| `POST/DELETE /v1/topics/{id}/likes` | 201 `Envelope<User>` / 204 | 401, 403 (свой топик), 409 |
| `GET/POST /v1/topics/{id}/comments` | 200 / 201 | 400 `Text` Empty, 401, 403 (топик закрыт), 410 |
| `DELETE /v1/topics/{id}/comments/unread` | 204 | 401, 410 |
| `GET/PATCH/DELETE /v1/forum/comments/{id}` | 200 / 200 / 204 | 401, 403, 410 `Comment {id} not found` |
| `POST/DELETE /v1/forum/comments/{id}/likes` | 201 / 204 | 401, 403, 409 |

Права (как в dm): править топик — автор незакрытого топика, модератор форума или администратор; закрывать,
закреплять, переносить и удалять — модератор или администратор; комментарий правит и удаляет автор или
администратор; свой топик/комментарий лайкнуть нельзя (403), повторный лайк — 409
`User already liked this topic`, снятие несуществующего — 409 `User never liked this topic in the first place`.
Отказ в праве — 403 `User is not allowed to perform <Intention> action` (dm дописывает JSON цели — его не эмулируем).

Непрочитанное — коллекция Mongo `UnreadCounters`, как в dm. События — `dm.events`: `forum.topic.created` (101),
`.changed` (102), `.deleted` (103), `.liked` (104), `forum.comment.created` (111), `.changed` (112), `.deleted` (113),
`.liked` (114); тело `{"type", "entityId"}`.
