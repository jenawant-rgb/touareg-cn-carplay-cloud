#!/bin/ksh
# CloudTouaregSense: independent read-only DSI collector for the cloud product.
# It only adds/updates its own OSGi entry and JAR. Other slots and files are
# preserved byte-for-byte apart from normal line-ending handling.

B=${CT_BUNDLE_REG:-/mnt/app/eso/hmi/lsd/config/bundles.properties}
JD=${CT_JAR_DIR:-/mnt/app/eso/hmi/lsd/jars}
JAR=CloudTouaregSense.jar
J="$JD/$JAR"
VERSION_FILE="$JD/CloudTouaregSense.version"
BNAME=CloudTouaregSense
BACT=cloudtouareg.sense.Activator
BCMT="# CloudTouaregSense: independent read-only DSI collector"
BPNEW="/tmp/ct_sense_bp.$$"
SLOT_MIN=102
SLOT_MAX=119

echo "=== CloudTouaregSense install ($RELEASE_VERSION) ==="
[ -n "$MOD_PATH" ] || { echo "ERROR: MOD_PATH is not set"; exit 1; }
[ -s "$MOD_PATH/$JAR" ] || { echo "ERROR: $JAR missing"; exit 1; }
[ -s "$MOD_PATH/collector.version" ] || { echo "ERROR: collector.version missing"; exit 1; }
[ -f "$B" ] || { echo "ERROR: bundles.properties missing"; exit 1; }

if [ "$(grep -c '^Bundle\.Startup\.Lateload[ 	]*=' "$B")" != "1" ]; then
    echo "ERROR: expected 1 Bundle.Startup.Lateload line"
    exit 1
fi

# Reuse an existing slot only when it is exactly our own bundle. Never infer
# ownership from a bare slot number or from a legacy module name.
OWNED_INFO=$(awk -v bname="$BNAME" '
{
 line=$0; sub(/\r$/, "", line)
 if (line ~ /^Bundle\.Name\.[0-9]+[ \t]*=/) {
   p=index(line,"="); lhs=substr(line,1,p-1); val=substr(line,p+1)
   gsub(/^[ \t]+|[ \t]+$/, "", val); gsub(/[ \t]+/, "", lhs)
   if (val == bname) {
     slot=lhs; sub(/^Bundle\.Name\./, "", slot); n++; found=slot
   }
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
        BID=$(awk -v lo="$SLOT_MIN" -v hi="$SLOT_MAX" '
        {
          line=$0; sub(/\r$/, "", line)
          if (line ~ /^Bundle\.Startup\.Lateload[ \t]*=/) {
            p=index(line,"="); rhs=substr(line,p+1); gsub(/[ \t\r]+/, "", rhs)
            n=split(rhs,a,",")
            for(i=1;i<=n;i++) { v=a[i]+0; if (v>=lo && v<=hi) used[v]=1 }
          } else if (line ~ /^Bundle\.(Name|Activator)\.[0-9]+[ \t]*=/) {
            p=index(line,"="); lhs=substr(line,1,p-1); sub(/^Bundle\.(Name|Activator)\./, "", lhs)
            gsub(/[ \t\r]+/, "", lhs); v=lhs+0; if (v>=lo && v<=hi) used[v]=1
          }
        }
        END { for(j=lo;j<=hi;j++) if (!used[j]) { print j; exit } }' "$B") || {
            echo "ERROR: cannot select an OSGi slot"; exit 1
        }
        [ -n "$BID" ] || { echo "ERROR: no free OSGi slot in $SLOT_MIN-$SLOT_MAX"; exit 1; }
        ;;
    OK)
        BID=$2
        ;;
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

if [ "$1" = "OK" ]; then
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
fi

# Preserve every foreign line/entry. Insert our entry only at our chosen slot.
awk -v bid="$BID" -v bname="$BNAME" -v bact="$BACT" -v bcmt="$BCMT" '
BEGIN { blanks=0; skipped=0 }
/^Bundle\.Startup\.Lateload[ \t]*=/ {
  for(k=0;k<blanks;k++) print ""; blanks=0; skipped=0
  line=$0; sub(/\r$/, "", line); p=index(line,"="); lhs=substr(line,1,p); rhs=substr(line,p+1); gsub(/[ \t]+/, "", rhs)
  n=split(rhs,a,","); out=""
  for(i=1;i<=n;i++) if(a[i]!="" && a[i]!=bid) out=(out==""?a[i]:out "," a[i])
  out=(out==""?bid:out "," bid)
  print lhs " " out; next
}
{
  line=$0; sub(/\r$/, "", line)
  if (index(line, bcmt) == 1 || line ~ ("^Bundle\\.(Name|Activator)\\." bid "[ \t]*=")) {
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
}' "$B" > "$BPNEW" || { echo "ERROR: cannot stage bundles.properties"; rm -f "$BPNEW"; exit 1; }

LATE_OK=$(awk -v bid="$BID" '
/^Bundle\.Startup\.Lateload[ \t]*=/ {lc++; p=index($0,"="); rhs=substr($0,p+1); gsub(/[ \t\r]+/, "", rhs); n=split(rhs,a,","); hit=0; total=0; for(i=1;i<=n;i++){if(a[i]!="")total++;if(a[i]==bid)hit++} if(hit==1&&total>=1)ok=1}
END {print (lc==1&&ok==1)?1:0}' "$BPNEW")
if [ "$LATE_OK" != "1" ]; then echo "ERROR: Lateload check failed"; rm -f "$BPNEW"; exit 1; fi

if [ -w "$B" ] || mount -uw /mnt/app; then
  mkdir -p "$JD" || { echo "ERROR: cannot create jars dir"; rm -f "$BPNEW"; exit 1; }
  cp -f "$MOD_PATH/$JAR" "$J.ctnew" && chmod 644 "$J.ctnew" && \
    mv -f "$J.ctnew" "$J" && \
    cp -f "$MOD_PATH/collector.version" "$VERSION_FILE.ctnew" && \
    chmod 644 "$VERSION_FILE.ctnew" && \
    mv -f "$VERSION_FILE.ctnew" "$VERSION_FILE" && \
    cp -f "$BPNEW" "$B.ctnew" && chmod 644 "$B.ctnew" && \
    mv -f "$B.ctnew" "$B" || {
      echo "ERROR: CloudTouaregSense install failed"
      rm -f "$J.ctnew" "$B.ctnew" "$BPNEW" "$VERSION_FILE.ctnew"
      exit 1
    }
  sync
  rm -f "$BPNEW"
  echo "=== CloudTouaregSense install done (bundle $BID; reboot starts it) ==="
else
  echo "ERROR: cannot mount /mnt/app writable"; rm -f "$BPNEW"; exit 1
fi
