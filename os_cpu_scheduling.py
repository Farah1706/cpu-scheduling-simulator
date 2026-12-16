from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple


# ====== Datasets ======
DATASET_A = [
    {"pid": "P1", "arrival": 0, "burst": 9, "priority": 3},
    {"pid": "P2", "arrival": 1, "burst": 5, "priority": 5},
    {"pid": "P3", "arrival": 2, "burst": 3, "priority": 2},
    {"pid": "P4", "arrival": 3, "burst": 7, "priority": 4},
    {"pid": "P5", "arrival": 5, "burst": 4, "priority": 1},
]

DATASET_B = [
    {"pid": "P1", "arrival": 0, "burst": 6, "priority": 4},
    {"pid": "P2", "arrival": 0, "burst": 8, "priority": 2},
    {"pid": "P3", "arrival": 2, "burst": 7, "priority": 5},
    {"pid": "P4", "arrival": 4, "burst": 3, "priority": 3},
    {"pid": "P5", "arrival": 6, "burst": 5, "priority": 1},

]

def pid_key(pid: str) -> int:
    try:
        return int(pid[1:])
    except:
        return 10**9

@dataclass
class Process:
    pid: str
    arrival: int
    burst: int
    priority: int  # initial priority
    remaining: int = field(init=False)
    completion: int = 0
    turnaround: int = 0
    waiting: int = 0
    response: int = -1

    # A2 dynamic fields
    current_priority: int = field(init=False)
    waiting_ticks: int = 0        # counts while ready & not on CPU
    exec_ticks_cont: int = 0      # counts continuous time on CPU

    # A3 fields
    original_burst: int = field(init=False)
    q1_quantum_used: int = 0

    def __post_init__(self):
        self.remaining = self.burst
        self.current_priority = self.priority
        self.original_burst = self.burst

@dataclass
class GanttSlice:
    pid: str
    start: int
    end: int
    meta: Dict[str, int]  # e.g., {"priority": 2} or {"queue": 1}

@dataclass
class Result:
    awt: float
    atat: float
    art: float
    preemptions: int
    context_switches: int
    gantt: List[GanttSlice]
    timeline: Dict[str, List[Tuple[int, int]]]  # time, priority (A2 only)


