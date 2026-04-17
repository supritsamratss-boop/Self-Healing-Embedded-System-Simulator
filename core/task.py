"""
Task Model — Task Lifecycle and State Machine
===============================================
Defines Task objects with priority, resource requirements,
execution state, and a full lifecycle state machine.
"""

import uuid
import random
from config import (
    TaskState, DEFAULT_PRIORITY, MAX_RESTART_ATTEMPTS,
    MIN_PRIORITY, MAX_PRIORITY
)


# Valid state transitions
_TRANSITIONS = {
    TaskState.CREATED:   {TaskState.READY},
    TaskState.READY:     {TaskState.RUNNING, TaskState.SUSPENDED},
    TaskState.RUNNING:   {TaskState.READY, TaskState.BLOCKED, TaskState.COMPLETED,
                          TaskState.CRASHED, TaskState.TIMED_OUT, TaskState.SUSPENDED},
    TaskState.BLOCKED:   {TaskState.READY, TaskState.CRASHED, TaskState.TIMED_OUT},
    TaskState.SUSPENDED: {TaskState.READY},
    TaskState.COMPLETED: set(),  # Terminal state
    TaskState.CRASHED:   {TaskState.READY},  # Can restart
    TaskState.TIMED_OUT: {TaskState.READY},  # Can restart
}


class Task:
    """
    Represents a simulated embedded system task.
    
    Attributes:
        task_id: Unique identifier
        name: Human-readable task name
        priority: 0 (highest) to 10 (lowest)
        cpu_requirement: CPU units needed (0.0 - 1.0 per core)
        memory_mb: Memory requirement in MB
        execution_ticks: Total ticks needed to complete
        period_ticks: For periodic tasks, re-schedule every N ticks (0 = one-shot)
        state: Current lifecycle state
    """

    def __init__(self, name, priority=None, cpu_requirement=0.25,
                 memory_mb=64, execution_ticks=20, period_ticks=0):
        self.task_id = str(uuid.uuid4())[:8]
        self.name = name
        self.priority = priority if priority is not None else DEFAULT_PRIORITY
        self.cpu_requirement = max(0.01, min(1.0, cpu_requirement))
        self.memory_mb = max(1, memory_mb)
        self.execution_ticks = max(1, execution_ticks)
        self.period_ticks = max(0, period_ticks)

        # State
        self.state = TaskState.CREATED
        self.ticks_executed = 0
        self.ticks_waiting = 0
        self.ticks_blocked = 0
        self.quantum_remaining = 0

        # Resource holding (for deadlock detection)
        self.held_resources = set()
        self.waiting_for_resource = None

        # Recovery tracking
        self.restart_count = 0
        self.max_restarts = MAX_RESTART_ATTEMPTS
        self.crash_history = []
        self.is_throttled = False
        self.throttle_factor = 1.0

        # Timestamps
        self.created_at_tick = 0
        self.started_at_tick = None
        self.completed_at_tick = None
        self.last_state_change_tick = 0

        # Assigned core (-1 = unassigned)
        self.assigned_core = -1

    def transition_to(self, new_state, tick=0):
        """
        Attempt a state transition. Returns True if successful.
        
        Args:
            new_state: Target TaskState
            tick: Current simulation tick
            
        Returns:
            bool: True if transition was valid and applied
        """
        if new_state not in _TRANSITIONS.get(self.state, set()):
            return False

        old_state = self.state
        self.state = new_state
        self.last_state_change_tick = tick

        if new_state == TaskState.RUNNING and self.started_at_tick is None:
            self.started_at_tick = tick
        elif new_state == TaskState.COMPLETED:
            self.completed_at_tick = tick
        elif new_state == TaskState.CRASHED:
            self.crash_history.append(tick)
            self.assigned_core = -1
        elif new_state == TaskState.READY and old_state in (TaskState.CRASHED, TaskState.TIMED_OUT):
            self.restart_count += 1

        return True

    def execute_tick(self):
        """
        Simulate one tick of execution.
        
        Returns:
            bool: True if task completed this tick
        """
        if self.state != TaskState.RUNNING:
            return False

        effective_work = self.throttle_factor if self.is_throttled else 1.0
        self.ticks_executed += effective_work

        if self.ticks_executed >= self.execution_ticks:
            return True  # Task completed
        return False

    def can_restart(self):
        """Check if this task can be restarted."""
        return self.restart_count < self.max_restarts

    def reset_for_restart(self):
        """Reset task state for a restart, preserving history."""
        self.ticks_executed = 0
        self.ticks_waiting = 0
        self.ticks_blocked = 0
        self.quantum_remaining = 0
        self.assigned_core = -1
        self.held_resources.clear()
        self.waiting_for_resource = None
        self.started_at_tick = None

    @property
    def progress(self):
        """Return execution progress as a fraction (0.0 to 1.0)."""
        if self.execution_ticks == 0:
            return 1.0
        return min(1.0, self.ticks_executed / self.execution_ticks)

    @property
    def is_active(self):
        """Check if task is in an active (non-terminal) state."""
        return self.state in (TaskState.CREATED, TaskState.READY,
                              TaskState.RUNNING, TaskState.BLOCKED,
                              TaskState.SUSPENDED)

    @property
    def is_terminal(self):
        """Check if task is in a terminal state."""
        return self.state in (TaskState.COMPLETED,)

    def to_dict(self):
        """Serialize task to dict for API/dashboard."""
        return {
            "task_id": self.task_id,
            "name": self.name,
            "priority": self.priority,
            "state": self.state,
            "cpu_requirement": self.cpu_requirement,
            "memory_mb": self.memory_mb,
            "execution_ticks": self.execution_ticks,
            "ticks_executed": round(self.ticks_executed, 1),
            "progress": round(self.progress * 100, 1),
            "restart_count": self.restart_count,
            "is_throttled": self.is_throttled,
            "assigned_core": self.assigned_core,
            "held_resources": list(self.held_resources),
            "waiting_for_resource": self.waiting_for_resource,
            "period_ticks": self.period_ticks,
        }

    def __repr__(self):
        return (f"Task({self.name}, id={self.task_id}, pri={self.priority}, "
                f"state={self.state}, progress={self.progress:.0%})")


