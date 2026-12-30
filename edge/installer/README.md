# Edge installer and provisioning tools

This directory contains independent provisioning tools for the cloud product.
It does not contain the old HUD/instrument/configurator application.

## `cloudagent_configure.py`

Writes `agent.conf` into `VW_CT/Update`:

- validates an HTTPS origin, port, host and device token;
- writes only the new agent fields (`cloud_host`, `cloud_port`, `use_tls=1`,
  `local_snapshot_file=/tmp/cloudtouareg_snapshot.json`, `bind_interface=ecm1`);
- sets file mode to 600 and never prints the token.

It replaces the old `cloud.go` configurator code and its HUD-coupled mutual
exclusion rules. The old files remain in the full-history `legacy/upstream-full`
branch but are no longer part of the product tree.

## `build_usb.py`

Builds a new USB directory containing only:

- `edge/packages/base` (`Data`, `Meta`, `Logs`, `Mods`, `smartphone_env.awk`);
- `VW_CT` and `VW_CTS` modules;
- generated `VW_CT/Update/agent.conf`;
- license and third-party notice copies.

It refuses a non-empty output directory and never prints the device token.

## Tests

```sh
python3 -m pytest -q edge/installer/tests
```
