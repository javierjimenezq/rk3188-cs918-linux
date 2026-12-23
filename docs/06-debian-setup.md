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

Upgrade one release at a time. *Status on the tested box: 10 → 13 in progress.*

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

## Measured performance (Debian 10, 1.2 GHz)

| Test | Result |
| --- | --- |
| Welch PSD, 44.1 kHz, `nperseg` 262144, one minute of audio | 4.37 s, about 7.3 % of one core |
| SD card write with fsync | 6.1 MB/s |
| 4-core load for 5 minutes | stable |
