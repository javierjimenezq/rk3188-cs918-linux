# 8. What the box can do as a headless server

A 2013 TV box that would otherwise be e-waste runs here as a silent, always-on
Linux machine: it starts by itself when power returns, joins Wi-Fi, keeps
accurate time, and runs measurement jobs around the clock with three of its
four cores to spare. This page sums up what it offers once set up as in
docs 01–07, and where its limits are.

## Resources

| Resource | What is available | Notes |
| --- | --- | --- |
| CPU | 4× Cortex-A9, 312–1200 MHz, voltage scaled by Linux | 32-bit ARMv7; 1416 MHz possible after a cooling check |
| RAM | 2 GB, about 145 MB used at idle | zram swap in RAM, no swap on the card |
| System storage | SD card, system partition about 2 GB used | Debian 13 after trimming |
| Data storage | separate ext4 partition on the same card | mounted with `nofail`, its empty mount point locked against writes |
| Network | USB Wi-Fi (Realtek 8811AU tested), 2.4 and 5 GHz | 1.3–3.5 MB/s measured on a 5 GHz extender at about -60 dBm |
| USB | two USB 2.0 ports behind an internal hub, one OTG port | the OTG port works as a host under Linux |
| Video | HDMI console up to 1280×720 | optional: the box needs no screen |
| Cooling | fanless | silent, suitable for bedrooms and quiet rooms |

## How it runs without a screen

- **Starts by itself:** power on means Linux, with no key press and no menu
  (docs/05). After a power cut it comes back by itself.
- **Recovers from hangs:** the hardware watchdog restarts the box if the
  kernel stops for about 34 seconds.
- **Stays reachable:**
  - a fixed address on Wi-Fi, set in NetworkManager
  - several networks, tried by priority
  - reconnecting after an outage, with a watch that steps in when
    NetworkManager gives up (tools/install-wifi-watch.sh)
  - SSH for administration
- **Shares its data:** a Samba share of the data partition, so a Windows or
  Linux PC opens the results like a network drive.
- **Keeps time:** chrony synchronises from the internet or from a local time
  server. The clock is saved regularly, because the board's RTC has no backup
  battery; see the limits below.
- **Keeps evidence:**
  - the system log is stored on the card, capped at 100 MB, so the last
    seconds before a crash survive a restart
  - kernel crash messages go to a RAM buffer that survives a warm restart
    (`/sys/fs/pstore`)

## Services that stay enabled

After trimming (docs/06), these start at boot:

| Area | Services |
| --- | --- |
| Network | NetworkManager, wpa_supplicant, ssh, smbd and nmbd (Samba) |
| Time | chrony, fake-hwclock |
| System | systemd-journald (on the card), cron, logrotate, systemd-pstore |
| Armbian tuning | armbian-hardware-optimize (CPU governor, I/O settings), armbian-hardware-monitor, armbian-zram-config |

Removed or disabled:
- compilers, DKMS, packagekit, SELinux and the mail server
- unattended upgrades, plus the daily apt and man-db timers
- rsyslog (duplicate logging), haveged and rng-tools
- the access-point daemon (hostapd), and Armbian's log-in-RAM service (logs now
  go straight to the card)

## Performance

| Workload | Result at 1.2 GHz |
| --- | --- |
| Welch power spectrum, 44.1 kHz, 262,144-point segments, one minute of audio | 4.37 s (numpy 1.16), about 7 % of one core |
| A real-time audio analysis service: USB audio capture at 44.1 kHz, 500 ms blocks, band levels, event detection and a narrowband spectrum every minute | 52 % of one core in its self-test, 58–60 % with a live USB microphone; 50 MB of RAM |
| The same service's full self-test (synthetic signals) | about 35 minutes, 835 MB of RAM |
| SD card writes with `fsync` after each write | 6.1 MB/s |
| 4-core load for 5 minutes | stable |

### Why one core matters

The audio analysis service above processes each block in a single thread, as
most Python and numpy programs do. So its speed is set by **one core's
performance, not by the four cores together.**

- **How fast one core is:** a Cortex-A9 at 1.2 GHz is roughly 4 to 5 times
  slower per core than a 2016 Intel Atom x5. The same service that needs 13 %
  of one core on an Atom needs about 55 % here.
- **The other three cores stay free.** The box can run more jobs side by
  side: a second sensor with its own process, file sharing, reports, backups.
  But one job never gets faster than one core allows.
- **Headroom for one stream:** about 40 % of the busy core. A heavier
  single-threaded job could be split into processes, or the CPU could run at
  1416 MHz after a cooling check.

## Good uses

- **Sensor and measurement node:** USB audio or USB serial devices (I²C devices
  are possible too, but need wires soldered inside the case), logging to the data partition and shared over Samba.
- **Small file server or backup target** on the local network.
- **Home-network helper:** time server, monitoring, scheduled jobs, a small
  web page.
- **Learning platform:** a full Debian 13 system on hardware that is
  essentially free.

## Limits to plan around

| Limit | Effect | What to do |
| --- | --- | --- |
| No battery for the RTC | after a power cut, the time is unknown until the network returns | keep it on a network with time sync; record when a step was corrected (docs/06) |
| Built-in Ethernet freezes the box | wired network is unusable | USB Wi-Fi; the `dm9601` driver blacklisted |
| 32-bit ARMv7, older kernel (5.10) | some software has no 32-bit build; Debian 14 will be at the kernel's limit | Debian 13 is supported until 2030 |
| One core's speed | single-threaded jobs need most of a core | split work into processes, or check cooling for 1416 MHz |
| The 8 GB NAND isn't usable from Linux | storage stays on the SD card | use a high-endurance card |
| HDMI at most 720p | only matters for a screen | none needed when headless |
| One unexplained stop in the first week | under investigation, logs now persistent | see docs/07 |
