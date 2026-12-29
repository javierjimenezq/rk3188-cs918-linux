# 7. Known issues and open questions

## Built-in Ethernet freezes the box

The Ethernet port is a USB SR9700 chip, handled by the `dm9601` driver.
- **Plugged in at boot,** the cable froze the box before it even mounted the
  SD card (seen twice).
- **Plugged in after boot,** it sometimes worked. Other times the box stopped
  right after the link came up, with
  `dwc2 … ChHltd set, but reason is unknown` in the log.
- **The driver misreports the link.** It says "link up" with no cable, so
  Linux keeps routing through a dead `eth0` after the cable is pulled.

**Workaround:** use a USB Wi-Fi adapter and blacklist `dm9601`. Not
investigated further. To keep the chip off the USB bus as well, a udev rule
switches it off at every start:
```
echo 'ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="0fe6", ATTR{idProduct}=="9700", ATTR{authorized}="0"' > /etc/udev/rules.d/90-no-ethernet.rules
```

## USB Wi-Fi: slowdowns on a weak signal

With a Realtek 8811AU adapter (`rtl88XXau` driver) on a distant 5 GHz access
point, downloads crawled after a while, with retries, and new SSH
connections timed out even though `ping` still worked. A reboot helped only
briefly. Moving to a closer access point (signal about -60 dBm, 434 Mbit/s
link) fixed it: several hundred MB then downloaded at 2–3.5 MB/s with no
retries. Check `iw dev wlan0 link` first. With NetworkManager, give the
nearest network a higher `connection.autoconnect-priority`.
*Not yet tested: whether it stays stable over days.*

## Wi-Fi: NetworkManager gives up after the access point refuses it

Seen twice in three days (Debian 13, NetworkManager 1.52.1, Realtek 8811AU).
The box kept running; only the network was lost, until a restart.

1. The link drops (`CTRL-EVENT-DISCONNECTED ... reason=0`). Short drops come
   back by themselves within seconds.
2. When the network is not seen for about 15 seconds, NetworkManager marks the
   connection failed (`ssid-not-found`) and tries again. The access point
   refuses a few times (`CTRL-EVENT-ASSOC-REJECT status_code=1`).
3. NetworkManager then takes it as a wrong password,
   `state change: config -> failed (reason 'no-secrets')`, and **stops
   trying**. That happens even with `autoconnect-retries 0` and the password
   stored on the box (`psk-flags 0`). A headless box has nobody to type a
   password, so it stays offline.

Re-plugging the adapter did not bring it back; restarting the box did.

**Workaround:** [`tools/install-wifi-watch.sh`](../tools/install-wifi-watch.sh)
installs a check that runs every 5 minutes. If the link is down, it runs
`nmcli connection up` on the known networks in range, which clears the failed
state. While no known network is in range (the access points are off), it
waits; if the adapter sees no network at all, it resets the adapter on its USB
port. Each action is logged in `/var/log/wifi-watch.log`.

Result so far: during a four-hour night outage of the access points, the box
stayed up, and rejoined the network a second after the access point came back,
with no restart.

## USB audio: about 0.5 % of blocks missing behind the internal hub

*Open question.* A USB measurement microphone (full speed, 44.1 kHz, 16-bit
stereo, synchronous endpoint) on the internal hub loses about 36 of the 7,200
half-second blocks recorded per hour, steadily, day and night, with no error in
`dmesg`. The same microphone on an x86 board loses none. The rate did not change
with the box idle, so CPU load is not the cause. Switching off the built-in
Ethernet chip on the same hub changed nothing either. Next test: the USB port
that is not behind the hub.

## One unexplained stop

On the sixth day of running (Debian 13, idle, no jobs running) the box stopped
answering overnight. The TV showed "no signal", and the box did not restart by
itself. A power cycle brought it back normally. The cause is unknown: at the
time, Armbian kept the logs in RAM and saved them only at the daily log
rotation, so the last saved entry was hours before the stop. The logs now go
straight to the card. If it happens again:

1. Look at the TV before cutting the power.
2. With the box's USB cable on a PC, check `lsusb` for `2207:310b`: that would
   mean it fell into the loader's flashing mode rather than hanging in Linux.
3. After the power cycle, read `journalctl -b -1`.

## HDMI is limited to 1280×720

The Armbian IT66121 driver drives the chip with 12-bit dual-edge pixels and
caps the pixel clock at 74.25 MHz, so 720p is the maximum. Many TVs crop the
edges ("overscan"); set the TV's picture size to "full pixel" or "just scan".

## The real-time clock

The board has a PCF8563 RTC with no backup supply.
- **Restart with the power kept:** it keeps the time.
- **Power removed (tested, about 13 minutes off):** the time is lost. At the next
  boot the kernel reports "low voltage detected, date/time is not reliable", and
  `fake-hwclock` restores the last saved time.

So the clock is behind after every power cut, until the network returns and NTP
corrects it. Start time-sensitive services after the clock is synchronised, with
a time limit, so they also start when there is no network.

## The internal NAND can't be used by Linux

The 8 GB NAND is organised by Rockchip's closed-source translation layer
(FTL).
- **The old way:** Linux could use it in the past only with Rockchip's own
  3.0.36 kernel and its closed `rknand` driver. Modern Debian can't run on
  that kernel: glibc needs 3.2 or newer.
- **The open driver:** the kernel used here includes the open raw NAND
  controller driver (`rockchip,rk2928-nfc`, which covers the RK3188), but raw
  access can't read Rockchip's FTL. Using the NAND that way means erasing it.
  That destroys Android and the loader's partitions, including the way this
  project boots. On MLC NAND, UBI also needs SLC mode, which halves the
  capacity.

This project leaves the NAND alone apart from `recovery` and `misc`.

## The OTG port is host-only under Linux

See docs/01. Never connect it to a PC while Linux runs.

## Things not tested

- Other CS918 board revisions and other RK3188 boxes.
- CPU speeds above 1.2 GHz: the cooling needs checking first.
- Suspend and resume.
- The AP6210 built-in Wi-Fi and Bluetooth.
- 1080p HDMI: it would need the driver changed to 24-bit mode.
