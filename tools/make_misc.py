#!/usr/bin/env python3
"""Make Linux (the recovery image) or Android the default boot of the box.

The stock Rockchip loader reads a "bootloader control block" from the misc
partition, 16 KiB in. If its 32-byte command field says "boot-recovery", the
loader boots the recovery partition (our Linux image) on every start,
including a cold power-on. If the field is empty, it boots Android.

    make_misc.py linux   misc-original.img misc-linux.img
    make_misc.py android misc-linux.img    misc-android.img

Always start from a misc dump of your own box (rkflashtool r misc > misc.img)
and keep that original. The script changes only the 32-byte command field.
See docs/05-linux-by-default.md.
"""
import sys

OFFSET = 16 * 1024      # MISC_COMMAND_OFFSET in the loader source
FIELD = 32              # bootloader_message.command[32]


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("linux", "android"):
        sys.exit(__doc__)
    mode, src, dst = sys.argv[1:]
    b = bytearray(open(src, "rb").read())
    if len(b) < OFFSET + FIELD:
        sys.exit("%s is too small to be a misc partition dump" % src)
    old = bytes(b[OFFSET:OFFSET + FIELD]).rstrip(b"\0")
    cmd = b"boot-recovery" if mode == "linux" else b""
    b[OFFSET:OFFSET + FIELD] = cmd.ljust(FIELD, b"\0")
    open(dst, "wb").write(b)
    print("%s: command field %r -> %r" % (dst, old.decode(errors="replace"),
                                           cmd.decode()))


if __name__ == "__main__":
    main()
