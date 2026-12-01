# Контракт dm: RabbitMQ

Топология и форматы сообщений совпадают с dm. Источники: `DM.Services.MessageQueuing` и параметры консьюмеров
(`RabbitConsumerParameters`) в `DM.Services.Mail.Sender.Consumer`, `DM.Services.Search.Consumer`,
`DM.Services.Notifications.Consumer/NotificationConsumer.cs`, `DM.Web.API/Notifications/RealtimeNotificationConsumer.cs`;
семантика объявлений — библиотека `Jamq.Client.Rabbit` 0.10.0. В коде всё описано в одном месте:
`application/clients/brokers/rabbit/topology.py`.

## Как объявляет Jamq

- Продюсер: `ExchangeDeclare(name, topic, durable)`. Публикация `mandatory=true`, без delivery mode, content type и
  заголовков (сообщения не персистентные). Тело — System.Text.Json с Web-настройками: camelCase, enum числом.
- Консьюмер: объявляет свой exchange (topic, durable), очередь `durable`, не `auto-delete`; на каждый routing key — один
  `QueueBind`. `Exclusive=true` — очередь эксклюзивная, к имени добавляется случайный суффикс (у нас `-<uuid4 hex>`).
- Dead-letter: exchange `fanout` durable, очередь `{dlx}-dlq` (durable) с биндингом на него с ключом `""`; у основной
  очереди аргументы ровно `x-dead-letter-exchange = dlx`, `x-dead-letter-routing-key = <имя очереди>`.
- Порядок: Sequential — `basic.qos(prefetch_count=1, global=true)`; Unmanaged — без qos.
- Подтверждения: успех — `ack`; "retry" — `nack(requeue=true)`; ошибка или исключение — `nack(requeue=false)`
  (в dead-letter, если он есть, иначе сообщение пропадает).

## Exchange-ы

| Exchange | Тип | Кто публикует |
|---|---|---|
| `dm.mail.sending` | topic, durable | API (письма при регистрации и т.п.) |
| `dm.mail.unsent` | fanout, durable | dead-letter почтовой очереди |
| `dm.events` | topic, durable | API (`InvokedEvent`) |
| `dm.notifications.sent` | topic, durable | консьюмер уведомлений |

## Очереди

| Очередь | Exchange, ключи | Порядок | Параметры | Консьюмер |
|---|---|---|---|---|
| `dm.mail.sender` | `dm.mail.sending`, `#` | Sequential | DLX `dm.mail.unsent`, routing key `dm.mail.sender` | `application/consumers/mail.py` |
| `dm.mail.unsent-dlq` | `dm.mail.unsent`, `""` | — | durable | никто (как в dm) |
| `dm.search-engine` | `dm.events`: `community.user.activated`, `forum.comment.{created,changed,deleted}`, `forum.topic.{created,changed,deleted}` | Unmanaged | durable | индексатор поиска |
| `dm.notifications` | `dm.events`: `community.user.activated`, `forum.comment.{created,changed,deleted,liked}`, `forum.topic.{created,changed,deleted,liked}`, `game.character.created` | Unmanaged | durable | `application/consumers/notifications.py` |
| `dm.notifications.api-<hex>` | `dm.notifications.sent`, `#` | Sequential | exclusive | API, на всё время жизни процесса |

API при старте объявляет все durable-очереди (`RabbitClient.connect()`), чтобы они существовали до первого сообщения
(уроки опрашивают Management API). Эксклюзивная очередь API объявляется её консьюмером
(`application/services/notifications/realtime.py`); в dm он пушит в SignalR, у нас — подтверждает и пишет в debug-лог.

Старая очередь `dm.mail.sender`, объявленная прежней версией (только `x-dead-letter-exchange`), несовместима:
брокер откажет в передекларации с другими аргументами — стенд нужно пересоздать с нуля.

## Форматы сообщений

- Письмо (`dm.mail.sending`, ключ задаёт отправитель): `{"address": "...", "subject": "...", "body": "..."}`
  (`MailLetter`).
- Событие (`dm.events`, ключ — `EventType`-ключ, см. `application/services/dm/events.py`):
  `{"type": <int>, "entityId": "<guid>"}` (`InvokedEvent`).
- Уведомление (`dm.notifications.sent`, ключ `""`) — `RealtimeNotification`:

```json
{"notificationId": "<guid>", "eventType": 104, "createDate": "2026-01-01T00:00:00.000000Z",
 "metadata": {"authorLogin": "...", "topicTitle": "...", "topicId": "<readable>"}, "recipientIds": ["<guid>"]}
```

## Уведомления

В dm уведомления порождают только два генератора (`Notifiers/Forum/TopicLikedNotificationGenerator.cs`,
`Notifiers/Gaming/NewCharacterNotificationGenerator.cs`); остальные события очереди `dm.notifications` ничего не создают.

- `forum.topic.liked` (`entityId` — `LikeId`): получатель — автор темы; метаданные `AuthorLogin` (кто лайкнул),
  `TopicTitle`, `TopicId` = `EncodeToReadable(topicId, title)` (транслит заголовка, `~`, base64 `Guid.ToByteArray()`).
- `game.character.created`: в песочнице игр нет — ничего не создаётся.
- Mongo, коллекция `RealtimeNotifications` (`[MongoCollectionName]` на `Notification`): `{NotificationId, CreateDate (UTC),
  UsersInterested: [guid], UsersNotified: [], Metadata: {PascalCase}, EventType: int}`; Guid — `CSHARP_LEGACY` (binary
  subtype 3), как у C#-драйвера по умолчанию.

## Kafka (не из dm)

Топики песочницы не менялись относительно `main`: `register-events` (группа `register-events-job`) и
`register-events-errors` (группа `register-events-error-job`); сообщение — `Registration` в JSON по алиасам.
