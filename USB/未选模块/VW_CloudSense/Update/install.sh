#!/bin/ksh
# VW_CloudSense: 云·途锐 lightweight read-only DSI probe (bundle slot 100 in light mode).
# Do not install together with VW_HUD_3_CarPlayCluster (which uses slot 97).
B=/mnt/app/eso/hmi/lsd/config/bundles.properties
JD=/mnt/app/eso/hmi/lsd/jars
JAR=VWCloudSense.jar
J="$JD/$JAR"
BID=100
BNAME=VWCloudSense
BACT=vwcs.Activator
BCMT="# VWCloudSense: yuntuorui light read-only DSI probe (slot 100)"

echo "=== VW_CloudSense install ($RELEASE_VERSION) ==="
[ -s "$MOD_PATH/$JAR" ] || { echo "ERROR: VWCloudSense.jar missing"; exit 1; }
[ -f "$B" ] || { echo "ERROR: bundles.properties missing"; exit 1; }

if [ "$(grep -c '^Bundle\.Startup\.Lateload[ 	]*=' "$B")" != "1" ]; then
    echo "ERROR: expected 1 Bundle.Startup.Lateload line"
    exit 1
fi

# Slot 97 is ours only when the existing names match; otherwise refuse (e.g. VWClusterNav).
CONFLICT=$(awk -v bid="$BID" -v bname="$BNAME" -v bact="$BACT" '
{
 line=$0; sub(/\r$/, "", line)
 if (line ~ ("^Bundle\\.Name\\." bid "[ \t]*=")) {
   p=index(line,"="); val=substr(line,p+1); gsub(/^[ \t]+|[ \t]+$/, "", val)
   if (val != bname) c++
 }
 if (line ~ ("^Bundle\\.Activator\\." bid "[ \t]*=")) {
   p=index(line,"="); val=substr(line,p+1); gsub(/^[ \t]+|[ \t]+$/, "", val)
   if (val != bact) c++
 }
} END {print c+0}' "$B") || { echo "ERROR: cannot read bundles.properties"; exit 1; }
if [ "$CONFLICT" != "0" ]; then
    echo "ERROR: bundle slot $BID is used by another module (VWClusterNav?). Use light mode only, or remove the other module."; exit 1
fi

# Migrate the old slot 97 registration only when it is exactly our legacy VWCloudSense;
# never touch slot 97 when it belongs to VWClusterNav/HUD.
LEGACY97=0
if grep -q '^Bundle.Name.97 = VWCloudSense$' "$B" && grep -q '^Bundle.Activator.97 = vwcs.Activator$' "$B"; then
    LEGACY97=1
    echo "legacy VWCloudSense slot 97 detected; migrating to slot $BID"
fi

awk -v bid="$BID" -v bname="$BNAME" -v bact="$BACT" -v bcmt="$BCMT" -v legacy97="$LEGACY97" '
BEGIN { blanks=0; skipped=0 }
/^Bundle\.Startup\.Lateload[ \t]*=/ {
  for(k=0;k<blanks;k++) print ""; blanks=0; skipped=0
  line=$0; sub(/\r$/, "", line); p=index(line,"="); lhs=substr(line,1,p); rhs=substr(line,p+1); gsub(/[ \t]+/, "", rhs)
  n=split(rhs,a,","); out=""
  for(i=1;i<=n;i++) if(a[i]!="" && a[i]!=bid && !(legacy97==1 && a[i]=="97")) out=(out==""?a[i]:out "," a[i])
  out=(out==""?bid:out "," bid)
  print lhs " " out; next
}
{
  line=$0; sub(/\r$/, "", line)
  if (index(line, "# " bname ":")==1 || line ~ ("^Bundle\\.(Name|Activator)\\." bid "[ \t]*=") || (legacy97==1 && line ~ "^Bundle\\.(Name|Activator)\\.97[ \t]*=")) {
    if (skipped==0 && blanks>0) blanks--
    skipped=1; next
  }
  if (line ~ /^[ \t]*$/) { blanks++; next }
  for(k=0;k<blanks;k++) print ""
  blanks=0; skipped=0; print line
}
END {
  if (skipped==0) for(k=0;k<blanks;k++) print ""
  print ""
  print bcmt
  print "Bundle.Name." bid " = " bname
  print "Bundle.Activator." bid " = " bact
}' "$B" > /tmp/bp_cs_new || { echo "ERROR: cannot stage bundles.properties"; exit 1; }

LATE_OK=$(awk -v bid="$BID" '
/^Bundle\.Startup\.Lateload[ \t]*=/ {lc++; p=index($0,"="); rhs=substr($0,p+1); gsub(/[ \t\r]+/, "", rhs); n=split(rhs,a,","); hit=0; total=0; for(i=1;i<=n;i++){if(a[i]!="")total++;if(a[i]==bid)hit++} if(hit==1&&total>=2)ok=1}
END {print (lc==1&&ok==1)?1:0}' /tmp/bp_cs_new)
if [ "$LATE_OK" != "1" ]; then echo "ERROR: Lateload check failed"; rm -f /tmp/bp_cs_new; exit 1; fi

if [ -w "$B" ] || mount -uw /mnt/app; then
  mkdir -p "$JD" || { echo "ERROR: cannot create jars dir"; exit 1; }
  cp -f "$MOD_PATH/$JAR" "$J.cs-new" && chmod 644 "$J.cs-new" && \
    mv -f "$J.cs-new" "$J" && cp -f /tmp/bp_cs_new "$B.cs-new" && chmod 644 "$B.cs-new" && \
    mv -f "$B.cs-new" "$B" || { echo "ERROR: VW_CloudSense install failed"; rm -f "$J.cs-new" "$B.cs-new" /tmp/bp_cs_new; exit 1; }
  sync
  rm -f /tmp/bp_cs_new
  echo "=== VW_CloudSense install done (bundle $BID; reboot starts it) ==="
else
  echo "ERROR: cannot mount /mnt/app writable"; rm -f /tmp/bp_cs_new; exit 1
fi
