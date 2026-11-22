"""Скільки ядер CPU споживає кожна група процесів під навантаженням wrk.

Рахує приріст utime+stime з /proc за вікно вимірювання (лише Linux).
Запуск: python3 scripts/lab6/cpu_share.py URL [секунд=10]
"""

import os
import subprocess
import sys
import time
from pathlib import Path

HZ = os.sysconf("SC_CLK_TCK")
GROUPS = ("uvicorn", "postgres", "nginx", "wrk")


def classify(cmdline: str) -> str | None:
    if cmdline.startswith("wrk"):
        return "wrk"
    return next((g for g in GROUPS[:3] if g in cmdline), None)


def sample() -> dict[str, int]:
    ticks: dict[str, int] = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            stat = (proc / "stat").read_text()
            cmdline = (proc / "cmdline").read_text().replace("\0", " ")
        except OSError:
            continue
        group = classify(cmdline)
        if group:
            fields = stat.rsplit(")", 1)[1].split()
            ticks[group] = ticks.get(group, 0) + int(fields[11]) + int(fields[12])
    return ticks


def main() -> None:
    url = sys.argv[1]
    window = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    load = subprocess.Popen(
        ["wrk", "-t2", "-c50", f"-d{window + 4}s", url], stdout=subprocess.DEVNULL
    )
    time.sleep(2)  # даємо навантаженню вийти на сталий режим
    before, started = sample(), time.time()
    time.sleep(window)
    after, elapsed = sample(), time.time() - started
    load.wait()

    total = 0.0
    for group in GROUPS:
        cores = (after.get(group, 0) - before.get(group, 0)) / HZ / elapsed
        total += cores
        print(f"  {group:<9} {cores:4.2f} ядра")
    print(f"  {'РАЗОМ':<9} {total:4.2f} з {os.cpu_count()} ядер")


if __name__ == "__main__":
    main()
