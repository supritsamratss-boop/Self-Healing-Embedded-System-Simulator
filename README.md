# Self-Healing Embedded System Simulator

A software-only simulator for an embedded system featuring real-time task scheduling, resource monitoring, fault detection (crash, overload, timeout, deadlock), automatic recovery, adaptive healing strategies, and a live web dashboard.

---

## Features

| Feature | Description |
|---------|-------------|
| **Task Scheduling** | Hybrid priority-preemptive + round-robin scheduler with configurable time quantum across multiple CPU cores |
| **Resource Monitoring** | Real-time CPU (per-core) and memory tracking with historical trends |
| **Fault Detection** | Detects 4 fault types: crash, CPU/memory overload, timeout, deadlock (DFS cycle detection) |
| **Automatic Recovery** | 5 recovery actions: restart, throttle, kill, redistribute, preempt |
| **Adaptive Healing** | Strategy engine learns from past outcomes and evolves its preferred actions over time |
| **Fault Injection** | API and dashboard controls for injecting faults during simulation |
| **Structured Logging** | JSON-formatted logs with severity, source, tick, timestamp |
| **Live Dashboard** | Real-time web UI with gauges, charts, task grid, event feeds, and controls |

## Architecture

```
server.py                    ← HTTP/WebSocket server (entry point)
config.py                    ← Centralized configuration & thresholds
core/
  ├── event_logger.py        ← Structured JSON logging
  ├── task.py                ← Task model & state machine
  ├── scheduler.py           ← Priority + round-robin scheduler
  ├── resource_monitor.py    ← CPU/memory monitoring + trends
  ├── fault_detector.py      ← 4-type fault detection engine
  ├── recovery_engine.py     ← Automatic recovery actions
  └── healing_strategist.py  ← Adaptive recovery strategy
simulation/
  ├── engine.py              ← Main tick-based simulation loop
  └── fault_injector.py      ← Controlled fault injection
api/
  └── routes.py              ← REST API endpoints
dashboard/
  ├── index.html             ← Dashboard layout
  ├── style.css              ← Premium dark theme styles
  └── app.js                 ← Real-time WebSocket client
tests/
  ├── test_task.py           ← Task model tests (21 tests)
  ├── test_scheduler.py      ← Scheduler tests (11 tests)
  ├── test_resource_monitor.py ← Resource monitor tests (8 tests)
  ├── test_fault_detector.py ← Fault detection tests (10 tests)
  ├── test_recovery_engine.py ← Recovery engine tests (5 tests)
  ├── test_integration.py    ← End-to-end tests (12 tests)
  └── test_stress.py         ← Stress/adversarial tests (17 tests)
```

## Quick Start

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Run the Simulator

```bash
python server.py
```

Then open **http://127.0.0.1:8080** in your browser.

### Dashboard Controls

1. Click **Initialize** to create tasks
2. Click **Start** to begin simulation
3. Use **Inject Fault** buttons (💥 Crash, 🔥 Overload, ⏱️ Timeout, 🔒 Deadlock)
4. Watch real-time fault detection and automatic recovery
5. Switch between **Faults**, **Recovery**, and **Logs** tabs

### Run Tests

```bash
# All tests
python -m pytest tests/ -v

# With coverage report
python -m pytest tests/ --cov=core --cov=simulation --cov-report=term-missing
```

## Data Structures & Algorithms

| Component | DS/Algorithm | Complexity | Justification |
|-----------|-------------|------------|---------------|
| Task Queue | Min-Heap (`heapq`) | O(log n) insert/extract | Optimal for priority scheduling |
| Round-Robin | `deque` rotation | O(1) rotate | Perfect for time-slice cycling |
| Deadlock Detection | Directed graph + DFS | O(V+E) | Standard cycle detection in wait-for graphs |
| Resource Tracking | Dictionary | O(1) lookup | Fast threshold comparison |
| Fault History | Bounded `deque` | O(1) append/pop | Constant memory, sliding window |
| Recovery Strategy | Weighted scoring | O(k) per recommendation | Learns from k historical outcomes |

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/state` | GET | Full simulation state snapshot |
| `/api/init` | POST | Initialize with tasks |
| `/api/start` | POST | Start simulation |
| `/api/stop` | POST | Stop simulation |
| `/api/pause` | POST | Toggle pause |
| `/api/tick` | POST | Advance one tick manually |
| `/api/speed` | POST | Set simulation speed |
| `/api/tasks` | GET/POST | List or create tasks |
| `/api/inject` | POST | Inject a fault |
| `/api/stats` | GET | Detailed statistics |
| `/api/logs` | GET | Recent log entries |
| `/api/reset` | POST | Reset simulation |

## Configuration

All parameters are in `config.py`:

- **System**: `CPU_CORES`, `TOTAL_MEMORY_MB`, `TICK_DURATION_MS`
- **Scheduler**: `TIME_QUANTUM_TICKS`, `MAX_TASKS`
- **Fault Thresholds**: `CPU_OVERLOAD_THRESHOLD`, `MEMORY_OVERLOAD_THRESHOLD`, `TASK_TIMEOUT_TICKS`
- **Recovery**: `MAX_RESTART_ATTEMPTS`, `THROTTLE_REDUCTION`
- **Server**: `SERVER_PORT`, `WEBSOCKET_PORT`

## Test Coverage

```
84 tests | 85% code coverage
─────────────────────────────────────
core/fault_detector.py      99%
core/task.py                95%
core/scheduler.py           94%
core/resource_monitor.py    92%
core/healing_strategist.py  92%
simulation/engine.py        86%
```

## Known Limitations

- Single-threaded simulation (uses virtual time, not real-time OS threading)
- WebSocket server uses basic handshake (not full RFC 6455 compliance for all edge cases)
- Resource values are simulated, not tied to actual host OS metrics
- Dashboard requires a modern browser with WebSocket and Canvas support

## License

MIT
