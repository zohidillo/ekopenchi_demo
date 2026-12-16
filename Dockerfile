# docker-compose.yml (laptop) builds with the defaults below, exactly as before.
# docker-compose.prod.yml (VPS) passes PYTHON_IMAGE=python:3.11.14-bookworm (Debian 12, same full image family:
# WeasyPrint's pango/cairo libraries included) and PG_CLIENT_VERSION=17 (pg_dump/pg_restore for backup_database).
ARG PYTHON_IMAGE=python:3.11.1
FROM ${PYTHON_IMAGE}

WORKDIR /usr/src/app

ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

# PostgreSQL client from the PostgreSQL apt repository (PGDG), the same major version as the db container.
# Skipped when PG_CLIENT_VERSION is empty (the laptop image).
ARG PG_CLIENT_VERSION=""
RUN if [ -n "$PG_CLIENT_VERSION" ]; then \
      set -eux; \
      . /etc/os-release; \
      install -d /usr/share/postgresql-common/pgdg; \
      curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc; \
      echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list; \
      apt-get update; \
      apt-get install -y --no-install-recommends "postgresql-client-${PG_CLIENT_VERSION}"; \
      rm -rf /var/lib/apt/lists/*; \
      pg_dump --version; \
    fi

RUN pip install --upgrade pip

COPY requirements.txt /usr/src/app

RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . /usr/src/app
EXPOSE 8088
