# GraphQL dm

Эмуляция GraphQL API dm (HotChocolate 13, `Web/DM.Web.API/GraphQL/**`). Реализация: `application/services/account/graphql.py` (strawberry).
Схема: `docs/contracts/graphql-schema.graphql` — снимок, сверяется юнит-тестом `tests/unit/services/account/test_graphql.py`.

## Endpoint

- `POST /graphql` на dm-поверхности (`http://localhost:5051/graphql`); `GET` в браузере открывает GraphiQL.
- Подписки — WebSocket на том же пути (`graphql-transport-ws` и `graphql-ws`). dm: `c.MapGraphQL()` в `Startup.cs`.

## Авторизация

Токен передаётся аргументом `accessToken`, заголовок `X-Dm-Auth-Token` GraphQL не читает
(`AccountQuery.cs`, `AccountMutation.UpdateAccount`, `LoginMutation.LogoutAccount`). Это тот же токен, что возвращает `loginAccount`.
Без токена или с негодным токеном поле возвращает `null` и ошибку в `errors`.

## Операции

| Тип | Поле | Аргументы | Результат |
| --- | --- | --- | --- |
| Query | `accountCurrent` | `accessToken` | `UserDetailsEnvelope` |
| Query | `accounts` | `withInactive: Boolean!`, `paging: PagingQueryInput` | `AccountsResponse` |
| Mutation | `registerAccount` | `registration: RegistrationInput` | `AccountRegisterResponse` |
| Mutation | `activateAccount` | `activationToken: UUID!` | `UserEnvelope` |
| Mutation | `changeAccountEmail` | `changeEmail: ChangeEmailInput` | `UserEnvelope` |
| Mutation | `resetAccountPassword` | `resetPassword: ResetPasswordInput` | `UserEnvelope` |
| Mutation | `changeAccountPassword` | `changePassword: ChangePasswordInput` | `UserEnvelope` |
| Mutation | `updateAccount` | `accessToken`, `userData: UpdateUserInput` | `UserDetailsEnvelope` |
| Mutation | `loginAccount` | `login: LoginCredentialsInput` | `AccountLoginResponse` (`token`, `user`) |
| Mutation | `logoutAccount`, `logoutAllAccount` | `accessToken` | `MutationResult!` (`OK`) |
| Subscription | `userLogin` | — | `LoginEvent` (`login`, `timestamp`) при каждом `loginAccount` |

Именование как у HotChocolate: поля camelCase, значения enum в UPPER_SNAKE (`UserRole`: `NANNY_MODERATOR`, `ColorSchema`: `CLASSIC_PALE`),
`Envelope<User>` называется `UserEnvelope`, `object` — скаляр `Any`, `DateTimeOffset` — `DateTime`, `Guid` — `UUID`.
Бизнес-логика — та же `AccountService` / `CommunityService`, что у REST и gRPC.

## Ошибки

`errors[].message` — сообщение исключения, как в dm (`ExceptionFilter` в `ErrorFilter.cs`): `User must be authenticated`, заголовок `DmError`,
для валидации `Validation failed: \n -- Login: Taken`. Поле с ошибкой становится `null`, HTTP-статус всегда 200.

## Отличия от dm

- Подписка `userLogin` работает в памяти одного процесса (как `AddInMemorySubscriptions`).
- Описания полей из XML-документации dm не воспроизводятся; в SDL нет `@authorize` и т.п. (в dm их тоже нет).
- Проверка токена в `updateAccount` — по `AccountService.authenticate`, текст ошибки `User must be authenticated`, а не `Not authorized: <причина>`.
- `ColorSchema` / `UserRole` / `BbParseMode` берутся из C#-enum'ов; `info` отдаётся как `InfoBbText { value, parseMode: INFO }` без BB-рендеринга.
