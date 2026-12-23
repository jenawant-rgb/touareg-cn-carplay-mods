FROM node:22-bookworm-slim AS web
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build

FROM python:3.13-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/*.py backend/
COPY --from=web /app/dist frontend/dist
USER 10001:10001
CMD ["uvicorn","backend.main:app","--factory","--host","0.0.0.0","--port","8787","--no-access-log"]
