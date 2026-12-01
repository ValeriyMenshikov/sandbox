# sandbox

Зависимости — [uv](https://docs.astral.sh/uv/):

```bash
uv sync                 # .venv с зависимостями и dev-группой (pytest, ruff, mypy, playwright)
make lint               # ruff + mypy
uv run pytest           # юнит-тесты
docker compose up -d --build
docker compose --profile consumers up -d consumer-mail consumer-kafka-register
uv run playwright install chromium   # один раз, для UI-теста фронтенда
uv run pytest tests/e2e -m e2e -v    # e2e против поднятого стека
```

Что где:

| Порт | Что |
|---|---|
| 5050 | фронтенд dm (`frontend/`): аккаунт, форум, профиль; игры, чаты, опросы, отзывы — заглушки |
| 5051 | dm API `/v1/...`: account, login, fora, topics, forum comments, users; GraphQL `/graphql` |
| 8085 | sandbox API: `register`, `users`, `auth`, `mail`, `accountV1` (= dm account), `accountV2`, `broker`, `admin`, `forum` (= dm forum) |
| 50051 | gRPC: `account_proxy.AccountServiceProxy` (dm account.proto), `kafka.KafkaStreamService`, reflection |
| 5055 | gRPC: dm's own `account.AccountService` (same logic as `account_proxy`), reflection |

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