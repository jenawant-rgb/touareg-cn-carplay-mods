#!/bin/ksh
# VW_CloudProbe - minimal read-only cloud probe for MH2p.
# Installs one small ARMv7 binary plus its endpoint config under wifi_dev's
# sibling directory. It does not modify any other module or bundle registry.

export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/mnt/app/armle/sbin:/mnt/app/armle/usr/sbin:/mnt/app/armle/bin:/mnt/app/armle/usr/bin:$PATH
D=/mnt/app/eso/bin/apps/cloudprobe

echo "=== VW_CloudProbe install ($RELEASE_VERSION) ==="

# Preserve the previous boot's in-RAM probe log before this update replaces it.
# This is the only way to see status 0 / resolver failures without SSH.
if [ -n "$MEDIA_PATH" ]; then
    if [ -f /tmp/cloudprobe.log ]; then
        cat /tmp/cloudprobe.log > "$MEDIA_PATH/Logs/cloudprobe_runtime.txt" 2>/dev/null
    fi
    if [ -f /mnt/ota/modkit/Logs/_ModKit_Persist.log ]; then
        cat /mnt/ota/modkit/Logs/_ModKit_Persist.log > "$MEDIA_PATH/Logs/_ModKit_Persist_prev.txt" 2>/dev/null
    fi
    {
        echo "--- ifconfig -a ---"
        ifconfig -a
        echo "--- resolv.conf ---"
        cat /etc/resolv.conf
        echo "--- route ---"
        netstat -rn
    } > "$MEDIA_PATH/Logs/cloudprobe_net.txt" 2>&1
fi

if [ ! -d /mnt/app/eso ] && ! mount -t qnx6 /dev/mnanda0t177.1 /mnt/app; then
    echo "ERROR: cannot mount app; skipping USB changes"
    exit 1
fi
if [ ! -d /mnt/app/eso/bin ] || [ ! -x /mnt/app/eso/bin ]; then
    echo "ERROR: app unavailable; skipping USB changes"
    exit 1
fi
if [ -e /mnt/app/eso/bin/apps/.ota_pending ]; then
    echo "ERROR: unfinished OTA transaction. 请先恢复 OTA，再重试 U 盘安装。"
    exit 1
fi
if [ ! -f "$MOD_PATH/cloudprobe" ] || [ ! -f "$MOD_PATH/probe.conf" ]; then
    echo "ERROR: cloudprobe or probe.conf missing on USB"
    exit 1
fi

mount -uw /mnt/app || { echo "ERROR: cloudprobe app write failed"; exit 1; }
mkdir -p "$D" || { echo "ERROR: cloudprobe app dir failed"; exit 1; }
chmod 711 "$D" || { echo "ERROR: cloudprobe app dir failed"; exit 1; }
# Offline snapshot spool is written after the probe drops to uid 65534.
if ! mkdir -p "$D/spool" || ! chown 65534 "$D/spool" || ! chmod 700 "$D/spool"; then
    chmod 777 "$D/spool" 2>/dev/null || true
fi

cp "$MOD_PATH/cloudprobe" "$D/cloudprobe.new" && \
    chmod 755 "$D/cloudprobe.new" && \
    mv -f "$D/cloudprobe.new" "$D/cloudprobe" || {
    echo "ERROR: cloudprobe binary install failed"
    exit 1
}

cp "$MOD_PATH/probe.conf" "$D/probe.conf.new" && \
    chmod 600 "$D/probe.conf.new" && \
    mv -f "$D/probe.conf.new" "$D/probe.conf" || {
    echo "ERROR: cloudprobe config install failed"
    exit 1
}

echo "v1" > "$D/probe_version"

# ModKit's recursive cp reported "Filename too long" for the original long
# VW_CloudProbe/Persist path and left no persist installer in /mnt/ota. The
# package now uses the shorter folder name VW_CP; write the standard Persist
# entry explicitly as a fallback so the next boot really runs the probe.
_pm="${MOD:-VW_CP}"
_pd="/mnt/ota/modkit/Mods/$_pm/Persist"
_ps="${MOD_PATH%/*}/Persist/install.sh"
if [ -f "$_ps" ]; then
    mkdir -p "$_pd" || { echo "ERROR: cloudprobe persist dir failed"; exit 1; }
    cat "$_ps" > "$_pd/install.sh" || {
        echo "ERROR: cloudprobe persist copy failed"
        exit 1
    }
    chmod 755 "$_pd/install.sh" 2>/dev/null || true
    echo "persist install written: $_pd/install.sh"
else
    echo "WARN: cloudprobe Persist/install.sh source missing ($_ps)"
fi
# Remove the superseded longer-name Persist copy left by the first probe build.
rm -rf /mnt/ota/modkit/Mods/VW_CloudProbe 2>/dev/null || true
sync
echo "=== VW_CloudProbe install done ==="
