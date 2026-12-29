#!/bin/bash
# install-wifi-watch.sh  v1.1.0  (2026-12-28)
# Wi-Fi watch for a headless box that uses NetworkManager. Every 5 minutes it checks that wlan0 is connected.
# If not, it asks NetworkManager to connect to the best known network in range (highest priority first, then
# the strongest), and what it does next depends on what it sees:
#   known networks in range, but none accepts it, 3 checks in a row  -> restart NetworkManager
#   other networks in range, none of ours (our access points are off) -> wait; restart NetworkManager only
#       once an hour, as a safety
#   no network at all, 2 checks in a row (the adapter is blind)        -> reset the USB Wi-Fi adapter
# It never restarts the box. Each action goes to /var/log/wifi-watch.log and to the journal (tag wifi-watch).
# Why: NetworkManager can stop trying for good after the access point refuses it a few times (state
# 'failed', reason 'no-secrets'), even with autoconnect-retries 0 and the password stored. An explicit
# connect clears that state. See docs/07-known-issues.md.
# Use:  bash install-wifi-watch.sh            install (as root)
#       bash install-wifi-watch.sh --remove   remove it
#       wifi-watch --check                    one check now, shown on screen
# The interface is wlan0; for another, add Environment=WIFI_WATCH_DEV=<name> to the service.
# Changelog:
#   1.1.0 (2026-12-28) Tells "our networks are off" from "the adapter sees nothing"; while ours are off it
#         waits and restarts NetworkManager only once an hour; a blind adapter is reset on its USB port;
#         logs how long the link was down.
#   1.0.0 (2026-12-27) first version.
set -e
DEST=${DEST_PREFIX:-}
BIN=$DEST/usr/local/bin/wifi-watch
UNIT=$DEST/etc/systemd/system
ctl() { [ -n "$DEST" ] && return 0; systemctl "$@"; }
[ -n "$DEST" ] || [ "$(id -u)" = 0 ] || { echo "Run it as root."; exit 1; }
if [ "$1" = "--remove" ]; then
  ctl disable --now wifi-watch.timer 2>/dev/null || true
  rm -f "$BIN" "$UNIT/wifi-watch.service" "$UNIT/wifi-watch.timer"; ctl daemon-reload
  echo "Wi-Fi watch removed. Its log file stays."; exit 0
