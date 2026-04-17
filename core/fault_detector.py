"""
Fault Detector — Crash, Overload, Timeout, and Deadlock Detection
==================================================================
Monitors system state each tick and detects four categories of faults:
  1. CRASH     — Task unexpectedly stops executing
  2. OVERLOAD  — CPU or memory exceeds threshold
  3. TIMEOUT   — Task runs longer than allowed
  4. DEADLOCK  — Circular wait detected in resource graph
"""

from collections import deque
from config import (
    FaultType, TaskState, Severity,
    TASK_TIMEOUT_TICKS, DEADLOCK_CHECK_INTERVAL, HEALTH_CHECK_INTERVAL
)
from core.event_logger import logger


class FaultEvent:
    """Represents a detected fault."""

    def __init__(self, fault_type, description, affected_tasks=None,
                 severity=Severity.ERROR, details=None):
        self.fault_type = fault_type
        self.description = description
        self.affected_tasks = affected_tasks or []
        self.severity = severity
        self.details = details or {}
        self.tick = 0
        self.resolved = False
        self.resolution = None

    def to_dict(self):
        return {
            "fault_type": self.fault_type,
            "description": self.description,
            "affected_tasks": [t.name if hasattr(t, 'name') else str(t)
                               for t in self.affected_tasks],
            "severity": self.severity,
            "tick": self.tick,
            "resolved": self.resolved,
            "resolution": self.resolution,
            "details": self.details,
        }


