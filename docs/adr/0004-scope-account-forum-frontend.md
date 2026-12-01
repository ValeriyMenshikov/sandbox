# 0004. Объём: эмуляция dm без игр, чатов и опросов

Дата: 2026-11-30, пересмотрено 2026-12-01. Статус: принято. Сужает объём ADR 0001 и мастер-плана.

## Решение

Sandbox заменяет связку «dm + sandbox-обёртка» и включает:

- **account / login**: эмуляция dm на `:5051/v1/account*` и как `accountV1` на `:8085`; собственный account sandbox —
  `accountV2`; `register`, `auth`, `users`, `mail`, `admin`, `broker` — как были;
- **forum**: эмуляция dm (`/v1/fora*`, `/v1/topics*`, `/v1/forum/comments*`), на `:8085` — `forum`;
- **community**: пользователи и профиль (`/v1/users*`) в объёме фронтенда;
- **поиск**: консьюмер `dm.search-engine` → OpenSearch, gRPC `:5052`, `/v1/search`;
- **GraphQL** `/graphql` (account/login) и **gRPC** dm `account.AccountService` на `:5055`; sandbox-gRPC `:50051` как был;
- **брокеры**: обменники, очереди, привязки и формат сообщений RabbitMQ — один в один как в dm (Jamq), включая
  нотификации (`dm.notifications` → `dm.notifications.sent`); Kafka — как в sandbox (в dm Kafka нет);
- **инфраструктура** как ресурсы для уроков; **фронтенд** `DM.Web.Modern` на `:5050`.

Не делаем: игры, чаты, переписку, опросы, отзывы — во фронтенде заглушки, API этих разделов нет; SignalR-хаб
уведомлений не эмулируется (очередь `dm.notifications.api*` вычитывается без пуша в браузер).
