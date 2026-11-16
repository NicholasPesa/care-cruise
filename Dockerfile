# Local Compose image: build the frontend assets, then run Django's development server.
FROM node:22-alpine AS assets
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY templates/ /build/templates/
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential default-libmysqlclient-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.lock.txt .
RUN python -m pip install --no-cache-dir -r requirements.lock.txt
COPY . .
COPY --from=assets /build/static/dist ./static/dist
CMD ["sh", "scripts/start_container.sh"]
