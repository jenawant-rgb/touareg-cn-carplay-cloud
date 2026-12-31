FROM node:22-bookworm-slim AS web
WORKDIR /app/apps/web
COPY apps/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ .
RUN npm run build

FROM python:3.13-slim-bookworm
WORKDIR /app
COPY apps/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY apps/api/backend/ apps/api/backend/
COPY apps/worker/worker.py apps/worker/worker.py
COPY apps/admin/ apps/admin/
COPY edge/installer/build_usb.py edge/installer/build_usb.py
COPY edge/installer/cloudagent_configure.py edge/installer/cloudagent_configure.py
COPY edge/packages/ edge/packages/
COPY docs/licenses/ docs/licenses/
COPY LICENSE LICENSE
COPY --from=web /app/apps/web/dist/ apps/web/dist/
WORKDIR /app/apps/api
USER 10001:10001
CMD ["uvicorn","backend.main:app","--factory","--host","0.0.0.0","--port","8787","--no-access-log"]
