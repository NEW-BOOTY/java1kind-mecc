# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Resource awareness: memory, disk, cpu — read from /proc and shutil, stdlib only."""
import os
import shutil


def memory_info():
    info = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:", "SwapTotal:"):
                    info[parts[0].rstrip(":")] = int(parts[1])  # kB
    except OSError:
        pass
    return {
        "total_mb": round(info.get("MemTotal", 0) / 1024),
        "available_mb": round(info.get("MemAvailable", 0) / 1024),
        "swap_total_mb": round(info.get("SwapTotal", 0) / 1024),
    }


def disk_info(path):
    usage = shutil.disk_usage(path)
    return {
        "path": str(path),
        "total_gb": round(usage.total / (1024 ** 3), 2),
        "used_gb": round(usage.used / (1024 ** 3), 2),
        "free_gb": round(usage.free / (1024 ** 3), 2),
    }


def cpu_info():
    return {"cpus": os.cpu_count() or 0, "loadavg": [round(x, 2) for x in os.getloadavg()]}


def snapshot(path="."):
    return {"memory": memory_info(), "disk": disk_info(path), "cpu": cpu_info()}


def heavy_op_allowed(config):
    """A heavy operation (install, full scan) may proceed only above the memory floor."""
    floor = int(config.get("min_available_memory_mb_for_heavy_ops", 256))
    avail = memory_info()["available_mb"]
    return (avail >= floor, avail, floor)
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
