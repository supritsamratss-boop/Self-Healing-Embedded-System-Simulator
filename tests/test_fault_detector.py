"""
Test Suite — Fault Detector Tests
====================================
Unit tests for crash, overload, timeout, and deadlock detection.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import config
config.LOG_TO_CONSOLE = False

from config import TaskState, FaultType, TASK_TIMEOUT_TICKS
from core.task import Task
from core.scheduler import Scheduler
from core.resource_monitor import ResourceMonitor
from core.fault_detector import FaultDetector


class TestCrashDetection:
    """Test crash fault detection."""

    def setup_method(self):
        self.detector = FaultDetector()
        self.scheduler = Scheduler(num_cores=2)
        self.monitor = ResourceMonitor(num_cores=2, total_memory_mb=1024)

    def test_detect_crashed_task(self):
        task = Task("CrashMe", priority=1)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.transition_to(TaskState.CRASHED)

        tasks = {task.task_id: task}
        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 1)

        crash_faults = [f for f in faults if f.fault_type == FaultType.CRASH]
        assert len(crash_faults) == 1
        assert task in crash_faults[0].affected_tasks

    def test_no_duplicate_crash_detection(self):
        task = Task("CrashMe", priority=1)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.transition_to(TaskState.CRASHED)

        tasks = {task.task_id: task}
        # Detect twice
        self.detector.detect(tasks, self.scheduler, self.monitor, 1)
        faults2 = self.detector.detect(tasks, self.scheduler, self.monitor, 2)

        crash_faults = [f for f in faults2 if f.fault_type == FaultType.CRASH]
        assert len(crash_faults) == 0  # Already tracked


class TestOverloadDetection:
    """Test overload fault detection."""

    def setup_method(self):
        self.detector = FaultDetector()
        self.scheduler = Scheduler(num_cores=2)
        self.monitor = ResourceMonitor(num_cores=2, total_memory_mb=100)

    def test_detect_memory_overload(self):
        # Create tasks that exceed memory
        t1 = Task("Heavy1", memory_mb=50)
        t2 = Task("Heavy2", memory_mb=45)
        tasks = {t1.task_id: t1, t2.task_id: t2}

        self.monitor.update(self.scheduler, tasks, 1)
        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 1)

        overload_faults = [f for f in faults if f.fault_type == FaultType.OVERLOAD]
        assert len(overload_faults) >= 1

    def test_detect_cpu_overload(self):
        # Force CPU overload
        self.monitor.cpu_per_core = {0: 0.95, 1: 0.95}
        tasks = {}

        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 1)
        overload_faults = [f for f in faults if f.fault_type == FaultType.OVERLOAD]
        assert len(overload_faults) >= 1


class TestTimeoutDetection:
    """Test timeout fault detection."""

    def setup_method(self):
        self.detector = FaultDetector()
        self.scheduler = Scheduler(num_cores=2)
        self.monitor = ResourceMonitor(num_cores=2)

    def test_detect_timeout(self):
        task = Task("SlowTask", execution_ticks=9999)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.ticks_executed = TASK_TIMEOUT_TICKS + 10  # Exceeds timeout

        tasks = {task.task_id: task}
        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 100)

        timeout_faults = [f for f in faults if f.fault_type == FaultType.TIMEOUT]
        assert len(timeout_faults) == 1

    def test_no_timeout_for_normal_task(self):
        task = Task("NormalTask", execution_ticks=10)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.ticks_executed = 5

        tasks = {task.task_id: task}
        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 10)

        timeout_faults = [f for f in faults if f.fault_type == FaultType.TIMEOUT]
        assert len(timeout_faults) == 0


class TestDeadlockDetection:
    """Test deadlock (cycle) detection."""

    def setup_method(self):
        self.detector = FaultDetector()
        self.scheduler = Scheduler(num_cores=2)
        self.monitor = ResourceMonitor(num_cores=2)

    def test_detect_deadlock(self):
        t1 = Task("A")
        t2 = Task("B")
        t1.transition_to(TaskState.READY)
        t2.transition_to(TaskState.READY)

        # Create circular wait
        t1.state = TaskState.BLOCKED
        t1.held_resources.add("R1")
        t1.waiting_for_resource = "R2"

        t2.state = TaskState.BLOCKED
        t2.held_resources.add("R2")
        t2.waiting_for_resource = "R1"

        tasks = {t1.task_id: t1, t2.task_id: t2}
        # Deadlock check happens every DEADLOCK_CHECK_INTERVAL ticks
        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 0)

        deadlock_faults = [f for f in faults if f.fault_type == FaultType.DEADLOCK]
        assert len(deadlock_faults) == 1

    def test_no_deadlock_without_cycle(self):
        t1 = Task("A")
        t1.transition_to(TaskState.READY)
        t1.state = TaskState.BLOCKED
        t1.held_resources.add("R1")
        t1.waiting_for_resource = "R2"
        # No one holds R2, so no cycle

        tasks = {t1.task_id: t1}
        faults = self.detector.detect(tasks, self.scheduler, self.monitor, 0)

        deadlock_faults = [f for f in faults if f.fault_type == FaultType.DEADLOCK]
        assert len(deadlock_faults) == 0


class TestFaultDetectorStats:
    """Test fault detector statistics."""

    def test_stats(self):
        detector = FaultDetector()
        stats = detector.get_stats()
        assert stats["total_detected"] == 0
        assert stats["active_faults"] == 0

    def test_fault_resolution(self):
        detector = FaultDetector()
        scheduler = Scheduler()
        monitor = ResourceMonitor()

        task = Task("T1")
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.transition_to(TaskState.CRASHED)

        tasks = {task.task_id: task}
        faults = detector.detect(tasks, scheduler, monitor, 1)
        assert len(detector.active_faults) == 1

        detector.resolve_fault(faults[0], "Restarted successfully")
        assert len(detector.active_faults) == 0
        assert faults[0].resolved is True