class Engine:
    def __init__(self, processes: List[Dict]):
        # Deep-copy into Process objects
        self.time = 0
        self.procs: List[Process] = [Process(**p) for p in processes]
        self.gantt: List[GanttSlice] = []
        self.running: Optional[Process] = None
        self.completed = 0
        self.preemptions = 0
        self.context_switches = 0
        self.last_pid: Optional[str] = None
        self.timeline: Dict[str, List[Tuple[int,int]]] = {p["pid"]: [(0, p["priority"])] for p in processes}

        # A3 step-by-step state (initialized on demand)
        self._a3_window_pos = 0
        self._a3_q1 = []
        self._a3_q2 = []
        self._a3_preempt_q2_next = False
    def ready_now(self) -> List[Process]:
        return [p for p in self.procs if p.arrival <= self.time and p.remaining > 0]

    def waiting_future(self) -> List[Process]:
        return [p for p in self.procs if p.arrival > self.time and p.remaining > 0]

    def all_done(self) -> bool:
        return self.completed == len(self.procs)

    def _append_gantt(self, pid: str, start: int, end: int, meta: Dict[str,int]):
        if self.gantt and self.gantt[-1].pid == pid and self.gantt[-1].meta == meta and self.gantt[-1].end == start:
            self.gantt[-1].end = end
        else:
            self.gantt.append(GanttSlice(pid=pid, start=start, end=end, meta=dict(meta)))

    def _switch_to(self, next_proc: Optional[Process], meta: Dict[str,int]):
        """Handle context switch bookkeeping and start a new gantt slice if needed."""
        # count context switch when the running pid changes (ignore None->None)
        next_pid = next_proc.pid if next_proc else "IDLE"
        if self.last_pid is None:
            self.last_pid = next_pid
        elif next_pid != self.last_pid:
            # If we are leaving a still-incomplete process for another -> it's a preemption
            if self.running and self.running.remaining > 0 and next_proc and next_proc.pid != self.running.pid:
                self.preemptions += 1
            # Count context switch for any pid change (including IDLE)
            if self.last_pid != next_pid:
                self.context_switches += 1
            self.last_pid = next_pid

        self.running = next_proc
        # Start a new slice at this time
        if next_proc:
            self._append_gantt(next_proc.pid, self.time, self.time+1, meta)
        else:
            self._append_gantt("IDLE", self.time, self.time+1, meta)

    # ===== A1: Preemptive Fixed Priority =====
    def step_A1(self):
        ready = self.ready_now()
        if not ready:
            self._switch_to(None, {"priority": -1})
            self.time += 1
            return
        # choose by (priority, arrival, pid-number)
        ready.sort(key=lambda p: (p.priority, p.arrival, pid_key(p.pid)))
        chosen = ready[0]

        # response time
        if chosen.response == -1:
            chosen.response = self.time - chosen.arrival

        # context/preemption bookkeeping
        self._switch_to(chosen, {"priority": chosen.priority})

        # execute 1 tick
        for p in ready:
            if p is chosen:
                p.remaining -= 1
            else:
                # waiting time counts only after first response moment (common convention)
                if p.response != -1:
                    p.waiting += 1

        self.time += 1
        if chosen.remaining == 0:
            chosen.completion = self.time
            chosen.turnaround = chosen.completion - chosen.arrival
            chosen.waiting = chosen.turnaround - chosen.burst
            self.completed += 1


    # ===== A2: Dynamic Priority (Aging + Execution Decay) =====
    def step_A2(self):
        ready = self.ready_now()

        # 1) Apply AGING to all ready-but-NOT-running processes
        for p in ready:
            if p is not self.running:
                p.waiting_ticks += 1
                if p.waiting_ticks >= 2 and p.current_priority > 1:
                    p.current_priority -= 1
                    p.waiting_ticks = 0
                    self.timeline[p.pid].append((self.time, p.current_priority))

        # 2) SORT by (current_priority, arrival, pid)
        if not ready:
            self._switch_to(None, {"priority": -1})
            self.time += 1
            return

        ready.sort(key=lambda p: (p.current_priority, p.arrival, pid_key(p.pid)))
        chosen = ready[0]

        # If the CPU holder changes, reset continuous exec ticks of the previous
        if self.running and self.running.pid != chosen.pid:
            self.running.exec_ticks_cont = 0

        # response time
        if chosen.response == -1:
            chosen.response = self.time - chosen.arrival

        # 3) Switch to chosen and run 1 tick
        self._switch_to(chosen, {"priority": chosen.current_priority})
        chosen.remaining -= 1
        chosen.exec_ticks_cont += 1

        # Other ready processes accumulate waiting (after they got response)
        for p in ready:
            if p is not chosen and p.response != -1:
                p.waiting += 1

        self.time += 1

        # 4) Apply EXECUTION DECAY to the chosen AFTER running 2 continuous ticks
        if chosen.exec_ticks_cont >= 2 and chosen.current_priority < 10:
            chosen.current_priority += 1
            chosen.exec_ticks_cont = 0
            self.timeline[chosen.pid].append((self.time, chosen.current_priority))

        # 5) Finish
        if chosen.remaining == 0:
            chosen.completion = self.time
            chosen.turnaround = chosen.completion - chosen.arrival
            chosen.waiting = chosen.turnaround - chosen.burst
            self.completed += 1
            chosen.exec_ticks_cont = 0  # reset (done)
            chosen.waiting_ticks = 0


    # ===== A3: Two-Queue Multilevel (Q1 RR q=3, Q2 FCFS) with 80/20 window =====
    def run_A3(self):

        from typing import List, Optional

        window_pos = 0  # cycles 0..9
        q1: List[Process] = []  # RR (q=3)
        q2: List[Process] = []  # FCFS
        preempt_q2_next = False  # one-tick override for Rule D

        while not self.all_done():
            # 1) Admit arrivals at current time
            new_q1_arrival_this_tick = False
            for p in self.procs:
                if p.arrival == self.time and p.remaining > 0:
                    if p.original_burst <= 6:
                        q1.append(p)
                        new_q1_arrival_this_tick = True
                    else:
                        q2.append(p)

            # 2) Remove finished (if any finished last tick)
            q1 = [p for p in q1 if p.remaining > 0]
            q2 = [p for p in q2 if p.remaining > 0]

            # 3) Decide who owns this tick by window, honoring Rule D if armed
            use_q1_slot = (window_pos % 10) < 8
            if preempt_q2_next and q1:
                use_q1_slot = True
                preempt_q2_next = False

            chosen: Optional[Process] = None

            if use_q1_slot:
                # ---------- Q1 preferred ----------
                if q1:
                    # RR front
                    chosen = q1[0]
                    meta = {"queue": 1}
                    if chosen.response == -1:
                        chosen.response = self.time - chosen.arrival

                    self._switch_to(chosen, meta)
                    chosen.remaining -= 1
                    chosen.q1_quantum_used += 1

                    # Waiting accrual: other Q1 + all Q2 (after first response)
                    for p in q1[1:]:
                        if p.response != -1:
                            p.waiting += 1
                    for p in q2:
                        if p.response != -1:
                            p.waiting += 1

                    # Completion / RR rotation
                    if chosen.remaining == 0:
                        chosen.completion = self.time + 1
                        chosen.turnaround = chosen.completion - chosen.arrival
                        chosen.waiting = chosen.turnaround - chosen.burst
                        self.completed += 1
                        chosen.q1_quantum_used = 0
                    elif chosen.q1_quantum_used >= 3:
                        chosen.q1_quantum_used = 0
                        q1.append(q1.pop(0))  # move to back
                    # else: keep at front for next Q1 slot
                else:
                    # Q1 empty → let Q2 borrow; else idle
                    if q2:
                        q2.sort(key=lambda p: (p.arrival, pid_key(p.pid)))
                        chosen = q2[0]
                        meta = {"queue": 2}
                        if chosen.response == -1:
                            chosen.response = self.time - chosen.arrival

                        self._switch_to(chosen, meta)
                        chosen.remaining -= 1

                        for p in q2[1:]:
                            if p.response != -1:
                                p.waiting += 1
                        for p in q1:
                            if p.response != -1:
                                p.waiting += 1

                        if chosen.remaining == 0:
                            chosen.completion = self.time + 1
                            chosen.turnaround = chosen.completion - chosen.arrival
                            chosen.waiting = chosen.turnaround - chosen.burst
                            self.completed += 1
                    else:
                        self._switch_to(None, {"queue": 0})

            else:
                # ---------- Q2 preferred ----------
                if q2:
                    # Run Q2 normally in its slot
                    q2.sort(key=lambda p: (p.arrival, pid_key(p.pid)))
                    chosen = q2[0]
                    meta = {"queue": 2}
                    if chosen.response == -1:
                        chosen.response = self.time - chosen.arrival

                    self._switch_to(chosen, meta)
                    chosen.remaining -= 1

                    # Waiting accrual: other Q2 + all Q1
                    for p in q2[1:]:
                        if p.response != -1:
                            p.waiting += 1
                    for p in q1:
                        if p.response != -1:
                            p.waiting += 1

                    if chosen.remaining == 0:
                        chosen.completion = self.time + 1
                        chosen.turnaround = chosen.completion - chosen.arrival
                        chosen.waiting = chosen.turnaround - chosen.burst
                        self.completed += 1

                    # Rule D: if NEW Q1 arrived during THIS Q2 tick,
                    # then the NEXT tick goes to Q1 (one-tick override)
                    if new_q1_arrival_this_tick:
                        preempt_q2_next = True

                else:
                    # Q2 empty → Q1 borrows; else idle
                    if q1:
                        chosen = q1[0]
                        meta = {"queue": 1}
                        if chosen.response == -1:
                            chosen.response = self.time - chosen.arrival

                        self._switch_to(chosen, meta)
                        chosen.remaining -= 1
                        chosen.q1_quantum_used += 1

                        for p in q1[1:]:
                            if p.response != -1:
                                p.waiting += 1
                        for p in q2:
                            if p.response != -1:
                                p.waiting += 1

                        if chosen.remaining == 0:
                            chosen.completion = self.time + 1
                            chosen.turnaround = chosen.completion - chosen.arrival
                            chosen.waiting = chosen.turnaround - chosen.burst
                            self.completed += 1
                            chosen.q1_quantum_used = 0
                        elif chosen.q1_quantum_used >= 3:
                            chosen.q1_quantum_used = 0
                            q1.append(q1.pop(0))
                    else:
                        self._switch_to(None, {"queue": 0})

            # 4) Advance time and window
            self.time += 1
            window_pos = (window_pos + 1) % 10

        return self._final_results()


    # ===== A3: Single-step version for the visualizer =====
    def step_A3(self):
        """Advance A3 by exactly one tick, preserving the same logic as run_A3()."""
        # 1) Admit arrivals at current time
        new_q1_arrival_this_tick = False
        for p in self.procs:
            if p.arrival == self.time and p.remaining > 0:
                if p.original_burst <= 6:
                    self._a3_q1.append(p)
                    new_q1_arrival_this_tick = True
                else:
                    self._a3_q2.append(p)

        # 2) Remove finished (if any finished last tick)
        self._a3_q1 = [p for p in self._a3_q1 if p.remaining > 0]
        self._a3_q2 = [p for p in self._a3_q2 if p.remaining > 0]

        # 3) Decide which queue owns this tick
        use_q1_slot = (self._a3_window_pos % 10) < 8
        if self._a3_preempt_q2_next and self._a3_q1:
            use_q1_slot = True
            self._a3_preempt_q2_next = False

        chosen = None
        if use_q1_slot:
            if self._a3_q1:
                chosen = self._a3_q1[0]
                meta = {"queue": 1}
                if chosen.response == -1:
                    chosen.response = self.time - chosen.arrival
                self._switch_to(chosen, meta)
                chosen.remaining -= 1
                chosen.q1_quantum_used += 1
                # Waiting accrual
                for p in self._a3_q1[1:]:
                    if p.response != -1:
                        p.waiting += 1
                for p in self._a3_q2:
                    if p.response != -1:
                        p.waiting += 1
                # Completion / rotation
                if chosen.remaining == 0:
                    chosen.completion = self.time + 1
                    chosen.turnaround = chosen.completion - chosen.arrival
                    chosen.waiting = chosen.turnaround - chosen.burst
                    self.completed += 1
                    chosen.q1_quantum_used = 0
                elif chosen.q1_quantum_used >= 3:
                    chosen.q1_quantum_used = 0
                    self._a3_q1.append(self._a3_q1.pop(0))
            else:
                if self._a3_q2:
                    self._a3_q2.sort(key=lambda p: (p.arrival, pid_key(p.pid)))
                    chosen = self._a3_q2[0]
                    meta = {"queue": 2}
                    if chosen.response == -1:
                        chosen.response = self.time - chosen.arrival
                    self._switch_to(chosen, meta)
                    chosen.remaining -= 1
                    for p in self._a3_q2[1:]:
                        if p.response != -1:
                            p.waiting += 1
                    for p in self._a3_q1:
                        if p.response != -1:
                            p.waiting += 1
                    if chosen.remaining == 0:
                        chosen.completion = self.time + 1
                        chosen.turnaround = chosen.completion - chosen.arrival
                        chosen.waiting = chosen.turnaround - chosen.burst
                        self.completed += 1
                else:
                    self._switch_to(None, {"queue": 0})
        else:
            if self._a3_q2:
                self._a3_q2.sort(key=lambda p: (p.arrival, pid_key(p.pid)))
                chosen = self._a3_q2[0]
                meta = {"queue": 2}
                if chosen.response == -1:
                    chosen.response = self.time - chosen.arrival
                self._switch_to(chosen, meta)
                chosen.remaining -= 1
                for p in self._a3_q2[1:]:
                    if p.response != -1:
                        p.waiting += 1
                for p in self._a3_q1:
                    if p.response != -1:
                        p.waiting += 1
                if chosen.remaining == 0:
                    chosen.completion = self.time + 1
                    chosen.turnaround = chosen.completion - chosen.arrival
                    chosen.waiting = chosen.turnaround - chosen.burst
                    self.completed += 1
                # Rule D
                if new_q1_arrival_this_tick:
                    self._a3_preempt_q2_next = True
            else:
                if self._a3_q1:
                    chosen = self._a3_q1[0]
                    meta = {"queue": 1}
                    if chosen.response == -1:
                        chosen.response = self.time - chosen.arrival
                    self._switch_to(chosen, meta)
                    chosen.remaining -= 1
                    chosen.q1_quantum_used += 1
                    for p in self._a3_q1[1:]:
                        if p.response != -1:
                            p.waiting += 1
                    for p in self._a3_q2:
                        if p.response != -1:
                            p.waiting += 1
                    if chosen.remaining == 0:
                        chosen.completion = self.time + 1
                        chosen.turnaround = chosen.completion - chosen.arrival
                        chosen.waiting = chosen.turnaround - chosen.burst
                        self.completed += 1
                        chosen.q1_quantum_used = 0
                    elif chosen.q1_quantum_used >= 3:
                        chosen.q1_quantum_used = 0
                        self._a3_q1.append(self._a3_q1.pop(0))
                else:
                    self._switch_to(None, {"queue": 0})

        # 4) Advance time and window
        self.time += 1
        self._a3_window_pos = (self._a3_window_pos + 1) % 10

    def _q2_waiting_add(self, q1: List[Process]):
        for p in q1:
            if p.response != -1:
                p.waiting += 1

    def run_A1(self):
        while not self.all_done():
            self.step_A1()
        return self._final_results()

    def run_A2(self):
        while not self.all_done():
            self.step_A2()
        return self._final_results()

    def _final_results(self) -> Result:
        n = len(self.procs)
        awt = sum(p.waiting for p in self.procs) / n
        atat = sum((p.completion - p.arrival) for p in self.procs) / n
        art = sum(p.response for p in self.procs) / n
        return Result(
            awt=awt, atat=atat, art=art,
            preemptions=self.preemptions,
            context_switches=self.context_switches,
            gantt=self.gantt,
            timeline=self.timeline,
        )


