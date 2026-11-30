# Imagem de produção do backend + interface web.
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run typecheck && node build.mjs --out /out/frontend

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ADRADAR_ENV=production ADRADAR_FRONTEND_DIST=/app/build/frontend ADRADAR_DB_PATH=/data/adradar.db
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY database/ database/
COPY --from=web /out/frontend build/frontend
RUN useradd -r -u 10001 adradar && mkdir -p /data && chown adradar /data
USER adradar
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/health')"
CMD ["python", "backend/run.py", "--host", "0.0.0.0", "--port", "8765"]
