# 0004. Объём: эмуляция dm account и forum, фронтенд с заглушками

Дата: 2026-11-30. Статус: принято. Сужает объём ADR 0001 и мастер-плана.

## Решение

Sandbox заменяет связку «dm + sandbox-обёртка» и включает:

- **account**: эмуляция dm (`:5051/v1/account*`, `/v1/account/login*`) и та же эмуляция на sandbox-поверхности как
  `accountV1`; собственный account sandbox — `accountV2`; `register`, `auth`, `users`, `mail`, `admin`, `broker` как были;
- **forum**: эмуляция dm (`/v1/fora*`, `/v1/topics*`, `/v1/forum/comments*`), на sandbox-поверхности — `forum`;
- **инфраструктура** как ресурсы для уроков: Postgres, Mongo, Redis, ClickHouse, Kafka, RabbitMQ, mailhog и прочее;
- **фронтенд** `DM.Web.Modern` на :5050: работают account и forum, остальные разделы — заглушки.

Не делаем: поиск (`/v1/search`, gRPC :5052, индексатор), GraphQL, gRPC `account.proto` :5055, community сверх нужного фронту.
