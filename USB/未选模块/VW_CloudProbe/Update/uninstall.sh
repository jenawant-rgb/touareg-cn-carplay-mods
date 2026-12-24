#!/bin/ksh
# VW_CloudProbe uninstall. Removes only its own application directory and
# persisted boot entry; other ModKit modules and original system files remain.

export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/mnt/app/armle/sbin:/mnt/app/armle/usr/sbin:/mnt/app/armle/bin:/mnt/app/armle/usr/bin:$PATH
D=/mnt/app/eso/bin/apps/cloudprobe

echo "=== VW_CloudProbe uninstall ==="
slay -f cloudprobe 2>/dev/null

if [ ! -d /mnt/app/eso ] && ! mount -t qnx6 /dev/mnanda0t177.1 /mnt/app; then
    echo "ERROR: cannot mount app"
    exit 1
fi
mount -uw /mnt/app || { echo "ERROR: cloudprobe app write failed"; exit 1; }
rm -rf "$D" || { echo "ERROR: cloudprobe remove failed"; exit 1; }

[ -d /mnt/ota ] || mount -t qnx6 /dev/mnanda0t177.16 /mnt/ota 2>/dev/null
mount -uw /mnt/ota 2>/dev/null || true
rm -rf /mnt/ota/modkit/Mods/VW_CloudProbe 2>/dev/null || true
rm -f /tmp/cloudprobe.log /tmp/cloudprobe.pid
sync
echo "=== VW_CloudProbe uninstall done ==="
