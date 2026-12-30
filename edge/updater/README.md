# CloudTouareg updater engine

The independent updater core is being extracted from the original project's
`touareg_netd` headers. The current files are:

- `ota_util.h`: SHA-256, allowlisted TAR parsing, Ed25519 verification, atomic
  install/backup/rollback with its own transaction directory;
- `ed25519_verify.h`: pure-C RFC 8032 verifier (third-party/original notice kept);
- `ota_pubkey.h`: product-owned dual-slot public-key table. **Both slots are
  inactive/zero in the migration baseline**; a release pipeline must provision
  its own product public key(s) before any package can be accepted. The old
  project's public key is not present.
- `ota_plan.h` (old local-console update planner) is not part of the product.
  The cloud agent will implement the plan/eligibility step when the update
  command transport is added.

## Product boundaries

- Allowlist contains only `cloudtouareg-agent` and `CloudTouaregSense.jar`.
- Packages must contain a trusted Ed25519 signature; the old
  `allow_unsigned_ota` development bypass was removed.
- Transaction state lives under
  `/mnt/app/eso/bin/apps/cloudtouareg/.update/` (`pending`, `stage`, `backup`,
  `undo`), and the version file is
  `/mnt/app/eso/bin/apps/cloudtouareg/ota_version`. It never reads/writes the
  old global `/mnt/app/eso/bin/apps/.ota_*` entries or the old
  `wifi_dev/ota_version`.
- Old HUD/Siri voice-pair checks, popup-specific gating and HUD retired-flag
  cleanup were removed.
- The engine does not mount filesystems, reboot, poll the network, or decide
  when the vehicle is parked. Those remain the caller's responsibility.

## Verify

```sh
cc -std=c99 -Wall -Wextra -Werror -I. tools/tests/test_updater.c \
  -o /tmp/test_updater && /tmp/test_updater
```

The test covers signature rejection, wrong keys, tampered payloads, old-module
packages, install, rollback, own-state paths and preservation of foreign
HUD/Siri files.
