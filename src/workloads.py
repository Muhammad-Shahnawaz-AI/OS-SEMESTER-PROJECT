"""
Deterministic synthetic workload generator for CPU/GPU scheduling experiments.
Exports and loads workloads as CSV so runs are 100% reproducible.
"""
from __future__ import annotations

import csv
import os
import random
from typing import List

from src.models import Task


def generate_workload(name: str, num_tasks: int = 100, seed: int = 42) -> List[Task]:
    """
    Generates deterministic workloads so all scheduling policies are judged
    on the exact same task stream.
      - 'balanced':      50% GPU-friendly (compute-heavy), 50% CPU-friendly (control-heavy)
      - 'compute_heavy': 80% GPU-friendly, 20% CPU-friendly
      - 'data_heavy':    large input/output buffers stressing PCIe transfer cost
      - 'bursty':        alternating quiet periods and heavy bursts stressing queues & aging
    """
    rng = random.Random(seed)
    tasks: List[Task] = []
    t = 0.0

    for i in range(num_tasks):
        if name == "bursty":
            if (i // 15) % 2 == 0:
                t += rng.expovariate(1.0 / 0.002)  # tight burst
            else:
                t += rng.expovariate(1.0 / 0.030)  # calm gap
        else:
            t += rng.expovariate(1.0 / 0.015)

        if name == "compute_heavy":
            is_compute = rng.random() < 0.8
        elif name in ("data_heavy", "bursty", "balanced"):
            is_compute = rng.random() < 0.5
        else:
            raise ValueError(f"Unknown workload name: {name}")

        if is_compute:
            gpu_time = rng.uniform(0.008, 0.025)
            cpu_time = gpu_time * rng.uniform(4.0, 8.0)
            t_type = "compute_heavy"
        else:
            cpu_time = rng.uniform(0.005, 0.018)
            gpu_time = cpu_time * rng.uniform(1.5, 3.0)
            t_type = "control_heavy"

        if name == "data_heavy":
            data_in = rng.uniform(50e6, 250e6)   # 50–250 MB
            data_out = rng.uniform(20e6, 100e6)  # 20–100 MB
        else:
            data_in = rng.uniform(1e6, 20e6)     # 1–20 MB
            data_out = rng.uniform(0.5e6, 10e6)  # 0.5–10 MB

        tasks.append(
            Task(
                task_id=i,
                arrival_time=round(t, 6),
                priority=rng.randint(1, 3),
                data_in_bytes=round(data_in, 1),
                data_out_bytes=round(data_out, 1),
                exec_times={"CPU": round(cpu_time, 6), "GPU": round(gpu_time, 6)},
                task_type=t_type,
            )
        )

    return tasks


def save_workload_csv(tasks: List[Task], filepath: str) -> None:
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "task_id", "arrival_time", "priority", "data_in_bytes",
                "data_out_bytes", "cpu_exec_time", "gpu_exec_time", "task_type",
            ],
        )
        writer.writeheader()
        for t in tasks:
            writer.writerow({
                "task_id": t.task_id,
                "arrival_time": t.arrival_time,
                "priority": t.priority,
                "data_in_bytes": t.data_in_bytes,
                "data_out_bytes": t.data_out_bytes,
                "cpu_exec_time": t.exec_times["CPU"],
                "gpu_exec_time": t.exec_times["GPU"],
                "task_type": t.task_type,
            })
