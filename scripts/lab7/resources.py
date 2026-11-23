"""Монітор CPU та RAM сервісів під час навантажувального тесту.

Знімає показники кожну секунду, доки не отримає SIGTERM/SIGINT, і друкує
підсумок у JSON: середнє і пікове CPU та RSS для кожної групи сервісів.

    python3 scripts/lab7/resources.py proc   > stats.json   # процеси Linux (/proc)
    python3 scripts/lab7/resources.py docker > stats.json   # контейнери (docker stats)

CPU — у «ядрах» (1.0 = одне повністю завантажене ядро), RAM — у МБ (PSS для proc).
"""

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

GROUPS = ("api", "postgres", "nginx", "redis")
running = True


def _stop(*_):
    global running
    running = False


def _group_from_cmdline(cmd: str) -> str | None:
    if "uvicorn" in cmd:
        return "api"
    if cmd.startswith("postgres"):
        return "postgres"
    if cmd.startswith("nginx"):
        return "nginx"
    if "redis-server" in cmd:
        return "redis"
    return None


def _pss_mb(proc: Path, rss_bytes: int) -> float:
    """PSS: спільна пам'ять ділиться між процесами (інакше PostgreSQL рахується в рази більше)."""
    try:
        for line in (proc / "smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return rss_bytes / 2**20


def sample_proc() -> tuple[dict[str, float], dict[str, float]]:
    """Сумарні CPU-тіки та RSS (МБ) по групах процесів."""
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


def run_proc() -> list[dict]:
    samples = []
    prev, prev_t = sample_proc()[0], time.time()
    while running:
        time.sleep(1)
        ticks, rss = sample_proc()
        now = time.time()
        dt = now - prev_t
        cpu = {g: max(ticks.get(g, 0) - prev.get(g, 0), 0) / dt for g in ticks}
        samples.append({"cpu": cpu, "mem": rss})
        prev, prev_t = ticks, now
    return samples


_UNITS = {"B": 1 / 2**20, "KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "kB": 1 / 1024, "MB": 1}


def _mem_mb(text: str) -> float:
    m = re.match(r"([\d.]+)\s*([A-Za-z]+)", text.split("/")[0].strip())
    return float(m.group(1)) * _UNITS.get(m.group(2), 1) if m else 0.0


def _group_from_container(name: str) -> str | None:
    if re.search(r"api-\d", name):
        return "api"
    for key, group in (("db", "postgres"), ("nginx", "nginx"), ("redis", "redis")):
        if re.search(rf"[-_]{key}[-_]", name):
            return group
    return None


def run_docker() -> list[dict]:
    samples = []
    while running:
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
                cpu[group] = cpu.get(group, 0) + float(row["CPUPerc"].rstrip("%")) / 100
                mem[group] = mem.get(group, 0) + _mem_mb(row["MemUsage"])
        if cpu:
            samples.append({"cpu": cpu, "mem": mem})
    return samples


def summarize(samples: list[dict]) -> dict:
    # Перший і останній замір — перехідні (прогрів/зупинка), відкидаємо.
    core = samples[1:-1] or samples
    result = {}
    for group in GROUPS:
        cpu = [s["cpu"].get(group, 0) for s in core]
        mem = [s["mem"].get(group, 0) for s in core]
        if any(mem):
            result[group] = {
                "cpu_avg_cores": round(sum(cpu) / len(cpu), 2),
                "cpu_max_cores": round(max(cpu), 2),
                "mem_avg_mb": round(sum(mem) / len(mem), 1),
                "mem_max_mb": round(max(mem), 1),
            }
    total_cpu = [sum(s["cpu"].values()) for s in core]
    total_mem = [sum(s["mem"].get(g, 0) for g in GROUPS) for s in core]
    result["total"] = {
        "cpu_avg_cores": round(sum(total_cpu) / len(total_cpu), 2),
        "mem_max_mb": round(max(total_mem), 1),
    }
    result["samples"] = len(core)
    return result


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    data = run_docker() if sys.argv[1:] == ["docker"] else run_proc()
    print(json.dumps(summarize(data), ensure_ascii=False))
