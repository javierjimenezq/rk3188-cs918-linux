# Linux on the RK3188 CS918 TV box, booted by its own stock loader

This repository turns a 2013-era **Rockchip RK3188** Android TV box (CS918 board) into a
headless Linux machine running **Armbian / Debian with kernel 5.10**, without
soldering, without opening the case, and without replacing the box's bootloader.

The approach: the box's stock Rockchip loader already knows how to boot an
Android "recovery" image from its NAND. We build a recovery image whose kernel
part is a small start-up stub plus the Armbian kernel and a fixed device tree.
The loader boots it like any recovery image, the stub prepares the hardware and
starts Linux, and Linux runs from the SD card. A one-field change in the `misc`
partition then makes the loader boot this image on every power-on. Android stays
on the NAND, untouched, as a fallback.

> **Status: working, still being hardened.** The box boots Linux by itself
> from a cold start, with all 4 cores, voltage scaling, a hardware watchdog,
> HDMI and USB Wi-Fi, and runs **Debian 13 (Trixie)** on the Armbian 5.10
> kernel. A read-only system and long unattended runs are still to come.
> See [What works](#what-works).

## The box

| | |
| --- | --- |
| Board | CS918 type (tested unit: Netxeon X5II V3.1) |
| SoC | Rockchip RK3188T, 4× Cortex-A9, rated 1.4 GHz |
| RAM / storage | 2 GB DDR3 / 8 GB NAND (not eMMC) |
| PMIC | Active-Semi ACT8846 |
| HDMI | ITE IT66121 |
| Stock firmware | Android 4.4.2 (engineering build) |

Other RK3188 boxes with the same loader should work with a different device
tree. See [docs/01-hardware.md](docs/01-hardware.md).

## What works

| Feature | State | Notes |
| --- | --- | --- |
| Boot from cold power-on, no Android | ✅ | via the `misc` partition |
| 4 cores (SMP) | ✅ | 4779 BogoMIPS |
| CPU frequency and voltage scaling | ✅ | 312–1200 MHz, `ondemand`; Linux controls VDD_ARM |
| Hardware watchdog | ✅ | armed by the stub (~34 s), fed by the kernel |
| HDMI console | ✅ | up to 1280×720 (driver limit) |
| USB host, USB audio class | ✅ | |
| USB Wi-Fi (Realtek 8811AU tested) | ✅ | slows down on a weak signal; NetworkManager can give up after an outage, fixed by `tools/install-wifi-watch.sh`: see known issues |
| SD card root filesystem | ✅ | |
| Debian 13 (Trixie) userland | ✅ | upgraded 10 → 11 → 12 → 13 in place; Python 3.13, numpy 2.2 |
| Kernel log kept across a reboot (ramoops) | ✅ | |
| Samba file share, fixed Wi-Fi address, persistent system log | ✅ | docs/08 |
| Built-in Ethernet (USB SR9700) | ⚠️ | freezes the box; driver blacklisted |
| Built-in Wi-Fi (AP6210) | ❌ | not used |
| Internal NAND from Linux | ❌ | Rockchip's closed FTL; see known issues |
| Battery-backed clock | ❌ | RTC chip present, no backup supply: the time is lost without power and comes back from the network |
| CPU above 1.2 GHz | ⏸ | removed until cooling is checked |

## How to use this repository

1. **Read** [docs/02-how-it-boots.md](docs/02-how-it-boots.md) to understand what
   you are about to flash.
2. **Prepare the SD card** with the Armbian image named in
   [docs/03-building.md](docs/03-building.md), and note its root partition UUID.
3. **Build** the recovery image from that card's `/boot` files:
   ```
   python3 build/build_image.py --boot /path/to/boot --root-uuid <UUID>
   ```
   `--reference` rebuilds the image that was flashed and tested here and
   checks that your build is byte-for-byte identical to it.
4. **Back up and flash**, following [docs/04-flashing.md](docs/04-flashing.md).
   Test it with `adb reboot recovery` while Android is still the default.
5. **Make Linux the default** with [docs/05-linux-by-default.md](docs/05-linux-by-default.md).
6. **Set up Debian**: [docs/06-debian-setup.md](docs/06-debian-setup.md).
7. **See what it can do**: [docs/08-what-the-box-can-do.md](docs/08-what-the-box-can-do.md).

Every step has a way back. The recovery partition and the `misc` partition are
the only parts of the NAND that get written, and you back both up first.

## Repository map

```
build/build_image.py   builds recovery.img from the Armbian /boot files
build/stub.S.in        the start-up stub (ARM assembly)
tools/rkmem.c          read/write one hardware register (used to enter flashing mode from Linux)
tools/make_misc.py     switch the default boot between Linux and Android
tools/install-wifi-watch.sh  reconnects Wi-Fi when NetworkManager has given up (systemd timer)
tools/install-login-banner.sh  login banner that shows the real Debian release, not the image's "Buster"
docs/                  how it works, building, flashing, Debian setup, known issues, capabilities
SHA256SUMS             checksums of the inputs and of the reference image
```

## Credits

Project directed, tested and documented by javierjimenezq. Code and kernel
patches written with Claude, an AI assistant.

Built on the work of others:

- **Armbian** and its RK3188 community kernel (5.10.27-rk3188).
- **Alex Bee**: the `rk3188-rbox-cs918` device tree this work starts from.
- **rkflashtool**, for talking to the loader over USB.
- **Rockchip's RK3188 U-Boot source**, which documents the loader's boot logic.

## License

MIT, see [LICENSE](LICENSE). The build script applies its device-tree changes
to Armbian's `rk3188-rbox-cs918.dtb`, which is licensed `GPL-2.0+ OR MIT`.
The Linux kernel and Armbian's files are not part of this repository; they
keep their own licenses.

## Disclaimer

This writes to your device's flash. It was done on one box, and it worked
there. Take the backups, and read before you flash.
