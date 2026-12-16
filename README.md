# CPU Scheduling Simulator

Introduction to Operating Systems assignment (CIT 301), Fall 2025.

Simulates and compares three CPU scheduling algorithms on the same process sets:

1. Preemptive fixed priority (baseline)
2. Dynamic priority with aging and execution decay
3. Two-queue multilevel scheduling: Round Robin and FCFS with an 80/20 CPU split

For each algorithm it reports waiting, turnaround and response times and shows a Gantt chart,
to compare fairness and starvation.

## Run
```powershell
pip install pygame
python os_cpu_scheduling.py
python os_cpu_scheduling_visualization.py
```

[Report.pdf](Report.pdf)
