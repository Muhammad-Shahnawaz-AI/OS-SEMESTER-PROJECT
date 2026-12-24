# StarPU-Based Heterogeneous CPU/GPU Task Scheduler

A professional academic Operating Systems project replicating **StarPU's Earliest Finish Time (EFT / `dmda`)** scheduling policy on heterogeneous CPU/GPU architectures (Augonnet et al., *Concurrency and Computation: Practice and Experience*, 2011), extended with **shared PCIe bus contention modeling** and **wait-time aging for starvation prevention**, and verified with strict lock-ordered concurrency (**CLO_3**).

## Project Objectives & CLO Mapping
- **CLO_1 (Scheduling Problem & Cost Model):** Models heterogeneous execution times ($e_{i,d}$), host-to-device PCIe transfer costs ($T^{	ext{xfer}}_{i,d} = L + s_i/B$), and multi-objective evaluation (makespan, average/P95 waiting time, throughput, CPU/GPU utilization, Jain's fairness index).
- **CLO_2 (OS Scheduling Concepts):** Implements and compares classical baselines (`FCFS`, `RoundRobin`), the replicated paper policy (`StarPU_EFT`), and the novel extension (`StarPU_EFT_PCIe_Aging`).
- **CLO_3 (Concurrency & Deadlock Prevention):** Producer and dispatcher threads communicate over a condition-variable-guarded ready queue. Deadlock is eliminated via strict global lock ordering: `queue_lock` → `device_lock` → `pcie_lock`.

## Repository Structure
```text
cpu-gpu-scheduler/
├── src/
│   ├── __init__.py
│   ├── models.py          # Task, Device, PCIeBus, TaskResult, SchedulerSyncContext
│   ├── workloads.py       # Deterministic workload generators (balanced, compute_heavy, data_heavy, bursty)
│   ├── policies.py        # Transfer cost & EST/EFT calculation
│   └── simulator.py       # Multi-threaded producer-consumer runner & CSV exporter
├── scripts/
│   └── plot_results.py    # Generates IEEE-style PDF/PNG figures from results/raw_results.csv
├── tests/
│   └── test_scheduler.py  # Unit & concurrency verification tests
├── workloads/             # Auto-exported workload CSVs
├── results/               # raw_results.csv and summary_results.csv
├── docs/figures/          # IEEE-ready figures
├── .github/workflows/ci.yml
├── requirements.txt
└── release_and_version.sh # Automated git commit, test, and v0.1..v1.0 versioning script
```

## Quick Start (GitHub Codespaces / Local)
```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 -m src.simulator
python3 scripts/plot_results.py
```

## Automated Testing & Release Pipeline (v0.1.0 → v1.0.0)
Run the included script after initializing your repository:
```bash
chmod +x release_and_version.sh
./release_and_version.sh
```
It sequentially tests each milestone, commits logically, tags versions `v0.1.0` through `v1.0.0`, and prints the exact commit hash for your IEEE paper's **Code Availability** section.

## Reference
C. Augonnet, S. Thibault, R. Namyst, and P.-A. Wacrenier, "StarPU: A unified platform for task scheduling on heterogeneous multicore architectures," *Concurrency and Computation: Practice and Experience*, vol. 23, no. 2, pp. 187–198, Feb. 2011, doi: `10.1002/cpe.1631`.
