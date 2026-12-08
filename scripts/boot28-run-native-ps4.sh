#!/usr/bin/env bash
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
candidate_root="${repo_root}/../../outputs/boot28-ps4-native-init-fix"
launch_loader="${candidate_root}/loader/launch-loader.py"
if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo "Usage: $0 PS4_IP [OUTPUT_DIR]" >&2
    exit 64
fi
ps4_ip="$1"
output_dir="${2:-${repo_root}/../../outputs/native-ps4-boot-run-$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$output_dir"
adb_target="${ps4_ip}:5555"

echo "candidate=${candidate_root}" >"${output_dir}/run.txt"
echo "ps4_ip=${ps4_ip}" >>"${output_dir}/run.txt"
echo "started_utc=$(date -u --iso-8601=seconds)" >>"${output_dir}/run.txt"

if ! python3 "$launch_loader" "$ps4_ip" >"${output_dir}/loader.txt" 2>&1; then
    echo "loader_send=failed; ensure GoldHEN BinLoader listens on port 9090" >>"${output_dir}/run.txt"
    cat "${output_dir}/loader.txt"
    exit 2
fi
echo "loader_send=success" >>"${output_dir}/run.txt"

deadline=$((SECONDS + 1200))
connected=0
while (( SECONDS < deadline )); do
    adb connect "$adb_target" >>"${output_dir}/adb-connect.txt" 2>&1 || true
    state="$(adb devices | awk -v target="$adb_target" '$1 == target {print $2}')"
    if [[ "$state" == "device" ]]; then
        connected=1
        break
    fi
    sleep 5
done

if (( ! connected )); then
    echo "adb_connection=timeout after 1200 seconds" >>"${output_dir}/run.txt"
    exit 3
fi
echo "adb_connection=connected" >>"${output_dir}/run.txt"

adb -s "$adb_target" root >"${output_dir}/adb-root.txt" 2>&1 || true
adb -s "$adb_target" wait-for-device

adb -s "$adb_target" logcat -b all -v threadtime >"${output_dir}/logcat-live.txt" 2>&1 &
logcat_pid=$!
cleanup() {
    kill "$logcat_pid" 2>/dev/null || true
    wait "$logcat_pid" 2>/dev/null || true
}
trap cleanup EXIT

boot_deadline=$((SECONDS + 1200))
boot_complete=0
stabilize_until=0
while (( SECONDS < boot_deadline )); do
    if adb -s "$adb_target" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' | grep -qx 1; then
        if (( ! boot_complete )); then
            boot_complete=1
            stabilize_until=$((SECONDS + 120))
            echo "sys.boot_completed=1 at_seconds=$SECONDS" >>"${output_dir}/run.txt"
        elif (( SECONDS >= stabilize_until )); then
            break
        fi
    fi
    sleep 5
done

echo "boot_completed=${boot_complete}" >>"${output_dir}/run.txt"
echo "capture_utc=$(date -u --iso-8601=seconds)" >>"${output_dir}/run.txt"

capture() {
    local file="$1"
    shift
    adb -s "$adb_target" shell "$@" >"${output_dir}/${file}" 2>&1 || true
}

capture getprop.txt getprop
capture cmdline.txt cat /proc/cmdline
capture mounts.txt cat /proc/mounts
capture df.txt df -h
capture processes.txt ps -A -o USER,PID,PPID,STAT,NAME
capture services.txt service list
capture ip-address.txt ip addr
capture ip-route.txt ip route
capture dmesg.txt dmesg
capture logcat-final.txt logcat -b all -d -v threadtime
capture dumpsys-display.txt dumpsys display
capture dumpsys-window.txt dumpsys window
capture dumpsys-power.txt dumpsys power
capture dumpsys-activity.txt dumpsys activity activities
capture dumpsys-surfaceflinger.txt dumpsys SurfaceFlinger

adb -s "$adb_target" shell getprop sys.boot_completed >"${output_dir}/sys-boot-completed.txt" 2>&1 || true
adb -s "$adb_target" shell pidof system_server >"${output_dir}/system-server-pid.txt" 2>&1 || true
if (( boot_complete )); then
    echo "result=boot completed and stabilized for 120 seconds" >>"${output_dir}/run.txt"
else
    echo "result=boot completion timeout; captured the reachable system state" >>"${output_dir}/run.txt"
fi
echo "output=${output_dir}" >>"${output_dir}/run.txt"
cat "${output_dir}/run.txt"
