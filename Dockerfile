FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.2 /uv /uvx /bin/

WORKDIR /app

# The virtualenv `uv sync` builds is on PATH, so compose commands run plain `python`/`uvicorn`
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock .python-version /app/
RUN uv sync --frozen --no-dev

COPY application /app/application

CMD ["uvicorn", "application.main:main_app", "--host", "0.0.0.0", "--port", "8085", "--reload"]
