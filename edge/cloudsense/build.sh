#!/bin/sh
# Build the independent CloudTouaregSense Java 1.4/J9 collector. Set JDK8 to a JDK 8 directory.
set -e
cd "$(dirname "$0")"
: "${JDK8:?set JDK8 to a JDK 8 directory}"
RELEASE_VERSION=${RELEASE_VERSION:-0.1.0}
case "$RELEASE_VERSION" in
  ''|*[!0-9.]*) echo "ERROR: invalid RELEASE_VERSION: $RELEASE_VERSION" >&2; exit 2 ;;
esac
rm -rf out && mkdir -p out/stubs out/classes
"$JDK8/bin/javac" -encoding UTF-8 -nowarn -source 1.4 -target 1.4 -d out/stubs $(find stubs -name '*.java' | sort)
"$JDK8/bin/javac" -encoding UTF-8 -nowarn -source 1.4 -target 1.4 -cp out/stubs -d out/classes $(find src -name '*.java' | sort)
cat > out/MANIFEST.MF <<MF
Manifest-Version: 1.0
Bundle-ManifestVersion: 2
Bundle-Name: CloudTouaregSense
Bundle-SymbolicName: cloudtouareg.sense
Bundle-Version: $RELEASE_VERSION
Bundle-Activator: cloudtouareg.sense.Activator
Import-Package: org.osgi.framework, org.dsi.ifc.base
MF
"$JDK8/bin/jar" cfm out/CloudTouaregSense.jar out/MANIFEST.MF -C out/classes .
python3 ../../tools/check_j9_jar.py --pkg cloudtouareg.sense out/CloudTouaregSense.jar