# ===== printing helpers =====

def print_gantt(gantt: List[GanttSlice]):

    slices = []
    for s in gantt:
        if slices and slices[-1].pid == s.pid and slices[-1].meta == s.meta and slices[-1].end == s.start:
            slices[-1].end = s.end
        else:
            slices.append(GanttSlice(pid=s.pid, start=s.start, end=s.end, meta=dict(s.meta)))


    segs = []
    ticks = []
    time_positions = []
    cursor = 0
    for s in slices:
        label = s.pid
        if "priority" in s.meta and s.pid != "IDLE":
            label += f"(P{s.meta['priority']})"
        elif "queue" in s.meta and s.pid != "IDLE":
            label += f"(Q{s.meta['queue']})"
        width = max(3, (s.end - s.start))
        text = f"{label}"
        pad = max(0, width - len(text))
        left = pad//2
        right = pad - left
        segs.append("|" + " " * left + text + " " * right)
        ticks.append(f"{s.start}")
        time_positions.append(len("".join(segs)))  # position after adding this segment


    segs.append("|")
    top = "".join(segs)

    tick_line = []
    printed = 0
    pos = 0
    idx = 0
    for s in slices:
        seg = segs[idx]
        # print start time at current position
        t = str(s.start)
        tick_line.append(t)
        printed += len(t)
        # fill until next bar start
        seg_len = len(seg)
        fill = seg_len - printed
        tick_line.append(" " * max(0, fill))
        printed = 0
        idx += 1
    # final end time
    last_end = str(slices[-1].end) if slices else "0"
    tick_line.append(last_end)

    print("Gantt Chart:")
    print(top)
    print("".join(tick_line))