class FaultDetector:
    """
    Detects faults in the simulated embedded system.
    
    Runs detection checks each tick and emits FaultEvent objects
    for any detected issues.
    """

    def __init__(self):
        self.fault_history = deque(maxlen=200)
        self.active_faults = []
        self.total_faults_detected = 0

        # Counters by type
        self.fault_counts = {
            FaultType.CRASH: 0,
            FaultType.OVERLOAD: 0,
            FaultType.TIMEOUT: 0,
            FaultType.DEADLOCK: 0,
        }

    def detect(self, tasks, scheduler, resource_monitor, current_tick):
        """
        Run all fault detection checks.
        
        Args:
            tasks: Dict of task_id -> Task
            scheduler: Scheduler instance
            resource_monitor: ResourceMonitor instance
            current_tick: Current simulation tick
            
        Returns:
            list[FaultEvent]: List of newly detected faults
        """
        new_faults = []

        # 1. Detect crashes
        crash_faults = self._detect_crashes(tasks, current_tick)
        new_faults.extend(crash_faults)

        # 2. Detect overload
        overload_faults = self._detect_overload(resource_monitor, tasks, current_tick)
        new_faults.extend(overload_faults)

        # 3. Detect timeouts
        timeout_faults = self._detect_timeouts(tasks, current_tick)
        new_faults.extend(timeout_faults)

        # 4. Detect deadlocks (less frequently)
        if current_tick % DEADLOCK_CHECK_INTERVAL == 0:
            deadlock_faults = self._detect_deadlocks(tasks, current_tick)
            new_faults.extend(deadlock_faults)

        # Record new faults
        for fault in new_faults:
            fault.tick = current_tick
            self.fault_history.append(fault)
            self.active_faults.append(fault)
            self.total_faults_detected += 1
            self.fault_counts[fault.fault_type] = self.fault_counts.get(fault.fault_type, 0) + 1

            logger.log(fault.severity, "FaultDetector",
                       f"FAULT [{fault.fault_type}]: {fault.description}",
                       fault.to_dict())

        return new_faults

    def resolve_fault(self, fault, resolution_msg):
        """Mark a fault as resolved."""
        fault.resolved = True
        fault.resolution = resolution_msg
        if fault in self.active_faults:
            self.active_faults.remove(fault)
        logger.info("FaultDetector",
                    f"Fault resolved [{fault.fault_type}]: {resolution_msg}")

    def _detect_crashes(self, tasks, current_tick):
        """Detect tasks that have crashed (state == CRASHED)."""
        faults = []
        for task in tasks.values():
            if task.state == TaskState.CRASHED:
                # Only detect if not already in active faults for this task
                already_tracked = any(
                    f.fault_type == FaultType.CRASH and
                    task in f.affected_tasks and
                    not f.resolved
                    for f in self.active_faults
                )
                if not already_tracked:
                    fault = FaultEvent(
                        fault_type=FaultType.CRASH,
                        description=f"Task '{task.name}' has crashed",
                        affected_tasks=[task],
                        severity=Severity.ERROR,
                        details={
                            "task_id": task.task_id,
                            "restart_count": task.restart_count,
                            "can_restart": task.can_restart(),
                            "progress": task.progress,
                        }
                    )
                    faults.append(fault)
        return faults

    def _detect_overload(self, resource_monitor, tasks, current_tick):
        """Detect CPU and memory overload conditions."""
        faults = []

        # CPU overload
        if resource_monitor.is_cpu_overloaded:
            already_tracked = any(
                f.fault_type == FaultType.OVERLOAD and
                f.details.get("resource") == "CPU" and
                not f.resolved
                for f in self.active_faults
            )
            if not already_tracked:
                running = [t for t in tasks.values() if t.state == TaskState.RUNNING]
                fault = FaultEvent(
                    fault_type=FaultType.OVERLOAD,
                    description=f"CPU overload: {resource_monitor.average_cpu:.1%} "
                                f"(threshold: {resource_monitor.cpu_overload_threshold:.0%})",
                    affected_tasks=running,
                    severity=Severity.WARNING,
                    details={
                        "resource": "CPU",
                        "utilization": resource_monitor.average_cpu,
                        "threshold": resource_monitor.cpu_overload_threshold,
                        "trend": resource_monitor.get_cpu_trend(),
                    }
                )
                faults.append(fault)

        # Memory overload
        if resource_monitor.is_memory_overloaded:
            already_tracked = any(
                f.fault_type == FaultType.OVERLOAD and
                f.details.get("resource") == "Memory" and
                not f.resolved
                for f in self.active_faults
            )
            if not already_tracked:
                # Find biggest memory consumers
                active = [t for t in tasks.values() if t.is_active]
                active.sort(key=lambda t: t.memory_mb, reverse=True)
                fault = FaultEvent(
                    fault_type=FaultType.OVERLOAD,
                    description=f"Memory overload: {resource_monitor.memory_used_mb}MB / "
                                f"{resource_monitor.total_memory_mb}MB "
                                f"({resource_monitor.memory_utilization:.1%})",
                    affected_tasks=active[:3],  # Top 3 consumers
                    severity=Severity.WARNING,
                    details={
                        "resource": "Memory",
                        "used_mb": resource_monitor.memory_used_mb,
                        "total_mb": resource_monitor.total_memory_mb,
                        "utilization": resource_monitor.memory_utilization,
                        "threshold": resource_monitor.memory_overload_threshold,
                    }
                )
                faults.append(fault)

        return faults

    def _detect_timeouts(self, tasks, current_tick):
        """Detect tasks that have exceeded the timeout threshold."""
        faults = []
        for task in tasks.values():
            if task.state == TaskState.RUNNING:
                running_time = task.ticks_executed
                if running_time > TASK_TIMEOUT_TICKS:
                    already_tracked = any(
                        f.fault_type == FaultType.TIMEOUT and
                        task in f.affected_tasks and
                        not f.resolved
                        for f in self.active_faults
                    )
                    if not already_tracked:
                        fault = FaultEvent(
                            fault_type=FaultType.TIMEOUT,
                            description=f"Task '{task.name}' timed out "
                                        f"(running {running_time} ticks, "
                                        f"limit {TASK_TIMEOUT_TICKS})",
                            affected_tasks=[task],
                            severity=Severity.ERROR,
                            details={
                                "task_id": task.task_id,
                                "ticks_executed": running_time,
                                "timeout_limit": TASK_TIMEOUT_TICKS,
                                "progress": task.progress,
                            }
                        )
                        faults.append(fault)
        return faults

    def _detect_deadlocks(self, tasks, current_tick):
        """
        Detect deadlocks using cycle detection in the wait-for graph.
        
        Build a directed graph where edges represent:
          Task A → Task B  means  A is waiting for a resource held by B
        Then run DFS to find cycles.
        """
        # Build wait-for graph
        # resource_holder: resource_name -> task that holds it
        resource_holder = {}
        for task in tasks.values():
            if task.is_active:
                for res in task.held_resources:
                    resource_holder[res] = task

        # Build adjacency list: task_id -> [task_ids it waits for]
        wait_graph = {}
        waiting_tasks = {}
        for task in tasks.values():
            if task.state == TaskState.BLOCKED and task.waiting_for_resource:
                holder = resource_holder.get(task.waiting_for_resource)
                if holder and holder.task_id != task.task_id:
                    if task.task_id not in wait_graph:
                        wait_graph[task.task_id] = []
                    wait_graph[task.task_id].append(holder.task_id)
                    waiting_tasks[task.task_id] = task
                    waiting_tasks[holder.task_id] = holder

        if not wait_graph:
            return []

        # DFS cycle detection
        cycles = self._find_cycles(wait_graph)

        faults = []
        for cycle in cycles:
            cycle_tasks = [waiting_tasks[tid] for tid in cycle if tid in waiting_tasks]
            if not cycle_tasks:
                continue

            already_tracked = any(
                f.fault_type == FaultType.DEADLOCK and
                not f.resolved and
                set(t.task_id for t in f.affected_tasks) == set(t.task_id for t in cycle_tasks)
                for f in self.active_faults
            )
            if not already_tracked:
                task_names = [t.name for t in cycle_tasks]
                fault = FaultEvent(
                    fault_type=FaultType.DEADLOCK,
                    description=f"Deadlock detected among: {', '.join(task_names)}",
                    affected_tasks=cycle_tasks,
                    severity=Severity.CRITICAL,
                    details={
                        "cycle": [t.task_id for t in cycle_tasks],
                        "resources": {t.name: list(t.held_resources) for t in cycle_tasks},
                    }
                )
                faults.append(fault)

        return faults

    def _find_cycles(self, graph):
        """Find all cycles in a directed graph using DFS."""
        visited = set()
        rec_stack = set()
        cycles = []

        def dfs(node, path):
            visited.add(node)
            rec_stack.add(node)
            path.append(node)

            for neighbor in graph.get(node, []):
                if neighbor not in visited:
                    dfs(neighbor, path)
                elif neighbor in rec_stack:
                    # Found a cycle
                    cycle_start = path.index(neighbor)
                    cycle = path[cycle_start:]
                    cycles.append(cycle)

            path.pop()
            rec_stack.discard(node)

        for node in graph:
            if node not in visited:
                dfs(node, [])

        return cycles

    def get_stats(self):
        """Get fault detection statistics."""
        return {
            "total_detected": self.total_faults_detected,
            "active_faults": len(self.active_faults),
            "by_type": dict(self.fault_counts),
            "recent_faults": [f.to_dict() for f in list(self.fault_history)[-10:]],
        }

    def get_active_faults(self):
        """Get all currently active (unresolved) faults."""
        return [f.to_dict() for f in self.active_faults]
