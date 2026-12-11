"""Drive DIVA f in headless Vita3K to the first song and capture gameplay.

Usage:
  python3 tools/vita3k/drive.py OUTDIR [--difficulty N] [--shots N] [--refs DIR]

Starts the virtual pad and headless Vita3K, recognises screens by comparing
screenshots with reference images (kept outside Git, default
/mnt/G/mofuchart/vita3k_refs), walks the menus from the attract movie to the
first song of the Rhythm Game list, then saves gameplay screenshots.
Reference names: title, newload, savelist, loadconfirm, loadcomplete, home, play, select,
playthis, prestart.
"""

import argparse
import glob
import os
import subprocess
import sys
import time

from PIL import Image, ImageChops, ImageStat

HERE = os.path.dirname(os.path.abspath(__file__))


def signature(path):
    return Image.open(path).convert("L").resize((96, 54))


def kill_matching(pattern):
    """pkill -f, sparing this process and its ancestors (whose command lines may quote the pattern)."""
    spared, pid = set(), os.getpid()
    while pid > 1:
        spared.add(pid)
        try:
            pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    found = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    for victim in {int(p) for p in found} - spared:
        try:
            os.kill(victim, 15)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--difficulty", type=int, default=0, help="RB presses from Easy")
    ap.add_argument("--shots", type=int, default=16)
    ap.add_argument("--song", type=int, default=0, help="D-pad Down presses from the first song")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--refs", default="/mnt/G/mofuchart/vita3k_refs")
    ap.add_argument("--hold", action="store_true",
                    help="Stop at song select and leave Vita3K running (the list remembers the last song)")
    ap.add_argument("--stop", action="store_true", help="Only stop a previous headless run")
    args = ap.parse_args()
    if args.stop:
        for pattern in ("gamescope --backend headless", "vpad.py"):
            kill_matching(pattern)
        return 0
    out = args.out
    os.makedirs(out, exist_ok=True)
    refs = {os.path.basename(p)[:-4]: signature(p) for p in glob.glob(args.refs + "/*.png")}
    fifo = os.path.join(out, "pad.fifo")

    for pattern in ("gamescope --backend headless", "vpad.py"):
        kill_matching(pattern)
    time.sleep(2)
    subprocess.Popen([sys.executable, os.path.join(HERE, "vpad.py"), fifo],
                     stdout=open(os.path.join(out, "vpad.log"), "w"), stderr=subprocess.STDOUT)
    time.sleep(2)
    subprocess.Popen([os.path.join(HERE, "run_headless.sh"), os.path.join(out, "vita3k.log")])

    done = fifo + ".done"

    def batches():
        try:
            return int(open(done).read() or 0)
        except (OSError, ValueError):
            return 0

    def send(cmd):
        before = batches()
        with open(fifo, "w") as f:
            f.write(cmd + "\n")
        limit = time.time() + 60
        while batches() <= before and time.time() < limit:  # vpad acknowledges each batch
            time.sleep(0.1)

    counter = [0]

    def shot(name=None):
        counter[0] += 1
        path = os.path.join(out, name or f"nav_{counter[0]:03d}") + ".png"
        subprocess.run([os.path.join(HERE, "shot.sh"), path])
        return path

    def state():
        path = shot()
        if not os.path.exists(path):
            return None, path, 999
        sig = signature(path)
        best = min(refs.items(), key=lambda kv: ImageStat.Stat(ImageChops.difference(sig, kv[1])).mean[0])
        score = ImageStat.Stat(ImageChops.difference(sig, best[1])).mean[0]
        return (best[0] if score < 25 else None), path, score

    deadline = time.time() + 420
    time.sleep(40)
    confirmed = False
    while time.time() < deadline:
        name, path, score = state()
        print(f"{time.strftime('%X')} state={name} {os.path.basename(path)} {score:.1f}", flush=True)
        if name is None:
            send("START; WAIT 2500")
        elif name in ("title", "newload"):
            send("A; WAIT 3000")
        elif name == "savelist":
            send("A 300; WAIT 2500")
        elif name == "loadconfirm" and not confirmed:
            send("SRIGHT 600; WAIT 800; A 300; WAIT 5000")  # dialogs ignore the D-pad
            confirmed = True
        elif name in ("loadconfirm", "loadcomplete"):
            send("SDOWN 300; WAIT 500; A 500; WAIT 6000")
        elif name in ("home", "play"):
            send("A; WAIT 5000")
        elif name == "select":
            if args.hold:
                shot("select")
                print(f"holding at song select; send pad commands to {fifo}", flush=True)
                return 0
            for _ in range(args.difficulty):
                send("RB 250; WAIT 1000")
            for _ in range(args.song):
                send("DOWN 200; WAIT 600")
            shot("select")

            def advance(current, nxt, tries=10, settle=60):
                """Press Cross until the screen leaves `current`, then wait for `nxt`."""
                for _ in range(tries):
                    send("A 250; WAIT 2000")
                    if state()[0] != current:
                        break
                limit = time.time() + settle
                while nxt and state()[0] != nxt and time.time() < limit:
                    time.sleep(1)

            advance("select", "playthis")
            advance("playthis", "prestart")  # the song loads behind a NOW LOADING screen
            time.sleep(3)
            advance("prestart", None)
            for k in range(1, args.shots + 1):
                time.sleep(args.interval)
                shot(f"play_{k:02d}")
            print("done", flush=True)
            return 0
    print("timeout", flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