def print_a3_per_queue(all_slices: List[GanttSlice]):
    q1 = [s for s in all_slices if s.meta.get("queue") == 1 and s.pid != "IDLE"]
    q2 = [s for s in all_slices if s.meta.get("queue") == 2 and s.pid != "IDLE"]

    print("\n(Q1 only)")
    print_gantt(q1)

    print("\n(Q2 only)")
    print_gantt(q2)

def print_metrics(res: Result):
    print("\nMetrics:")
    print(f"  Average Waiting Time : {res.awt:.2f}")
    print(f"  Average Turnaround   : {res.atat:.2f}")
    print(f"  Average Response     : {res.art:.2f}")
    print(f"  # Preemptions        : {res.preemptions}")
    print(f"  # Context Switches   : {res.context_switches}")

def print_priority_timeline(tl: Dict[str, List[Tuple[int,int]]]):
    print("\nPriority Timeline (A2):")
    for pid, points in tl.items():
        # compress consecutive identicals
        parts = [f"t{t}:P{p}" for (t,p) in points]
        print(f"  {pid}: {' -> '.join(parts)}")

# ===== CLI =====
def choose(prompt: str, options: List[str]) -> str:
    while True:
        ans = input(prompt).strip().upper()
        if ans in options:
            return ans
        print(f"Choose from {options}")

