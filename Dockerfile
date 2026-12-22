FROM node:26-alpine AS interface
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY --from=interface /app/dist /app/frontend/dist
RUN useradd --no-create-home applicatif
USER applicatif
EXPOSE 8000
# Pour lancer plusieurs conteneurs, réglez PLUSIEURS_SERVEURS=true (voir README).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
