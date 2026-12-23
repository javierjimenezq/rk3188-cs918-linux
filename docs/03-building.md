# 3. Building the recovery image

## Inputs

The build starts from the `/boot` folder of **Armbian 21.05 (Debian 10
"Buster") for RK3188, kernel `5.10.27-rk3188`**, a community build that uses
the `rk3188-rbox-cs918.dtb` device tree. Its `/etc/armbian-release` reads:

```
BOARD=rk3188  BOARD_TYPE=csc  BRANCH=current  VERSION=21.05.0-trunk
IMAGE_TYPE=user-built  KERNEL_IMAGE_TYPE=Image
BUILD_REPOSITORY_URL=https://github.com/150balbes/build.git
BUILD_REPOSITORY_COMMIT=d3d5c05ff
```

It is not an official Armbian download: it was built with balbes150's build
scripts at that commit. If you can't find the same image, the SHA-256 check
below tells you at once whether your files are the ones the patches fit. The kernel patches are tied to these
exact files, so the script checks their SHA-256 before touching anything:

| File in `/boot` | SHA-256 |
| --- | --- |
| `vmlinuz-5.10.27-rk3188` | `cada6f9e6e4107966bdacfef5a0b93f67bc58aa2bee57cff50bcb5fa9c8c93fc` |
| `uInitrd-5.10.27-rk3188` | `ec9a9baa1c2a1977b425b5903c83359448129fc2f38118151d57f25376dda888` |
| `dtb/rk3188-rbox-cs918.dtb` | `bb75f80f7f923bd2020694fc03dedbd84cbcb1ebf780fe4c084696fd93c1fc30` |

Write the Armbian image to an SD card, then copy the three files from its
first partition, or point `--boot` at the mounted card's `/boot`.

Take them from a **freshly written** card, or straight from the image file.
After `apt upgrade` on the box, Armbian rebuilds `/boot/uInitrd`, and the
card's copy no longer matches. The box doesn't care: it boots the copies
inside the recovery image.

## Requirements

- Python 3
- `dtc` (Debian/Ubuntu package `device-tree-compiler`, version 1.6 or newer)
- An ARM assembler: `clang` with `llvm-objcopy`, or `arm-none-eabi-as` with
  `arm-none-eabi-objcopy`

## Running it

```
blkid /dev/sdX1                       # the card's root partition: note UUID="…"
python3 build/build_image.py --boot /mnt/card/boot --root-uuid <UUID> --out recovery.img
```

To prove your toolchain produces exactly what was tested on the box:

```
python3 build/build_image.py --boot /mnt/card/boot --reference
```

It should end with `REFERENCE MATCH` and an image with md5
`873ea5409e30e807fbcaf89211e043c1`. The reference image uses the tested card's
root UUID, so build your own image with `--root-uuid` before flashing.

`--work DIR` keeps the intermediate files (`node.dts`, `node.dtb`, `stub.S`,
`stub.bin`) for inspection.

## What the script does

### 1. Check the inputs
It compares the SHA-256 of each input with the table above and stops on any
difference.

### 2. Unpack and patch the kernel
It takes the gzip stream out of the zImage, which gives the uncompressed Image
(SHA-256 `4cf496fc…`), and applies two patches. Each patch first checks the
original bytes.

| Address | Function | Change | Why |
| --- | --- | --- | --- |
| `0xc058bd94` | `rockchip_rk3066_pll_init` | `mov r0,#0; bx lr` | Linux keeps the PLL setup made by the stock loader instead of programming the PLLs itself |
| `0xc0639cd8` | `it66121_irq_threaded_handler` | `ldrne r0,[r4,#0x34]; cmpne r0,#0; blne drm_helper_hpd_irq_event` | the original code passes a NULL pointer to the hotplug helper when an HDMI interrupt arrives early, and crashes |

Kernel addresses are `0xc0008000 + offset into the Image`.

### 3. Build the ramdisk
It uses Armbian's uInitrd payload (CRC-checked), padded to 4 bytes, plus a
small cpio archive that adds `conf/conf.d/zz-recovery-root` with
`ROOT="UUID=…"`.

### 4. Build the device tree
It decompiles the Armbian DTB with `dtc` and makes these text edits. Each edit
must match exactly once.

| Change | Why |
| --- | --- |
| on-chip Ethernet MAC disabled | the Ethernet port is a USB SR9700 chip, not the SoC's MAC |
| REG10 (VCCIO_WL) 3.3 V → 1.8 V | the Wi-Fi I/O rail, as Android sets it |
| IT66121 `reset-gpios` → GPIO3_B2, active low | the real reset line of the HDMI chip |
| operating points 1416 and 1608 MHz removed | stay within a speed that needs no cooling check |
| CRU `assigned-clocks` removed | don't let Linux re-program the loader's clocks |
| power-hold pin GPIO0_A0 → output high | keep the board powered |
| memory starts at `0x61000000` | the kernel runs from `0x61008000` |
| `/chosen` added | command line, and initrd start and end |
| `/reserved-memory` added | 1 MB `ramoops` at `0x7E100000`, and a 32 MB `no-map` area at `0xC0000000` |

The 32 MB area at `0xC0000000` is left over from bring-up debugging. It is
harmless, costing 32 MB of 2 GB, and it is kept so the reference build stays
identical to the tested one.

The command line is:

```
root=UUID=<uuid> rootwait rw console=ttyS2,115200n8 console=tty0 coherent_pool=2M
video=HDMI-A-1:1280x720@60e no_console_suspend consoleblank=0 fsck.repair=yes
net.ifnames=0 panic=10 cpuidle.off=1 clk_ignore_unused pd_ignore_unused
```

`clk_ignore_unused` and `pd_ignore_unused` stop Linux from switching off
clocks and power domains it doesn't know the loader is using.
`cpuidle.off=1` avoids CPU idle states.

### 5. Assemble the stub
It fills in the Image length and the device tree offset in `build/stub.S.in`,
assembles it, and checks that it fits before `0x380`.

### 6. Write the image
It writes the header, the ID SHA-1, the kernel blob (stub, Image, DTB) and the
ramdisk, then checks that everything fits the 32 MiB recovery partition.
Expected size: 25,149,440 bytes (1535 pages).

## Changing things

- **Another root partition:** `--root-uuid`.
- **1416 MHz:** remove the `opp-1416000000` block from that `DTS_EDITS` entry
  (keep 1608 removed), then check temperatures under load.
- **Another kernel:** the two kernel patches are byte offsets into this exact
  Image. With any other kernel, find the same two functions in its
  `System.map` and redo the patches, or fix them in the kernel source.
