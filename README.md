# sandbox

Зависимости — [uv](https://docs.astral.sh/uv/):

```bash
uv sync                 # .venv с зависимостями и dev-группой (pytest, ruff, mypy)
make lint               # ruff + mypy
uv run pytest           # юнит-тесты; e2e: uv run pytest tests/e2e -m e2e -v
docker compose up -d --build
```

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