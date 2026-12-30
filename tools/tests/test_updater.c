/*
 * Host tests for the independent CloudTouareg updater engine.
 * It may only replace cloudtouareg-agent and CloudTouaregSense.jar, must require
 * a trusted Ed25519 signature, and must keep its transaction state inside
 * cloudtouareg/.update.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "edge/updater/ota_util.h"

static void unhex(const char *h, uint8_t *out, size_t n) {
    for (size_t i = 0; i < n; i++) {
        unsigned v = 0;
        assert(sscanf(h + i * 2, "%2x", &v) == 1);
        out[i] = (uint8_t)v;
    }
}

static void mkdir_p(const char *path) {
    char tmp[512];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = '\0';
            mkdir(tmp, 0755);
            *p = '/';
        }
    }
    mkdir(tmp, 0755);
}

static void write_file_str(const char *path, const char *data, size_t len) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    assert(fd >= 0);
    assert(write(fd, data, len) == (ssize_t)len);
    close(fd);
}

static void read_file_str(const char *path, char *out, size_t cap) {
    int fd = open(path, O_RDONLY);
    assert(fd >= 0);
    ssize_t n = read(fd, out, cap - 1);
    assert(n >= 0);
    out[n] = '\0';
    close(fd);
}

static void tar_append_entry(int fd, const char *name, char typeflag, const void *data, size_t len) {
    uint8_t hdr[512];
    memset(hdr, 0, sizeof(hdr));
    snprintf((char *)hdr, 100, "%s", name);
    snprintf((char *)hdr + 100, 8, "%07o", 0644);
    snprintf((char *)hdr + 108, 8, "%07o", 0);
    snprintf((char *)hdr + 116, 8, "%07o", 0);
    snprintf((char *)hdr + 124, 12, "%011lo", (unsigned long)len);
    snprintf((char *)hdr + 136, 12, "%011lo", 1700000000UL);
    memset(hdr + 148, ' ', 8);
    hdr[156] = (uint8_t)typeflag;
    memcpy(hdr + 257, "ustar", 6);
    memcpy(hdr + 263, "00", 2);
    size_t sum = 0;
    for (int i = 0; i < 512; i++) sum += hdr[i];
    snprintf((char *)hdr + 148, 8, "%06lo", (unsigned long)sum);
    hdr[155] = ' ';
    assert(write(fd, hdr, 512) == 512);
    if (len > 0) {
        assert(write(fd, data, len) == (ssize_t)len);
        size_t pad = (512 - (len & 511u)) & 511u;
        if (pad > 0) {
            uint8_t z[512];
            memset(z, 0, pad);
            assert(write(fd, z, pad) == (ssize_t)pad);
        }
    }
}

static void tar_finish(int fd) {
    uint8_t z[1024];
    memset(z, 0, sizeof(z));
    assert(write(fd, z, sizeof(z)) == (ssize_t)sizeof(z));
}

static const char *PAYLOAD_AGENT = "CLOUDTOUAREG_AGENT_NEW_V1";
static const char *PAYLOAD_SENSE = "CLOUDTOUAREG_SENSE_NEW_V1";
static const char *PAYLOAD_VER = "v1.0.0-test\n";
static const char *MANIFEST =
    "0e3add8e3c94bd996edfaa5017932ba99519bc21d7aa4020f0e932f9f3fa60ef  cloudtouareg-agent\n"
    "4163ab7b46ce18ccf54f51dae2d7c835d7668f5776e32b60860bb011e2f74d7e  CloudTouaregSense.jar\n"
    "f24b67a0f575c7001fa068caf2d74b48da1d0ebbec9b2045a088884c50c4518a  version.txt\n";
static const char *SIGNATURE =
    "c618244ef9f9c73ea0b26833b914383b5007a4eef2cafcdc0c14dd1e39956ceb"
    "999d121e5fb29b24c996596d708dbbe6c16248f72fdef76a4d6c769948c7480b\n";
static const char *TEST_PK_HEX =
    "d04ab232742bb4ab3a1368bd4615e4e6d0224ab71a016baf8520a332c9778737";

struct fixture {
    char root[256];
    char app_dir[400];
    char jar_dir[400];
    char agent[448];
    char sense[448];
    char version[448];
    char state[448];
};

static void setup_installed(struct fixture *f, const char *family) {
    snprintf(f->root, sizeof(f->root), "/tmp/touareg_ct_%s_XXXXXX", family);
    assert(mkdtemp(f->root) != NULL);
    snprintf(f->app_dir, sizeof(f->app_dir), "%s/eso/bin/apps/cloudtouareg", f->root);
    snprintf(f->jar_dir, sizeof(f->jar_dir), "%s/eso/hmi/lsd/jars", f->root);
    mkdir_p(f->app_dir);
    mkdir_p(f->jar_dir);
    snprintf(f->agent, sizeof(f->agent), "%s/cloudtouareg-agent", f->app_dir);
    snprintf(f->sense, sizeof(f->sense), "%s/CloudTouaregSense.jar", f->jar_dir);
    snprintf(f->version, sizeof(f->version), "%s/ota_version", f->app_dir);
    snprintf(f->state, sizeof(f->state), "%s/.update", f->app_dir);
    write_file_str(f->agent, "OLD_AGENT", strlen("OLD_AGENT"));
    write_file_str(f->sense, "OLD_SENSE", strlen("OLD_SENSE"));
    write_file_str(f->version, "v0.9.0", strlen("v0.9.0"));
}

static void make_package(const char *path, int with_sig, int tamper, int old_name) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    assert(fd >= 0);
    if (old_name) {
        tar_append_entry(fd, "touareg_netd", '0', "OLD_MODULE", 10);
    } else {
        tar_append_entry(fd, "cloudtouareg-agent", '0',
                         tamper ? "EVIL_AGENT" : PAYLOAD_AGENT,
                         tamper ? 10 : strlen(PAYLOAD_AGENT));
        tar_append_entry(fd, "CloudTouaregSense.jar", '0', PAYLOAD_SENSE, strlen(PAYLOAD_SENSE));
    }
    tar_append_entry(fd, "version.txt", '0', PAYLOAD_VER, strlen(PAYLOAD_VER));
    tar_append_entry(fd, "manifest.sha256", '0', MANIFEST, strlen(MANIFEST));
    if (with_sig) tar_append_entry(fd, "manifest.sha256.sig", '0', SIGNATURE, strlen(SIGNATURE));
    tar_finish(fd);
    close(fd);
}

static void cleanup(const char *root) {
    char cmd[512];
    snprintf(cmd, sizeof(cmd), "rm -rf %s", root);
    if (system(cmd) != 0) {}
}

static void test_crypto_vectors(void) {
    uint8_t pk[32], sig[64];
    unhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", pk, 32);
    unhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
          "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b", sig, 64);
    assert(t_ed25519_verify(sig, (const uint8_t *)"", 0, pk) == 0);
    sig[10] ^= 1;
    assert(t_ed25519_verify(sig, (const uint8_t *)"", 0, pk) != 0);
}

static void test_trust_anchors_are_empty_and_product_owned(void) {
    assert(OTA_PUBKEY_SLOT_COUNT == 2);
    for (int i = 0; i < OTA_PUBKEY_SLOT_COUNT; i++) {
        assert(OTA_TRUSTED_PUBKEYS[i].active == 0);
        for (int j = 0; j < 32; j++) assert(OTA_TRUSTED_PUBKEYS[i].pubkey[j] == 0);
    }
}

static void test_apply_rollback_and_state_isolation(void) {
    struct fixture f;
    setup_installed(&f, "apply");
    uint8_t test_pk[32];
    unhex(TEST_PK_HEX, test_pk, 32);

    /* Foreign modules and the old project's state must remain untouched. */
    char hud[448], voice[448], old_pending[448], old_backup[448], old_stage[448];
    snprintf(hud, sizeof(hud), "%s/VWClusterNav_v6.jar", f.jar_dir);
    snprintf(voice, sizeof(voice), "%s/VWVoiceClimate.jar", f.jar_dir);
    write_file_str(hud, "HUD", 3);
    write_file_str(voice, "SIRI", 4);
    char apps_dir[400];
    snprintf(apps_dir, sizeof(apps_dir), "%s/eso/bin/apps", f.root);
    snprintf(old_pending, sizeof(old_pending), "%s/.ota_pending", apps_dir);
    snprintf(old_backup, sizeof(old_backup), "%s/.ota_backup", apps_dir);
    snprintf(old_stage, sizeof(old_stage), "%s/.ota_stage", apps_dir);
    write_file_str(old_pending, "OLD_PENDING", 11);

    char tar[448], msg[256], buf[128];
    snprintf(tar, sizeof(tar), "%s/pkg.tar", f.root);
    make_package(tar, 1, 0, 0);
    assert(ota_apply_tar_with_key(f.root, tar, test_pk, msg, sizeof(msg)) == 0);
    read_file_str(f.agent, buf, sizeof(buf));
    assert(strcmp(buf, PAYLOAD_AGENT) == 0);
    read_file_str(f.sense, buf, sizeof(buf));
    assert(strcmp(buf, PAYLOAD_SENSE) == 0);
    read_file_str(f.version, buf, sizeof(buf));
    assert(strcmp(buf, "v1.0.0-test") == 0);
    assert(access(f.state, F_OK) == 0);
    char backup[448];
    snprintf(backup, sizeof(backup), "%s/backup", f.state);
    assert(access(backup, F_OK) == 0);
    read_file_str(hud, buf,sizeof(buf)); assert(strcmp(buf,"HUD")==0);
    read_file_str(voice,buf,sizeof(buf)); assert(strcmp(buf,"SIRI")==0);
    read_file_str(old_pending,buf,sizeof(buf)); assert(strcmp(buf,"OLD_PENDING")==0);
    assert(access(old_backup, F_OK) != 0);
    assert(access(old_stage, F_OK) != 0);

    assert(ota_rollback_backup(f.root, msg, sizeof(msg)) == 0);
    read_file_str(f.agent, buf, sizeof(buf));
    assert(strcmp(buf, "OLD_AGENT") == 0);
    read_file_str(f.sense, buf, sizeof(buf));
    assert(strcmp(buf, "OLD_SENSE") == 0);
    read_file_str(f.version, buf, sizeof(buf));
    assert(strcmp(buf, "v0.9.0") == 0);
    cleanup(f.root);
}

