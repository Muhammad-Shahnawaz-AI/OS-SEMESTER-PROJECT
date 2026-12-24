"""
Cost models and scheduling policies:
  - FCFS (First-Come-First-Served baseline)
  - RoundRobin (strict alternation baseline)
  - StarPU_EFT (replicated StarPU dmda/EFT policy, Augonnet et al. 2011)
  - StarPU_EFT_PCIe_Aging (novel extension: shared PCIe contention + aging boost)
"""
from __future__ import annotations

from typing import Tuple

from src.models import Device, PCIeBus, Task


def raw_transfer_duration(task: Task, device: Device, pcie: PCIeBus) -> float:
    """Pure PCIe transfer duration T^xfer_{i,d} ignoring bus contention."""
    if not device.is_gpu:
        return 0.0
    t_in = 0.0 if task.task_id in device.resident_tasks else (
        pcie.latency_s + task.data_in_bytes / pcie.bandwidth_bps
    )
    t_out = (
        pcie.latency_s + task.data_out_bytes / pcie.bandwidth_bps
        if task.data_out_bytes > 0
        else 0.0
    )
    return t_in + t_out


def compute_est_eft(
    task: Task,
    device: Device,
    pcie: PCIeBus,
    model_pcie_contention: bool = False,
) -> Tuple[float, float, float, float]:
    """
    Computes (transfer_duration, pcie_wait, EST, EFT) for assigning task to device.
    """
    t_xfer = raw_transfer_duration(task, device, pcie)
    if device.is_gpu and model_pcie_contention and t_xfer > 0:
        xfer_start = max(task.arrival_time, pcie.free_time)
        pcie_wait = xfer_start - task.arrival_time
        data_ready = xfer_start + t_xfer
    else:
        pcie_wait = 0.0
        data_ready = task.arrival_time + t_xfer

    est = max(device.ready_time, data_ready)
    eft = est + task.exec_times[device.name]
    return t_xfer, pcie_wait, est, eft
