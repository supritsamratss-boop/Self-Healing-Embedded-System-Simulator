"""
Recovery Engine — Automatic Fault Recovery
============================================
Applies recovery actions in response to detected faults:
  - RESTART:      Reset and re-queue a crashed/timed-out task
  - THROTTLE:     Reduce CPU allocation to ease overload
  - KILL:         Terminate a task permanently
  - REDISTRIBUTE: Move tasks to less-loaded cores
  - PREEMPT:      Suspend low-priority tasks to free resources
"""

from config import (
    RecoveryAction, FaultType, TaskState, Severity,
    RESTART_COOLDOWN_TICKS, THROTTLE_REDUCTION
)
from core.event_logger import logger


class RecoveryEvent:
    """Records a recovery action taken."""

    def __init__(self, fault, action, target_task, success, description, tick=0):
        self.fault = fault
        self.action = action
        self.target_task = target_task
        self.success = success
        self.description = description
        self.tick = tick

    def to_dict(self):
        return {
            "action": self.action,
            "fault_type": self.fault.fault_type if self.fault else None,
            "target_task": self.target_task.name if self.target_task else None,
            "success": self.success,
            "description": self.description,
            "tick": self.tick,
        }


class RecoveryEngine:
    """
    Executes recovery actions for detected faults.
    
    Uses the healing strategist to determine the best action,
    then applies it and records the outcome.
    """

    def __init__(self, scheduler, healing_strategist=None):
        self.scheduler = scheduler
        self.healing_strategist = healing_strategist
        self.recovery_history = []
        self.total_recoveries = 0
        self.successful_recoveries = 0
        self.failed_recoveries = 0

    def recover(self, faults, tasks, resource_monitor, current_tick):
        """
        Apply recovery actions for a list of faults.
        
        Args:
            faults: List of FaultEvent objects
            tasks: Dict of all tasks
            resource_monitor: ResourceMonitor instance
            current_tick: Current simulation tick
            
        Returns:
            list[RecoveryEvent]: List of recovery actions taken
        """
        events = []

        for fault in faults:
            # Determine best action
            action = self._choose_action(fault, tasks, resource_monitor)

            # Apply the action
            recovery_event = self._apply_action(
                action, fault, tasks, resource_monitor, current_tick
            )
            events.append(recovery_event)

            # Record outcome
            self.recovery_history.append(recovery_event)
            self.total_recoveries += 1
            if recovery_event.success:
                self.successful_recoveries += 1
            else:
                self.failed_recoveries += 1

            # Notify healing strategist
            if self.healing_strategist:
                self.healing_strategist.record_outcome(recovery_event)

        return events

    def _choose_action(self, fault, tasks, resource_monitor):
        """
        Choose the best recovery action for a fault.
        Consults the healing strategist if available.
        """
        # If strategist is available, use it
        if self.healing_strategist:
            action = self.healing_strategist.recommend_action(fault, tasks, resource_monitor)
            if action:
                return action

        # Default strategy based on fault type
        if fault.fault_type == FaultType.CRASH:
            # Try restart first, kill if max restarts exceeded
            for task in fault.affected_tasks:
                if task.can_restart():
                    return RecoveryAction.RESTART
            return RecoveryAction.KILL

        elif fault.fault_type == FaultType.OVERLOAD:
            resource = fault.details.get("resource", "CPU")
            if resource == "CPU":
                return RecoveryAction.THROTTLE
            else:
                return RecoveryAction.KILL  # Memory overload → kill biggest consumer

        elif fault.fault_type == FaultType.TIMEOUT:
            for task in fault.affected_tasks:
                if task.can_restart():
                    return RecoveryAction.RESTART
            return RecoveryAction.KILL

        elif fault.fault_type == FaultType.DEADLOCK:
            return RecoveryAction.KILL  # Kill lowest priority in deadlock

        return RecoveryAction.KILL  # Fallback

    def _apply_action(self, action, fault, tasks, resource_monitor, current_tick):
        """Apply a specific recovery action."""

        if action == RecoveryAction.RESTART:
            return self._do_restart(fault, current_tick)

        elif action == RecoveryAction.THROTTLE:
            return self._do_throttle(fault, tasks, current_tick)

        elif action == RecoveryAction.KILL:
            return self._do_kill(fault, current_tick)

        elif action == RecoveryAction.REDISTRIBUTE:
            return self._do_redistribute(fault, tasks, current_tick)

        elif action == RecoveryAction.PREEMPT:
            return self._do_preempt(fault, tasks, current_tick)

        return RecoveryEvent(fault, action, None, False,
                             f"Unknown action: {action}", current_tick)

    def _do_restart(self, fault, current_tick):
        """Restart a crashed or timed-out task."""
        for task in fault.affected_tasks:
            if task.can_restart():
                # Unassign from core
                self.scheduler.unassign_task(task, current_tick)

                # Reset task for restart
                task.reset_for_restart()
                task.transition_to(TaskState.READY, current_tick)

                # Re-queue
                self.scheduler.requeue_task(task, current_tick)

                msg = (f"Restarted task '{task.name}' "
                       f"(attempt {task.restart_count}/{task.max_restarts})")
                logger.info("RecoveryEngine", msg)
                fault.resolved = True
                fault.resolution = msg

                return RecoveryEvent(fault, RecoveryAction.RESTART, task,
                                     True, msg, current_tick)

        # No task could be restarted
        msg = "No restartable tasks found"
        logger.warning("RecoveryEngine", msg)
        return RecoveryEvent(fault, RecoveryAction.RESTART, None,
                             False, msg, current_tick)

    def _do_throttle(self, fault, tasks, current_tick):
        """Throttle tasks to reduce CPU usage."""
        throttled = []
        # Find running tasks sorted by priority (lowest priority first)
        running = [t for t in tasks.values() if t.state == TaskState.RUNNING]
        running.sort(key=lambda t: t.priority, reverse=True)

        for task in running:
            if not task.is_throttled:
                task.is_throttled = True
                task.throttle_factor = THROTTLE_REDUCTION
                throttled.append(task.name)
                logger.info("RecoveryEngine",
                            f"Throttled task '{task.name}' by {THROTTLE_REDUCTION:.0%}")
                if len(throttled) >= 2:  # Throttle up to 2 tasks
                    break

        if throttled:
            msg = f"Throttled tasks: {', '.join(throttled)}"
            fault.resolved = True
            fault.resolution = msg
            return RecoveryEvent(fault, RecoveryAction.THROTTLE,
                                 running[0] if running else None,
                                 True, msg, current_tick)

        msg = "No tasks available to throttle"
        return RecoveryEvent(fault, RecoveryAction.THROTTLE, None,
                             False, msg, current_tick)

    def _do_kill(self, fault, current_tick):
        """Kill a task permanently."""
        # For deadlocks, kill the lowest priority task
        tasks = sorted(fault.affected_tasks, key=lambda t: t.priority, reverse=True)

        for task in tasks:
            if task.is_active:
                self.scheduler.unassign_task(task, current_tick)
                task.transition_to(TaskState.CRASHED, current_tick)
                # Remove from scheduler
                self.scheduler.remove_task(task.task_id)

                msg = f"Killed task '{task.name}' (pri={task.priority})"
                logger.warning("RecoveryEngine", msg)
                fault.resolved = True
                fault.resolution = msg

                return RecoveryEvent(fault, RecoveryAction.KILL, task,
                                     True, msg, current_tick)

        msg = "No active tasks to kill"
        return RecoveryEvent(fault, RecoveryAction.KILL, None,
                             False, msg, current_tick)

    def _do_redistribute(self, fault, tasks, current_tick):
        """Redistribute tasks across cores more evenly."""
        # Calculate per-core load
        core_loads = {}
        for core_id in range(self.scheduler.num_cores):
            task = self.scheduler.cores[core_id]
            core_loads[core_id] = task.cpu_requirement if task else 0.0

        # Find the most and least loaded cores
        max_core = max(core_loads, key=core_loads.get)
        min_core = min(core_loads, key=core_loads.get)

        if core_loads[max_core] - core_loads[min_core] < 0.1:
            msg = "Cores are already balanced"
            return RecoveryEvent(fault, RecoveryAction.REDISTRIBUTE, None,
                                 False, msg, current_tick)

        # Move task from most loaded to least loaded core
        task = self.scheduler.cores[max_core]
        if task:
            self.scheduler.cores[max_core] = None
            task.transition_to(TaskState.READY, current_tick)
            self.scheduler.requeue_task(task, current_tick)

            msg = f"Redistributed '{task.name}' from core {max_core} to queue"
            logger.info("RecoveryEngine", msg)
            fault.resolved = True
            fault.resolution = msg

            return RecoveryEvent(fault, RecoveryAction.REDISTRIBUTE, task,
                                 True, msg, current_tick)

        msg = "No task to redistribute"
        return RecoveryEvent(fault, RecoveryAction.REDISTRIBUTE, None,
                             False, msg, current_tick)

    def _do_preempt(self, fault, tasks, current_tick):
        """Preempt lowest-priority running tasks to free resources."""
        running = [t for t in tasks.values() if t.state == TaskState.RUNNING]
        running.sort(key=lambda t: t.priority, reverse=True)  # Lowest priority first

        if running:
            task = running[0]
            self.scheduler.unassign_task(task, current_tick)
            task.transition_to(TaskState.SUSPENDED, current_tick)

            msg = f"Preempted task '{task.name}' (pri={task.priority})"
            logger.info("RecoveryEngine", msg)
            fault.resolved = True
            fault.resolution = msg

            return RecoveryEvent(fault, RecoveryAction.PREEMPT, task,
                                 True, msg, current_tick)

        msg = "No running tasks to preempt"
        return RecoveryEvent(fault, RecoveryAction.PREEMPT, None,
                             False, msg, current_tick)

    def get_stats(self):
        """Get recovery statistics."""
        action_counts = {}
        success_by_fault = {}
        for event in self.recovery_history:
            action_counts[event.action] = action_counts.get(event.action, 0) + 1
            ft = event.fault.fault_type if event.fault else "UNKNOWN"
            if ft not in success_by_fault:
                success_by_fault[ft] = {"success": 0, "failure": 0}
            if event.success:
                success_by_fault[ft]["success"] += 1
            else:
                success_by_fault[ft]["failure"] += 1

        return {
            "total_recoveries": self.total_recoveries,
            "successful": self.successful_recoveries,
            "failed": self.failed_recoveries,
            "success_rate": (self.successful_recoveries / self.total_recoveries * 100
                             if self.total_recoveries > 0 else 0),
            "by_action": action_counts,
            "by_fault_type": success_by_fault,
            "recent": [e.to_dict() for e in self.recovery_history[-10:]],
        }