static void test_unsigned_wrong_key_and_tamper_are_rejected(void) {
    struct fixture f;
    setup_installed(&f, "reject");
    uint8_t test_pk[32], wrong_pk[32];
    unhex(TEST_PK_HEX, test_pk, 32);
    memset(wrong_pk, 0x22, sizeof(wrong_pk));
    char tar[448], msg[256], buf[128];
    snprintf(tar, sizeof(tar), "%s/pkg.tar", f.root);

    make_package(tar, 0, 0, 0);
    assert(ota_apply_tar_with_key(f.root, tar, test_pk, msg, sizeof(msg)) == -21);
    read_file_str(f.agent, buf, sizeof(buf)); assert(strcmp(buf,"OLD_AGENT")==0);
    assert(access(f.state, F_OK) != 0);

    make_package(tar, 1, 0, 0);
    assert(ota_apply_tar_with_key(f.root, tar, wrong_pk, msg, sizeof(msg)) == -23);
    read_file_str(f.agent, buf, sizeof(buf)); assert(strcmp(buf,"OLD_AGENT")==0);
    assert(access(f.state, F_OK) != 0);

    make_package(tar, 1, 1, 0);
    assert(ota_apply_tar_with_key(f.root, tar, test_pk, msg, sizeof(msg)) == -18);
    read_file_str(f.agent, buf, sizeof(buf)); assert(strcmp(buf,"OLD_AGENT")==0);
    assert(access(f.state, F_OK) != 0);
    cleanup(f.root);
}

