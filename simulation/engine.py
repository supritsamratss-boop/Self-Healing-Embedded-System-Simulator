"""
Simulation Engine — Main Simulation Loop
==========================================
Orchestrates the entire simulation by coordinating the scheduler,
resource monitor, fault detector, recovery engine, and fault injector
in a tick-based simulation loop.
"""

import time
import random
from config import (
    TaskState, TICK_DURATION_MS, MAX_TICKS,
    INITIAL_TASK_COUNT, AUTO_GENERATE_TASKS,
    HEALTH_CHECK_INTERVAL, CRASH_PROBABILITY,
    CPU_CORES, TOTAL_MEMORY_MB
)
from core.event_logger import logger
from core.task import Task, generate_random_task
from core.scheduler import Scheduler
from core.resource_monitor import ResourceMonitor
from core.fault_detector import FaultDetector
from core.recovery_engine import RecoveryEngine
from core.healing_strategist import HealingStrategist
from simulation.fault_injector import FaultInjector


class SimulationEngine:
    """
    Main simulation engine that drives the self-healing embedded system.
    
    Runs a tick-based loop that:
    1. Executes tasks
    2. Schedules new tasks
    3. Monitors resources
    4. Detects faults
    5. Applies recovery
    6. Logs everything
    """

    def __init__(self):
        # Core components
        self.scheduler = Scheduler()
        self.resource_monitor = ResourceMonitor()
        self.fault_detector = FaultDetector()
        self.healing_strategist = HealingStrategist()
        self.recovery_engine = RecoveryEngine(self.scheduler, self.healing_strategist)
        self.fault_injector = FaultInjector()

        # State
        self.current_tick = 0
        self.running = False
        self.paused = False
        self.tasks = {}  # task_id -> Task
        self.speed = 1.0

        # Stats
        self.tasks_created = 0
        self.tasks_completed = 0
        self.total_faults = 0
        self.total_recoveries = 0
        self.iteration = 0

        # Event callbacks for WebSocket
        self._on_state_change = None

        logger.info("SimEngine", "Simulation engine initialized",
                     {"cores": CPU_CORES, "memory_mb": TOTAL_MEMORY_MB})

    def initialize(self, task_count=None):
        """
        Initialize the simulation with auto-generated tasks.
        
        Args:
            task_count: Number of tasks to generate (default from config)
        """
        count = task_count or INITIAL_TASK_COUNT

        if AUTO_GENERATE_TASKS:
            for i in range(count):
                task = generate_random_task(i)
                task.created_at_tick = 0
                self.add_task(task)

        logger.info("SimEngine", f"Simulation initialized with {count} tasks")

    def add_task(self, task):
        """Add a task to the simulation."""
        self.tasks[task.task_id] = task
        self.scheduler.add_task(task)
        self.tasks_created += 1
        return task

    def create_task(self, name, priority=5, cpu=0.25, memory=64,
                    execution_ticks=20, period=0):
        """Create and add a new task with specified parameters."""
        task = Task(
            name=name,
            priority=priority,
            cpu_requirement=cpu,
            memory_mb=memory,
            execution_ticks=execution_ticks,
            period_ticks=period,
        )
        task.created_at_tick = self.current_tick
        return self.add_task(task)

    def tick(self):
        """
        Execute one simulation tick.
        
        Returns:
            dict: Tick summary with events that occurred
        """
        if self.paused:
            return {"tick": self.current_tick, "paused": True}

        self.current_tick += 1
        logger.set_tick(self.current_tick)

        tick_events = {
            "tick": self.current_tick,
            "scheduling_decisions": [],
            "faults_detected": [],
            "recovery_actions": [],
            "tasks_completed": [],
            "tasks_crashed": [],
        }

        # Step 1: Execute running tasks
        self._execute_tasks(tick_events)

        # Step 2: (Random faults disabled — faults only via manual injection)

        # Step 3: Schedule tasks
        decisions = self.scheduler.schedule(self.current_tick)
        tick_events["scheduling_decisions"] = decisions

        # Step 4: Update resource monitor
        self.resource_monitor.update(self.scheduler, self.tasks, self.current_tick)

        # Step 5: Detect faults
        faults = self.fault_detector.detect(
            self.tasks, self.scheduler, self.resource_monitor, self.current_tick
        )
        tick_events["faults_detected"] = [f.to_dict() for f in faults]
        self.total_faults += len(faults)

        # Step 6: Apply recovery
        if faults:
            recoveries = self.recovery_engine.recover(
                faults, self.tasks, self.resource_monitor, self.current_tick
            )
            tick_events["recovery_actions"] = [r.to_dict() for r in recoveries]
            self.total_recoveries += len(recoveries)

        # Step 7: Handle periodic tasks
        self._handle_periodic_tasks(tick_events)

        # Step 8: Unthrottle tasks if overload resolved
        self._check_unthrottle()

        return tick_events

    def run(self, max_ticks=None, tick_callback=None):
        """
        Run the simulation for a specified number of ticks.
        
        Args:
            max_ticks: Maximum ticks to run (default from config)
            tick_callback: Optional callback called after each tick with tick_events
        """
        max_ticks = max_ticks or MAX_TICKS
        self.running = True
        self.iteration += 1

        logger.info("SimEngine", f"Starting simulation (iteration {self.iteration}, "
                     f"max_ticks={max_ticks})")

        while self.running and self.current_tick < max_ticks:
            tick_events = self.tick()

            if tick_callback:
                tick_callback(tick_events)

            # Sleep for real-time pacing
            time.sleep((TICK_DURATION_MS / 1000.0) / self.speed)

            # Check if all tasks are done
            active = sum(1 for t in self.tasks.values() if t.is_active)
            if active == 0 and self.tasks:
                logger.info("SimEngine", "All tasks completed")
                break

        self.running = False
        logger.info("SimEngine", f"Simulation stopped at tick {self.current_tick}")

    def stop(self):
        """Stop the simulation."""
        self.running = False

    def pause(self):
        """Pause/unpause the simulation."""
        self.paused = not self.paused
        state = "paused" if self.paused else "resumed"
        logger.info("SimEngine", f"Simulation {state}")

    def set_speed(self, speed):
        """Set simulation speed multiplier."""
        self.speed = max(0.1, min(50.0, speed))
        logger.info("SimEngine", f"Speed set to {self.speed}x")

    def inject_fault(self, fault_type, task_id=None):
        """
        Inject a fault via the fault injector.
        
        Args:
            fault_type: FaultType constant
            task_id: Optional specific task to target
            
        Returns:
            dict: Injection result
        """
        from config import FaultType as FT

        target_task = self.tasks.get(task_id) if task_id else None

        if fault_type == FT.CRASH:
            if target_task:
                success = self.fault_injector.inject_crash(target_task, self.current_tick)
            else:
                # Pick a random running task
                running = [t for t in self.tasks.values()
                          if t.state in (TaskState.RUNNING, TaskState.READY, TaskState.BLOCKED)]
                if running:
                    target_task = random.choice(running)
                    success = self.fault_injector.inject_crash(target_task, self.current_tick)
                else:
                    return {"success": False, "reason": "No running tasks"}
            return {"success": success, "task": target_task.name if target_task else None}

        elif fault_type == FT.OVERLOAD:
            res_type = random.choice(["CPU", "Memory"])
            affected = self.fault_injector.inject_overload(self.tasks, res_type)
            return {"success": True, "resource": res_type, "affected": len(affected)}

        elif fault_type == FT.TIMEOUT:
            if target_task:
                success = self.fault_injector.inject_timeout(target_task, self.current_tick)
            else:
                running = [t for t in self.tasks.values()
                          if t.state in (TaskState.RUNNING, TaskState.READY)]
                if running:
                    target_task = random.choice(running)
                    success = self.fault_injector.inject_timeout(target_task, self.current_tick)
                else:
                    return {"success": False, "reason": "No running tasks"}
            return {"success": success, "task": target_task.name if target_task else None}

        elif fault_type == FT.DEADLOCK:
            affected = self.fault_injector.inject_deadlock(self.tasks, self.current_tick)
            return {"success": len(affected) > 0, "tasks": [t.name for t in affected]}

        return {"success": False, "reason": f"Unknown fault type: {fault_type}"}

    def get_state(self):
        """Get complete simulation state for dashboard."""
        return {
            "tick": self.current_tick,
            "running": self.running,
            "paused": self.paused,
            "speed": self.speed,
            "iteration": self.iteration,
            "tasks": {tid: t.to_dict() for tid, t in self.tasks.items()},
            "resources": self.resource_monitor.get_snapshot(),
            "scheduler": self.scheduler.get_stats(),
            "faults": self.fault_detector.get_stats(),
            "active_faults": self.fault_detector.get_active_faults(),
            "recovery": self.recovery_engine.get_stats(),
            "strategy": self.healing_strategist.get_stats(),
            "injector": self.fault_injector.get_stats(),
            "logs": [entry for entry in logger.get_recent(30)],
            "cpu_history": self.resource_monitor.get_history("cpu", 100),
            "memory_history": self.resource_monitor.get_history("memory", 100),
            "summary": {
                "tasks_created": self.tasks_created,
                "tasks_completed": self.tasks_completed,
                "active_tasks": sum(1 for t in self.tasks.values() if t.is_active),
                "total_faults": self.total_faults,
                "total_recoveries": self.total_recoveries,
            },
        }

    def _execute_tasks(self, tick_events):
        """Execute all running tasks for one tick."""
        for task in list(self.tasks.values()):
            if task.state == TaskState.RUNNING:
                completed = task.execute_tick()
                if completed:
                    task.transition_to(TaskState.COMPLETED, self.current_tick)
                    self.scheduler.unassign_task(task, self.current_tick)
                    self.tasks_completed += 1
                    tick_events["tasks_completed"].append(task.name)
                    logger.info("SimEngine",
                                f"Task '{task.name}' completed "
                                f"(ticks={task.ticks_executed:.0f})")

            elif task.state == TaskState.BLOCKED:
                task.ticks_blocked += 1

    def _simulate_random_faults(self, tick_events):
        """Simulate random task crashes based on probability."""
        for task in list(self.tasks.values()):
            if task.state == TaskState.RUNNING:
                if random.random() < CRASH_PROBABILITY:
                    task.transition_to(TaskState.CRASHED, self.current_tick)
                    self.scheduler.unassign_task(task, self.current_tick)
                    tick_events["tasks_crashed"].append(task.name)
                    logger.error("SimEngine",
                                 f"Task '{task.name}' crashed randomly")

    def _handle_periodic_tasks(self, tick_events):
        """Re-create periodic tasks that have completed."""
        for task in list(self.tasks.values()):
            if (task.state == TaskState.COMPLETED and
                    task.period_ticks > 0 and
                    self.current_tick - task.completed_at_tick >= task.period_ticks):
                # Create a new instance of this periodic task
                new_task = Task(
                    name=task.name,
                    priority=task.priority,
                    cpu_requirement=task.cpu_requirement,
                    memory_mb=task.memory_mb,
                    execution_ticks=task.execution_ticks,
                    period_ticks=task.period_ticks,
                )
                new_task.created_at_tick = self.current_tick
                # Remove old completed task
                self.scheduler.remove_task(task.task_id)
                del self.tasks[task.task_id]
                # Add new instance
                self.add_task(new_task)
                logger.debug("SimEngine",
                             f"Periodic task '{task.name}' re-created")

    def _check_unthrottle(self):
        """Remove throttle if CPU is back to normal."""
        if not self.resource_monitor.is_cpu_overloaded:
            for task in self.tasks.values():
                if task.is_throttled:
                    task.is_throttled = False
                    task.throttle_factor = 1.0
                    logger.debug("SimEngine",
                                 f"Unthrottled task '{task.name}'")
