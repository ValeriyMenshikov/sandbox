# Контракт dm: account / login и общие форматы

Выведен из исходников dm (`DM.Web.API`: контроллеры, `ErrorHandlingMiddleware`, `ExceptionProblemDetailsFactoryExtensions`,
`JsonConfiguration`) и подтверждён ответом живого dm из `register-events-errors` (`m.py`). Фикстуры —
`tests/contract/fixtures/account/`; `traceId` в них нормализуется.

## Общее

- JSON: camelCase, `null`-поля не пишутся (`DefaultIgnoreCondition = WhenWritingNull`), enum — строками.
- `Envelope<T>`: `{"resource": ..., "metadata": ...}`, `metadata` есть, только если не null.
  `ListEnvelope<T>`: `{"resources": [...], "paging": {"pages", "current", "size", "number", "total"}}`.
  `number` в пейджинге — номер записи, а не страницы; страницу выбирает `skip` или `number`, длину — `size` (10 по умолчанию).
- Ошибки — ASP.NET Core 6 ProblemDetails:
  - FluentValidation: `400 {"type": ".../rfc7231#section-6.5.1", "title": "Validation failed", "status": 400, "traceId", "errors": {"Login": ["Taken"]}}` — ключи — имена свойств (PascalCase), значения — `Empty`/`Short`/`Long`/`Taken`/`Invalid`;
  - `HttpBadRequestException` (логин): тот же формат, но `title: "One or more validation errors occurred."` и ключ `login`;
  - прочие (`HttpException`): `{"type"?, "title": "<сообщение>", "status", "traceId"}` без `detail`; `type` есть для 401/403/404/409/500, для 410 — нет.
- Пользователь `User`: `login, roles, mediumPictureUrl, smallPictureUrl, status, rating {enabled, quality, quantity}, online, name, location`;
  `roles` всегда содержит `Guest` (новый пользователь — `["Guest", "Player"]`). `UserDetails` (только `GET /v1/account`)
  добавляет `registration, icq, skype, originalPictureUrl, info, settings`.
- Авторизация — заголовок `X-Dm-Auth-Token`; невалидный токен = гость, на методах с `[AuthenticationRequired]` — 401
  `"User must be authenticated"`.

## Account — `/v1/account*`, Login — `/v1/account/login*`

| Метод | Успех | Ошибки |
|---|---|---|
| `POST /v1/account` | 201, пустое тело, `Location` | 400 Validation failed: `Login`/`Email`/`Password` |
| `GET /v1/account` | 200 `Envelope<UserDetails>` | 401 |
| `PUT /v1/account/{token}` | 200 `Envelope<User>` | 410 `Activation token is invalid! Address the technical support for further assistance` |
| `POST /v1/account/password` | 200 `Envelope<User>`, `metadata.email` — обфусцированный | 400 `Login`/`Email` |
| `PUT /v1/account/password` | 200 `Envelope<User>` | 400 `Token`/`OldPassword`/`NewPassword` |
| `PUT /v1/account/email` | 200 `Envelope<User>` | 400 `Login`/`Password`/`Email` |
| `POST /v1/account/login` | 200 `Envelope<User>` + `X-Dm-Auth-Token` | 400 (`login`), 403 `User is inactive/removed/banned. Address the technical support for more details` |
| `DELETE /v1/account/login`, `/login/all` | 204 | 401 |

События: `dm.events` — `community.user.registered` (1), `community.user.activated` (2); тело `{"type", "entityId"}`.
