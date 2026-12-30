#!/bin/ksh
# CloudTouareg agent boot hook (ModKit Persist). Starts one read-only uploader
# in RAM only. It does not change network, firewall, package slots or sleep
# policy, and it never reads any other module's logs or state.

export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/mnt/app/armle/sbin:/mnt/app/armle/usr/sbin:/mnt/app/armle/bin:/mnt/app/armle/usr/bin:$PATH
D=/mnt/app/eso/bin/apps/cloudtouareg
LOG=/tmp/cloudtouareg_agent.log

[ -x "$D/cloudtouareg-agent" ] || exit 0
[ -f "$D/agent.conf" ] || exit 0
[ -e "$D/disable" ] && exit 0

if pidin arg 2>/dev/null | grep -q "[c]loudtouareg-agent"; then
    exit 0
fi

# Never block the ModKit boot pass. The ecm1 address may not be available yet;
# wait for it and start the agent asynchronously so other modules are not
# delayed by this product.
(
    trap "" HUP
    _e1=""
    _i=0
    while [ $_i -lt 60 ]; do
        _e1=$(ifconfig ecm1 2>/dev/null | awk '/inet / && !/inet6/ {print $2; exit}')
        [ -n "$_e1" ] && [ "$_e1" != "0.0.0.0" ] && break
        sleep 3
        _i=$((_i+1))
    done

    _CFG="$D/agent.conf"
    if [ -n "$_e1" ] && [ "$_e1" != "0.0.0.0" ]; then
        sed 's/^run_uid=.*/run_uid=1065/' "$D/agent.conf" > /tmp/cloudtouareg_agent_ecm1.conf
        echo "bind_source=$_e1" >> /tmp/cloudtouareg_agent_ecm1.conf
        echo "bind_interface=ecm1" >> /tmp/cloudtouareg_agent_ecm1.conf
        _CFG=/tmp/cloudtouareg_agent_ecm1.conf
        echo "ecm1 egress config ready: bind_source=$_e1" >> "$LOG"
    else
        echo "ecm1 IPv4 missing; starting without ecm1 binding" >> "$LOG"
    fi

    echo "cloudtouareg-agent guard starting" >> "$LOG"
    ( trap "" HUP; exec "$D/cloudtouareg-agent" "$_CFG" >> "$LOG" 2>&1 ) </dev/null &
) </dev/null >/dev/null 2>&1 &

exit 0
