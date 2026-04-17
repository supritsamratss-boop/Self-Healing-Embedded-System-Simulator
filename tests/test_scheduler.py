"""
Test Suite — Scheduler Tests
================================
Unit tests for the priority-based preemptive + round-robin scheduler.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from config import TaskState, LOG_TO_CONSOLE
# Suppress console logs during tests
import config
config.LOG_TO_CONSOLE = False

from core.task import Task
from core.scheduler import Scheduler


class TestSchedulerBasic:
    """Basic scheduler operations."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=2)

    def test_add_task(self):
        task = Task("T1", priority=3, cpu_requirement=0.5)
        result = self.scheduler.add_task(task)
        assert result is True
        assert task.task_id in self.scheduler.task_registry
        assert task.state == TaskState.READY

    def test_add_duplicate_task(self):
        task = Task("T1")
        self.scheduler.add_task(task)
        result = self.scheduler.add_task(task)
        assert result is False

    def test_remove_task(self):
        task = Task("T1")
        self.scheduler.add_task(task)
        removed = self.scheduler.remove_task(task.task_id)
        assert removed is not None
        assert task.task_id not in self.scheduler.task_registry

    def test_schedule_assigns_to_core(self):
        task = Task("T1", priority=1)
        self.scheduler.add_task(task)
        decisions = self.scheduler.schedule(1)
        assert len(decisions) >= 1
        assert task.state == TaskState.RUNNING
        assert task.assigned_core >= 0

    def test_schedule_multiple_tasks(self):
        t1 = Task("T1", priority=1)
        t2 = Task("T2", priority=2)
        self.scheduler.add_task(t1)
        self.scheduler.add_task(t2)
        self.scheduler.schedule(1)
        # Both should be running on 2 cores
        assert t1.state == TaskState.RUNNING
        assert t2.state == TaskState.RUNNING

    def test_more_tasks_than_cores(self):
        t1 = Task("T1", priority=1)
        t2 = Task("T2", priority=2)
        t3 = Task("T3", priority=3)
        self.scheduler.add_task(t1)
        self.scheduler.add_task(t2)
        self.scheduler.add_task(t3)
        self.scheduler.schedule(1)
        # Only 2 cores available, so T3 should still be READY
        running = [t for t in [t1, t2, t3] if t.state == TaskState.RUNNING]
        ready = [t for t in [t1, t2, t3] if t.state == TaskState.READY]
        assert len(running) == 2
        assert len(ready) == 1


class TestSchedulerPriority:
    """Priority scheduling tests."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=1)

    def test_higher_priority_scheduled_first(self):
        low = Task("Low", priority=8)
        high = Task("High", priority=1)
        self.scheduler.add_task(low)
        self.scheduler.add_task(high)
        self.scheduler.schedule(1)
        # High priority should be running
        assert high.state == TaskState.RUNNING
        assert low.state == TaskState.READY

    def test_preemption(self):
        low = Task("Low", priority=8)
        self.scheduler.add_task(low)
        self.scheduler.schedule(1)  # Low gets assigned
        assert low.state == TaskState.RUNNING

        # Add high priority task
        high = Task("High", priority=1)
        self.scheduler.add_task(high)
        self.scheduler.schedule(2)  # Should preempt low
        assert high.state == TaskState.RUNNING
        assert low.state == TaskState.READY


class TestSchedulerRoundRobin:
    """Round-robin quantum tests."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=1)
        self.scheduler.time_quantum = 2

    def test_quantum_expiry(self):
        t1 = Task("T1", priority=5)
        t2 = Task("T2", priority=5)
        self.scheduler.add_task(t1)
        self.scheduler.add_task(t2)

        # Tick 1: T1 gets scheduled (quantum=2)
        self.scheduler.schedule(1)
        assert t1.state == TaskState.RUNNING

        # Tick 2: quantum decrements
        self.scheduler.schedule(2)

        # Tick 3: quantum expired, T1 should be preempted
        self.scheduler.schedule(3)
        # T1 should have been moved back to READY, T2 now running
        assert t2.state == TaskState.RUNNING


class TestSchedulerStats:
    """Scheduler statistics tests."""

    def test_stats(self):
        scheduler = Scheduler(num_cores=2)
        t1 = Task("T1", priority=1)
        scheduler.add_task(t1)
        scheduler.schedule(1)

        stats = scheduler.get_stats()
        assert stats["total_tasks"] == 1
        assert stats["running_tasks"] == 1
        assert stats["total_scheduled"] >= 1

    def test_core_utilization(self):
        scheduler = Scheduler(num_cores=2)
        t1 = Task("T1", priority=1, cpu_requirement=0.5)
        scheduler.add_task(t1)
        scheduler.schedule(1)

        util = scheduler.get_core_utilization()
        assert len(util) == 2
        busy_cores = [c for c in util.values() if c["busy"]]
        assert len(busy_cores) == 1
