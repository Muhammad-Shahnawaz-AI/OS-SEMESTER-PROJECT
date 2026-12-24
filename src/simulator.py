"""
StarPU-based Concurrent CPU/GPU Heterogeneous Task Scheduling Simulator.
Runs a multi-threaded producer-consumer dispatcher with strict lock ordering:
    queue_lock -> device_lock -> pcie_lock
"""
from __future__ import annotations

import csv
import os
import threading
from typing import Dict, List, Tuple

from src.models import Device, PCIeBus, SchedulerSyncContext, Task, TaskResult
from src.policies import compute_est_eft
from src.workloads import generate_workload, save_workload_csv


ALL_WORKLOADS = ["balanced", "compute_heavy", "data_heavy", "bursty"]
ALL_POLICIES = ["FCFS", "RoundRobin", "StarPU_EFT", "StarPU_EFT_PCIe_Aging"]


def run_policy(
    policy: str,
    workload_name: str,
    tasks: List[Task],
    aging_alpha: float = 0.25,
) -> Tuple[List[TaskResult], Dict[str, float]]:
    if not tasks:
        raise ValueError("Task list must not be empty.")

    sync = SchedulerSyncContext()
    devices = [
        Device(name="CPU", is_gpu=False),
        Device(name="GPU", is_gpu=True),
    ]
    pcie = PCIeBus()

    ready_queue: List[Task] = []
    producer_done = False
    results: List[TaskResult] = []
    rr_index = 0

    def producer() -> None:
        nonlocal producer_done
        for task in tasks:
            with sync.tasks_available:
                ready_queue.append(task)
                sync.tasks_available.notify()
        with sync.tasks_available:
            producer_done = True
            sync.tasks_available.notify_all()

    def dispatcher() -> None:
        nonlocal rr_index
        while True:
            # Lock Level 1: queue_lock (via Condition)
            with sync.tasks_available:
                while not ready_queue and not producer_done:
                    sync.tasks_available.wait()
                if not ready_queue and producer_done:
                    return

                if policy == "StarPU_EFT_PCIe_Aging" and len(ready_queue) > 1:
                    current_ref_t = max(t.arrival_time for t in ready_queue)
                    task = max(
                        ready_queue,
                        key=lambda t: t.priority + aging_alpha * (current_ref_t - t.arrival_time),
                    )
                    ready_queue.remove(task)
                else:
                    task = ready_queue.pop(0)

            # Release queue_lock BEFORE entering Lock Level 2 -> Lock Level 3
            with sync.device_lock:
                with sync.pcie_lock:
                    model_contention = (policy == "StarPU_EFT_PCIe_Aging")

                    if policy == "FCFS":
                        chosen = min(devices, key=lambda d: d.ready_time)
                    elif policy == "RoundRobin":
                        chosen = devices[rr_index % len(devices)]
                        rr_index += 1
                    elif policy in ("StarPU_EFT", "StarPU_EFT_PCIe_Aging"):
                        chosen = min(
                            devices,
                            key=lambda d: compute_est_eft(
                                task, d, pcie, model_pcie_contention=model_contention
                            )[3],
                        )
                    else:
                        raise ValueError(f"Unknown policy: {policy}")

                    t_xfer, pcie_wait, est, eft = compute_est_eft(
                        task, chosen, pcie, model_pcie_contention=model_contention
                    )

                    chosen.ready_time = eft
                    chosen.busy_time += task.exec_times[chosen.name]
                    chosen.resident_tasks.add(task.task_id)

                    if chosen.is_gpu and t_xfer > 0:
                        xfer_start = (
                            max(task.arrival_time, pcie.free_time)
                            if model_contention
                            else task.arrival_time
                        )
                        pcie.free_time = max(pcie.free_time, xfer_start + t_xfer)

                    turnaround = max(0.0, eft - task.arrival_time)
                    results.append(
                        TaskResult(
                            policy=policy,
                            workload=workload_name,
                            task_id=task.task_id,
                            task_type=task.task_type,
                            priority=task.priority,
                            device=chosen.name,
                            arrival_time=round(task.arrival_time, 6),
                            transfer_time=round(t_xfer, 6),
                            pcie_wait_time=round(pcie_wait, 6),
                            start_time=round(est, 6),
                            exec_time=round(task.exec_times[chosen.name], 6),
                            finish_time=round(eft, 6),
                            wait_time=round(max(0.0, est - task.arrival_time), 6),
                            turnaround_time=round(turnaround, 6),
                        )
                    )

    t_prod = threading.Thread(target=producer, name="ProducerThread")
    t_disp = threading.Thread(target=dispatcher, name="DispatcherThread")
    t_prod.start()
    t_disp.start()
    t_prod.join()
    t_disp.join()

    min_arrival = min(t.arrival_time for t in tasks)
    makespan = max(r.finish_time for r in results) - min_arrival
    avg_wait = sum(r.wait_time for r in results) / len(results)
    throughput = len(results) / makespan if makespan > 0 else 0.0
    cpu_util = next(d for d in devices if d.name == "CPU").busy_time / makespan if makespan > 0 else 0.0
    gpu_util = next(d for d in devices if d.name == "GPU").busy_time / makespan if makespan > 0 else 0.0

    xs = [r.exec_time / max(1e-9, r.turnaround_time) for r in results]
    jain = (sum(xs) ** 2) / (len(xs) * sum(x ** 2 for x in xs))

    # 95th percentile waiting time (tail latency)
    sorted_waits = sorted(r.wait_time for r in results)
    p95_idx = min(len(sorted_waits) - 1, int(0.95 * len(sorted_waits)))
    p95_wait = sorted_waits[p95_idx]

    summary = {
        "policy": policy,
        "workload": workload_name,
        "num_tasks": len(results),
        "makespan_s": round(makespan, 4),
        "avg_wait_s": round(avg_wait, 4),
        "p95_wait_s": round(p95_wait, 4),
        "throughput_tps": round(throughput, 2),
        "cpu_util": round(cpu_util, 4),
        "gpu_util": round(gpu_util, 4),
        "jains_fairness": round(jain, 4),
    }
    return results, summary