static void test_old_module_package_is_not_allowed(void) {
    struct fixture f;
    setup_installed(&f, "oldmodule");
    uint8_t test_pk[32];
    unhex(TEST_PK_HEX, test_pk, 32);
    char tar[448], msg[256], buf[128];
    snprintf(tar, sizeof(tar), "%s/pkg.tar", f.root);
    make_package(tar, 1, 0, 1);
    assert(ota_apply_tar_with_key(f.root, tar, test_pk, msg, sizeof(msg)) != 0);
    read_file_str(f.agent, buf, sizeof(buf)); assert(strcmp(buf,"OLD_AGENT")==0);
    cleanup(f.root);
}

static void test_missing_target_is_not_created(void) {
    char root[] = "/tmp/touareg_ct_missing_XXXXXX";
    assert(mkdtemp(root) != NULL);
    char app_dir[384], tar[448], msg[256];
    snprintf(app_dir, sizeof(app_dir), "%s/eso/bin/apps/cloudtouareg", root);
    mkdir_p(app_dir);
    snprintf(tar, sizeof(tar), "%s/pkg.tar", root);
    uint8_t test_pk[32];
    unhex(TEST_PK_HEX, test_pk, 32);
    make_package(tar, 1, 0, 0);
    assert(ota_apply_tar_with_key(root, tar, test_pk, msg, sizeof(msg)) == -24);
    char live[448];
    snprintf(live, sizeof(live), "%s/cloudtouareg-agent", app_dir);
    assert(access(live, F_OK) != 0);
    cleanup(root);
}

int main(void) {
    test_crypto_vectors();
    test_trust_anchors_are_empty_and_product_owned();
    test_apply_rollback_and_state_isolation();
    test_unsigned_wrong_key_and_tamper_are_rejected();
    test_old_module_package_is_not_allowed();
    test_missing_target_is_not_created();
    puts("test_updater: ALL PASSED");
    return 0;
}
