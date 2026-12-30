# CloudTouareg agent source

This directory builds the independent QNX ARMv7 uploader for the cloud product.
It is no longer named or packaged as a VoiceClimate probe.

## Inputs and outputs

- `agent.c`: read-only uploader; reads only `/tmp/cloudtouareg_snapshot.json`;
- `agent.conf.example`: configuration template (real config is generated, never committed);
- `ca-bundle.pem`: explicit CA trust anchors installed with the agent; TLS chain
  and hostname verification are mandatory (`MBEDTLS_SSL_VERIFY_REQUIRED`);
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
  --claim-code <one-time-code>
```

The generated file contains the HTTPS origin, CA path, local snapshot path,
upload cadence and egress interface. A supplied claim code is exchanged once
for a per-device token on first start; the token is stored at `token_file`
(mode 600). Existing deployments may still supply `--device-token`.

## Enrollment and TLS

- The agent never accepts plaintext HTTP. It verifies the server certificate
  chain, validity time and hostname against the installed CA bundle.
- `claim_code` is single-use and short-lived. The returned token is written to
  `device.token` atomically and is never logged. A revoked token is not
  resurrected by a restart; an owner must issue a new claim code.
- The CA bundle is vendored from certifi 2025.10.05 with its MPL-2.0 license;
  see `docs/licenses/THIRD_PARTY_NOTICES.md` and `certifi_LICENSE.txt`.

## OTA execution

The agent compiles the independent updater headers from `edge/updater/`. It
polls `/api/v1/device/ota/command`, reports its own and collector versions,
and refuses an update unless the local snapshot says parked and speed is 0.
The network child runs as `run_uid`; a root parent supervisor with no network
code performs the signed updater apply and writes the two version sidecars.
Only `cloudtouareg-agent` and `CloudTouaregSense.jar` can be replaced.

The default build has both trust-anchor slots inactive. A release build must be
supplied a generated public-key header:

```sh
python3 tools/ota_release.py keygen --private-key /secure/ota-key.pem
python3 tools/ota_release.py public-header \
  --public-key <hex> --out /secure/ota_pubkey_provisioned.h
python3 edge/cloudagent/build.py --ota-pubkey-header /secure/ota_pubkey_provisioned.h
```

Private keys stay outside the repository. `--require-ota-key` refuses to build
a release without one. See `edge/updater/README.md` and `tools/ota_release.py`.
