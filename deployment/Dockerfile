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
COPY deployment/entrypoint.py deployment/entrypoint.py
COPY --from=web /out/frontend build/frontend
# central privada do proprietário: fora da pasta pública, entregue só pelo backend ao dono autenticado
COPY --from=web /out/private build/private
RUN useradd -r -u 10001 adradar && mkdir -p /data && chown adradar /data
# Sem "USER": o entrypoint ajusta o dono de /data (disco persistente montado como root em
# Railway/Render) e troca para o usuário adradar (uid 10001) antes de iniciar o serviço.
# Sem instrução de volume aqui: o Railway a recusa; o disco é anexado pela plataforma ou
# pelo docker-compose.yml.
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/api/health' % (os.environ.get('PORT') or '8765'))"
ENTRYPOINT ["python", "/app/deployment/entrypoint.py"]
# porta: variável PORT (definida pela hospedagem) ou 8765
CMD ["python", "backend/run.py", "--host", "0.0.0.0"]
