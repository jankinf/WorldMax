# API-only command-line runner. Mount .env read-only at runtime.
FROM node:22-bookworm-slim AS coder
RUN npm install --prefix /opt/coder --no-audit --no-fund @github/copilot@1.0.125

FROM python:3.12-slim-trixie
COPY --from=coder /usr/local/bin/node /usr/local/bin/node
COPY --from=coder /opt/coder /opt/coder
RUN apt-get update && apt-get install -y --no-install-recommends \
      chromium ffmpeg fonts-noto-cjk git libstdc++6 ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.12.9 \
    && useradd --create-home --uid 10001 worldmax
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
COPY agents/ agents/
COPY core/ core/
COPY vendor/ vendor/
COPY LICENSES/ LICENSES/
COPY worldmax LICENSE THIRD_PARTY_NOTICES.md ./
RUN install -d -o worldmax -g worldmax /app/outputs
ENV PATH="/app/.venv/bin:/opt/coder/node_modules/.bin:${PATH}" \
    WORLDMAX_CHROMIUM=/usr/bin/chromium \
    PYTHONDONTWRITEBYTECODE=1
USER worldmax
ENTRYPOINT ["./worldmax"]
CMD ["--help"]