def generate_random_task(task_number=None):
    """Generate a random task with realistic parameters."""
    task_types = [
        ("SensorRead", 1, 0.08, 16, 40, 60),
        ("DataProcess", 3, 0.20, 64, 80, 0),
        ("CommLink", 2, 0.12, 32, 50, 70),
        ("MotorCtrl", 0, 0.15, 48, 35, 50),
        ("LogWriter", 6, 0.05, 16, 25, 40),
        ("Watchdog", 1, 0.04, 8, 20, 30),
        ("ImageProc", 4, 0.30, 128, 120, 0),
        ("NavCalc", 2, 0.25, 64, 70, 80),
        ("TelemetrySend", 3, 0.08, 24, 45, 60),
        ("PowerMgmt", 1, 0.06, 16, 30, 40),
        ("DiagCheck", 5, 0.10, 32, 55, 80),
        ("FirmwareUpdate", 7, 0.25, 96, 200, 0),
    ]

    name, pri, cpu, mem, ticks, period = random.choice(task_types)
    suffix = f"_{task_number}" if task_number is not None else f"_{random.randint(100,999)}"

    # Add some randomness
    cpu = max(0.01, min(1.0, cpu + random.uniform(-0.05, 0.05)))
    mem = max(1, int(mem * random.uniform(0.8, 1.2)))
    ticks = max(1, int(ticks * random.uniform(0.8, 1.5)))

    return Task(
        name=name + suffix,
        priority=pri,
        cpu_requirement=round(cpu, 2),
        memory_mb=mem,
        execution_ticks=ticks,
        period_ticks=period,
    )
