"""Photograph the Vivado GUI at each step of vivado_gui_shots.tcl.

    python Report/scripts/vivado_gui_shots.py <design.dcp> <out dir>

Runs Vivado twice in GUI mode on the routed checkpoint (from C:/vrep, a
short path). The first session maximises the Device panel and saves the
die, the die with each module coloured, and a close-up of those cells
(found in the picture and zoomed onto with the mouse wheel). The second
maximises the report panel and saves the Power, Utilization and Timing
reports. Pictures go to <out dir>/vivado_<step>.png. Windows only; the
click positions are those of Vivado's Default Layout on a maximised window.
"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

from PIL import ImageGrab

VIVADO = r"C:\Xilinx\Vivado\2023.1\bin\vivado.bat"
HERE = os.path.dirname(os.path.abspath(__file__))
FLAGS = r"C:\vrep\shot_flags"
user32 = ctypes.windll.user32
ctypes.windll.shcore.SetProcessDpiAwareness(2)   # physical pixels throughout

DEVICE_MAX = (698, 202)     # the Device panel's title: a double-click maximises it
REPORT_MAX = (66, 699)      # the bottom panel's first tab: likewise


def vivado_window():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if "Vivado 2023" in buf.value:
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def front():
    hwnd = vivado_window()
    user32.ShowWindow(hwnd, 3)                  # SW_MAXIMIZE
    user32.SetForegroundWindow(hwnd)
    time.sleep(2)
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (max(r.left, 0), max(r.top, 0), r.right, r.bottom)


def click(x, y, wheel=0, double=False):
    user32.SetCursorPos(x, y)
    time.sleep(0.5)
    if wheel:
        for _ in range(abs(wheel)):
            user32.mouse_event(0x0800, 0, 0, 120 if wheel > 0 else -120, 0)   # WHEEL
            time.sleep(0.6)
    else:
        for _ in range(2 if double else 1):
            user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
            time.sleep(0.05)
            user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
            time.sleep(0.08)
    time.sleep(2.5)


def drag(x0, y0, x1, y1):
    """A left-button drag down and right: Vivado's device view zooms to it."""
    user32.SetCursorPos(x0, y0)
    time.sleep(0.4)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    for k in range(1, 21):
        time.sleep(0.03)
        user32.SetCursorPos(x0 + (x1 - x0) * k // 20, y0 + (y1 - y0) * k // 20)
    time.sleep(0.2)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(3)


def shoot(path):
    box = front()
    user32.SetCursorPos(960, 140)              # off the canvas: no tooltip
    time.sleep(2)
    im = ImageGrab.grab(bbox=box, all_screens=True)
    im.save(path)
    print("wrote", path)
    return im


def highlighted_box(base, im, top=285, bottom=1050):
    """Box round the highlighted cells: what changed between the plain
    device picture and the highlighted one, grown by a margin."""
    from PIL import Image
    a, b = base.convert("RGB"), im.convert("RGB")
    pa, pb = a.load(), b.load()
    mask = Image.new("L", b.size, 0)
    pm = mask.load()
    for y in range(top, min(bottom, b.size[1]), 2):
        for x in range(50, b.size[0] - 30, 2):
            r, g, bb_ = pb[x, y]
            if max(r, g, bb_) > 200 and min(r, g, bb_) < 60 and pa[x, y] != pb[x, y]:
                pm[x, y] = 255                  # newly a pure colour: a highlighted cell
    bb = mask.getbbox()
    if not bb:
        return None
    m = 40
    return bb[0] - m, bb[1] - m, bb[2] + m, bb[3] + m


def focused_top(im):
    """Top edge of the focused panel: Vivado borders it in (74, 124, 206)."""
    px = im.convert("RGB").load()
    w, h = im.size
    for y in range(200, h - 100):
        n = sum(1 for x in range(0, w, 8) if px[x, y] == (74, 124, 206))
        if n > w // 8 // 2:
            return y
    return None


def session(dcp, out, mode):
    os.makedirs(FLAGS, exist_ok=True)
    for f in os.listdir(FLAGS):
        os.remove(os.path.join(FLAGS, f))
    proc = subprocess.Popen([VIVADO, "-mode", "gui", "-nojournal", "-nolog", "-source",
                             os.path.join(HERE, "vivado_gui_shots.tcl").replace("\\", "/"),
                             "-tclargs", dcp, FLAGS.replace("\\", "/"), mode], cwd=r"C:\vrep",
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    done, t0, first, shots = set(), time.time(), True, {}
    while not os.path.exists(os.path.join(FLAGS, "all.done")) and time.time() - t0 < 900:
        for f in sorted(os.listdir(FLAGS)):
            name = f[:-6]
            if not f.endswith(".ready") or name in done:
                continue
            time.sleep(3)
            front()
            if first and mode == "reports":     # maximise the report panel once
                for _ in range(2):
                    top = focused_top(ImageGrab.grab(bbox=front(), all_screens=True))
                    print("report panel top", top)
                    if top is None or top < 300:
                        break
                    click(60, top + 23, double=True)
                    time.sleep(2)
                first = False
            if first:                            # maximise the panel once
                for _ in range(2):
                    # the Netlist panel shows white here until a panel is maximised
                    probe = ImageGrab.grab(bbox=(280, 380, 300, 400), all_screens=True)
                    if probe.convert("L").getextrema()[0] < 200:
                        break
                    click(*(DEVICE_MAX if mode == "device" else REPORT_MAX), double=True)
                    time.sleep(2)
                first = False
            if name == "prep":
                open(os.path.join(FLAGS, name + ".done"), "w").close()
                done.add(name)
                continue
            im = shoot(os.path.join(out, "vivado_%s.png" % name))
            shots[name] = im
            if name == "device_modules" and "device" in shots:
                b = highlighted_box(shots["device"], im)
                print("highlighted cells in", b)
                if b:
                    drag(*b)
                    shoot(os.path.join(out, "vivado_device_zoom.png"))
            open(os.path.join(FLAGS, name + ".done"), "w").close()
            done.add(name)
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    try:
        log, _ = proc.communicate(timeout=120)
        for line in log.splitlines():
            if line.startswith("SHOT:"):
                print(line)
    except subprocess.TimeoutExpired:
        proc.kill()


def main():
    dcp, out = sys.argv[1], os.path.abspath(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    for mode in (sys.argv[3:] or ["device", "reports"]):
        session(dcp, out, mode)


if __name__ == "__main__":
    main()
