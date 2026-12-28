#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if [[ ! -d web/node_modules ]]; then npm --prefix web ci; fi
npm --prefix web run build -- --outDir ../build/cluster-web
./gradlew --max-workers=2 :protocol:test :server:test :server:installDist
# Keep the distribution's typelib dependencies local when their system packages are missing.
if ! python3 -c 'import gi; gi.require_version("GstApp","1.0"); from gi.repository import GstApp' 2>/dev/null; then
    root="$PWD/build/gst"
    mkdir -p "$root/packages"
    cd "$root/packages"
    apt download gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0
    for package in gir1.2-*.deb; do dpkg-deb -x "$package" "$root"; done
fi
