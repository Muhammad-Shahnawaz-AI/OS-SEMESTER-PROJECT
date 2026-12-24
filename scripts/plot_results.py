"""
Generates IEEE-ready comparison plots and a LaTeX summary table directly from
results/raw_results.csv produced by src/simulator.py.
"""
from __future__ import annotations

import csv
import os
from collections import defaultdict
from typing import Dict, List, Tuple

import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 7.5,
    "figure.dpi": 300,
    "savefig.bbox": "tight",
    "axes.grid": True,
    "grid.linestyle": "--",
    "grid.alpha": 0.4,
    "axes.axisbelow": True,
})

WORKLOAD_ORDER = ["balanced", "compute_heavy", "data_heavy", "bursty"]
WORKLOAD_LABELS = ["Balanced", "Compute-Heavy", "Data-Heavy", "Bursty"]
POLICY_ORDER = ["FCFS", "RoundRobin", "StarPU_EFT", "StarPU_EFT_PCIe_Aging"]
POLICY_LABELS = {
    "FCFS": "FCFS",
    "RoundRobin": "Round-Robin",
    "StarPU_EFT": "StarPU EFT (Paper)",
    "StarPU_EFT_PCIe_Aging": "EFT + PCIe + Aging (Ours)",
}
POLICY_COLORS = {
    "FCFS": "#7f7f7f",
    "RoundRobin": "#1f77b4",
    "StarPU_EFT": "#ff7f0e",
    "StarPU_EFT_PCIe_Aging": "#2ca02c",
}


def load_and_summarize(csv_path: str) -> Dict[Tuple[str, str], Dict[str, float]]:
    groups: Dict[Tuple[str, str], List[Dict[str, float]]] = defaultdict(list)
    with open(csv_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            groups[(row["workload"], row["policy"])].append({
                "device": row["device"],
                "arrival_time": float(row["arrival_time"]),
                "exec_time": float(row["exec_time"]),
                "finish_time": float(row["finish_time"]),
                "wait_time": float(row["wait_time"]),
            })

    summary: Dict[Tuple[str, str], Dict[str, float]] = {}
    for (wl, pol), rows in groups.items():
        min_arrival = min(r["arrival_time"] for r in rows)
        makespan = max(r["finish_time"] for r in rows) - min_arrival
        avg_wait = sum(r["wait_time"] for r in rows) / len(rows)
        cpu_busy = sum(r["exec_time"] for r in rows if r["device"] == "CPU")
        gpu_busy = sum(r["exec_time"] for r in rows if r["device"] == "GPU")
        xs = [r["exec_time"] / max(1e-9, r["finish_time"] - r["arrival_time"]) for r in rows]
        jain = (sum(xs) ** 2) / (len(xs) * sum(x ** 2 for x in xs))
        summary[(wl, pol)] = {
            "makespan_s": makespan,
            "avg_wait_s": avg_wait,
            "cpu_util_pct": (cpu_busy / makespan) * 100.0 if makespan > 0 else 0.0,
            "gpu_util_pct": (gpu_busy / makespan) * 100.0 if makespan > 0 else 0.0,
            "jains_fairness": jain,
        }
    return summary


def plot_grouped(summary, metric_key, ylabel, title, out_prefix, ylim=None, fmt=".2f"):
    x = np.arange(len(WORKLOAD_ORDER))
    n = len(POLICY_ORDER)
    width = 0.8 / n
    fig, ax = plt.subplots(figsize=(6.8, 3.3))
    for i, pol in enumerate(POLICY_ORDER):
        vals = [summary.get((wl, pol), {}).get(metric_key, 0.0) for wl in WORKLOAD_ORDER]
        offset = (i - (n - 1) / 2.0) * width
        bars = ax.bar(x + offset, vals, width, label=POLICY_LABELS[pol],
                      color=POLICY_COLORS[pol], edgecolor="black", linewidth=0.4)
        for b in bars:
            h = b.get_height()
            ax.annotate(f"{h:{fmt}}", xy=(b.get_x() + b.get_width() / 2, h),
                        xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=6)
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(WORKLOAD_LABELS)
    if ylim:
        ax.set_ylim(*ylim)
    ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.16), frameon=False)
    fig.savefig(f"{out_prefix}.pdf")
    fig.savefig(f"{out_prefix}.png")
    plt.close(fig)


def plot_utilization(summary, out_prefix):
    x = np.arange(len(WORKLOAD_ORDER))
    n = len(POLICY_ORDER)
    width = 0.8 / n
    fig, (ax_cpu, ax_gpu) = plt.subplots(1, 2, figsize=(7.2, 3.1), sharey=True)
    for i, pol in enumerate(POLICY_ORDER):
        offset = (i - (n - 1) / 2.0) * width
        ax_cpu.bar(x + offset, [summary.get((wl, pol), {}).get("cpu_util_pct", 0.0) for wl in WORKLOAD_ORDER],
                   width, label=POLICY_LABELS[pol], color=POLICY_COLORS[pol], edgecolor="black", linewidth=0.4)
        ax_gpu.bar(x + offset, [summary.get((wl, pol), {}).get("gpu_util_pct", 0.0) for wl in WORKLOAD_ORDER],
                   width, label=POLICY_LABELS[pol], color=POLICY_COLORS[pol], edgecolor="black", linewidth=0.4)
    ax_cpu.set_title("CPU Utilization (%)", fontweight="bold")
    ax_gpu.set_title("GPU Utilization (%)", fontweight="bold")
    ax_cpu.set_ylabel("Utilization (%)")
    for ax in (ax_cpu, ax_gpu):
        ax.set_xticks(x)
        ax.set_xticklabels(WORKLOAD_LABELS)
        ax.set_ylim(0, 105)
    handles, labels = ax_cpu.get_legend_handles_labels()
    fig.legend(handles, labels, ncol=4, loc="lower center", bbox_to_anchor=(0.5, -0.10), frameon=False)
    plt.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(f"{out_prefix}.pdf")
    fig.savefig(f"{out_prefix}.png")
    plt.close(fig)


def main() -> None:
    out_dir = os.path.join("docs", "figures")
    os.makedirs(out_dir, exist_ok=True)
    summary = load_and_summarize(os.path.join("results", "raw_results.csv"))
    plot_grouped(summary, "makespan_s", "Makespan (s) — lower is better",
                 "Total Makespan by Workload and Policy", os.path.join(out_dir, "makespan_comparison"))
    plot_grouped(summary, "avg_wait_s", "Avg. Waiting Time (s) — lower is better",
                 "Average Task Waiting Time", os.path.join(out_dir, "avg_wait_comparison"), fmt=".3f")
    plot_utilization(summary, os.path.join(out_dir, "device_utilization"))
    plot_grouped(summary, "jains_fairness", "Jain's Fairness Index — higher is better",
                 "Scheduling Fairness (Jain's Index)", os.path.join(out_dir, "jains_fairness"),
                 ylim=(0, 1.08), fmt=".3f")
    print(f"Saved 4 IEEE figures (PDF + PNG) to {out_dir}/")


if __name__ == "__main__":
    main()
