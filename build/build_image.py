#!/usr/bin/env python3
"""Build a recovery.img that boots Armbian (kernel 5.10.27-rk3188) on an RK3188
CS918 TV box through the box's stock Rockchip loader.

    build_image.py --boot DIR --root-uuid UUID [--out recovery.img] [--work DIR]
    build_image.py --boot DIR --reference

DIR is the /boot folder of the Armbian image (or a copy of it). It must hold
    vmlinuz-5.10.27-rk3188, uInitrd-5.10.27-rk3188, dtb/rk3188-rbox-cs918.dtb
Their SHA-256 sums are checked first: every patch below is tied to these exact
files. UUID is the filesystem UUID of the SD card's root partition
(`blkid` on the card's first partition).

--reference rebuilds the image that was flashed and tested ("image T") and
checks that the result is byte-for-byte identical to it.

Needs: python3, dtc (device-tree-compiler >= 1.6), and either clang +
llvm-objcopy or an ARM GNU assembler (arm-none-eabi-as / arm-linux-gnueabihf-as
with the matching objcopy). See docs/03-building.md for what every step does.
"""
import argparse, hashlib, os, re, shutil, struct, subprocess, sys, tempfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- inputs -----------------------------------------------------------------
INPUTS = {   # path inside --boot : sha256
    "vmlinuz-5.10.27-rk3188":
        "cada6f9e6e4107966bdacfef5a0b93f67bc58aa2bee57cff50bcb5fa9c8c93fc",
    "uInitrd-5.10.27-rk3188":
        "ec9a9baa1c2a1977b425b5903c83359448129fc2f38118151d57f25376dda888",
    "dtb/rk3188-rbox-cs918.dtb":
        "bb75f80f7f923bd2020694fc03dedbd84cbcb1ebf780fe4c084696fd93c1fc30",
}
IMAGE_SHA256 = "4cf496fc885d41a0b9e7798a8bb03ef4ec5d5dfb51b18961cfbcc8e32bbebfdc"

REFERENCE_UUID = "ff308d0e-e3fa-496e-9a11-ac07af45608b"
REFERENCE_SHA256 = "df9a0840404a10072a8e548b3314fc55f31d3b89fa5c32f257d3432960dbf3b8"

# ---- kernel patches (offsets into the uncompressed Image; VA = 0xc0008000 + offset)
KERNEL_PATCHES = [
    # rockchip_rk3066_pll_init -> "mov r0,#0; bx lr": leave the PLLs exactly as
    # the stock loader set them up.
    (0x583d94, "f0432de9303d0ce3", "0000a0e31eff2fe1",
     "rockchip_rk3066_pll_init: return at once"),
    # it66121_irq_threaded_handler: the driver calls drm_helper_hpd_irq_event()
    # with a NULL pointer when an HDMI interrupt arrives before the connector
    # exists -> kernel oops. New code: load the pointer, compare it with 0,
    # and only call the helper when it is set.
    (0x631cd8, "c1ffff0a340094e59ac5feeb", "34009415000050139ac5fe1b",
     "it66121_irq_threaded_handler: skip the hotplug helper on a NULL pointer"),
]

