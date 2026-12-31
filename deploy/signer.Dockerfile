FROM python:3.13-slim-bookworm
WORKDIR /app
COPY apps/signer/requirements.txt apps/signer/requirements.txt
RUN pip install --no-cache-dir -r apps/signer/requirements.txt
COPY apps/signer/ apps/signer/
COPY tools/ota_release.py tools/ota_release.py
WORKDIR /app/apps/signer
USER 10001:10001
CMD ["uvicorn","main:app","--factory","--host","0.0.0.0","--port","8789","--no-access-log"]