# ========output preparation ========
from collections import defaultdict

def _dataset_to_map(dataset):
    info = {}
    for d in dataset:
        info[d["pid"]] = {"arrival": d["arrival"], "burst": d["burst"], "priority": d["priority"]}
    return info

def _per_process_rows(algo: str, dataset: list, gantt: List[GanttSlice]):
    """Build per-process rows using dataset + gantt. Uses Finish=end boundary convention."""
    info = _dataset_to_map(dataset)
    starts = defaultdict(lambda: None)
    finishes = defaultdict(int)
    # Find first start and last finish for each pid
    for s in gantt:
        pid = s.pid
        if pid == "IDLE":
            continue
        if starts[pid] is None:
            starts[pid] = s.start
        finishes[pid] = max(finishes[pid], s.end)

    rows = []
    for pid, meta in sorted(info.items(), key=lambda kv: pid_key(kv[0])):
        arr = meta["arrival"]
        bur = meta["burst"]
        pri = meta["priority"]
        st  = starts[pid] if starts[pid] is not None else None
        fin = finishes[pid] if finishes[pid] != 0 else None
        tat = (fin - arr) if fin is not None else None
        wt  = (tat - bur) if tat is not None else None
        rt  = (st - arr) if st is not None else None
        row = {
            "PID": pid,
            "Arr": arr,
            "Burst": bur,
            "Start": st,
            "Finish": fin,
            "TAT": tat,
            "WT": wt,
            "RT": rt,
        }
        if algo == "A1":
            row["Priority"] = pri
        if algo == "A3":
            row["Queue"] = 1 if bur <= 6 else 2
        rows.append(row)
    return rows

