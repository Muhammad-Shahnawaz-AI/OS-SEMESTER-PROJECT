"""
Domain models and synchronization context for the heterogeneous CPU/GPU scheduler.
Matches Section III (System Model & Concurrency Design) of the IEEE report.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Dict, Set


@dataclass(frozen=True)
class Task:
    task_id: int
    arrival_time: float          # a_i (seconds)
    priority: int                # p_i (1=low, 2=medium, 3=high)
    data_in_bytes: float         # s_i^in (bytes)
    data_out_bytes: float        # s_i^out (bytes)
    exec_times: Dict[str, float] # e_{i,d} for each device d in D
    task_type: str               # "compute_heavy" | "control_heavy"


@dataclass
class Device:
    name: str
    is_gpu: bool
    ready_time: float = 0.0
    busy_time: float = 0.0
    resident_tasks: Set[int] = field(default_factory=set)

    def reset(self) -> None:
        self.ready_time = 0.0
        self.busy_time = 0.0
        self.resident_tasks.clear()


@dataclass
class PCIeBus:
    """Shared host-to-device interconnect state (guarded by pcie_lock)."""
    bandwidth_bps: float = 12e9  # 12 GB/s PCIe Gen3 x16 effective bandwidth
    latency_s: float = 1e-4      # 0.1 ms fixed host-device latency
    free_time: float = 0.0       # timestamp when bus becomes free

    def reset(self) -> None:
        self.free_time = 0.0


@dataclass
class TaskResult:
    policy: str
    workload: str
    task_id: int
    task_type: str
    priority: int
    device: str
    arrival_time: float
    transfer_time: float
    pcie_wait_time: float
    start_time: float
    exec_time: float
    finish_time: float
    wait_time: float
    turnaround_time: float


class SchedulerSyncContext:
    """
    Holds all synchronization primitives in one place (CLO_3).

    STRICT GLOBAL LOCK-ORDERING HIERARCHY (never acquire out of order):
        1. queue_lock (Condition: tasks_available)
        2. device_lock
        3. pcie_lock

    Enforcing this total ordering breaks the Circular Wait condition
    (Coffman's deadlock conditions), guaranteeing deadlock freedom.
    """
    def __init__(self) -> None:
        self.queue_lock = threading.Lock()
        self.tasks_available = threading.Condition(self.queue_lock)
        self.device_lock = threading.Lock()
        self.pcie_lock = threading.Lock()
