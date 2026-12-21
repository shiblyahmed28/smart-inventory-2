# Backend image. Targets: `dev` (compose; source is bind-mounted, includes test tools) and `prod` (8.7).
FROM python:3.13-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_COMPILE_BYTECODE=0 \
    PATH=/opt/venv/bin:$PATH
RUN pip install --no-cache-dir uv==0.13.9
# WeasyPrint (labels, later reports) lays out text with Pango; the fonts it prints with are in the repository.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig \
    && rm -rf /var/lib/apt/lists/*
# Same uid as the usual host developer so the bind-mounted source stays writable.
ARG UID=1000
RUN useradd --create-home --uid ${UID} app
WORKDIR /app
COPY pyproject.toml uv.lock ./

FROM base AS dev
RUN uv sync --frozen --no-install-project
COPY . /app
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--reload", "--access-logfile", "-"]

FROM base AS prod
RUN uv sync --frozen --no-install-project --no-dev
COPY . /app
# a new named volume takes its owner from the image: the app must be able to write attachments
RUN mkdir -p /app/var/attachments && chown -R app /app/var
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-"]