# ---- device tree changes, applied to the text that `dtc -I dtb -O dts` prints
DTS_EDITS = [
    ("on-chip Ethernet MAC off (the CS918's Ethernet port is a USB SR9700 chip)",
     '\t\tphy-mode = "rmii";\n\t\tstatus = "okay";',
     '\t\tphy-mode = "rmii";\n\t\tstatus = "disabled";'),
    ("VCCIO_WL (ACT8846 REG10, Wi-Fi I/O rail) at 1.8 V, as in Android",
     '\t\t\t\t\tregulator-name = "VCCIO_WL";\n'
     '\t\t\t\t\tregulator-min-microvolt = <0x325aa0>;\n'
     '\t\t\t\t\tregulator-max-microvolt = <0x325aa0>;',
     '\t\t\t\t\tregulator-name = "VCCIO_WL";\n'
     '\t\t\t\t\tregulator-min-microvolt = <0x1b7740>;\n'
     '\t\t\t\t\tregulator-max-microvolt = <0x1b7740>;'),
    ("IT66121 reset line: GPIO3_B2, active low (phandle 0x5c = gpio3)",
     "\t\t\treset-gpios = <0x31 0x0a 0x00>;",
     "\t\t\treset-gpios = <0x5c 0x0a 0x01>;"),
    ("CPU speeds above 1.2 GHz removed (RK3188T is rated 1.4 GHz; no cooling tests yet)",
     "\n\n\t\topp-1416000000 {\n\t\t\topp-hz = <0x00 0x54667200>;\n"
     "\t\t\topp-microvolt = <0x1312d0>;\n\t\t};\n"
     "\n\t\topp-1608000000 {\n\t\t\topp-hz = <0x00 0x5fd82200>;\n"
     "\t\t\topp-microvolt = <0x149970>;\n\t\t};",
     ""),
    ("no clock re-programming by the kernel: keep the loader's clock tree",
     "\t\tassigned-clocks = <0x02 0x04 0x02 0x03 0x02 0xcb 0x02 0x1d4 0x02 0x15e "
     "0x02 0xcc 0x02 0x1d5 0x02 0x15f 0x02 0xc3 0x02 0xc4>;\n"
     "\t\tassigned-clock-rates = <0x2367b880 0x23c34600 0x11b3dc40 0x8d9ee20 "
     "0x46cf710 0x11b3dc40 0x8d9ee20 0x46cf710 0x11b3dc40 0x11b3dc40>;\n",
     ""),
    ("label the output-high pin config so the power-hold pin can use it",
     "\t\tpcfg-output-high {\n\t\t\toutput-high;\n\t\t};",
     "\t\tpcfg-output-high {\n\t\t\toutput-high;\n\t\t\tphandle = <0x62>;\n\t\t};"),
    ("power-hold pin GPIO0_A0 driven high",
     "\t\t\tpower-on {\n\t\t\t\trockchip,pins = <0x00 0x00 0x00 0x52>;",
     "\t\t\tpower-on {\n\t\t\t\trockchip,pins = <0x00 0x00 0x00 0x62>;"),
    ("RAM starts at 0x61000000 for Linux (the kernel runs from 0x61008000)",
     "\t\treg = <0x60000000 0x80000000>;",
     "\t\treg = <0x61000000 0x7f000000>;"),
]

BOOTARGS = ("root=UUID={uuid} rootwait rw console=ttyS2,115200n8 console=tty0 "
            "coherent_pool=2M video=HDMI-A-1:1280x720@60e no_console_suspend "
            "consoleblank=0 fsck.repair=yes net.ifnames=0 panic=10 cpuidle.off=1 "
            "clk_ignore_unused pd_ignore_unused")

DTS_TAIL = """
\tchosen {{
\t\tbootargs = "{bootargs}";
\t\tlinux,initrd-start = <0x{start:x}>;
\t\tlinux,initrd-end = <0x{end:x}>;
\t}};

\treserved-memory {{
\t\t#address-cells = <0x01>;
\t\t#size-cells = <0x01>;
\t\tranges;

\t\tprobe@c0000000 {{
\t\t\treg = <0xc0000000 0x2000000>;
\t\t\tno-map;
\t\t}};

\t\tramoops@7e100000 {{
\t\t\tcompatible = "ramoops";
\t\t\treg = <0x7e100000 0x100000>;
\t\t\tconsole-size = <0x100000>;
\t\t}};
\t}};
}};
"""

# ---- image layout -----------------------------------------------------------
PAGE = 0x4000
KERNEL_ADDR, RAMDISK_ADDR = 0x64000000, 0x66000000   # where the loader puts them
SECOND_ADDR, TAGS_ADDR = 0x60F00000, 0x60088000
IMG_OFF = 0x400            # Image offset inside the kernel part (stub before it)
RECOVERY_SIZE = 0x2000000  # 32 MiB recovery partition


def die(msg):
    sys.exit("ERROR: " + msg)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def align(n, a):
    return (n + a - 1) // a * a


def check_inputs(boot):
    data = {}
    for rel, want in INPUTS.items():
        p = os.path.join(boot, rel)
        if not os.path.exists(p):
            die("missing %s" % p)
        b = open(p, "rb").read()
        if sha256(b) != want:
            die("%s has sha256 %s, expected %s.\nThe patches only fit the exact "
                "Armbian 5.10.27-rk3188 files listed in docs/03-building.md."
                % (p, sha256(b), want))
        data[rel] = b
        print("  ok  %s" % rel)
    return data


def unpack_zimage(z):
    if struct.unpack("<I", z[0x24:0x28])[0] != 0x016F2818:
        die("vmlinuz is not an ARM zImage")
    i = z.find(b"\x1f\x8b\x08")
    if i < 0:
        die("no gzip stream inside the zImage")
    img = zlib.decompressobj(16 + 15).decompress(z[i:])
    if sha256(img) != IMAGE_SHA256:
        die("decompressed Image has an unexpected checksum")
    return bytearray(img)


