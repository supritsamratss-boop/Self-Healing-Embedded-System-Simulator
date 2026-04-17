"""
Test Suite — Recovery Engine Tests
=====================================
Unit tests for recovery actions: restart, throttle, kill, redistribute, preempt.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import config
config.LOG_TO_CONSOLE = False

from config import TaskState, FaultType, RecoveryAction
from core.task import Task
from core.scheduler import Scheduler
from core.resource_monitor import ResourceMonitor
from core.fault_detector import FaultDetector, FaultEvent
from core.recovery_engine import RecoveryEngine
from core.healing_strategist import HealingStrategist


class TestRecoveryRestart:
    """Test RESTART recovery action."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=2)
        self.strategist = HealingStrategist()
        self.recovery = RecoveryEngine(self.scheduler, self.strategist)
        self.monitor = ResourceMonitor(num_cores=2)

    def test_restart_crashed_task(self):
        task = Task("CrashTask", priority=3)
        self.scheduler.add_task(task)
        self.scheduler.schedule(1)
        task.transition_to(TaskState.CRASHED, tick=5)

        fault = FaultEvent(FaultType.CRASH, "Task crashed",
                           affected_tasks=[task])

        events = self.recovery.recover([fault], {task.task_id: task},
                                        self.monitor, 6)
        assert len(events) == 1
        assert events[0].success is True
        assert events[0].action == RecoveryAction.RESTART
        assert task.state == TaskState.READY
        assert task.restart_count == 1

    def test_restart_exceeded(self):
        task = Task("FrequentCrash", priority=3)
        task.restart_count = 3  # Max reached
        task.max_restarts = 3
        self.scheduler.add_task(task)
        self.scheduler.schedule(1)
        task.transition_to(TaskState.CRASHED, tick=5)

        fault = FaultEvent(FaultType.CRASH, "Task crashed",
                           affected_tasks=[task])

        events = self.recovery.recover([fault], {task.task_id: task},
                                        self.monitor, 6)
        # Should KILL instead of RESTART since max restarts exceeded
        assert len(events) == 1
        assert events[0].action == RecoveryAction.KILL


class TestRecoveryThrottle:
    """Test THROTTLE recovery action."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=2)
        self.recovery = RecoveryEngine(self.scheduler)
        self.monitor = ResourceMonitor(num_cores=2)

    def test_throttle_on_overload(self):
        t1 = Task("T1", priority=5, cpu_requirement=0.9)
        t2 = Task("T2", priority=8, cpu_requirement=0.9)
        self.scheduler.add_task(t1)
        self.scheduler.add_task(t2)
        self.scheduler.schedule(1)

        fault = FaultEvent(FaultType.OVERLOAD, "CPU overload",
                           affected_tasks=[t1, t2],
                           details={"resource": "CPU"})

        tasks = {t1.task_id: t1, t2.task_id: t2}
        events = self.recovery.recover([fault], tasks, self.monitor, 2)

        assert len(events) == 1
        assert events[0].action == RecoveryAction.THROTTLE
        assert events[0].success is True
        # At least one task should be throttled
        throttled = [t for t in tasks.values() if t.is_throttled]
        assert len(throttled) >= 1


class TestRecoveryKill:
    """Test KILL recovery action."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=2)
        self.recovery = RecoveryEngine(self.scheduler)
        self.monitor = ResourceMonitor(num_cores=2)

    def test_kill_on_deadlock(self):
        t1 = Task("A", priority=2)
        t2 = Task("B", priority=8)
        self.scheduler.add_task(t1)
        self.scheduler.add_task(t2)
        self.scheduler.schedule(1)

        # Simulate deadlock
        t1.state = TaskState.BLOCKED
        t2.state = TaskState.BLOCKED

        fault = FaultEvent(FaultType.DEADLOCK, "Deadlock detected",
                           affected_tasks=[t1, t2])

        tasks = {t1.task_id: t1, t2.task_id: t2}
        events = self.recovery.recover([fault], tasks, self.monitor, 5)

        assert len(events) == 1
        assert events[0].action == RecoveryAction.KILL
        assert events[0].success is True
        # Lower priority task should be killed
        assert t2.state == TaskState.CRASHED  # pri=8 is lower priority


class TestRecoveryStats:
    """Test recovery statistics."""

    def test_stats_tracking(self):
        scheduler = Scheduler(num_cores=2)
        recovery = RecoveryEngine(scheduler)
        monitor = ResourceMonitor(num_cores=2)

        task = Task("T1", priority=3)
        scheduler.add_task(task)
        scheduler.schedule(1)
        task.transition_to(TaskState.CRASHED, tick=5)

        fault = FaultEvent(FaultType.CRASH, "Task crashed",
                           affected_tasks=[task])

        recovery.recover([fault], {task.task_id: task}, monitor, 6)

        stats = recovery.get_stats()
        assert stats["total_recoveries"] == 1
        assert stats["successful"] >= 1
        assert "by_action" in stats
        assert "by_fault_type" in stats
