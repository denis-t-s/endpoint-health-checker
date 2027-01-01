FROM python:3.13-slim

# No .pyc files, and unbuffered output so `docker logs` shows lines immediately.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Copy only what the build needs; .dockerignore keeps tests, git history etc. out of the image.
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[metrics]"

# Run as an unprivileged user instead of root.
RUN useradd --create-home --uid 10001 healthcheck
USER healthcheck

ENTRYPOINT ["healthcheck"]
CMD ["--help"]
