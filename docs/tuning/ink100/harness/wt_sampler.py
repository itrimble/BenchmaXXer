#!/usr/bin/env python3
"""wt_sampler.py OUT.csv [INTERVAL_S]: sample the amdgpu iGPU and CPU sensors of this box until killed.

Columns: epoch, gpu_power_w (power1_average, falls back to power1_input), gpu_edge_c, gpu_sclk_mhz, cpu_tctl_c,
gtt_used_gib, mem_available_gib. Stdlib only; reads sysfs, needs no root. Used by wt_bench.py (local box) and started
over ssh on the second StrixFold box so both boxes' power and temperature are on record for every measured window.
"""
import glob, os, sys, time


def first(paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def hwmon(name):
    for h in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            if open(os.path.join(h, "name")).read().strip() == name:
                return h
        except OSError:
            pass
    return None


def rd(p, scale=1.0):
    try:
        return int(open(p).read().split()[0]) / scale
    except Exception:
        return None


def main():
    out, iv = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    g, k = hwmon("amdgpu"), hwmon("k10temp")
    card = first(sorted(glob.glob("/sys/class/drm/card*/device/mem_info_gtt_used")))
    pw = first([os.path.join(g, "power1_average"), os.path.join(g, "power1_input")]) if g else None
    with open(out, "a", buffering=1) as f:
        if f.tell() == 0:
            f.write("epoch,gpu_power_w,gpu_edge_c,gpu_sclk_mhz,cpu_tctl_c,gtt_used_gib,mem_available_gib\n")
        while True:
            ma = None
            try:
                for line in open("/proc/meminfo"):
                    if line.startswith("MemAvailable:"):
                        ma = int(line.split()[1]) / 2**20
                        break
            except OSError:
                pass
            vals = [time.time(), rd(pw, 1e6) if pw else None, rd(os.path.join(g, "temp1_input"), 1e3) if g else None,
                    rd(os.path.join(g, "freq1_input"), 1e6) if g else None,
                    rd(os.path.join(k, "temp1_input"), 1e3) if k else None, rd(card, 2**30) if card else None, ma]
            f.write(",".join("" if v is None else f"{v:.3f}" for v in vals) + "\n")
            time.sleep(iv)


if __name__ == "__main__":
    main()