fi
[ -n "$DEST" ] || command -v nmcli >/dev/null || { echo "nmcli not found: this box does not use NetworkManager. Nothing installed."; exit 1; }
mkdir -p "$(dirname "$BIN")" "$UNIT"
cat > "$BIN" <<'EOF'
#!/bin/bash
# wifi-watch, written by install-wifi-watch.sh v1.1.0
DEV=${WIFI_WATCH_DEV:-wlan0}
LOG=${WIFI_WATCH_LOG:-/var/log/wifi-watch.log}; STATE=${WIFI_WATCH_STATE:-/run/wifi-watch-fails}; SYS=${WIFI_WATCH_SYS:-/sys}
SHOW=0; [ "$1" = "--check" ] && SHOW=1
say() { local l="$(date -Iseconds)  $*"; echo "$l" >> "$LOG" 2>/dev/null; logger -t wifi-watch -- "$*" 2>/dev/null; [ $SHOW = 1 ] && echo "$l"; return 0; }
up() { [ "$(nmcli -g GENERAL.STATE device show "$DEV" 2>/dev/null | cut -d' ' -f1)" = 100 ]; }
back() { local t0 m=""; t0=$(cat "$STATE.since" 2>/dev/null); [ -n "$t0" ] && m=" after $(( ($(date +%s) - t0) / 60 )) minutes down"; say "connected again to '$(nmcli -g GENERAL.CONNECTION device show "$DEV")'${1:+ $1}$m"; rm -f "$STATE" "$STATE.since"; }
if up; then [ -f "$STATE" ] && back; [ $SHOW = 1 ] && echo "$DEV connected: $(nmcli -g GENERAL.CONNECTION device show "$DEV")"; exit 0; fi
n=0; b=0; o=0; [ -f "$STATE" ] && read -r n b o < "$STATE"; n=$(( ${n:-0} + 1 )); b=${b:-0}; o=${o:-0}
[ -f "$STATE.since" ] || date +%s > "$STATE.since"
nmcli device wifi rescan ifname "$DEV" >/dev/null 2>&1; sleep 6
total=$(nmcli -t -f SSID device wifi list ifname "$DEV" 2>/dev/null | grep -c .)
say "$DEV not connected (check $n in a row), $total networks in range. Looking for a known network."
declare -A sig; while IFS= read -r l; do s=${l%%:*}; id=${l#*:}; id=${id//\\:/:}; [ -n "$id" ] && [ "${sig[$id]:-0}" -lt "$s" ] && sig[$id]=$s; done < <(nmcli -t -f SIGNAL,SSID device wifi list ifname "$DEV" 2>/dev/null)
list=$(nmcli -t -f NAME,TYPE,AUTOCONNECT-PRIORITY connection show 2>/dev/null | while IFS= read -r l; do
  p=${l##*:}; r=${l%:*}; t=${r##*:}; name=${r%:*}; name=${name//\\:/:}
  [ "$t" = 802-11-wireless ] || continue
  id=$(nmcli -g 802-11-wireless.ssid connection show "$name" 2>/dev/null); s=${sig[$id]:-}
  [ -n "$s" ] && printf '%s\t%s\t%s\n' "$p" "$s" "$name"
done | sort -t$'\t' -k1,1nr -k2,2nr)
if [ -z "$list" ]; then
  if [ "$total" -eq 0 ]; then b=$((b+1)); o=0; say "no network at all in range (blind check $b in a row)"
  else b=0; o=$((o+1)); say "none of our networks in range (our access points are off?)"; fi
else b=0; o=0; fi
while IFS=$'\t' read -r p s name; do
  [ -n "$name" ] || continue
  if timeout 60 nmcli connection up "$name" ifname "$DEV" >/dev/null 2>&1 && up; then
    back "(signal $s, priority $p)"; exit 0
  fi
  say "could not connect to '$name' (signal $s, priority $p)"
done <<< "$list"
usb=$(basename "$(dirname "$(readlink -f "$SYS/class/net/$DEV/device")")" 2>/dev/null)
if [ "$b" -ge 2 ] && [ -w "$SYS/bus/usb/devices/$usb/authorized" ]; then
  say "the dongle sees no network at all: resetting it on USB port $usb"
  echo 0 > "$SYS/bus/usb/devices/$usb/authorized"; sleep 3; echo 1 > "$SYS/bus/usb/devices/$usb/authorized"; b=0; n=0
elif [ -n "$list" ] && [ "$n" -ge 3 ]; then
  say "known networks in range refuse it after $n checks: restarting NetworkManager"; systemctl restart NetworkManager; n=0
elif [ "$o" -ge 12 ]; then
  say "our networks still off after about an hour: restarting NetworkManager as a safety"; systemctl restart NetworkManager; o=0
fi
echo "$n $b $o" > "$STATE"
exit 0
EOF
chmod 755 "$BIN"
cat > "$UNIT/wifi-watch.service" <<'EOF'
[Unit]
Description=Wi-Fi watch (reconnect if wlan0 is down)
After=NetworkManager.service
[Service]
Type=oneshot
ExecStart=/usr/local/bin/wifi-watch
TimeoutStartSec=10min
Nice=10
EOF
cat > "$UNIT/wifi-watch.timer" <<'EOF'
[Unit]
Description=Wi-Fi watch every 5 minutes
[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
EOF
ctl daemon-reload; ctl enable --now wifi-watch.timer
echo "Wi-Fi watch v1.1.0 installed: checks every 5 minutes, log in /var/log/wifi-watch.log"
[ -n "$DEST" ] || "$BIN" --check
