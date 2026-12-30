# One image for the API, the worker, the scheduler and the monitor. Only the command differs.
# Build it inside backend/:  docker build -t dinevoice-backend .

FROM python:3.13-slim-trixie AS packages
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
# Compiled files make the start faster. "copy", because the cache is on another disk.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /code
# First only the list of packages. As long as it stays the same, Docker takes this from its cache.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev


FROM python:3.13-slim-trixie
# FFmpeg opens files from strangers. From Debian it gets security fixes with every new build.
# postgresql-client has pg_dump, for the backup.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/*
# Not root: whoever breaks into the program can't change the system around it.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin dinevoice
WORKDIR /code
COPY --from=packages /code/.venv .venv
COPY alembic.ini ./
COPY migrations migrations
COPY app app
ENV PATH="/code/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER dinevoice
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
