"""
Resource Monitor — CPU and Memory Monitoring
==============================================
Tracks simulated CPU and memory usage across all cores and tasks,
maintaining historical data for trend analysis and fault detection.
"""

from collections import deque
from config import (
    CPU_CORES, TOTAL_MEMORY_MB,
    CPU_OVERLOAD_THRESHOLD, MEMORY_OVERLOAD_THRESHOLD
)
from core.event_logger import logger


class ResourceMonitor:
    """
    Monitors simulated system resources (CPU, memory).
    
    Tracks per-core CPU usage, total memory consumption,
    and maintains a sliding window of historical metrics
    for trend analysis.
    """

    def __init__(self, num_cores=None, total_memory_mb=None, history_size=200):
        self.num_cores = num_cores or CPU_CORES
        self.total_memory_mb = total_memory_mb or TOTAL_MEMORY_MB

        # Current state
        self.cpu_per_core = {i: 0.0 for i in range(self.num_cores)}
        self.memory_used_mb = 0

        # History for trend analysis
        self.cpu_history = deque(maxlen=history_size)
        self.memory_history = deque(maxlen=history_size)

        # Thresholds
        self.cpu_overload_threshold = CPU_OVERLOAD_THRESHOLD
        self.memory_overload_threshold = MEMORY_OVERLOAD_THRESHOLD

        # Peak tracking
        self.peak_cpu = 0.0
        self.peak_memory = 0

    def update(self, scheduler, tasks, current_tick):
        """
        Update resource metrics based on current task assignments.
        
        Args:
            scheduler: Scheduler instance (to read core assignments)
            tasks: Dict of all tasks
            current_tick: Current simulation tick
        """
        # Reset per-core CPU
        for core_id in range(self.num_cores):
            self.cpu_per_core[core_id] = 0.0

        # Calculate CPU usage from running tasks
        core_util = scheduler.get_core_utilization()
        for core_id, info in core_util.items():
            if info["busy"]:
                self.cpu_per_core[core_id] = min(1.0, info["cpu_load"])

        # Calculate memory usage from all active tasks
        self.memory_used_mb = 0
        for task in tasks.values():
            if task.is_active:
                self.memory_used_mb += task.memory_mb

        # Update history
        avg_cpu = self.average_cpu
        self.cpu_history.append({"tick": current_tick, "value": avg_cpu})
        self.memory_history.append({"tick": current_tick, "value": self.memory_used_mb})

        # Update peaks
        self.peak_cpu = max(self.peak_cpu, avg_cpu)
        self.peak_memory = max(self.peak_memory, self.memory_used_mb)

    @property
    def average_cpu(self):
        """Average CPU utilization across all cores (0.0 - 1.0)."""
        if self.num_cores == 0:
            return 0.0
        return sum(self.cpu_per_core.values()) / self.num_cores

    @property
    def cpu_utilization(self):
        """Overall CPU utilization as a fraction (0.0 - 1.0)."""
        return self.average_cpu

    @property
    def memory_utilization(self):
        """Memory utilization as a fraction (0.0 - 1.0)."""
        if self.total_memory_mb == 0:
            return 0.0
        return self.memory_used_mb / self.total_memory_mb

    @property
    def is_cpu_overloaded(self):
        """Check if CPU usage exceeds the overload threshold."""
        return self.average_cpu > self.cpu_overload_threshold

    @property
    def is_memory_overloaded(self):
        """Check if memory usage exceeds the overload threshold."""
        return self.memory_utilization > self.memory_overload_threshold

    def get_cpu_trend(self, window=10):
        """
        Get CPU trend over last N samples.
        Returns: 'rising', 'falling', or 'stable'
        """
        if len(self.cpu_history) < window:
            return "stable"
        recent = [h["value"] for h in list(self.cpu_history)[-window:]]
        first_half = sum(recent[:window//2]) / (window//2)
        second_half = sum(recent[window//2:]) / (window - window//2)
        diff = second_half - first_half
        if diff > 0.05:
            return "rising"
        elif diff < -0.05:
            return "falling"
        return "stable"

    def get_memory_trend(self, window=10):
        """Get memory trend over last N samples."""
        if len(self.memory_history) < window:
            return "stable"
        recent = [h["value"] for h in list(self.memory_history)[-window:]]
        first_half = sum(recent[:window//2]) / (window//2)
        second_half = sum(recent[window//2:]) / (window - window//2)
        diff = second_half - first_half
        threshold = self.total_memory_mb * 0.05  # 5% change
        if diff > threshold:
            return "rising"
        elif diff < -threshold:
            return "falling"
        return "stable"

    def get_snapshot(self):
        """Get current resource state as a dict."""
        return {
            "cpu": {
                "per_core": {str(k): round(v, 3) for k, v in self.cpu_per_core.items()},
                "average": round(self.average_cpu, 3),
                "peak": round(self.peak_cpu, 3),
                "overloaded": self.is_cpu_overloaded,
                "trend": self.get_cpu_trend(),
                "threshold": self.cpu_overload_threshold,
            },
            "memory": {
                "used_mb": self.memory_used_mb,
                "total_mb": self.total_memory_mb,
                "utilization": round(self.memory_utilization, 3),
                "peak_mb": self.peak_memory,
                "overloaded": self.is_memory_overloaded,
                "trend": self.get_memory_trend(),
                "threshold": self.memory_overload_threshold,
            },
            "cores": self.num_cores,
        }

    def get_history(self, metric="cpu", count=50):
        """Get historical data points for charting."""
        if metric == "cpu":
            return list(self.cpu_history)[-count:]
        elif metric == "memory":
            mem_list = list(self.memory_history)[-count:]
            # Normalize to percentage
            return [{"tick": m["tick"], "value": m["value"] / self.total_memory_mb}
                    for m in mem_list]
        return []
