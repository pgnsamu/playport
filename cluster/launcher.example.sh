#!/bin/bash
set +x
set -euo pipefail
umask 077
# Copia in avvia-cluster.sh nella radice di PlayPort, chmod 700. Lascia vuoti i campi automatici.
WIFI_SSID=''
WIFI_PASSWORD=''
WIFI_CHANNEL=''
WIFI_SECURITY='wpa2'
BT_ADDRESS=''
BIND_IP=''
BT_BRIDGE='../DashPlay/linux/bt-bridge/bt-bridge'

export CLUSTER_RESOLUTION=1080
export CLUSTER_FPS=30
export CLUSTER_WIDTH_MM=127
export CLUSTER_HEIGHT_MM=127
export CLUSTER_SCALE=100
export CLUSTER_MODE=MAP
export CLUSTER_CODEC=H264
# export CLUSTER_SAFE=378,172,388,270
# export CLUSTER_MARKER_X=540
# export CLUSTER_MARKER_Y=540

cd "$(dirname "$0")"
BT_BRIDGE=$(realpath -e "$BT_BRIDGE")
[[ -n $WIFI_SSID && -n $WIFI_PASSWORD && -x $BT_BRIDGE ]] || { echo "Verifica rete e percorso bridge"; exit 2; }
export CLUSTER_LAB="$PWD/build/lab"
mkdir -p "$CLUSTER_LAB" build/lab-view/web
[[ -O $CLUSTER_LAB && ! -L $CLUSTER_LAB && $(stat -c %a "$CLUSTER_LAB") == 700 ]] || exit 2
[[ ! -e $CLUSTER_LAB/111.sock ]] || { echo "Socket già presente. Verifica lo stato del server."; exit 2; }
[[ -e build/lab-view/identity ]] || ln -s "$PWD/identity" build/lab-view/identity
[[ -e build/lab-view/web/dist ]] || ln -s "$PWD/build/cluster-web" build/lab-view/web/dist

args=(--wireless --bt-bridge "$BT_BRIDGE" --wifi-ssid "$WIFI_SSID" --wifi-passphrase "$WIFI_PASSWORD" --wifi-security "$WIFI_SECURITY")
if [[ -n $WIFI_CHANNEL ]]; then args+=(--wifi-channel "$WIFI_CHANNEL"); fi
if [[ -n $BT_ADDRESS ]]; then args+=(--bt-address "$BT_ADDRESS"); fi
if [[ -n $BIND_IP ]]; then args+=(--bind "$BIND_IP"); fi
args+=(--width 800 --height 480 --fps 30)
exec 3< <(
    echo com.playport.server.MainKt
    for value in "${args[@]}"; do
        value=${value//\\/\\\\}
        value=${value//\"/\\\"}
        printf '"%s"\n' "$value"
    done
)
cd build/lab-view
exec java -cp '../../server/build/install/server/lib/*' @/dev/fd/3 > >(
    while IFS= read -r line; do
        case "$line" in
            *'Browser UI'*)
                echo 'PlayPort pronto. Puoi collegare CarPlay.'
                python3 ../../cluster/viewer.py <<< "$line" & ;;
        esac
    done
) 2> >(
    while IFS= read -r line; do
        case "$line" in
            *'ERROR'*|*'Exception'*|*'unavailable'*|*'Could not start'*) echo 'Errore PlayPort. Verifica le impostazioni del server.' >&2 ;;
        esac
    done
)
