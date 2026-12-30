#!/bin/ksh
# CloudTouareg agent install. Installs one read-only uploader binary and its
# own config; it does not modify another module, OSGi registry, network or
# boot policy.

export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/mnt/app/armle/sbin:/mnt/app/armle/usr/sbin:/mnt/app/armle/bin:/mnt/app/armle/usr/bin:$PATH
APP_ROOT=${CT_APP_ROOT:-/mnt/app}
OTA_ROOT=${CT_OTA_ROOT:-/mnt/ota}
D="$APP_ROOT/eso/bin/apps/cloudtouareg"

echo "=== CloudTouareg agent install ($RELEASE_VERSION) ==="
[ -n "$MOD_PATH" ] || { echo "ERROR: MOD_PATH is not set"; exit 1; }
[ -f "$MOD_PATH/cloudtouareg-agent" ] || { echo "ERROR: cloudtouareg-agent missing"; exit 1; }
[ -f "$MOD_PATH/agent.conf" ] || { echo "ERROR: agent.conf missing"; exit 1; }
[ -s "$MOD_PATH/ca-bundle.pem" ] || { echo "ERROR: ca-bundle.pem missing"; exit 1; }
[ -s "$MOD_PATH/agent.version" ] || { echo "ERROR: agent.version missing"; exit 1; }

if [ "$APP_ROOT" = "/mnt/app" ] && [ ! -d "$APP_ROOT/eso" ]; then
    mount -t qnx6 /dev/mnanda0t177.1 /mnt/app || {
        echo "ERROR: cannot mount app; skipping USB changes"; exit 1
    }
fi
[ -d "$APP_ROOT/eso/bin" ] && [ -x "$APP_ROOT/eso/bin" ] || {
    echo "ERROR: app unavailable; skipping USB changes"; exit 1
}

if [ ! -w "$APP_ROOT" ]; then
    if [ "$APP_ROOT" = "/mnt/app" ]; then
        mount -uw /mnt/app || { echo "ERROR: agent app write failed"; exit 1; }
    else
        echo "ERROR: test app root is not writable: $APP_ROOT"; exit 1
    fi
fi

mkdir -p "$D" || { echo "ERROR: agent app dir failed"; exit 1; }
chmod 700 "$D" || { echo "ERROR: agent app dir failed"; exit 1; }

cp "$MOD_PATH/cloudtouareg-agent" "$D/cloudtouareg-agent.ctnew" && \
    chmod 755 "$D/cloudtouareg-agent.ctnew" && \
    mv -f "$D/cloudtouareg-agent.ctnew" "$D/cloudtouareg-agent" || {
    echo "ERROR: agent binary install failed"
    rm -f "$D/cloudtouareg-agent.ctnew"
    exit 1
}

cp "$MOD_PATH/agent.conf" "$D/agent.conf.ctnew" && \
    chmod 600 "$D/agent.conf.ctnew" && \
    mv -f "$D/agent.conf.ctnew" "$D/agent.conf" || {
    echo "ERROR: agent config install failed"
    rm -f "$D/agent.conf.ctnew"
    exit 1
}

cp "$MOD_PATH/ca-bundle.pem" "$D/ca-bundle.pem.ctnew" && \
    chmod 644 "$D/ca-bundle.pem.ctnew" && \
    mv -f "$D/ca-bundle.pem.ctnew" "$D/ca-bundle.pem" || {
    echo "ERROR: agent CA bundle install failed"
    rm -f "$D/ca-bundle.pem.ctnew"
    exit 1
}

cp "$MOD_PATH/agent.version" "$D/agent.version.ctnew" && \
    chmod 644 "$D/agent.version.ctnew" && \
    mv -f "$D/agent.version.ctnew" "$D/agent.version" || {
    echo "ERROR: agent version install failed"
    rm -f "$D/agent.version.ctnew"
    exit 1
}

# ModKit copies the Persist tree for selected modules. Also write our short
# module name explicitly so the next boot has a hook even on older ModKit
# layouts; only our own module directory is touched.
_pd="$OTA_ROOT/modkit/Mods/VW_CT/Persist"
_ps="${MOD_PATH%/*}/Persist/install.sh"
if [ -f "$_ps" ]; then
    mkdir -p "$_pd" || { echo "ERROR: agent persist dir failed"; exit 1; }
    cp -f "$_ps" "$_pd/install.sh" || { echo "ERROR: agent persist copy failed"; exit 1; }
    chmod 755 "$_pd/install.sh" 2>/dev/null || true
else
    echo "WARN: agent Persist/install.sh source missing ($_ps)"
fi

sync
echo "=== CloudTouareg agent install done ==="
