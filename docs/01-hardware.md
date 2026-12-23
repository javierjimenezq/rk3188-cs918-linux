# 1. Hardware

Everything here was read from the tested box (Netxeon X5II V3.1, CS918 board)
while it ran Android or Linux. Other CS918 variants may differ in details.

## Main parts

| Part | Details |
| --- | --- |
| SoC | RK3188T: 4× Cortex-A9, PL310 L2 cache, rated 1.4 GHz |
| RAM | 2 GB DDR3, at physical `0x60000000`–`0xDFFFFFFF` |
| NAND | 8 GB Micron, managed by Rockchip's closed FTL |
| PMIC | ACT8846 on I²C bus 1, address `0x5a` |
| HDMI transmitter | ITE IT66121 on I²C bus 2, address `0x4c`, ID `54491216` |
| RTC | PCF8563 on I²C |
| Ethernet | USB SR9700 (`0fe6:9700`) on the internal USB hub |
| Built-in Wi-Fi | AP6210 (Broadcom, SDIO) – not used here |
| Serial console | `ttyS2`, 115200 baud |

## Power rails (ACT8846)

| Regulator | Rail | Notes |
| --- | --- | --- |
| REG3 | VDD_ARM | CPU core voltage, controlled by Linux |
| REG2 | VDD_LOG | logic voltage |
| REG10 | VCCIO_WL | Wi-Fi I/O, 1.8 V (the stock device tree said 3.3 V) |

The ACT8846 has two voltage settings per regulator, VSET0 and VSET1, selected
by pin **GPIO3_D3**. On this box that pin is low, so VSET0 is active, and that
is the setting the Linux driver writes. **Do not drive GPIO3_D3 high**: it
would switch VDD_ARM to the VSET1 value (1.0 V on this box) whatever the CPU
speed.

## CPU speeds

The device tree's operating points run from 312 MHz to 1608 MHz. The build
keeps them up to **1200 MHz** (875–1350 mV range). The RK3188T is rated
1.4 GHz. 1416 MHz is a one-line change, but test cooling first: the box is
fanless.

## USB

| Bus | Controller | What is on it |
| --- | --- | --- |
| 2 | dwc2 host, `101c0000` | internal hub `1a40:0101`: the two USB-A ports and the SR9700 Ethernet |
| 1 | dwc2 OTG, `10180000` | the micro-USB OTG port |

The dwc2 host controller has a fixed interrupt load of about 8,200/s.

**The OTG port is forced to host mode, with 5 V switched on, while Linux
runs.** Never connect it to a PC while Linux is running. Connect it only in
Android or in flashing mode.

## Partition table of the NAND (from `rkflashtool p`)

Sizes and offsets are in 512-byte sectors.

| Partition | Size @ offset | Size | Use here |
| --- | --- | --- | --- |
| misc | `0x2000@0x2000` | 4 MB | default-boot switch (docs/05) |
| kernel | `0x6000@0x4000` | 12 MB | Android, untouched |
| boot | `0x6000@0xa000` | 12 MB | Android, untouched (too small for our image) |
| **recovery** | `0x10000@0x10000` | 32 MB | **our Linux image** |
| backup, cache, userdata, metadata, kpanic, system, user | | | Android, untouched |

## Clocks as the loader leaves them

The kernel's own PLL setup is skipped (docs/03), so Linux runs on the stock
loader's clock tree.

| Clock | Rate |
| --- | --- |
| GPLL | 891 MHz |
| APLL (CPU) | 600 MHz at handover, then scaled by Linux |
| CPLL | 24 MHz (slow mode) |
| pclk_peri | 63.6 MHz |
| SD card | 31.8 MHz |
| dclk_lcdc1 | 74.25 MHz (720p) |
| aclk_lcdc1 | 24 MHz from the loader; set to 297 MHz by the stub |

## Useful registers

| Address | Register | Use |
| --- | --- | --- |
| `0x20004040` | PMU_OS_REG0 | loader boot-mode flag (docs/04) |
| `0x20000100` | CRU_GLB_SRST_FST | write `0xfdb9` for a full chip reset |
| `0x200000c0` | CRU_CLKSEL_CON31 | aclk_lcdc1 source and divider |
| `0x2004c000` | watchdog | armed by the stub |
| `0x20080000` | GPIO3 data | bit 10 = GPIO3_B2, the HDMI chip's reset line |
| `0x7E100000` | RAM | 1 MB ramoops log buffer |
