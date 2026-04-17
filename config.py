"""
Self-Healing Embedded System Simulator — Configuration
=======================================================
Central configuration for system parameters, thresholds, and defaults.
All tunable parameters are defined here for easy modification.
"""

# ─── System Resources ────────────────────────────────────────────────
CPU_CORES = 4                     # Number of simulated CPU cores
TOTAL_MEMORY_MB = 2048            # Total system memory in MB
TICK_DURATION_MS = 500            # Duration of one simulation tick (ms)

# ─── Scheduler ────────────────────────────────────────────────────────
TIME_QUANTUM_TICKS = 3            # Round-robin time quantum (in ticks)
MAX_PRIORITY = 10                 # Lowest priority value (higher number = lower priority)
MIN_PRIORITY = 0                  # Highest priority value
DEFAULT_PRIORITY = 5              # Default task priority
MAX_TASKS = 100                   # Maximum concurrent tasks

# ─── Fault Detection Thresholds ───────────────────────────────────────
CPU_OVERLOAD_THRESHOLD = 1.50     # 150% avg CPU triggers overload (only reachable via injection)
MEMORY_OVERLOAD_THRESHOLD = 0.95  # 95% memory usage triggers overload
TASK_TIMEOUT_TICKS = 500          # Task running > 500 ticks = timeout (only reachable via injection)
DEADLOCK_CHECK_INTERVAL = 5       # Check for deadlocks every N ticks
CRASH_PROBABILITY = 0.0           # Disabled: faults only via manual injection
HEALTH_CHECK_INTERVAL = 3         # Health check every N ticks

# ─── Recovery ─────────────────────────────────────────────────────────
MAX_RESTART_ATTEMPTS = 3          # Max times a task can be restarted
RESTART_COOLDOWN_TICKS = 5        # Ticks to wait before restarting a task
THROTTLE_REDUCTION = 0.5          # Reduce CPU allocation by 50% when throttling
RECOVERY_HISTORY_SIZE = 100       # Max recovery events to track for strategy

# ─── Logging ──────────────────────────────────────────────────────────
LOG_FILE = "simulation.log"
LOG_TO_CONSOLE = True
LOG_TO_FILE = True
LOG_LEVEL = "DEBUG"               # DEBUG, INFO, WARNING, ERROR, CRITICAL

# ─── Simulation ──────────────────────────────────────────────────────
DEFAULT_SIM_SPEED = 1.0           # Simulation speed multiplier (slider default)
MAX_TICKS = 10000                 # Maximum ticks before auto-stop
AUTO_GENERATE_TASKS = True        # Generate tasks automatically at start
INITIAL_TASK_COUNT = 8            # Number of tasks to auto-generate

# ─── Dashboard / Server ──────────────────────────────────────────────
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8080
WEBSOCKET_PORT = 8081
DASHBOARD_UPDATE_INTERVAL_MS = 500  # Push state to dashboard every N ms

# ─── Task State Constants ────────────────────────────────────────────
class TaskState:
    CREATED   = "CREATED"
    READY     = "READY"
    RUNNING   = "RUNNING"
    BLOCKED   = "BLOCKED"
    SUSPENDED = "SUSPENDED"
    COMPLETED = "COMPLETED"
    CRASHED   = "CRASHED"
    TIMED_OUT = "TIMED_OUT"

# ─── Fault Types ─────────────────────────────────────────────────────
class FaultType:
    CRASH     = "CRASH"
    OVERLOAD  = "OVERLOAD"
    TIMEOUT   = "TIMEOUT"
    DEADLOCK  = "DEADLOCK"

# ─── Recovery Actions ────────────────────────────────────────────────
class RecoveryAction:
    RESTART      = "RESTART"
    THROTTLE     = "THROTTLE"
    KILL         = "KILL"
    REDISTRIBUTE = "REDISTRIBUTE"
    PREEMPT      = "PREEMPT"

# ─── Log Severity ────────────────────────────────────────────────────
class Severity:
    DEBUG    = "DEBUG"
    INFO     = "INFO"
    WARNING  = "WARNING"
    ERROR    = "ERROR"
    CRITICAL = "CRITICAL"
