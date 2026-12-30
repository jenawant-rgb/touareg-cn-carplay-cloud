# Edge installer and provisioning tools

This directory contains independent provisioning tools for the cloud product.
It does not contain the old HUD/instrument/configurator application.

## `cloudagent_configure.py`

Writes `agent.conf` into `VW_CT/Update`:

- validates an HTTPS origin, port, host, device token or one-time claim code,
  device name and CA path;
- writes the TLS CA path, token/claim bootstrap fields, token/version sidecar
  paths, snapshot path, upload cadence and egress interface;
- sets file mode to 600 and never prints the token or claim code.

It replaces the old `cloud.go` configurator code and its HUD-coupled mutual
exclusion rules. The old files remain in the full-history `legacy/upstream-full`
branch but are no longer part of the product tree.

## `build_usb.py`

Builds a new USB directory containing only:

- `edge/packages/base` (`Data`, `Meta`, `Logs`, `Mods`, `smartphone_env.awk`);
- `VW_CT` and `VW_CTS` modules;
- generated `VW_CT/Update/agent.conf` (either an existing device token or a
  one-time claim code);
- license and third-party notice copies.

It refuses a non-empty output directory and never prints the device token or
claim code. The agent exchanges a claim code on first start and persists the
returned per-device token in its own `device.token` file (mode 600).

## Tests

```sh
python3 -m pytest -q edge/installer/tests
```
