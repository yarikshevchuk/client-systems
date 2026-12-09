FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
# Дедлайни зберігаються як місцевий час, тож сервер має жити в тому ж поясі, що й університет
ENV TZ=Europe/Kyiv PGTZ=Europe/Kyiv
RUN apt-get update && apt-get install -y --no-install-recommends nginx tzdata && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Модель пошуку за змістом (RAG) кладемо в образ, щоб сервер не завантажував її при старті
ENV FASTEMBED_CACHE_PATH=/app/.models
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', cache_dir='/app/.models')"
COPY backend/ .
COPY --from=frontend /frontend/dist /usr/share/nginx/html
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["sh", "-c", "nginx && exec uvicorn main:app --host 127.0.0.1 --port 8000"]
