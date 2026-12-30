#!/bin/bash
# install-login-banner.sh  v1.0.0  (2026-12-30)
# A login banner that stays true after the Debian upgrade. Armbian's header (/etc/update-motd.d/10-armbian-header)
# prints the release written into /etc/armbian-release when the image was built ("Armbian 21.05.0-trunk Buster"),
# even after the system has been upgraded to Debian 13. This installs 10-board-header in its place:
#   the same large board name (BOARD_NAME from /etc/armbian-release),
#   "Welcome to <release from /etc/os-release> with Linux <running kernel>",
#   the Armbian build that the kernel and board files came from.
# Armbian's own files are not edited (an Armbian package update would undo that, and /etc/armbian-release says
# not to): its header is switched off by adding "header" to MOTD_DISABLE in /etc/default/armbian-motd. The other
# Armbian login lines (system information, tips, updates, armbian-config) are not touched.
# Use:  bash install-login-banner.sh            install (as root)
#       bash install-login-banner.sh --remove   remove it; Armbian's header comes back
# Changelog:
#   1.0.0 (2026-12-30) first version.
set -e
DEST=${DEST_PREFIX:-}
F=$DEST/etc/update-motd.d/10-board-header
CONF=$DEST/etc/default/armbian-motd
[ -n "$DEST" ] || [ "$(id -u)" = 0 ] || { echo "Run it as root."; exit 1; }
[ -f "$CONF" ] || { echo "$CONF not found: this does not look like an Armbian image."; exit 1; }
cur=$(sed -n 's/^MOTD_DISABLE="\(.*\)"$/\1/p' "$CONF")
setlist() { sed -i "s/^MOTD_DISABLE=.*/MOTD_DISABLE=\"$1\"/" "$CONF"; }

if [ "$1" = "--remove" ]; then
  rm -f "$F"
  setlist "$(echo " $cur " | sed 's/ header / /g; s/^ *//; s/ *$//')"
  echo "Removed. Armbian's own header is back."
  exit 0
fi

mkdir -p "$(dirname "$F")"
cat > "$F" <<'EOF'
#!/bin/bash
# 10-board-header  v1.0.0  (written by install-login-banner.sh) -- large board name, then the system as it is now
BIG=$(. /etc/armbian-release 2>/dev/null; echo "${BOARD_NAME:-$(uname -m)}")
OS=$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-Linux}")
AV=$(. /etc/armbian-release 2>/dev/null; echo "$VERSION")
if command -v toilet >/dev/null; then TERM=linux toilet -f standard -F metal "$BIG"; else echo "$BIG"; fi
echo -e "Welcome to \e[0;91m${OS}\x1B[0m with \e[0;91mLinux $(uname -r)\x1B[0m"
[ -n "$AV" ] && echo "kernel and board support: Armbian ${AV} build"
echo
EOF
chmod 755 "$F"
case " $cur " in *" header "*) ;; *) setlist "$(echo "$cur header" | sed 's/^ *//')";; esac
echo "Installed. Log in again to see it, or run:  run-parts /etc/update-motd.d"
