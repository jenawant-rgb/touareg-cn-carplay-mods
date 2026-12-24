#!/bin/ksh
# VW_CloudProbe boot hook (ModKit Persist). Starts one read-only probe in RAM
# only. It does not make any network settings, firewall rules or sleep changes.

export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/mnt/app/armle/sbin:/mnt/app/armle/usr/sbin:/mnt/app/armle/bin:/mnt/app/armle/usr/bin:$PATH
D=/mnt/app/eso/bin/apps/cloudprobe
LOG=/tmp/cloudprobe.log
DIAG=/mnt/ota/modkit/Logs

# Record once-per-boot state to the persisted ModKit log directory. The next
# U-disk update copies it to Logs/cloudprobe_after.txt for inspection.
{
    echo "=== cloudprobe guard entered ==="
    id 2>&1
    ls -ld "$D" 2>&1
    ls -l "$D/cloudprobe" "$D/probe.conf" 2>&1
} >> "$DIAG/cloudprobe_guard.txt" 2>&1

(
    trap "" HUP
    sleep 90
    {
        echo "=== after 90 seconds ==="
        echo "--- pidin arg ---"
        pidin arg 2>&1 | grep -E "cloudprobe|VW_CP"
        echo "--- cloudprobe.log ---"
        cat /tmp/cloudprobe.log 2>&1
        echo "--- ifconfig -a ---"
        ifconfig -a 2>&1
        echo "--- resolv.conf ---"
        cat /etc/resolv.conf 2>&1
        echo "--- netstat -rn ---"
        netstat -rn 2>&1
        echo "--- pfctl -sr ---"
        pfctl -sr 2>&1
        echo "--- /etc/pf.ecm0.conf ---"
        cat /etc/pf.ecm0.conf 2>&1
        echo "--- pfctl -a mmi_data -sr ---"
        pfctl -a mmi_data -sr 2>&1
        echo "--- pfctl -a mmi_post -sr ---"
        pfctl -a mmi_post -sr 2>&1
        echo "--- pfctl -a dns_data -sr ---"
        pfctl -a dns_data -sr 2>&1
        echo "--- /etc/pf.data.default ---"
        cat /etc/pf.data.default 2>&1
        echo "--- ping gateway ---"
        _pgw=$(netstat -rn 2>/dev/null | awk '/^default/ {print $2; exit}')
        if [ -n "$_pgw" ]; then ping -c 1 "$_pgw" 2>&1; fi
        echo "--- ping cloud ip ---"
        ping -c 1 115.28.22.50 2>&1
        echo "--- pf state 115.28.22.50 ---"
        pfctl -ss 2>&1 | awk '/115\.28\.22\.50/'
        echo "--- one-shot port 443 test ---"
        sed 's/^cloud_port=.*/cloud_port=443/' "$D/probe.conf" > /tmp/cloudprobe_443.conf
        "$D/cloudprobe" /tmp/cloudprobe_443.conf --once >> "$DIAG/cloudprobe_443.txt" 2>&1
        echo "--- one-shot uid 1065 ecm1 test ---"
        sed 's/^run_uid=.*/run_uid=1065/' "$D/probe.conf" > /tmp/cloudprobe_1065.conf
        "$D/cloudprobe" /tmp/cloudprobe_1065.conf --once >> "$DIAG/cloudprobe_1065.txt" 2>&1
        "$D/cloudprobe" /tmp/cloudprobe_1065.conf --once >> "$DIAG/cloudprobe_1065.txt" 2>&1
        "$D/cloudprobe" /tmp/cloudprobe_1065.conf --once >> "$DIAG/cloudprobe_1065.txt" 2>&1
        echo "--- pf state after tests ---"
        pfctl -ss 2>&1 | awk '/115\.28\.22\.50/'
        echo "--- pfctl -sn ---"
        pfctl -sn 2>&1
        echo "--- pfctl -a wlan_data -sr ---"
        pfctl -a wlan_data -sr 2>&1
        echo "--- one-shot other HTTPS egress 1.1.1.1 ---"
        sed -e 's/^cloud_host=.*/cloud_host=one.one.one.one/' \
            -e 's/^cloud_connect_host=.*/cloud_connect_host=1.1.1.1/' \
            -e 's/^token=.*/token=x/' "$D/probe.conf" > /tmp/cloudprobe_1111.conf
        "$D/cloudprobe" /tmp/cloudprobe_1111.conf --once >> "$DIAG/cloudprobe_other.txt" 2>&1
        echo "--- one-shot other HTTPS egress 223.5.5.5 ---"
        sed -e 's/^cloud_host=.*/cloud_host=dns.alidns.com/' \
            -e 's/^cloud_connect_host=.*/cloud_connect_host=223.5.5.5/' \
            -e 's/^token=.*/token=x/' "$D/probe.conf" > /tmp/cloudprobe_aliddns.conf
        "$D/cloudprobe" /tmp/cloudprobe_aliddns.conf --once >> "$DIAG/cloudprobe_other.txt" 2>&1
        echo "=== end ==="
    } > "$DIAG/cloudprobe_after.txt" 2>&1
    sync
) </dev/null >/dev/null 2>&1 &

[ -x "$D/cloudprobe" ] || exit 0
[ -f "$D/probe.conf" ] || exit 0
[ -e "$D/disable" ] && exit 0

if pidin arg 2>/dev/null | grep -q "[c]loudprobe"; then
    echo "guard: process already present, skipped" >> "$DIAG/cloudprobe_guard.txt"
    exit 0
fi

echo "cloudprobe guard starting" >> "$LOG"

# 4G egress path: the car's only working internet egress is the ecm1 source
# address used by the Wi-Fi-client path. Bind the probe socket to ecm1's
# current address (default route stays on ecm0). The stock mmi_post anchor
# then matches from (ecm1) and passes uid 1065 with route-to ecm1.
_e1=""
_i=0
while [ $_i -lt 120 ]; do
    _e1=$(ifconfig ecm1 2>/dev/null | awk '/inet / && !/inet6/ {print $2; exit}')
    [ -n "$_e1" ] && [ "$_e1" != "0.0.0.0" ] && break
    sleep 2
    _i=$((_i+1))
done
_CFG="$D/probe.conf"
if [ -n "$_e1" ] && [ "$_e1" != "0.0.0.0" ]; then
    sed 's/^run_uid=.*/run_uid=1065/' "$D/probe.conf" > /tmp/cloudprobe_ecm1.conf
    echo "bind_source=$_e1" >> /tmp/cloudprobe_ecm1.conf
    echo "bind_interface=ecm1" >> /tmp/cloudprobe_ecm1.conf
    _CFG=/tmp/cloudprobe_ecm1.conf
    echo "ecm1 egress config ready: bind_source=$_e1" >> "$LOG"
else
    echo "ecm1 IPv4 missing; starting without ecm1 binding" >> "$LOG"
fi

( trap "" HUP; exec "$D/cloudprobe" "$_CFG" >> "$LOG" 2>&1 ) </dev/null &
exit 0
