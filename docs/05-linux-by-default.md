# 5. Making Linux the default boot

Up to now the box starts Android unless you ask for recovery. To make it start
Linux on every power-on, set the boot command in the `misc` partition.

## How it works

The stock loader reads a bootloader control block from `misc`, 16 KiB into
the partition. If its 32-byte command field says `boot-recovery`, the loader
boots the recovery partition, which holds our image. It does this on every
boot, cold starts included. Linux never clears the field, so the choice
sticks. An empty field means Android.

`tools/make_misc.py` changes only that field. On the tested box,
`misc-original.img` and the Linux version differ in exactly 13 bytes.

## Switch to Linux

Make the file on the PC from your own backup (docs/04):
```
python3 tools/make_misc.py linux misc-original.img misc-linux.img
```
Put the box in flashing mode (docs/04), then:
```
rkflashtool w misc < misc-linux.img
rkflashtool r misc | cmp - misc-linux.img && echo MATCH
```
Unplug the USB cable, then unplug the power, wait a few seconds and plug it
back in. **This cold start is the real test.** You should see:
- the boot text on the TV without running any script,
- `it66121 rev 1 successfully identified` in `dmesg`,
- `/root/rkmem 0x20080000` showing bit 10 set, which means the HDMI chip's
  reset line is released. On the tested box it read `0x80000402`.

## Switch back to Android

Enter flashing mode from Linux (docs/04), then:
```
rkflashtool w misc < misc-original.img
rkflashtool r misc | cmp - misc-original.img && echo MATCH
rkflashtool b
```

## Testing a new image once Linux is the default

Switch back to Android first, test the new image with `adb reboot recovery`
(docs/04), and only then switch to Linux again. That way a broken image never
becomes the default.
