/*
 * SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
 * Copyright (c) 2026 a78c7 (https://github.com/a78c7/touareg-cn-carplay-mods)
 * Licensed under PolyForm Noncommercial License 1.0.0 + LICENSE.ADDITIONAL-TERMS.md
 *
 * ota_pubkey.h — CloudTouareg signing trust anchors (dual-slot rotation).
 *
 * The private key is kept outside this repository and is never committed.
 * The migration baseline deliberately ships with BOTH slots inactive/zero.
 * A release build must provision the product's own public key (or keys) from
 * its release pipeline before the updater can accept a package. The old
 * project's public key is not trusted by this product.
 */
#ifndef CLOUDTOUAREG_OTA_PUBKEY_H
#define CLOUDTOUAREG_OTA_PUBKEY_H

#include <stdint.h>

#if defined(__GNUC__) || defined(__clang__)
#define OTA_MAYBE_UNUSED __attribute__((unused))
#else
#define OTA_MAYBE_UNUSED
#endif

typedef struct {
    uint32_t key_id;
    int      active;
    uint8_t  pubkey[32];
} ota_pubkey_slot_t;

#define OTA_PUBKEY_SLOT_COUNT 2

#ifdef CLOUDTOUAREG_OTA_PUBKEY_HEADER
/* Release builds pass the path of a generated, private-key-free header. */
#include CLOUDTOUAREG_OTA_PUBKEY_HEADER
#else
OTA_MAYBE_UNUSED static const ota_pubkey_slot_t OTA_TRUSTED_PUBKEYS[OTA_PUBKEY_SLOT_COUNT] = {
    {
        1u, 0,
        { 0 } /* provision the product's primary Ed25519 public key and set active=1 */
    },
    {
        2u, 0,
        { 0 } /* optional cold-rotation slot; stays inactive until provisioned */
    }
};
#endif

#endif /* CLOUDTOUAREG_OTA_PUBKEY_H */
