#!/bin/ksh
# VW_CloudSense uninstall: only removes its own bundle-registry entries and jar.
B=/mnt/app/eso/hmi/lsd/config/bundles.properties
JD=/mnt/app/eso/hmi/lsd/jars
J="$JD/VWCloudSense.jar"
BID=97
BNAME=VWCloudSense
BACT=vwcs.Activator
echo "=== VW_CloudSense uninstall ==="
[ -f "$B" ] || { echo "ERROR: bundles.properties missing"; exit 1; }
# refuse if slot 97 belongs to something else
if grep -q "^Bundle\\.Name\\.$BID" "$B" && ! grep -q "^Bundle\\.Name\\.$BID = $BNAME" "$B"; then
  echo "ERROR: slot 97 belongs to another bundle; refusing to edit registry"; exit 1
fi
awk -v bid="$BID" -v bname="$BNAME" '
BEGIN { blanks=0; skipped=0 }
/^Bundle\.Startup\.Lateload[ \t]*=/ {
 for(k=0;k<blanks;k++) print ""; blanks=0; skipped=0
 line=$0; sub(/\r$/, "", line); p=index(line,"="); lhs=substr(line,1,p); rhs=substr(line,p+1); gsub(/[ \t]+/, "", rhs)
 n=split(rhs,a,","); out=""
 for(i=1;i<=n;i++) if(a[i]!="" && a[i]!=bid) out=(out==""?a[i]:out "," a[i])
 print lhs " " out; next
}
{
 line=$0; sub(/\r$/, "", line)
 if (index(line,"# " bname ":")==1 || line ~ ("^Bundle\\.(Name|Activator)\\." bid "[ \t]*=")) {
  if (skipped==0 && blanks>0) blanks--; skipped=1; next
 }
 if (line ~ /^[ \t]*$/) { blanks++; next }
 for(k=0;k<blanks;k++) print ""; blanks=0; skipped=0; print line
}
END { if (skipped==0) for(k=0;k<blanks;k++) print "" }
' "$B" > /tmp/bp_cs_un || { echo "ERROR: cannot stage bundles.properties"; exit 1; }
if mount -uw /mnt/app; then
  cp -f /tmp/bp_cs_un "$B.cs-new" && chmod 644 "$B.cs-new" && mv -f "$B.cs-new" "$B" || { echo "ERROR: uninstall registry change failed"; exit 1; }
  rm -f "$J" "$J.cs-new" "$J.cs-prev" 2>/dev/null || true
  sync; rm -f /tmp/bp_cs_un
  echo "=== VW_CloudSense uninstall done ==="
else
  echo "ERROR: cannot mount /mnt/app writable"; rm -f /tmp/bp_cs_un; exit 1
fi
