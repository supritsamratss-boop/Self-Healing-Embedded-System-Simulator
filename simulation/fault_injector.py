"""
Fault Injector — Controlled Fault Injection for Testing
=========================================================
Provides APIs to inject faults into the running simulation
for testing fault detection and recovery mechanisms.
"""

import random
from config import TaskState, FaultType, Severity
from core.event_logger import logger


class FaultInjector:
    """
    Injects faults into the simulation for testing purposes.
    
    Supports:
    - Random crash injection
    - CPU/memory overload simulation
    - Timeout forcing
    - Deadlock creation
    - Bulk fault injection (stress testing)
    """

    def __init__(self):
        self.injections_count = 0
        self.injection_log = []

    def inject_crash(self, task, current_tick):
        """
        Force a task to crash.
        
        Args:
            task: Task to crash
            current_tick: Current simulation tick
            
        Returns:
            bool: True if crash was injected
        """
        if not task.is_active:
            return False

        old_state = task.state
        if task.state == TaskState.RUNNING:
            task.transition_to(TaskState.CRASHED, current_tick)
        elif task.state in (TaskState.READY, TaskState.BLOCKED):
            task.state = TaskState.CRASHED  # Force transition
            task.crash_history.append(current_tick)

        self._record("CRASH", task, current_tick,
                      f"Injected crash into '{task.name}' (was {old_state})")
        return True

    def inject_overload(self, tasks, resource_type="CPU"):
        """
        Simulate resource overload by inflating task resource requirements.
        
        Args:
            tasks: Dict of tasks
            resource_type: "CPU" or "Memory"
            
        Returns:
            list: Tasks affected
        """
        affected = []
        active = [t for t in tasks.values() if t.is_active]

        if resource_type == "CPU":
            for task in active[:4]:
                task.cpu_requirement = min(1.0, task.cpu_requirement * 3.0)
                affected.append(task)
        else:
            for task in active[:4]:
                task.memory_mb = int(task.memory_mb * 5)
                affected.append(task)

        self._record("OVERLOAD", None, 0,
                      f"Injected {resource_type} overload on {len(affected)} tasks")
        return affected

    def inject_timeout(self, task, current_tick):
        """
        Force a task to time out by inflating its execution ticks.
        
        Args:
            task: Task to make time out
            current_tick: Current simulation tick
        """
        if task.is_active:
            task.execution_ticks = 99999  # Will never complete naturally
            task.ticks_executed = 0
            self._record("TIMEOUT", task, current_tick,
                          f"Injected timeout into '{task.name}'")
            return True
        return False

    def inject_deadlock(self, tasks, current_tick):
        """
        Create an artificial deadlock between two tasks.
        
        Assigns resources in a circular wait pattern:
        Task A holds R1, waits for R2
        Task B holds R2, waits for R1
        
        Args:
            tasks: Dict of tasks
            current_tick: Current simulation tick
            
        Returns:
            list: Tasks involved in deadlock, or empty if not possible
        """
        active = [t for t in tasks.values()
                  if t.state in (TaskState.RUNNING, TaskState.READY)]

        if len(active) < 2:
            return []

        task_a = active[0]
        task_b = active[1]

        # Create circular resource dependency
        res_a = f"Resource_A_{current_tick}"
        res_b = f"Resource_B_{current_tick}"

        task_a.held_resources.add(res_a)
        task_a.waiting_for_resource = res_b
        if task_a.state != TaskState.BLOCKED:
            task_a.state = TaskState.BLOCKED
            task_a.assigned_core = -1

        task_b.held_resources.add(res_b)
        task_b.waiting_for_resource = res_a
        if task_b.state != TaskState.BLOCKED:
            task_b.state = TaskState.BLOCKED
            task_b.assigned_core = -1

        self._record("DEADLOCK", None, current_tick,
                      f"Injected deadlock between '{task_a.name}' and '{task_b.name}'")

        return [task_a, task_b]

    def inject_random(self, tasks, current_tick, probability=0.1):
        """
        Randomly inject a fault with given probability.
        
        Args:
            tasks: Dict of tasks
            current_tick: Current simulation tick
            probability: Chance of injection (0.0 to 1.0)
            
        Returns:
            str or None: Type of fault injected, or None
        """
        if random.random() > probability:
            return None

        active = [t for t in tasks.values() if t.is_active]
        if not active:
            return None

        fault_type = random.choice([FaultType.CRASH, FaultType.OVERLOAD,
                                     FaultType.TIMEOUT, FaultType.DEADLOCK])

        if fault_type == FaultType.CRASH:
            target = random.choice(active)
            self.inject_crash(target, current_tick)
            return FaultType.CRASH

        elif fault_type == FaultType.OVERLOAD:
            res = random.choice(["CPU", "Memory"])
            self.inject_overload(tasks, res)
            return FaultType.OVERLOAD

        elif fault_type == FaultType.TIMEOUT:
            target = random.choice(active)
            self.inject_timeout(target, current_tick)
            return FaultType.TIMEOUT

        elif fault_type == FaultType.DEADLOCK:
            self.inject_deadlock(tasks, current_tick)
            return FaultType.DEADLOCK

        return None

    def _record(self, fault_type, task, tick, description):
        """Record an injection event."""
        self.injections_count += 1
        entry = {
            "id": self.injections_count,
            "fault_type": fault_type,
            "task": task.name if task else None,
            "tick": tick,
            "description": description,
        }
        self.injection_log.append(entry)
        logger.warning("FaultInjector", description, entry)

    def get_stats(self):
        """Get injection statistics."""
        type_counts = {}
        for entry in self.injection_log:
            ft = entry["fault_type"]
            type_counts[ft] = type_counts.get(ft, 0) + 1
        return {
            "total_injections": self.injections_count,
            "by_type": type_counts,
            "recent": self.injection_log[-10:],
        }
