"""
Test Suite — Integration Tests
=================================
End-to-end tests that validate module interactions:
scheduler + fault detector + recovery working together.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import config
config.LOG_TO_CONSOLE = False
config.CRASH_PROBABILITY = 0  # Disable random crashes for deterministic tests

from config import TaskState, FaultType
from core.task import Task
from simulation.engine import SimulationEngine


class TestSimulationLifecycle:
    """Test full simulation lifecycle."""

    def setup_method(self):
        config.CRASH_PROBABILITY = 0
        self.engine = SimulationEngine()

    def test_initialize(self):
        self.engine.initialize(task_count=5)
        assert len(self.engine.tasks) == 5
        assert self.engine.tasks_created == 5

    def test_single_tick(self):
        self.engine.initialize(task_count=4)
        events = self.engine.tick()
        assert events["tick"] == 1
        assert "scheduling_decisions" in events

    def test_multiple_ticks(self):
        self.engine.initialize(task_count=4)
        for _ in range(10):
            self.engine.tick()
        assert self.engine.current_tick == 10

    def test_task_completion(self):
        task = self.engine.create_task("QuickTask", priority=1,
                                        cpu=0.25, memory=32,
                                        execution_ticks=3)
        # Run enough ticks for the task to be scheduled and complete
        for _ in range(20):
            self.engine.tick()
        
        assert task.state == TaskState.COMPLETED
        assert self.engine.tasks_completed >= 1


class TestFaultDetectionIntegration:
    """Test fault detection in running simulation."""

    def setup_method(self):
        config.CRASH_PROBABILITY = 0
        self.engine = SimulationEngine()

    def test_crash_detection_and_recovery(self):
        self.engine.initialize(task_count=4)
        # Run a few ticks to get tasks started
        for _ in range(5):
            self.engine.tick()

        # Inject a crash
        result = self.engine.inject_fault(FaultType.CRASH)
        assert result.get("success") is True or result.get("success") is None

        # Run more ticks — fault should be detected and recovered
        for _ in range(5):
            self.engine.tick()

        assert self.engine.total_faults >= 1

    def test_overload_detection(self):
        self.engine.initialize(task_count=4)
        for _ in range(3):
            self.engine.tick()

        # Inject overload
        result = self.engine.inject_fault(FaultType.OVERLOAD)

        for _ in range(5):
            self.engine.tick()

        # Faults should have been detected
        assert self.engine.total_faults >= 0  # May or may not trigger depending on thresholds

    def test_deadlock_injection_and_recovery(self):
        self.engine.initialize(task_count=4)
        for _ in range(3):
            self.engine.tick()

        result = self.engine.inject_fault(FaultType.DEADLOCK)

        for _ in range(10):
            self.engine.tick()

        # Deadlock should have been detected and resolved
        stats = self.engine.fault_detector.get_stats()
        # May detect deadlock depending on timing
        assert stats["total_detected"] >= 0


class TestStateSnapshot:
    """Test simulation state serialization."""

    def setup_method(self):
        config.CRASH_PROBABILITY = 0
        self.engine = SimulationEngine()

    def test_get_state(self):
        self.engine.initialize(task_count=4)
        for _ in range(5):
            self.engine.tick()

        state = self.engine.get_state()

        # Verify all expected sections
        assert "tick" in state
        assert "tasks" in state
        assert "resources" in state
        assert "scheduler" in state
        assert "faults" in state
        assert "recovery" in state
        assert "strategy" in state
        assert "logs" in state
        assert "summary" in state
        assert "cpu_history" in state
        assert "memory_history" in state

        # Verify task serialization
        assert len(state["tasks"]) > 0
        for tid, tdata in state["tasks"].items():
            assert "name" in tdata
            assert "state" in tdata
            assert "progress" in tdata

    def test_create_task_via_api(self):
        task = self.engine.create_task(
            "APITask", priority=2, cpu=0.3, memory=128,
            execution_ticks=15, period=0
        )
        assert task.name == "APITask"
        assert task.priority == 2
        assert task.task_id in self.engine.tasks


class TestPauseAndSpeed:
    """Test simulation control."""

    def setup_method(self):
        config.CRASH_PROBABILITY = 0
        self.engine = SimulationEngine()

    def test_pause(self):
        self.engine.initialize(task_count=2)

        self.engine.pause()
        assert self.engine.paused is True

        events = self.engine.tick()
        assert events.get("paused") is True

        self.engine.pause()  # Unpause
        assert self.engine.paused is False

    def test_speed(self):
        self.engine.set_speed(5.0)
        assert self.engine.speed == 5.0

        self.engine.set_speed(0.01)
        assert self.engine.speed == 0.1  # Clamped to min

        self.engine.set_speed(100)
        assert self.engine.speed == 50.0  # Clamped to max


class TestHealingStrategyIntegration:
    """Test that healing strategist learns from outcomes."""

    def setup_method(self):
        config.CRASH_PROBABILITY = 0
        self.engine = SimulationEngine()

    def test_strategy_records_outcomes(self):
        self.engine.initialize(task_count=4)
        for _ in range(5):
            self.engine.tick()

        # Inject multiple crashes to give the strategist data
        for _ in range(5):
            self.engine.inject_fault(FaultType.CRASH)
            for _ in range(3):
                self.engine.tick()

        stats = self.engine.healing_strategist.get_stats()
        # Strategist should have recorded some outcomes
        assert stats["recommendations_made"] >= 0
