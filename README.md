# sandbox

Зависимости — [uv](https://docs.astral.sh/uv/):

```bash
uv sync                 # .venv с зависимостями и dev-группой (pytest, ruff, mypy, playwright)
make lint               # ruff + mypy
uv run pytest           # юнит-тесты
docker compose up -d --build
docker compose --profile consumers up -d consumer-mail consumer-kafka-register consumer-notifications consumer-search-indexer
uv run playwright install chromium   # один раз, для UI-теста фронтенда
uv run pytest tests/e2e -m e2e -v    # e2e против поднятого стека
```

Что где (все адреса — `localhost`):

| Порт | Что | Как открыть |
|---|---|---|
| 5050 | фронтенд dm: аккаунт, форум, профиль, поиск; игры, чаты, опросы, отзывы — заглушки | http://localhost:5050 |
| 5051 | dm API `/v1/...` (account, login, fora, topics, forum comments, users, search) | Swagger http://localhost:5051/docs |
| 5051 | GraphQL dm (account, login, подписка `userLogin`) | GraphiQL http://localhost:5051/graphql |
| 8085 | sandbox API: `register`, `users`, `auth`, `mail`, `accountV1` (= dm account), `accountV2`, `broker`, `admin`, `forum` (= dm forum) | Swagger каждого: http://localhost:8085/<имя>/docs |
| 50051 | gRPC sandbox: `account_proxy.AccountServiceProxy`, `kafka.KafkaStreamService` | reflection, например `grpcurl -plaintext localhost:50051 list` |
| 5055 | gRPC dm: `AccountService` | reflection |
| 5052 | gRPC dm поиска: `SearchEngine` | reflection |

Админки:

| Порт | Что | Доступ |
|---|---|---|
| 15672 | RabbitMQ Management | http://localhost:15672, `guest` / `guest` |
| 8086 | AKHQ (Kafka) | http://localhost:8086, первая загрузка ~15 с |
| 5025 | Mailhog (письма) | http://localhost:5025; SMTP — 1025 |
| 5601 | OpenSearch Dashboards | http://localhost:5601; сам OpenSearch — http://localhost:9200 (без авторизации) |
| 8123 | ClickHouse, веб-консоль | http://localhost:8123/play, пользователь `default` без пароля, база `sandbox` |
| 9001 | MinIO Console | http://localhost:9001, `minio` / `miniokey`; S3 API — 9000 |
| 16686 | Jaeger UI | http://localhost:16686 |

Базы напрямую: Postgres `localhost:5432` (`postgres` / `QAZWSX_EDC_2026`, база `dm3.5`), Mongo `localhost:27017`
(без авторизации, база `sandbox`), Redis `localhost:6379`, Kafka `localhost:9092`, ZooKeeper `localhost:2181`.

Контракты dm — `docs/contracts/`.

Генерация gRPC-кода:

uv run python -m grpc_tools.protoc \
    -I=application/clients/grpc/protos \
    --mypy_out=readable_stubs,quiet:./application/clients/grpc/account \
    --mypy_grpc_out=readable_stubs,quiet:./application/clients/grpc/account \
    --python_out=./application/clients/grpc/account \
    --grpc_python_out=./application/clients/grpc/account ./application/clients/grpc/protos/account.proto



uv run python -m grpc_tools.protoc \
    -I=application/clients/grpc/protos/account_proxy \
    --mypy_out=readable_stubs,quiet:./application/clients/grpc/account_proxy \
    --mypy_grpc_out=readable_stubs,quiet:./application/clients/grpc/account_proxy \
    --python_out=./application/clients/grpc/account_proxy \
    --grpc_python_out=./application/clients/grpc/account_proxy ./application/clients/grpc/protos/account_proxy/account_proxy.proto



uv run python -m grpc_tools.protoc \
    -I=application/clients/grpc/protos/kafka \
    --mypy_out=readable_stubs,quiet:./application/clients/grpc/kafka \
    --mypy_grpc_out=readable_stubs,quiet:./application/clients/grpc/kafka \
    --python_out=./application/clients/grpc/kafka \
    --grpc_python_out=./application/clients/grpc/kafka ./application/clients/grpc/protos/kafka/kafka.proto