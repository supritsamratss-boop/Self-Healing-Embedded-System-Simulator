"""
Test Suite — Task Model Tests
================================
Unit tests for the Task class, state machine transitions,
and random task generation.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from config import TaskState
from core.task import Task, generate_random_task


class TestTaskCreation:
    """Test task initialization and defaults."""

    def test_create_basic_task(self):
        task = Task("TestTask", priority=3, cpu_requirement=0.5,
                     memory_mb=128, execution_ticks=30)
        assert task.name == "TestTask"
        assert task.priority == 3
        assert task.cpu_requirement == 0.5
        assert task.memory_mb == 128
        assert task.execution_ticks == 30
        assert task.state == TaskState.CREATED

    def test_default_values(self):
        task = Task("Default")
        assert task.priority == 5  # DEFAULT_PRIORITY
        assert task.cpu_requirement == 0.25
        assert task.memory_mb == 64
        assert task.state == TaskState.CREATED
        assert task.restart_count == 0
        assert task.ticks_executed == 0

    def test_clamp_cpu_requirement(self):
        task = Task("HighCPU", cpu_requirement=5.0)
        assert task.cpu_requirement == 1.0

        task2 = Task("NegCPU", cpu_requirement=-0.5)
        assert task2.cpu_requirement == 0.01

    def test_clamp_memory(self):
        task = Task("NegMem", memory_mb=-10)
        assert task.memory_mb == 1

    def test_unique_ids(self):
        task1 = Task("A")
        task2 = Task("B")
        assert task1.task_id != task2.task_id

    def test_to_dict(self):
        task = Task("SerTask", priority=2)
        d = task.to_dict()
        assert d["name"] == "SerTask"
        assert d["priority"] == 2
        assert d["state"] == TaskState.CREATED
        assert "task_id" in d
        assert "progress" in d


class TestTaskStateMachine:
    """Test state transitions."""

    def test_created_to_ready(self):
        task = Task("T")
        assert task.transition_to(TaskState.READY) is True
        assert task.state == TaskState.READY

    def test_ready_to_running(self):
        task = Task("T")
        task.transition_to(TaskState.READY)
        assert task.transition_to(TaskState.RUNNING, tick=5) is True
        assert task.state == TaskState.RUNNING
        assert task.started_at_tick == 5

    def test_running_to_completed(self):
        task = Task("T")
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING, tick=1)
        assert task.transition_to(TaskState.COMPLETED, tick=10) is True
        assert task.completed_at_tick == 10

    def test_running_to_crashed(self):
        task = Task("T")
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        assert task.transition_to(TaskState.CRASHED, tick=5) is True
        assert task.state == TaskState.CRASHED
        assert 5 in task.crash_history

    def test_invalid_transition(self):
        task = Task("T")
        # Can't go from CREATED to RUNNING directly
        assert task.transition_to(TaskState.RUNNING) is False
        assert task.state == TaskState.CREATED

    def test_completed_is_terminal(self):
        task = Task("T")
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.transition_to(TaskState.COMPLETED)
        # Can't transition out of COMPLETED
        assert task.transition_to(TaskState.READY) is False

    def test_crashed_to_ready_restart(self):
        task = Task("T")
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.transition_to(TaskState.CRASHED)
        # Restart
        assert task.transition_to(TaskState.READY, tick=10) is True
        assert task.restart_count == 1


class TestTaskExecution:
    """Test task execution logic."""

    def test_execute_tick(self):
        task = Task("T", execution_ticks=5)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)

        for i in range(4):
            assert task.execute_tick() is False
        assert task.execute_tick() is True  # Completed on 5th tick

    def test_progress(self):
        task = Task("T", execution_ticks=10)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.ticks_executed = 5
        assert task.progress == 0.5

    def test_throttled_execution(self):
        task = Task("T", execution_ticks=10)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING)
        task.is_throttled = True
        task.throttle_factor = 0.5

        task.execute_tick()
        assert task.ticks_executed == 0.5  # Half speed

    def test_can_restart(self):
        task = Task("T")
        assert task.can_restart() is True
        task.restart_count = 3
        assert task.can_restart() is False

    def test_reset_for_restart(self):
        task = Task("T", execution_ticks=10)
        task.transition_to(TaskState.READY)
        task.transition_to(TaskState.RUNNING, tick=5)
        task.ticks_executed = 7
        task.held_resources.add("R1")

        task.reset_for_restart()
        assert task.ticks_executed == 0
        assert task.ticks_waiting == 0
        assert len(task.held_resources) == 0
        assert task.assigned_core == -1

    def test_is_active(self):
        task = Task("T")
        assert task.is_active is True
        task.transition_to(TaskState.READY)
        assert task.is_active is True
        task.transition_to(TaskState.RUNNING)
        task.transition_to(TaskState.COMPLETED)
        assert task.is_active is False


class TestRandomTaskGeneration:
    """Test random task generation."""

    def test_generate_random_task(self):
        task = generate_random_task(1)
        assert task is not None
        assert task.name.endswith("_1")
        assert 0 <= task.priority <= 10
        assert 0.01 <= task.cpu_requirement <= 1.0
        assert task.memory_mb >= 1
        assert task.execution_ticks >= 1

    def test_generate_multiple_unique(self):
        tasks = [generate_random_task(i) for i in range(20)]
        ids = set(t.task_id for t in tasks)
        assert len(ids) == 20  # All unique IDs
