# CloudTouareg agent source

This directory builds the independent QNX ARMv7 uploader for the cloud product.
It is no longer named or packaged as a VoiceClimate probe.

## Inputs and outputs

- `agent.c`: read-only uploader; reads only `/tmp/cloudtouareg_snapshot.json`;
- `agent.conf.example`: configuration template (real config is generated, never committed);
- `aeabi_shim.h`: QNX 6.6 ARMv7 ABI helpers;
- `third_party/mbedtls`: TLS dependency and its license;
- `build.py`: reproducible build via the local `touareg-qnx-build:local` image,
  output `edge/packages/VW_CT/Update/cloudtouareg-agent`.

## Build

```sh
python3 edge/cloudagent/build.py
```

The script mounts this directory read-only, uses the installed QNX sysroot
(`/private/tmp/touareg-qnx65/sdp/target/qnx6` by default), and runs the QNX ABI
gate on the resulting binary.

## Configuration

Generate `edge/packages/VW_CT/Update/agent.conf` with:

```sh
python3 edge/installer/cloudagent_configure.py \
  --module-dir edge/packages/VW_CT \
  --url https://cloud.example.com \
  --device-token <device-token>
```

The generated file contains only the new agent fields: HTTPS origin/token,
`local_snapshot_file=/tmp/cloudtouareg_snapshot.json`, and the device's upload
cadence and egress interface. It has no VoiceClimate host/port fields and no
hard-coded old domain.

## Known security follow-up

The migration baseline keeps the old TLS setup (`MBEDTLS_SSL_VERIFY_NONE`).
Server certificate verification must be implemented before a production SaaS
release; this is tracked for the security milestone and is not required for the
M2 runtime-dependency cleanup.
