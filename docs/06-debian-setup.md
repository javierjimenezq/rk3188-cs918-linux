# 6. Setting up Debian

The image boots the root filesystem from the SD card. These are the steps used
on the tested box, with the mistakes that were made along the way, so you can
skip them.

## Before anything else

**Hold the kernel packages.** The running kernel lives inside the recovery
image in the NAND, and it loads its modules from the card:
`/lib/modules/5.10.27-rk3188`. That includes Wi-Fi, USB audio and overlayfs.
An Armbian kernel update would replace those modules with ones the NAND kernel
can't load:
```
dpkg -l | awk '/^ii +(linux-image|linux-dtb|linux-u-boot)/{print $2}' | xargs -r apt-mark hold
```
Also switch off Armbian's own package list: rename the files in
`/etc/apt/sources.list.d/` to `*.disabled`.

**Point apt at the Debian archive.** Debian 10 now lives on
`archive.debian.org`:
```
deb http://archive.debian.org/debian buster main contrib non-free
deb http://archive.debian.org/debian buster-updates main contrib non-free
deb http://archive.debian.org/debian-security buster/updates main contrib non-free
```
Add these settings in `/etc/apt/apt.conf.d/`:
```
Acquire::Check-Valid-Until "false";
Acquire::ForceIPv4 "true";
Acquire::Retries "5";
```
The archive's release files have expired dates, hence the first setting.
IPv4 only avoids long waits on networks without IPv6.

**Blacklist the built-in Ethernet driver** if you use Wi-Fi (see known
issues). Put `blacklist dm9601` in `/etc/modprobe.d/no-ethernet.conf`.

## Upgrading safely over flaky Wi-Fi

Run long upgrades in the background, download first, then install from the
downloaded files:
```
nohup sh -c 'apt-get update && apt-get -y --download-only full-upgrade; echo "=== EXIT $? ==="' \
  > /root/upg-dl.log 2>&1 < /dev/null &
# repeat until it ends with "=== EXIT 0 ===", then:
nohup sh -c 'DEBIAN_FRONTEND=noninteractive apt-get -y --no-download \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold full-upgrade; \
  echo "=== EXIT $? ==="' > /root/upg-inst.log 2>&1 < /dev/null &
```
A dropped SSH session or Wi-Fi then can't interrupt a half-done install.

**Don't paste an `apt install` line together with other commands.** apt
reads the rest of the paste as keyboard input and swallows it.

## How far Debian can go on this kernel

The kernel is fixed: it lives in the NAND image. The limit is systemd's
minimum kernel version.

