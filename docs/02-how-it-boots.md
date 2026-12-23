# 2. How it boots

## The idea

Most guides for RK3188 boxes replace the bootloader, or depend on SD-card boot
images that may no longer be online. This one keeps the box's **stock Rockchip
loader** in the NAND and uses a feature it already has: booting an
Android-format **recovery** image.

```
power on
  └─ boot ROM ─ loads the stock loader from the NAND
       └─ loader ─ decides: Android (boot partition) or recovery partition
            └─ recovery partition = our image
                 ├─ "kernel" part → copied to 0x64000000, loader jumps there
                 │     └─ stub: prepares hardware, copies Linux to 0x61008000,
                 │              jumps to it with the device tree
                 └─ "ramdisk" part → copied to 0x66000000 = Armbian's initramfs
                       └─ initramfs mounts the SD card by UUID → Debian
```

Android, its partitions and the loader are never modified. Only two NAND
areas are written: **recovery**, which holds our image, and **misc**, which
holds the default-boot switch.

## How the loader chooses

This was read from Rockchip's RK3188 U-Boot source (`common/cmd_fastboot.c`
`fbt_preboot`, `board/rockchip/rk30xx/rkloader.c`) and confirmed on the box.

1. **A held key**, then **the flag register** PMU_OS_REG0 (`0x20004040`):
   - `0x5242C301`: stay in the loader and wait for USB (flashing mode,
     USB ID `2207:310b`).
   - `0x5242C303`: boot recovery.
   - After using the flag, the loader rewrites it as `0xC3524200 | mode`.
2. Otherwise, **the `misc` partition**: if the command field at 16 KiB says
   `boot-recovery`, it boots recovery. This is checked on normal boots too,
   which is what makes Linux the default (docs/05).
3. Otherwise, Android's boot partition.

If an image fails its check, the loader falls back from recovery to backup,
and from backup to USB flashing mode.

Android's `adb reboot recovery` sets the flag. That is how a new image is
tested while Android is still the default.

## The recovery image

It is a standard Android boot image: a 16 KiB header page, then the "kernel"
blob and the "ramdisk" blob, each padded to 16 KiB.

| Header field | Value |
| --- | --- |
| kernel address | `0x64000000` |
| ramdisk address | `0x66000000` |
| second-stage address | `0x60F00000` (empty) |
| tags address | `0x60088000` |
| page size | `0x4000` |
| name, command line | empty (the loader's command line is ignored) |

**The ID field.** The loader refuses an image unless the header's ID holds a
SHA-1 over:
1. the kernel blob and its size,
2. the ramdisk blob and its size,
3. the empty second stage and its size,
4. the header bytes 32–576 (tags address, page size, unused words, name and
   command line).

`build_image.py` computes it.

## Why a stub instead of a zImage

The stock loader jumps to the kernel blob the way an Android 3.0 kernel
expects. It leaves several pieces of hardware in a state the 5.10 kernel
doesn't handle, and it passes its own command line and memory layout. The stub
(`build/stub.S.in`, about 360 bytes) runs first:

1. **L2 cache.** If the loader left the PL310 L2 cache on, the stub cleans and
   disables it.
2. **Copy.** It copies the uncompressed kernel Image to `0x61008000` and
   invalidates the instruction cache. RAM below `0x61000000` stays with the
   loader's leftovers, and the device tree tells Linux that RAM starts at
   `0x61000000`.
3. **HDMI reset.** It pulses GPIO3_B2 low and then high. That is the IT66121's
   reset line. Android drove it high, but the Linux driver never drives it, so
   after a cold power-on the chip stays in reset: `it66121 could not be
   identified`, and the TV shows "no signal".
4. **Display bus clock.** It sets aclk_lcdc1 to GPLL/3 = 297 MHz. The loader
   leaves it at 24 MHz, which gives a visibly noisy picture.
5. **Watchdog.** It ungates the watchdog's clock and arms it with the longest
   timeout, about 34 s. The kernel's `dw_wdt` driver takes over feeding it. A
   hang anywhere from here on becomes a reboot instead of a dead box.
6. **Jump.** It enters the kernel with `r0 = 0`, `r1 = ~0` and `r2` = the
   address of the device tree, which sits right after the Image in the blob.

Layout of the kernel blob:

| Offset | Content |
| --- | --- |
| `0x000` | stub |
| `0x400` | kernel Image (patched), copy length rounded up to 32 bytes |
| aligned to `0x40` | device tree |

## Where the initramfs and command line come from

The device tree's `/chosen` node carries the kernel command line,
`linux,initrd-start = 0x66000000`, and `linux,initrd-end` = start + ramdisk
size, which `build_image.py` fills in. The ramdisk is Armbian's own initramfs
with a tiny second cpio archive appended. That archive adds
`conf/conf.d/zz-recovery-root`, which tells initramfs-tools to mount the SD
card partition with the given UUID as root.

## Why the box survives a bad image

- Android stays the default until you change `misc`, so every test boot is a
  one-off. A failed image means: power-cycle, and the box is in Android.
- The watchdog turns hangs into reboots.
- Flashing mode can be entered from Android (`adb reboot bootloader`) and from
  Linux (docs/04), so you never need a key combination or a screwdriver.