def print_per_process_table(algo: str, dataset: list, gantt: List[GanttSlice]):
    rows = _per_process_rows(algo, dataset, gantt)
    # Choose column order
    if algo == "A1":
        cols = ["PID","Arr","Burst","Priority","Start","Finish","RT","TAT","WT"]
    elif algo == "A3":
        cols = ["PID","Arr","Burst","Queue","Start","Finish","RT","TAT","WT"]
    else: # A2
        cols = ["PID","Arr","Burst","Start","Finish","RT","TAT","WT"]
    # Print header
    header = " | ".join(f"{c:^8}" for c in cols)
    print("\nPer‑process table:")
    print(header)
    print("-"*len(header))
    # Print rows
    for r in rows:
        def fmt(v):
            return "-" if v is None else f"{v}"
        print(" | ".join(f"{fmt(r.get(c,'')):>8}" for c in cols))

def print_averages(res: Result):
    print("\nAverages / totals:")
    print(f"  AWT = {res.awt:.2f}")
    print(f"  ATAT = {res.atat:.2f}")
    print(f"  ART = {res.art:.2f}")
    print(f"  Preemptions = {res.preemptions}")
    print(f"  Context Switches = {res.context_switches}")

def print_interqueue_summary(gantt: List[GanttSlice]):
    q_ticks = {1:0, 2:0}
    for s in gantt:
        q = s.meta.get("queue")
        if q in (1,2):
            q_ticks[q] += (s.end - s.start)
    total = q_ticks[1] + q_ticks[2]
    if total > 0:
        q1p = 100.0 * q_ticks[1] / total
        q2p = 100.0 * q_ticks[2] / total
        print(f"\nInter‑queue usage: Q1={q_ticks[1]} ticks ({q1p:.1f}%), Q2={q_ticks[2]} ticks ({q2p:.1f}%)")

def run_cli():
    print("=== CPU Scheduling Algorithm Simulator ===")
    print("Please select from the following options:")
    ds = choose("Dataset? [A/B] : ", ["A", "B"])
    dataset = DATASET_A if ds == "A" else DATASET_B
    algo = choose("Algorithm? [A1/A2/A3] : ", ["A1","A2","A3"])
    print("")

    eng = Engine(dataset)
    if algo == "A1":
        res = eng.run_A1()
    elif algo == "A2":
        res = eng.run_A2()
    else:
        res = eng.run_A3()

    print_gantt(res.gantt)
    if algo == "A3":
        print_a3_per_queue(res.gantt)
    print_per_process_table(algo, dataset, res.gantt)
    print_averages(res)
    if algo == "A2":
        print_priority_timeline(res.timeline)
    if algo == "A3":
        print_interqueue_summary(res.gantt)

if __name__ == "__main__":
    run_cli()