def main(num_tasks: int = 100, seed: int = 42) -> None:
    all_task_results: List[TaskResult] = []
    summaries: List[Dict[str, float]] = []

    print(
        f"{'Workload':<14} {'Policy':<22} {'Makespan(s)':>11} {'AvgWait(s)':>11} "
        f"{'P95Wait(s)':>11} {'Thru(t/s)':>10} {'CPU_U':>7} {'GPU_U':>7} {'Jain':>7}"
    )
    print("-" * 108)

    for wl in ALL_WORKLOADS:
        tasks = generate_workload(wl, num_tasks=num_tasks, seed=seed)
        save_workload_csv(tasks, os.path.join("workloads", f"{wl}.csv"))
        for pol in ALL_POLICIES:
            task_res, summary = run_policy(pol, wl, tasks)
            all_task_results.extend(task_res)
            summaries.append(summary)
            print(
                f"{summary['workload']:<14} {summary['policy']:<22} "
                f"{summary['makespan_s']:>11.4f} {summary['avg_wait_s']:>11.4f} "
                f"{summary['p95_wait_s']:>11.4f} {summary['throughput_tps']:>10.2f} "
                f"{summary['cpu_util']:>7.2%} {summary['gpu_util']:>7.2%} {summary['jains_fairness']:>7.4f}"
            )
        print("-" * 108)

    os.makedirs("results", exist_ok=True)
    raw_csv_path = os.path.join("results", "raw_results.csv")
    with open(raw_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "policy", "workload", "task_id", "task_type", "priority", "device",
                "arrival_time", "transfer_time", "pcie_wait_time",
                "start_time", "exec_time", "finish_time", "wait_time", "turnaround_time",
            ],
        )
        writer.writeheader()
        for r in all_task_results:
            writer.writerow(r.__dict__)

    summary_csv_path = os.path.join("results", "summary_results.csv")
    with open(summary_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "workload", "policy", "num_tasks", "makespan_s", "avg_wait_s",
                "p95_wait_s", "throughput_tps", "cpu_util", "gpu_util", "jains_fairness",
            ],
        )
        writer.writeheader()
        for s in summaries:
            writer.writerow(s)

    print(f"\nSaved {len(all_task_results)} raw task records to {raw_csv_path}")
    print(f"Saved {len(summaries)} summary rows to {summary_csv_path}")


if __name__ == "__main__":
    main()
