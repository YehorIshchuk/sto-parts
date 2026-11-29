"""ЛР4. Часовий ряд CPU та RAM сервісів під час навантажувального тесту.

Кожні ~1–2 с записує рядок на кожну групу сервісів, доки не отримає SIGTERM/SIGINT:

    python3 scripts/lab4/sample_resources.py docker resources.csv   # контейнери (docker stats)
    python3 scripts/lab4/sample_resources.py proc   resources.csv   # процеси Linux (/proc)

Формат CSV: ts,group,cpu_cores,mem_mb
  cpu_cores — 1.0 = одне повністю завантажене ядро;
  group     — api | postgres | nginx | redis | locust | _capacity.
Рядок _capacity містить ресурси машини (ядра, ГБ RAM) — для розрахунку % завантаження.
"""

from __future__ import annotations

import csv
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

running = True


def _stop(*_):
    global running
    running = False


# ---------- Docker ----------
_UNITS = {
    "B": 1 / 2**20,
    "KiB": 1 / 1024,
    "MiB": 1,
    "GiB": 1024,
    "kB": 1 / 1024,
    "MB": 1,
    "GB": 1000,
}


def _mem_mb(text: str) -> float:
    m = re.match(r"([\d.]+)\s*([A-Za-z]+)", text.split("/")[0].strip())
    return float(m.group(1)) * _UNITS.get(m.group(2), 1) if m else 0.0


def _group_from_container(name: str) -> str | None:
    if re.search(r"api-\d", name):
        return "api"
    if "locust" in name:
        return "locust"
    for key, group in (("db", "postgres"), ("nginx", "nginx"), ("redis", "redis")):
        if re.search(rf"[-_]{key}([-_]|$)", name):
            return group
    return None


def docker_capacity() -> tuple[float, float]:
    out = subprocess.run(
        ["docker", "info", "--format", "{{.NCPU}} {{.MemTotal}}"], capture_output=True, text=True
    ).stdout.split()
    return float(out[0]), int(out[1]) / 2**20


def sample_docker() -> tuple[dict[str, float], dict[str, float]]:
    out = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
        capture_output=True,
        text=True,
    ).stdout
    cpu: dict[str, float] = {}
    mem: dict[str, float] = {}
    for line in out.splitlines():
        row = json.loads(line)
        group = _group_from_container(row["Name"])
        if group:
            cpu[group] = cpu.get(group, 0) + float(row["CPUPerc"].rstrip("%") or 0) / 100
            mem[group] = mem.get(group, 0) + _mem_mb(row["MemUsage"])
    return cpu, mem


# ---------- /proc (локальний стенд без Docker) ----------
def _group_from_cmdline(cmd: str) -> str | None:
    if "uvicorn" in cmd:
        return "api"
    if "locust" in cmd:
        return "locust"
    if cmd.startswith("postgres"):
        return "postgres"
    if cmd.startswith("nginx"):
        return "nginx"
    if "redis-server" in cmd:
        return "redis"
    return None


def _pss_mb(proc: Path, rss_bytes: int) -> float:
    try:
        for line in (proc / "smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return rss_bytes / 2**20


def proc_capacity() -> tuple[float, float]:
    mem_kb = next(
        int(line.split()[1])
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemTotal:")
    )
    return float(os.cpu_count() or 1), mem_kb / 1024


def _proc_ticks() -> tuple[dict[str, float], dict[str, float]]:
    hz, page = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
    ticks: dict[str, float] = {}
    rss: dict[str, float] = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            cmd = (proc / "cmdline").read_text().replace("\0", " ").strip()
            fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        group = _group_from_cmdline(cmd)
        if group:
            ticks[group] = ticks.get(group, 0) + (int(fields[11]) + int(fields[12])) / hz
            rss[group] = rss.get(group, 0) + _pss_mb(proc, int(fields[21]) * page)
    return ticks, rss


def main() -> None:
    mode, out_path = sys.argv[1], sys.argv[2]
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    cores, mem_total = docker_capacity() if mode == "docker" else proc_capacity()

    with open(out_path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ts", "group", "cpu_cores", "mem_mb"])
        w.writerow([round(time.time(), 1), "_capacity", cores, round(mem_total, 1)])
        prev, prev_t = (_proc_ticks()[0], time.time()) if mode == "proc" else ({}, 0.0)
        while running:
            if mode == "docker":
                cpu, mem = sample_docker()  # сам виклик триває ~1–2 с
            else:
                time.sleep(1)
                ticks, mem = _proc_ticks()
                now = time.time()
                cpu = {g: max(ticks[g] - prev.get(g, 0), 0) / (now - prev_t) for g in ticks}
                prev, prev_t = ticks, now
            ts = round(time.time(), 1)
            for group in sorted(set(cpu) | set(mem)):
                w.writerow([ts, group, round(cpu.get(group, 0), 3), round(mem.get(group, 0), 1)])
            fh.flush()


if __name__ == "__main__":
    main()
