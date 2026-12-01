# One container = website + API on one address.
#   docker build -t nagar-seva .                       (light: TF-IDF text model, photos stored but not analysed)
#   docker build -t nagar-seva --build-arg WITH_AI=1 .  (adds torch/transformers: needs ~3 GB RAM and the MuRIL folder)
#   docker run -p 8000:8000 --env-file .env nagar-seva

# ---- 1) build the React website
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV VITE_API_URL=""
RUN npm run build

# ---- 2) the API, serving the built website
FROM python:3.11-slim
ARG WITH_AI=0
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements-deploy.txt requirements-ai.txt ./
RUN pip install -r requirements-deploy.txt \
 && if [ "$WITH_AI" = "1" ]; then pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu && pip install transformers; fi
COPY backend/ ./backend/
COPY ml/models/ ./ml/models/
COPY --from=web /web/dist ./frontend/dist
ENV TEXT_MODEL=tfidf IMAGE_MODEL=off UPLOAD_DIR=/app/backend/uploads
RUN mkdir -p /app/backend/uploads
EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
