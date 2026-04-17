"""
Test Suite — Resource Monitor Tests
======================================
Unit tests for the CPU and memory monitoring system.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import config
config.LOG_TO_CONSOLE = False

from core.task import Task
from core.scheduler import Scheduler
from core.resource_monitor import ResourceMonitor
from config import TaskState


class TestResourceMonitor:
    """Test resource monitoring."""

    def setup_method(self):
        self.scheduler = Scheduler(num_cores=2)
        self.monitor = ResourceMonitor(num_cores=2, total_memory_mb=512)

    def test_initial_state(self):
        assert self.monitor.average_cpu == 0.0
        assert self.monitor.memory_used_mb == 0
        assert self.monitor.memory_utilization == 0.0
        assert self.monitor.is_cpu_overloaded is False
        assert self.monitor.is_memory_overloaded is False

    def test_cpu_tracking(self):
        task = Task("T1", priority=1, cpu_requirement=0.5, memory_mb=64)
        self.scheduler.add_task(task)
        self.scheduler.schedule(1)

        tasks = {task.task_id: task}
        self.monitor.update(self.scheduler, tasks, 1)

        assert self.monitor.average_cpu > 0
        snapshot = self.monitor.get_snapshot()
        assert snapshot["cpu"]["average"] > 0

    def test_memory_tracking(self):
        t1 = Task("T1", memory_mb=100)
        t2 = Task("T2", memory_mb=200)
        tasks = {t1.task_id: t1, t2.task_id: t2}

        # Both tasks are active (CREATED state = active)
        self.monitor.update(self.scheduler, tasks, 1)
        assert self.monitor.memory_used_mb == 300

    def test_memory_overload(self):
        self.monitor.total_memory_mb = 100
        t1 = Task("T1", memory_mb=90)
        tasks = {t1.task_id: t1}
        self.monitor.update(self.scheduler, tasks, 1)
        assert self.monitor.memory_utilization == 0.9
        assert self.monitor.is_memory_overloaded is True

    def test_peak_tracking(self):
        t1 = Task("T1", cpu_requirement=0.8, memory_mb=200)
        self.scheduler.add_task(t1)
        self.scheduler.schedule(1)
        tasks = {t1.task_id: t1}
        self.monitor.update(self.scheduler, tasks, 1)

        peak_cpu = self.monitor.peak_cpu
        peak_mem = self.monitor.peak_memory

        assert peak_cpu > 0
        assert peak_mem >= 200

    def test_history(self):
        t1 = Task("T1", cpu_requirement=0.3, memory_mb=64)
        self.scheduler.add_task(t1)
        self.scheduler.schedule(1)
        tasks = {t1.task_id: t1}

        for tick in range(10):
            self.monitor.update(self.scheduler, tasks, tick)

        cpu_hist = self.monitor.get_history("cpu", 10)
        mem_hist = self.monitor.get_history("memory", 10)
        assert len(cpu_hist) == 10
        assert len(mem_hist) == 10

    def test_trend_stable(self):
        assert self.monitor.get_cpu_trend() == "stable"
        assert self.monitor.get_memory_trend() == "stable"

    def test_snapshot_structure(self):
        snapshot = self.monitor.get_snapshot()
        assert "cpu" in snapshot
        assert "memory" in snapshot
        assert "cores" in snapshot
        assert snapshot["cpu"]["overloaded"] is False
        assert snapshot["memory"]["total_mb"] == 512
