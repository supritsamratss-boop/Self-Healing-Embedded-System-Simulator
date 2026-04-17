"""
API Routes — REST and WebSocket API
======================================
Provides HTTP REST endpoints and WebSocket for real-time
communication between the simulation engine and dashboard.
"""

import json
from config import FaultType


def parse_request_body(body_bytes):
    """Parse JSON request body, return dict or empty dict on failure."""
    try:
        return json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


def handle_api_request(method, path, body, engine):
    """
    Route API requests to appropriate handlers.
    
    Args:
        method: HTTP method (GET, POST, etc.)
        path: Request path
        body: Request body (bytes)
        engine: SimulationEngine instance
        
    Returns:
        tuple: (status_code, response_dict)
    """
    data = parse_request_body(body) if method == "POST" else {}

    # ── State ──
    if path == "/api/state" and method == "GET":
        return 200, engine.get_state()

    # ── Control ──
    elif path == "/api/start" and method == "POST":
        if not engine.running:
            import threading
            max_ticks = data.get("max_ticks", 500)
            t = threading.Thread(target=engine.run, args=(max_ticks,), daemon=True)
            t.start()
            return 200, {"status": "started", "max_ticks": max_ticks}
        return 200, {"status": "already_running"}

    elif path == "/api/stop" and method == "POST":
        engine.stop()
        return 200, {"status": "stopped"}

    elif path == "/api/pause" and method == "POST":
        engine.pause()
        return 200, {"status": "paused" if engine.paused else "resumed"}

    elif path == "/api/tick" and method == "POST":
        if not engine.running:
            events = engine.tick()
            return 200, {"status": "ticked", "events": events}
        return 400, {"error": "Cannot manual tick while running"}

    elif path == "/api/speed" and method == "POST":
        speed = data.get("speed", 1.0)
        engine.set_speed(speed)
        return 200, {"status": "speed_set", "speed": engine.speed}

    # ── Tasks ──
    elif path == "/api/tasks" and method == "GET":
        return 200, {"tasks": {tid: t.to_dict() for tid, t in engine.tasks.items()}}

    elif path == "/api/tasks" and method == "POST":
        name = data.get("name", f"UserTask_{engine.tasks_created}")
        priority = data.get("priority", 5)
        cpu = data.get("cpu", 0.25)
        memory = data.get("memory", 64)
        ticks = data.get("execution_ticks", 20)
        period = data.get("period", 0)
        task = engine.create_task(name, priority, cpu, memory, ticks, period)
        return 201, {"status": "created", "task": task.to_dict()}

    # ── Fault Injection ──
    elif path == "/api/inject" and method == "POST":
        fault_type = data.get("fault_type", "CRASH")
        task_id = data.get("task_id")
        ft_map = {
            "CRASH": FaultType.CRASH,
            "OVERLOAD": FaultType.OVERLOAD,
            "TIMEOUT": FaultType.TIMEOUT,
            "DEADLOCK": FaultType.DEADLOCK,
        }
        ft = ft_map.get(fault_type.upper())
        if not ft:
            return 400, {"error": f"Unknown fault type: {fault_type}"}
        result = engine.inject_fault(ft, task_id)
        return 200, {"status": "injected", "result": result}

    # ── Initialize ──
    elif path == "/api/init" and method == "POST":
        task_count = data.get("task_count", 8)
        engine.initialize(task_count)
        return 200, {"status": "initialized", "task_count": task_count}

    # ── Stats ──
    elif path == "/api/stats" and method == "GET":
        return 200, {
            "scheduler": engine.scheduler.get_stats(),
            "resources": engine.resource_monitor.get_snapshot(),
            "faults": engine.fault_detector.get_stats(),
            "recovery": engine.recovery_engine.get_stats(),
            "strategy": engine.healing_strategist.get_stats(),
            "injector": engine.fault_injector.get_stats(),
        }

    # ── Logs ──
    elif path == "/api/logs" and method == "GET":
        from core.event_logger import logger
        return 200, {"logs": logger.get_recent(100)}

    # ── Reset ──
    elif path == "/api/reset" and method == "POST":
        engine.stop()
        engine.__init__()
        return 200, {"status": "reset"}

    # ── Not Found ──
    return 404, {"error": f"Not found: {method} {path}"}