def patch_kernel(img):
    for off, old, new, what in KERNEL_PATCHES:
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if img[off:off + len(old)] != old:
            die("kernel bytes at 0x%x are not what the patch expects" % off)
        img[off:off + len(new)] = new
        print("  patched 0x%08x  %s" % (0xC0008000 + off, what))
    return bytes(img)


def cpio_newc(entries):
    out, ino = bytearray(), 1000
    for name, mode, data in entries + [("TRAILER!!!", 0, b"")]:
        nb = name.encode() + b"\0"
        hdr = "070701" + "".join("%08X" % v for v in (
            ino, mode, 0, 0, 2 if mode & 0o040000 else 1, 0, len(data),
            0, 0, 0, 0, len(nb), 0))
        out += hdr.encode() + nb
        out += b"\0" * (-len(out) % 4)
        out += data
        out += b"\0" * (-len(out) % 4)
        ino += 1
    return bytes(out)


def make_ramdisk(uinitrd, uuid):
    if struct.unpack(">I", uinitrd[:4])[0] != 0x27051956:
        die("uInitrd is not a U-Boot image")
    payload = uinitrd[64:64 + struct.unpack(">I", uinitrd[12:16])[0]]
    if zlib.crc32(payload) & 0xFFFFFFFF != struct.unpack(">I", uinitrd[24:28])[0]:
        die("uInitrd payload CRC mismatch")
    # The kernel unpacks concatenated cpio archives in order, so this small
    # one adds conf/conf.d/zz-recovery-root to Armbian's initramfs: it tells
    # initramfs-tools which partition is the root filesystem.
    conf = ('ROOT="UUID=%s"\nROOTFSTYPE="ext4"\n' % uuid).encode()
    extra = cpio_newc([("conf", 0o040755, b""), ("conf/conf.d", 0o040755, b""),
                       ("conf/conf.d/zz-recovery-root", 0o100644, conf)])
    return payload + b"\0" * (-len(payload) % 4) + extra


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        die("%s failed:\n%s" % (" ".join(cmd), r.stderr))
    return r


def make_dtb(orig, uuid, ramdisk_len, work):
    if not shutil.which("dtc"):
        die("dtc not found (install device-tree-compiler)")
    o = os.path.join(work, "orig.dtb")
    open(o, "wb").write(orig)
    dts = run(["dtc", "-q", "-I", "dtb", "-O", "dts", o]).stdout
    # sanity: the reset-gpios edit refers to gpio3 by phandle 0x5c
    m = re.search(r"gpio3@20080000 \{.*?phandle = <(0x[0-9a-f]+)>;", dts, re.S)
    if not m or m.group(1) != "0x5c":
        die("gpio3 does not have phandle 0x5c in this device tree")
    for what, old, new in DTS_EDITS:
        n = dts.count(old)
        if n != 1:
            die("device-tree edit '%s': expected text found %d times" % (what, n))
        dts = dts.replace(old, new)
        print("  dts: %s" % what)
    if not dts.endswith("};\n"):
        die("unexpected end of the decompiled device tree")
    dts = dts[:-3] + DTS_TAIL.format(
        bootargs=BOOTARGS.format(uuid=uuid),
        start=RAMDISK_ADDR, end=RAMDISK_ADDR + ramdisk_len)
    print("  dts: chosen (kernel command line, initrd location), "
          "reserved-memory (ramoops log buffer)")
    s = os.path.join(work, "node.dts")
    open(s, "w").write(dts)
    d = os.path.join(work, "node.dtb")
    run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", d, s])
    return open(d, "rb").read()


def assemble_stub(img_len, dtb_off, work):
    src = open(os.path.join(HERE, "stub.S.in")).read()
    src = src.replace("@IMG_LEN@", "0x%x" % img_len).replace("@DTB_OFF@", "0x%x" % dtb_off)
    s, o, b = (os.path.join(work, n) for n in ("stub.S", "stub.o", "stub.bin"))
    open(s, "w").write(src)
    if shutil.which("clang") and shutil.which("llvm-objcopy"):
        run(["clang", "--target=armv7a-none-eabi", "-c", s, "-o", o])
        run(["llvm-objcopy", "-O", "binary", "-j", ".text", o, b])
    else:
        for pre in ("arm-none-eabi-", "arm-linux-gnueabihf-"):
            if shutil.which(pre + "as"):
                run([pre + "as", "-march=armv7-a", s, "-o", o])
                run([pre + "objcopy", "-O", "binary", "-j", ".text", o, b])
                break
        else:
            die("no ARM assembler found (clang+llvm-objcopy or arm-none-eabi-as)")
    stub = open(b, "rb").read()
    if len(stub) > 0x380:
        die("stub too large")
    return stub


