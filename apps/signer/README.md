# OTA signing service

Run this service as a separate process/container from the cloud API. It loads
an Ed25519 private key from `SIGNER_KEY_FILE`, requires a distinct
`SIGNER_API_TOKEN` of at least 32 characters, and returns only a signed OTA tar.
It never returns, logs, or persists the private key.

```sh
SIGNER_API_TOKEN="$(openssl rand -hex 32)" \
SIGNER_KEY_FILE=/run/secrets/ota_signing_key \
uvicorn main:app --factory --host 127.0.0.1 --port 8789 --no-access-log
```

The key must be a passwordless PKCS#8 PEM Ed25519 key generated outside the
repository, for example with `tools/ota_release.py keygen`. Put the matching
public key into the cloud API's `OTA_PUBLIC_KEYS` and the GitHub Actions
secret/variable configuration described in `docs/architecture/admin-release.md`.

The service is intended for a private network or loopback port. Do not publish
it directly to the internet; if a remote self-hosted runner must reach it,
terminate TLS in front of it and restrict access to the runner and API.
