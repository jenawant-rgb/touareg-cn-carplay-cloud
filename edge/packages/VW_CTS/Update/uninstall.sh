#!/bin/ksh
# CloudTouaregSense uninstall: removes only this bundle's registry entry,
# its own JAR and its own RAM snapshot files. Foreign slots are untouched.

B=${CT_BUNDLE_REG:-/mnt/app/eso/hmi/lsd/config/bundles.properties}
JD=${CT_JAR_DIR:-/mnt/app/eso/hmi/lsd/jars}
JAR=CloudTouaregSense.jar
J="$JD/$JAR"
BNAME=CloudTouaregSense
BACT=cloudtouareg.sense.Activator
BPNEW="/tmp/ct_sense_bp_un.$$"

echo "=== CloudTouaregSense uninstall ==="
[ -f "$B" ] || { echo "ERROR: bundles.properties missing"; exit 1; }

OWNED_INFO=$(awk -v bname="$BNAME" '
{
 line=$0; sub(/\r$/, "", line)
 if (line ~ /^Bundle\.Name\.[0-9]+[ \t]*=/) {
   p=index(line,"="); lhs=substr(line,1,p-1); val=substr(line,p+1)
   gsub(/^[ \t]+|[ \t]+$/, "", val); gsub(/[ \t]+/, "", lhs)
   if (val == bname) { slot=lhs; sub(/^Bundle\.Name\./, "", slot); n++; found=slot }
 }
}
END {
 if (n == 0) print "NONE"
 else if (n > 1) print "MULTI " n
 else print "OK " found
}' "$B") || { echo "ERROR: cannot read bundles.properties"; exit 1; }

set -- $OWNED_INFO
case "$1" in
    NONE)
        echo "CloudTouaregSense is not registered; leaving all files untouched"
        exit 0
        ;;
    OK) BID=$2 ;;
    MULTI)
        echo "ERROR: multiple $BNAME registrations found; remove duplicates first"
        exit 1
        ;;
    *)
        echo "ERROR: cannot determine the existing OSGi registration"
        exit 1
        ;;
esac

case "$BID" in
    ''|*[!0-9]*) echo "ERROR: invalid OSGi slot [$BID]"; exit 1 ;;
esac

ACT=$(awk -v bid="$BID" '
{
  line=$0; sub(/\r$/, "", line)
  if (line ~ ("^Bundle\\.Activator\\." bid "[ \t]*=")) {
    p=index(line,"="); val=substr(line,p+1); gsub(/^[ \t]+|[ \t]+$/, "", val); print val
  }
}' "$B") || { echo "ERROR: cannot read bundles.properties"; exit 1; }
[ "$ACT" = "$BACT" ] || {
    echo "ERROR: slot $BID has $BNAME but activator is not $BACT; refusing to edit"
    exit 1
}

awk -v bid="$BID" -v bname="$BNAME" -v bact="$BACT" '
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
  if (index(line, "# CloudTouaregSense:")==1 || line ~ ("^Bundle\\.(Name|Activator)\\." bid "[ \t]*=")) {
    if (skipped==0 && blanks>0) blanks--
    skipped=1; next
  }
  if (line ~ /^[ \t]*$/) { blanks++; next }
  for(k=0;k<blanks;k++) print ""
  blanks=0; skipped=0; print line
}
END { if (skipped==0) for(k=0;k<blanks;k++) print "" }
' "$B" > "$BPNEW" || { echo "ERROR: cannot stage bundles.properties"; rm -f "$BPNEW"; exit 1; }

if [ -w "$B" ] || mount -uw /mnt/app; then
  cp -f "$BPNEW" "$B.ctnew" && chmod 644 "$B.ctnew" && mv -f "$B.ctnew" "$B" || {
    echo "ERROR: uninstall registry change failed"; rm -f "$B.ctnew" "$BPNEW"; exit 1
  }
  rm -f "$J" "$J.ctnew" "$J.ctprev" 2>/dev/null || true
  rm -f "$JD/CloudTouaregSense.version" "$JD/CloudTouaregSense.version.ctnew" 2>/dev/null || true
  rm -f /tmp/cloudtouareg_snapshot.json /tmp/cloudtouareg_probe.json 2>/dev/null || true
  sync
  rm -f "$BPNEW"
  echo "=== CloudTouaregSense uninstall done ==="
else
  echo "ERROR: cannot mount /mnt/app writable"; rm -f "$BPNEW"; exit 1
fi
