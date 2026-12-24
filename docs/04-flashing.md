# 4. Backing up and flashing

## What you need

- **A Linux PC with `rkflashtool`** (Debian/Ubuntu package `rkflashtool`) and
  `adb` (package `adb`). The commands below run on it as root.
- **A USB cable** from the box's micro-USB **OTG** port to the PC.
- **The rule:** connect that cable only while the box is in **Android** or in
  **flashing mode**, never while Linux runs. Linux switches the OTG port to
  host mode with 5 V on it.

## Entering flashing mode

In flashing mode the loader waits for commands over USB. `lsusb` shows
`2207:310b`, which some `lsusb` versions label "Mask ROM mode". It is really
the loader's USB mode: `rkflashtool p` works in it.

**From Android** (USB debugging is on in this engineering build). With the
cable connected:
```
adb devices                 # the box should be listed
adb reboot bootloader
sleep 5; lsusb | grep 2207  # expect 2207:310b
```
Run `lsusb` only after the box has had a few seconds to restart. Run too
early, it still shows Android's `2207:0010`, and `rkflashtool` then says
"cannot open device".

**From Linux on the box.** Build `tools/rkmem.c` on the box once, with
`gcc -O2 -o /root/rkmem rkmem.c`. Do it **before** trimming the system
(docs/06 removes the compilers), or build a static binary on a PC with an ARM
cross-compiler (`arm-linux-gnueabihf-gcc -O2 -static`). Then, over
SSH and **with the USB cable unplugged**:
```
sync; /root/rkmem 0x20004040 0x5242c301; /root/rkmem 0x20000100 0xfdb9
```
The first write sets the loader's "stay in flashing mode" flag. The second
resets the whole chip at once, so your SSH session freezes; that is expected.
Now connect the cable to the PC and check for `2207:310b`.

## First time only: back up the stock partitions

In flashing mode:
```
rkflashtool p > parameter.txt               # the partition table
rkflashtool r misc     > misc-original.img
rkflashtool r recovery > recovery-stock.img
rkflashtool r kernel   > kernel-stock.img
rkflashtool r boot     > boot-stock.img
od -A d -t x1 -j 16384 -N 32 misc-original.img   # the boot command field: normally all zero
```
Keep these files safe. `misc-original.img` is what the default-boot switch is
made from (docs/05).

## Flash and verify

```
rkflashtool w recovery < recovery.img
rkflashtool r recovery > check.img
cmp -n $(stat -c %s recovery.img) recovery.img check.img && echo MATCH
rkflashtool b                                # leave flashing mode
```
- **"premature end-of-file reached"** when writing is normal: the image
  (25 MB) is smaller than the partition (32 MB).
- **The read-back must print `MATCH`.**
- **After `rkflashtool b`,** the box starts its default system. The first time,
  that is Android.

## Test boot, while Android is still the default

```
adb wait-for-device; adb reboot recovery
```
**Unplug the USB cable as soon as the prompt returns.** With a TV on HDMI you
should see:
- the boot messages, then the Armbian login prompt,
- `it66121 rev 1 successfully identified` in `dmesg` (the driver prints it
  with typos: "succsessfully indentified").

A test boot like this only proves the image works after Android. Android had
already released the HDMI chip's reset, for example. The real test is a cold
power-on, after docs/05.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| Dark screen, no SSH after 3 minutes | Power-cycle. The box starts Android. |
| Android comes back by itself after ~35 s | The watchdog fired before Linux took over. Power-cycle not needed. |
| Linux text, then Android | Linux crashed: the kernel log survives in ramoops. |

To go back to a known-good image: start Android, connect the cable,
`adb reboot bootloader`, then
`rkflashtool w recovery < previous-good.img`, the read-back check, and
`rkflashtool b`.

Once Linux is the default boot (docs/05), a failed image means the box keeps
trying it. Enter flashing mode from Linux if Linux still starts. Otherwise,
power-cycle while holding the recovery/reset key (if your box has one), or
write `misc-original.img` back. Test every new image with Android as the
default first.

## Notes

- **Reading Android's `/proc/last_log` after a failed Linux boot** gave only
  random data here: the chip reset used for flashing mode does not keep RAM
  contents. Linux's own pstore (`/sys/fs/pstore`) does work after a watchdog
  reset or a crash.
- **`lsusb` names** and the "Mask ROM" label vary between distributions. Trust
  `rkflashtool p`.
