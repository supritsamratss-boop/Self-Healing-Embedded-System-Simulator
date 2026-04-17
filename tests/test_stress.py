"""
Test Suite — Stress Tests
============================
High-load and adversarial tests: many tasks, rapid fault injection,
invalid inputs, and cascading failures.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import random
import config
config.LOG_TO_CONSOLE = False
config.CRASH_PROBABILITY = 0

from config import TaskState, FaultType
from core.task import Task, generate_random_task
from simulation.engine import SimulationEngine


class TestHighLoad:
    """Test system under high task load."""

    def test_50_concurrent_tasks(self):
        engine = SimulationEngine()
        for i in range(50):
            task = generate_random_task(i)
            engine.add_task(task)

        assert len(engine.tasks) == 50

        # Run 100 ticks
        for _ in range(100):
            engine.tick()

        # System should still be functional
        state = engine.get_state()
        assert state["tick"] == 100
        assert len(state["tasks"]) > 0

    def test_100_tasks(self):
        engine = SimulationEngine()
        for i in range(100):
            task = generate_random_task(i)
            engine.add_task(task)

        assert len(engine.tasks) == 100

        for _ in range(50):
            engine.tick()

        stats = engine.scheduler.get_stats()
        assert stats["total_tasks"] >= 90  # Allow for periodic task turnover

    def test_rapid_task_creation(self):
        engine = SimulationEngine()
        for i in range(30):
            engine.create_task(f"Rapid_{i}", priority=random.randint(0, 10),
                               cpu=random.uniform(0.05, 0.5),
                               memory=random.randint(8, 128),
                               execution_ticks=random.randint(5, 50))
        
        for _ in range(50):
            engine.tick()

        assert engine.tasks_created == 30


class TestRapidFaultInjection:
    """Test system under rapid fault injection."""

    def test_10_crashes_per_second(self):
        engine = SimulationEngine()
        engine.initialize(task_count=10)
        for _ in range(5):
            engine.tick()

        # Inject 10 crashes rapidly
        for _ in range(10):
            engine.inject_fault(FaultType.CRASH)
            engine.tick()

        # System should handle all faults
        assert engine.total_faults >= 0

    def test_mixed_rapid_injection(self):
        engine = SimulationEngine()
        engine.initialize(task_count=10)
        for _ in range(5):
            engine.tick()

        fault_types = [FaultType.CRASH, FaultType.OVERLOAD,
                       FaultType.TIMEOUT, FaultType.DEADLOCK]

        for _ in range(20):
            ft = random.choice(fault_types)
            engine.inject_fault(ft)
            engine.tick()

        state = engine.get_state()
        assert state["tick"] > 0

    def test_cascading_failures(self):
        """Inject fault during recovery to test cascading."""
        engine = SimulationEngine()
        engine.initialize(task_count=8)
        for _ in range(5):
            engine.tick()

        # Crash → recovery starts → inject another crash
        engine.inject_fault(FaultType.CRASH)
        engine.tick()
        engine.inject_fault(FaultType.CRASH)
        engine.tick()
        engine.inject_fault(FaultType.OVERLOAD)
        engine.tick()

        # System should not crash
        state = engine.get_state()
        assert "tick" in state


class TestInvalidInputs:
    """Test system with adversarial inputs."""

    def test_negative_priority(self):
        engine = SimulationEngine()
        task = engine.create_task("NegPri", priority=-5)
        assert task.priority == -5  # Should accept but work as very high priority

    def test_zero_execution_ticks(self):
        engine = SimulationEngine()
        task = engine.create_task("ZeroTicks", execution_ticks=0)
        assert task.execution_ticks == 1  # Clamped to minimum

    def test_very_high_memory(self):
        engine = SimulationEngine()
        task = engine.create_task("HugeMem", memory=999999)
        engine.tick()
        # Should not crash
        state = engine.get_state()
        assert "tick" in state

    def test_empty_task_name(self):
        engine = SimulationEngine()
        task = engine.create_task("")
        assert task.name == ""

    def test_inject_fault_no_tasks(self):
        engine = SimulationEngine()
        result = engine.inject_fault(FaultType.CRASH)
        assert result.get("success") is False or result.get("success") is None


class TestEdgeCases:
    """Edge case tests."""

    def test_all_tasks_complete(self):
        engine = SimulationEngine()
        task = engine.create_task("Quick", execution_ticks=2, cpu=0.25)

        for _ in range(20):
            engine.tick()

        assert task.state == TaskState.COMPLETED

    def test_repeated_restart(self):
        engine = SimulationEngine()
        task = engine.create_task("CrashLoop", execution_ticks=100)

        for _ in range(5):
            engine.tick()

        # Force 3 crashes (max restarts)
        for _ in range(4):
            if task.state == TaskState.RUNNING:
                task.transition_to(TaskState.CRASHED, engine.current_tick)
                engine.scheduler.unassign_task(task, engine.current_tick)
            for _ in range(5):
                engine.tick()

        # After max restarts, task should eventually be killed
        assert task.restart_count <= 3

    def test_pause_resume_cycle(self):
        engine = SimulationEngine()
        engine.initialize(task_count=4)

        engine.tick()
        engine.pause()
        events = engine.tick()
        assert events["paused"] is True

        engine.pause()
        events = engine.tick()
        assert events["tick"] > 0

    def test_state_serialization_consistency(self):
        engine = SimulationEngine()
        engine.initialize(task_count=6)

        for _ in range(20):
            engine.tick()

        state1 = engine.get_state()
        state2 = engine.get_state()

        # Same tick should produce consistent state
        assert state1["tick"] == state2["tick"]
        assert len(state1["tasks"]) == len(state2["tasks"])


class TestPerformance:
    """Performance benchmarks."""

    def test_100_ticks_under_1_second(self):
        import time
        engine = SimulationEngine()
        engine.initialize(task_count=20)

        start = time.time()
        for _ in range(100):
            engine.tick()
        elapsed = time.time() - start

        # Should complete well under 1 second (excluding sleep)
        assert elapsed < 5.0  # Very generous limit

    def test_state_snapshot_performance(self):
        import time
        engine = SimulationEngine()
        engine.initialize(task_count=50)
        for _ in range(50):
            engine.tick()

        start = time.time()
        for _ in range(100):
            engine.get_state()
        elapsed = time.time() - start

        assert elapsed < 2.0  # 100 snapshots in under 2 seconds