| Debian | systemd | On kernel 5.10 |
| --- | --- | --- |
| 10 Buster | 241 | ✅ (Armbian's original) |
| 11 Bullseye | 247 | ✅ |
| 12 Bookworm | 252 | ✅ |
| 13 Trixie | 257 | ✅ (recommends ≥ 5.4) |
| 14 (future) | ≥ 259 | ⚠️ 5.10 is the bare minimum |

Upgrade one release at a time. On the tested box, 10 → 11 → 12 → 13 worked in
place, each step with the download-then-install method above. Before each
step, check that `/lib/modules/5.10.27-rk3188` is still there; the held kernel
packages keep it.

| Step | Package source | Notes |
| --- | --- | --- |
| 10 → 11 | `archive.debian.org/debian bullseye` | Debian 11 support ended in Aug 2026 |
| 11 → 12 | `deb.debian.org`, `bookworm` + `-updates` + `-security` | remove the `Check-Valid-Until` setting |
| 12 → 13 | `deb.debian.org`, `trixie` + `-updates` + `-security` | `/usr` was already merged on this image; 40 libraries are swapped for their `t64` versions, which is expected |

After the upgrade, Debian 13 has Python 3.13.5, numpy 2.2.4 and scipy 1.15.3.
Recreate any Python virtual environments made on older releases.

The Armbian login banner keeps saying "Armbian 21.05.0-trunk Buster": its header reads
`/etc/armbian-release`, a fixed file written when the image was built. Check
`/etc/debian_version` instead, or install a header that reads the real release:

```
bash tools/install-login-banner.sh
```

It keeps the large board name and prints "Welcome to Debian GNU/Linux 13 (trixie)
with Linux 5.10.27-rk3188", plus the Armbian build the kernel came from. Armbian's
own files are not edited: its header is switched off through `MOTD_DISABLE` in
`/etc/default/armbian-motd`. `--remove` brings it back. To also hide the tips or
the armbian-config hint, add `tips` or `config` to that same line.

## Trimming the system

The Armbian image installs compilers, DKMS, packagekit, SELinux tools, a mail
server (pulled in during the upgrade) and many utilities. On the tested box,
removing them freed about 600 MB.

- **Mark what must stay first:** `apt-mark manual network-manager wpasupplicant
  openssh-server chrony python3-numpy python3-scipy …`. A later `autoremove`
  then can't take them.
- **Always simulate first** with `apt-get -s purge …`, and grep the result for
  anything essential.
- **Trap:** on Debian 13, `python3-numpy` depends on `python3-numpy-dev`, so
  purging the `-dev` package removes numpy and scipy too.
- **DKMS:** check `dkms status` before removing the compilers; it pulls `dkms`
  out with them. Here it was empty: the Wi-Fi driver ships with the kernel.
- **`smartmontools` (`smartd`)** fails on SD cards and marks the system
  "degraded". Mask it: `systemctl mask --now smartmontools.service`.
- **Remove `unattended-upgrades`** on a measurement node, so libraries can't
  change between runs without you knowing.

Why bother: Debian 10 has Python 3.7 and numpy 1.16, which is too old for
current Python software (`numpy.random.default_rng` needs numpy 1.17 or
newer).

## SD card layout with a separate data partition

The tested box uses a 16 GB card: the system partition (7.3 GB) and a data
partition mounted at `/data`. The steps, done on a Linux PC with a USB
card reader:

1. **Back up the old card with `dd`, then compare the backup against the card
   with `cmp`.** In our case one megabyte came back different, with no error
   reported: the USB card reader had silently corrupted one read. Re-reading
   that megabyte with `iflag=direct` fixed the file. **Always verify, and
   clear the page cache first (`echo 3 > /proc/sys/vm/drop_caches`) so the
   compare really reads the card.**
2. **Write the backup to the new card with `dd ... oflag=direct conv=fsync`**,
   then verify the same way. A byte-for-byte copy keeps the root filesystem's
   UUID, so the same recovery image boots it.
3. **Add the data partition with an explicit start sector.**
   `echo ',,L' | sfdisk --append` puts the new partition in the *first* free
   gap, which on Armbian cards is a small area before the root partition, not
   the big space at the end. Use `echo '<start>,,L' | sfdisk --append /dev/sdX`
   with `<start>` just after partition 1, rounded up to 2048 sectors.
4. **Format the data partition on the box itself, or with options its
   `e2fsck` understands.** A filesystem made by `mke2fs` 1.47 (Debian 13) has
   features that Debian 10's `e2fsck` 1.44 refuses. Linux mounts it fine, but
   the boot-time check fails and systemd drops into emergency mode, even with
   `nofail`. If it happens, set the last field of its `/etc/fstab` line to `0`
   (no boot check), and turn the check back on after upgrading.

The fstab line used:
```
UUID=<data-uuid> /data ext4 defaults,noatime,nofail,x-systemd.device-timeout=10s 0 0
```
Before mounting, run `chattr +i /data` on the empty folder. If the
partition ever fails to mount, programs then get an error instead of quietly
filling the system partition.

## Headless extras

These make the box easy to reach and to use without a screen.

**Several Wi-Fi networks, by priority.** NetworkManager keeps one profile per
network. The highest priority in range wins at connect time, and
`autoconnect-retries 0` keeps it trying forever after an outage:
```
nmcli connection modify "<main SSID>"   connection.autoconnect-priority 20 connection.autoconnect-retries 0
nmcli connection modify "<second SSID>" connection.autoconnect-priority 10 connection.autoconnect-retries 0
```
The box switches only when it loses its current network, not while a
lower-priority one still works.

`autoconnect-retries 0` is not enough on its own: after a few refusals from
the access point, NetworkManager can stop trying for good (docs/07). Install
the watch, which reconnects within 5 minutes:
```
bash tools/install-wifi-watch.sh
```

**Fixed address.** Without access to the router, set the address on every
profile of the same network:
```
nmcli connection modify "<SSID>" ipv4.method manual ipv4.addresses <ip>/24 ipv4.gateway <router> ipv4.dns "<dns1> <dns2>"
```
To add another network of the same router, copy a working profile, so the
fixed address comes with it; a profile made with `nmcli connection add`
starts without it, and the box would get a different address:
```
nmcli connection clone "<SSID>" "<new SSID>"
nmcli connection modify "<new SSID>" 802-11-wireless.ssid "<new SSID>" 802-11-wireless.bssid "" 802-11-wireless.band "" connection.autoconnect-priority 15
read -rs -p "Password: " P; echo; nmcli connection modify "<new SSID>" wifi-sec.psk "$P"; unset P
```
The last line keeps the password out of the shell history.

A profile for a different network (a phone hotspot, say) keeps
`ipv4.method auto`. With router access, a DHCP reservation for the Wi-Fi
adapter's MAC address is the cleaner way.

**A Samba share of the data partition.** Install `samba`, add a login-only
user (`useradd --no-create-home --shell /usr/sbin/nologin <user>`, then
`smbpasswd -a <user>`), and append to `/etc/samba/smb.conf`:
```
[data]
   path = /data
   read only = No
   valid users = <user>
   force user = root
   force group = root
```
`force user = root` makes files created over the network match the ones the
box's own services write as root.

**Logs that survive a crash.** Armbian keeps `/var/log` in RAM and saves it
to the card only now and then, so the last minutes before a hang are lost.
Turn that off and cap the journal:
```
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=100M\n' > /etc/systemd/journald.conf.d/local.conf
systemctl disable armbian-ramlog
```

**Services the image starts that a headless node doesn't need:**
`systemctl disable --now hostapd` (an access-point daemon from the image).

## Measured performance (1.2 GHz)

| Test | Result |
| --- | --- |
| Welch PSD, 44.1 kHz, `nperseg` 262144, one minute of audio (Debian 10, numpy 1.16) | 4.37 s, about 7.3 % of one core |
| A real-time audio analysis program, 500 ms blocks (Debian 13, numpy 2.2) | 258 ms per block, about 52 % of one core |
| Its full self-test, single-threaded | about 35 minutes, 835 MB of RAM |
| SD card write with fsync | 6.1 MB/s |
| 4-core load for 5 minutes | stable |
