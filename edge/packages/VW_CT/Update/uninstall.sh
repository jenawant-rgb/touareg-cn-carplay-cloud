#!/bin/ksh
# CloudTouareg agent uninstall: removes only its own app dir, boot entry,
# config, logs, RAM files and own spool. Other modules stay untouched.

export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/mnt/app/armle/sbin:/mnt/app/armle/usr/sbin:/mnt/app/armle/bin:/mnt/app/armle/usr/bin:$PATH
APP_ROOT=${CT_APP_ROOT:-/mnt/app}
OTA_ROOT=${CT_OTA_ROOT:-/mnt/ota}
D="$APP_ROOT/eso/bin/apps/cloudtouareg"
PD="$OTA_ROOT/modkit/Mods/VW_CT"

echo "=== CloudTouareg agent uninstall ==="
slay -f cloudtouareg-agent 2>/dev/null

if [ "$APP_ROOT" = "/mnt/app" ] && [ ! -d "$APP_ROOT/eso" ]; then
    mount -t qnx6 /dev/mnanda0t177.1 /mnt/app || {
        echo "ERROR: cannot mount app"; exit 1
    }
fi
[ -d "$APP_ROOT/eso/bin" ] || { echo "ERROR: app unavailable"; exit 1; }
if [ ! -w "$APP_ROOT" ]; then
    if [ "$APP_ROOT" = "/mnt/app" ]; then
        mount -uw /mnt/app || { echo "ERROR: agent app write failed"; exit 1; }
    else
        echo "ERROR: test app root is not writable: $APP_ROOT"; exit 1
    fi
fi

rm -rf "$D" || { echo "ERROR: agent remove failed"; exit 1; }

if [ "$OTA_ROOT" = "/mnt/ota" ]; then
    [ -d "$OTA_ROOT" ] || mount -t qnx6 /dev/mnanda0t177.16 "$OTA_ROOT" 2>/dev/null
    mount -uw "$OTA_ROOT" 2>/dev/null || true
fi
rm -rf "$PD" 2>/dev/null || true

rm -f /tmp/cloudtouareg_agent.log /tmp/cloudtouareg_agent_ecm1.conf 2>/dev/null || true
# Only the agent's own spool directories / files (never another module's logs).
for _m in /fs/sda0 /fs/sdb0 /fs/usb0_0 /fs/usb1_0; do
    rm -rf "$_m/cloudtouareg_spool" 2>/dev/null || true
done
rm -f /tmp/cloudtouareg_*.json 2>/dev/null || true

sync
echo "=== CloudTouareg agent uninstall done ==="
