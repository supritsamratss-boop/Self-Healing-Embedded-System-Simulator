"""
Scheduler — Priority-Based Preemptive + Round-Robin Scheduler
==============================================================
Manages task scheduling across multiple CPU cores using a hybrid
priority-preemptive and round-robin algorithm with configurable
time quantum.
"""

import heapq
from collections import deque
from config import (
    TaskState, CPU_CORES, TIME_QUANTUM_TICKS, MAX_TASKS
)
from core.event_logger import logger


class Scheduler:
    """
    Hybrid priority-preemptive + round-robin task scheduler.
    
    - Higher priority (lower number) tasks preempt lower priority ones
    - Same-priority tasks use round-robin with configurable time quantum
    - Supports multiple CPU cores
    """

    def __init__(self, num_cores=None):
        self.num_cores = num_cores or CPU_CORES
        self.time_quantum = TIME_QUANTUM_TICKS

        # Core assignments: core_id -> task or None
        self.cores = {i: None for i in range(self.num_cores)}

        # Ready queue: list of (priority, insertion_order, task) for heapq
        self._ready_queue = []
        self._insertion_counter = 0

        # All registered tasks
        self.task_registry = {}

        # Stats
        self.total_scheduled = 0
        self.total_preemptions = 0
        self.total_context_switches = 0

    def add_task(self, task):
        """
        Register a new task and enqueue it.
        
        Args:
            task: Task object to add
            
        Returns:
            bool: True if task was added successfully
        """
        if len(self.task_registry) > MAX_TASKS:
            logger.warning("Scheduler", f"Max task limit ({MAX_TASKS}) reached, cannot add {task.name}")
            return False

        if task.task_id in self.task_registry:
            logger.warning("Scheduler", f"Task {task.name} already registered")
            return False

        self.task_registry[task.task_id] = task

        # Transition to READY and enqueue
        if task.state == TaskState.CREATED:
            task.transition_to(TaskState.READY)
        
        if task.state == TaskState.READY:
            self._enqueue(task)

        logger.info("Scheduler", f"Task added: {task.name} (pri={task.priority}, cpu={task.cpu_requirement})")
        return True

    def remove_task(self, task_id):
        """Remove a task from the scheduler."""
        task = self.task_registry.pop(task_id, None)
        if task:
            # Remove from core if running
            for core_id, running_task in self.cores.items():
                if running_task and running_task.task_id == task_id:
                    self.cores[core_id] = None
            logger.info("Scheduler", f"Task removed: {task.name}")
            return task
        return None

    def schedule(self, current_tick):
        """
        Run one scheduling cycle. Assigns ready tasks to available cores
        using priority-preemptive scheduling with round-robin for same priority.
        
        Args:
            current_tick: Current simulation tick
            
        Returns:
            list: List of scheduling decisions made
        """
        decisions = []

        # Step 1: Check quantum expiry for running tasks → move to READY
        for core_id, task in self.cores.items():
            if task and task.state == TaskState.RUNNING:
                task.quantum_remaining -= 1
                if task.quantum_remaining <= 0:
                    # Quantum expired → preempt back to ready
                    task.transition_to(TaskState.READY, current_tick)
                    self._enqueue(task)
                    self.cores[core_id] = None
                    decisions.append({
                        "action": "quantum_expire",
                        "task": task.name,
                        "core": core_id,
                    })

        # Step 2: Check for preemption — higher priority task in queue
        for core_id, task in self.cores.items():
            if task and task.state == TaskState.RUNNING and self._ready_queue:
                top_priority = self._ready_queue[0][0]
                if top_priority < task.priority:
                    # Preempt: higher priority task waiting
                    task.transition_to(TaskState.READY, current_tick)
                    self._enqueue(task)
                    self.cores[core_id] = None
                    self.total_preemptions += 1
                    decisions.append({
                        "action": "preempt",
                        "preempted_task": task.name,
                        "core": core_id,
                        "reason": f"higher priority task waiting (pri={top_priority})"
                    })

        # Step 3: Assign ready tasks to free cores
        for core_id in range(self.num_cores):
            if self.cores[core_id] is not None:
                continue  # Core busy

            task = self._dequeue()
            if task is None:
                continue  # No ready tasks

            # Assign to core
            task.transition_to(TaskState.RUNNING, current_tick)
            task.assigned_core = core_id
            task.quantum_remaining = self.time_quantum
            self.cores[core_id] = task
            self.total_scheduled += 1
            self.total_context_switches += 1

            decisions.append({
                "action": "assign",
                "task": task.name,
                "core": core_id,
                "priority": task.priority,
            })

        # Step 4: Increment wait time for tasks still in queue
        for _, _, task in self._ready_queue:
            if task.state == TaskState.READY:
                task.ticks_waiting += 1

        return decisions

    def unassign_task(self, task, current_tick):
        """Remove a task from its assigned core (e.g., after crash or completion)."""
        for core_id, running_task in self.cores.items():
            if running_task and running_task.task_id == task.task_id:
                self.cores[core_id] = None
                task.assigned_core = -1
                return core_id
        return -1

    def requeue_task(self, task, current_tick):
        """Put a task back into the ready queue (e.g., after recovery)."""
        if task.state != TaskState.READY:
            task.transition_to(TaskState.READY, current_tick)
        self._enqueue(task)
        logger.debug("Scheduler", f"Task requeued: {task.name}")

    def get_running_tasks(self):
        """Get all currently running tasks."""
        return [t for t in self.cores.values() if t is not None]

    def get_ready_tasks(self):
        """Get all tasks in the ready queue."""
        return [t for _, _, t in self._ready_queue if t.state == TaskState.READY]

    def get_core_utilization(self):
        """Get per-core utilization info."""
        result = {}
        for core_id in range(self.num_cores):
            task = self.cores[core_id]
            result[core_id] = {
                "busy": task is not None,
                "task": task.name if task else None,
                "task_id": task.task_id if task else None,
                "cpu_load": task.cpu_requirement if task else 0.0,
            }
        return result

    def get_stats(self):
        """Get scheduler statistics."""
        active_tasks = sum(1 for t in self.task_registry.values() if t.is_active)
        running_tasks = sum(1 for t in self.cores.values() if t is not None)
        return {
            "total_tasks": len(self.task_registry),
            "active_tasks": active_tasks,
            "running_tasks": running_tasks,
            "ready_queue_size": len(self._ready_queue),
            "total_scheduled": self.total_scheduled,
            "total_preemptions": self.total_preemptions,
            "total_context_switches": self.total_context_switches,
            "cores_available": self.num_cores - running_tasks,
        }

    def _enqueue(self, task):
        """Add a task to the priority queue."""
        self._insertion_counter += 1
        heapq.heappush(self._ready_queue, (task.priority, self._insertion_counter, task))

    def _dequeue(self):
        """Remove and return the highest priority ready task."""
        while self._ready_queue:
            priority, _, task = heapq.heappop(self._ready_queue)
            # Skip tasks that are no longer in READY state
            if task.state == TaskState.READY and task.task_id in self.task_registry:
                return task
        return None
