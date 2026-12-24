#!/bin/sh
# Build the VW_CloudSense Java 1.4/J9 scaffold. Set JDK8 to a JDK 8 directory.
set -e
cd "$(dirname "$0")"
: "${JDK8:?set JDK8 to a JDK 8 directory}"
rm -rf out && mkdir -p out/stubs out/classes
"$JDK8/bin/javac" -encoding UTF-8 -nowarn -source 1.4 -target 1.4 -d out/stubs $(find stubs -name '*.java' | sort)
"$JDK8/bin/javac" -encoding UTF-8 -nowarn -source 1.4 -target 1.4 -cp out/stubs -d out/classes $(find src -name '*.java' | sort)
cat > out/MANIFEST.MF <<'MF'
Manifest-Version: 1.0
Bundle-ManifestVersion: 2
Bundle-Name: VWCloudSense
Bundle-SymbolicName: vwcs.VWCloudSense
Bundle-Version: 0.0.1
Bundle-Activator: vwcs.Activator
Import-Package: org.osgi.framework, org.dsi.ifc.base
MF
"$JDK8/bin/jar" cfm out/VWCloudSense.jar out/MANIFEST.MF -C out/classes .
python3 ../../tools/check_j9_jar.py --pkg vwcs out/VWCloudSense.jar