def build(boot, uuid, out, work):
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", uuid):
        die("root UUID must look like 1234abcd-12ab-12ab-12ab-123456abcdef")
    print("[1/6] checking input files")
    inp = check_inputs(boot)
    print("[2/6] unpacking and patching the kernel")
    image = patch_kernel(unpack_zimage(inp["vmlinuz-5.10.27-rk3188"]))
    print("[3/6] building the ramdisk")
    ramdisk = make_ramdisk(inp["uInitrd-5.10.27-rk3188"], uuid)
    print("[4/6] building the device tree")
    dtb = make_dtb(inp["dtb/rk3188-rbox-cs918.dtb"], uuid, len(ramdisk), work)
    print("[5/6] assembling the start-up stub")
    img_len = align(len(image), 32)           # the stub copies 32-byte blocks
    dtb_off = align(IMG_OFF + len(image), 0x40)
    stub = assemble_stub(img_len, dtb_off, work)
    kernel = stub + b"\0" * (IMG_OFF - len(stub)) + image
    kernel += b"\0" * (dtb_off - len(kernel)) + dtb
    print("[6/6] writing the Android-format image")
    # Image ID checked by the stock loader: SHA-1 over kernel, ramdisk and
    # second-stage blobs with their sizes, then header fields 32..576.
    name, cmd = b"", b""
    h = hashlib.sha1()
    for blob in (kernel, ramdisk, b""):
        h.update(blob); h.update(struct.pack("<I", len(blob)))
    h.update(struct.pack("<IIII", TAGS_ADDR, PAGE, 0, 0))
    h.update(name.ljust(16, b"\0")); h.update(cmd.ljust(512, b"\0"))
    hdr = struct.pack("<8s10I16s512s32s", b"ANDROID!", len(kernel), KERNEL_ADDR,
                      len(ramdisk), RAMDISK_ADDR, 0, SECOND_ADDR, TAGS_ADDR,
                      PAGE, 0, 0, name, cmd, h.digest())
    img = bytearray(hdr) + b"\0" * (PAGE - len(hdr))
    for blob in (kernel, ramdisk):
        img += blob + b"\0" * (-len(blob) % PAGE)
    if len(img) > RECOVERY_SIZE:
        die("image larger than the 32 MiB recovery partition")
    open(out, "wb").write(img)
    print("\n%s: %d bytes (%d pages of 16 KiB)" % (out, len(img), len(img) // PAGE))
    print("  md5    %s" % hashlib.md5(img).hexdigest())
    print("  sha256 %s" % sha256(img))
    return sha256(img)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--boot", required=True, help="Armbian /boot folder (or copy)")
    ap.add_argument("--root-uuid", help="UUID of the SD card root partition")
    ap.add_argument("--out", default="recovery.img")
    ap.add_argument("--work", help="keep intermediate files in this folder")
    ap.add_argument("--reference", action="store_true",
                    help="rebuild the tested reference image and compare")
    a = ap.parse_args()
    if a.reference:
        a.root_uuid = REFERENCE_UUID
        if a.out == "recovery.img":
            a.out = "recovery-reference.img"
    elif not a.root_uuid:
        ap.error("--root-uuid is required (or use --reference)")
    work = a.work or tempfile.mkdtemp(prefix="rk3188-build-")
    os.makedirs(work, exist_ok=True)
    try:
        got = build(a.boot, a.root_uuid, a.out, work)
    finally:
        if not a.work:
            shutil.rmtree(work, ignore_errors=True)
    if a.reference:
        if got == REFERENCE_SHA256:
            print("\nREFERENCE MATCH: byte-for-byte identical to the tested image.")
        else:
            print("\nREFERENCE MISMATCH (expected sha256 %s).\nMost likely cause: a "
                  "different dtc version laid out the device tree differently. "
                  "Compare --work output with docs/03-building.md." % REFERENCE_SHA256)
            sys.exit(1)


if __name__ == "__main__":
    main()
