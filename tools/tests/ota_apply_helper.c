/* Host-only test helper: apply an OTA tar with the provisioned trust anchors. */
#include <stdio.h>
#include "ota_util.h"

int main(int argc, char **argv) {
    char message[256];
    int rc;
    if (argc != 3) return 2;
    message[0] = '\0';
    rc = ota_apply_tar(argv[1], argv[2], message, sizeof(message));
    if (rc != 0) {
        fprintf(stderr, "ota_apply_tar failed rc=%d: %s\n", rc, message);
        return 1;
    }
    return 0;
}
