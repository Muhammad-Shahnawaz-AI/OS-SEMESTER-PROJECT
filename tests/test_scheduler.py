"""
Comprehensive unit & concurrency test suite for the CPU/GPU scheduler.
Run with: python3 -m unittest discover -s tests -v
"""
import unittest

from src.models import Device, PCIeBus, Task
from src.policies import compute_est_eft, raw_transfer_duration
from src.simulator import ALL_POLICIES, ALL_WORKLOADS, run_policy
from src.workloads import generate_workload


class TestScheduler(unittest.TestCase):
    def test_workload_determinism(self):
        w1 = generate_workload("balanced", num_tasks=50, seed=123)
        w2 = generate_workload("balanced", num_tasks=50, seed=123)
        self.assertEqual(w1, w2)
        self.assertEqual(len(w1), 50)

    def test_cpu_zero_transfer_cost(self):
        t = Task(0, 0.0, 1, 1e8, 1e8, {"CPU": 0.05, "GPU": 0.01}, "compute_heavy")
        cpu = Device("CPU", is_gpu=False)
        pcie = PCIeBus()
        self.assertEqual(raw_transfer_duration(t, cpu, pcie), 0.0)

    def test_gpu_pcie_contention_increases_eft(self):
        t = Task(0, 0.0, 1, 120e6, 0.0, {"CPU": 0.1, "GPU": 0.01}, "compute_heavy")
        gpu = Device("GPU", is_gpu=True)
        pcie = PCIeBus(free_time=0.05)  # bus busy until 0.05s
        _, wait_no, _, eft_no = compute_est_eft(t, gpu, pcie, model_pcie_contention=False)
        _, wait_yes, _, eft_yes = compute_est_eft(t, gpu, pcie, model_pcie_contention=True)
        self.assertEqual(wait_no, 0.0)
        self.assertGreater(wait_yes, 0.0)
        self.assertGreater(eft_yes, eft_no)

    def test_all_policies_and_workloads_no_deadlock(self):
        for wl in ALL_WORKLOADS:
            tasks = generate_workload(wl, num_tasks=40, seed=7)
            for pol in ALL_POLICIES:
                res, summary = run_policy(pol, wl, tasks)
                self.assertEqual(len(res), 40)
                self.assertGreater(summary["makespan_s"], 0.0)
                self.assertTrue(0.0 < summary["jains_fairness"] <= 1.0001)
                for r in res:
                    self.assertGreaterEqual(r.finish_time, r.start_time)
                    self.assertGreaterEqual(r.start_time, r.arrival_time)

    def test_empty_workload_raises(self):
        with self.assertRaises(ValueError):
            run_policy("FCFS", "balanced", [])


if __name__ == "__main__":
    unittest.main()
