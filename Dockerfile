FROM artifactory.elering.sise:443/docker-hub/python:3.11-slim

ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONFAULTHANDLER=1 \
    PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=https://artifactory.elering.sise:443/artifactory/api/pypi/rcc-pypi/simple \
    UV_DEFAULT_INDEX=https://artifactory.elering.sise:443/artifactory/api/pypi/rcc-pypi/simple \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# CA chain provided by the CI build (not stored in the repo)
COPY certs/elering_chain.crt /usr/local/share/ca-certificates/elering_chain.crt
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt

ARG GID=1000
ARG UID=1000
RUN groupadd -g "${GID}" appuser && useradd --create-home --no-log-init -u "${UID}" -g "${GID}" appuser

WORKDIR /app

RUN pip install uv==0.13.13

COPY uv.lock pyproject.toml ./
RUN uv export --frozen --no-dev --no-emit-project --format requirements-txt -o requirements.txt \
    && uv pip sync requirements.txt --system --no-config \
    && uv cache clean

COPY opi/ ./opi/
COPY config/ ./config/

ARG APP_VERSION="0.0.0"
ENV APP_VERSION=$APP_VERSION \
    PYTHONPATH=/app
RUN printf "%s" "$APP_VERSION" > /app/.version

USER appuser

CMD ["python", "-m", "opi.worker"]
