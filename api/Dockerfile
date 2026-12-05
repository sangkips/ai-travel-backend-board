FROM python:3.13-slim

WORKDIR /app

# uv from its official image (pinned), so pip isn't needed even to build.
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

# Runtime dependencies only (test/CI tools are in requirements-dev.txt), without uv's download cache.
COPY requirements.txt ./
RUN uv pip install --system --no-cache -r requirements.txt

# Nothing at runtime uses pip; removing it (and ensurepip's bundled copy) drops the old libraries it vendors.
RUN python -m pip uninstall -y pip \
    && rm -rf "$(python -c 'import ensurepip, os; print(os.path.dirname(ensurepip.__file__))')"

# Pending Debian security fixes for the base image's packages. A cached layer would keep the fixes of the day
# it was built, so builds pass the date (CI and the Makefile do): a new day reruns this and the layers after it,
# which are cheap; the dependency install above stays cached.
ARG SECURITY_FIXES_DATE=
RUN echo "Debian security fixes as of ${SECURITY_FIXES_DATE:-the cached build}" \
    && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# Copy the application code
COPY src ./src
COPY entrypoint.sh ./entrypoint.sh
RUN chmod +x ./entrypoint.sh

# Run as a non-root user (best practice; satisfies Trivy DS-0002).
# uv writes its cache under $HOME, so the user needs a home directory.
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

# Expose port 8000
EXPOSE 8000

# Container healthcheck (satisfies Trivy DS-0026). Uses Python's stdlib so we
# don't need curl/wget in the slim image; a non-200 response or a connection
# error raises and exits non-zero, marking the container unhealthy.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health', timeout=4)" || exit 1
