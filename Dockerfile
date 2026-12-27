FROM node:22-bookworm-slim AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm install --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/starter
COPY starter/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY starter/ ./
COPY deploy/ ../deploy/
COPY contracts/ ../contracts/
COPY --from=ui /ui/dist ../web/dist/
RUN mkdir -p /app/private /app/keys && chown 10001:10001 /app/private /app/keys && \
    python -m compileall -q . ../deploy && \
    FC_ENV=test FC_SECRET=build-only python manage.py makemigrations control --noinput && \
    cp guard.py control/migrations/0002_guard.py && \
    FC_ENV=test FC_SECRET=build-only python manage.py check
USER 10001:10001
CMD ["gunicorn","--bind","0.0.0.0:3100","--workers","3","--timeout","75","wsgi:application"]
