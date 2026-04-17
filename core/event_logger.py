"""
Event Logger — Structured Logging System
==========================================
Provides structured JSON logging with severity levels, timestamps,
source tracking, and both console and file output.
"""

import json
import time
import os
from collections import deque
from config import Severity, LOG_FILE, LOG_TO_CONSOLE, LOG_TO_FILE, LOG_LEVEL


# Severity ordering for filtering
_SEVERITY_ORDER = {
    Severity.DEBUG: 0,
    Severity.INFO: 1,
    Severity.WARNING: 2,
    Severity.ERROR: 3,
    Severity.CRITICAL: 4,
}


class EventLogger:
    """Thread-safe structured event logger with console and file output."""

    def __init__(self, log_file=None, max_memory_logs=500):
        self.log_file = log_file or LOG_FILE
        self.min_severity = _SEVERITY_ORDER.get(LOG_LEVEL, 0)
        self.logs = deque(maxlen=max_memory_logs)
        self._start_time = time.time()
        self._tick = 0
        self._log_count = 0

        # Clear log file on init
        if LOG_TO_FILE:
            with open(self.log_file, 'w') as f:
                f.write("")

    def set_tick(self, tick):
        """Update the current simulation tick."""
        self._tick = tick

    def log(self, severity, source, message, details=None):
        """
        Log a structured event.
        
        Args:
            severity: One of Severity constants (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            source: Module or component name that generated the event
            message: Human-readable event description
            details: Optional dict with additional structured data
        """
        if _SEVERITY_ORDER.get(severity, 0) < self.min_severity:
            return

        self._log_count += 1
        entry = {
            "id": self._log_count,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "elapsed_ms": round((time.time() - self._start_time) * 1000, 1),
            "tick": self._tick,
            "severity": severity,
            "source": source,
            "message": message,
        }
        if details:
            entry["details"] = details

        self.logs.append(entry)

        if LOG_TO_CONSOLE:
            self._print_log(entry)

        if LOG_TO_FILE:
            self._write_log(entry)

        return entry

    def debug(self, source, message, details=None):
        return self.log(Severity.DEBUG, source, message, details)

    def info(self, source, message, details=None):
        return self.log(Severity.INFO, source, message, details)

    def warning(self, source, message, details=None):
        return self.log(Severity.WARNING, source, message, details)

    def error(self, source, message, details=None):
        return self.log(Severity.ERROR, source, message, details)

    def critical(self, source, message, details=None):
        return self.log(Severity.CRITICAL, source, message, details)

    def get_recent(self, count=50, severity_filter=None):
        """Get recent log entries, optionally filtered by severity."""
        logs = list(self.logs)
        if severity_filter:
            min_level = _SEVERITY_ORDER.get(severity_filter, 0)
            logs = [l for l in logs if _SEVERITY_ORDER.get(l["severity"], 0) >= min_level]
        return logs[-count:]

    def get_stats(self):
        """Get logging statistics."""
        severity_counts = {}
        for entry in self.logs:
            sev = entry["severity"]
            severity_counts[sev] = severity_counts.get(sev, 0) + 1
        return {
            "total_logs": self._log_count,
            "in_memory": len(self.logs),
            "by_severity": severity_counts,
        }

    def _print_log(self, entry):
        """Print a formatted log entry to console."""
        colors = {
            Severity.DEBUG:    "\033[90m",    # Gray
            Severity.INFO:     "\033[36m",    # Cyan
            Severity.WARNING:  "\033[33m",    # Yellow
            Severity.ERROR:    "\033[31m",    # Red
            Severity.CRITICAL: "\033[35;1m",  # Bold Magenta
        }
        reset = "\033[0m"
        color = colors.get(entry["severity"], "")
        tick_str = f"T{entry['tick']:>5}"
        sev_str = f"{entry['severity']:<8}"
        src_str = f"[{entry['source']:<20}]"
        try:
            print(f"{color}{tick_str} {sev_str} {src_str} {entry['message']}{reset}")
        except UnicodeEncodeError:
            # Fallback for Windows consoles that can't handle Unicode
            safe_msg = entry['message'].encode('ascii', 'replace').decode('ascii')
            print(f"{color}{tick_str} {sev_str} {src_str} {safe_msg}{reset}")

    def _write_log(self, entry):
        """Append a JSON log entry to the log file."""
        try:
            with open(self.log_file, 'a') as f:
                f.write(json.dumps(entry) + "\n")
        except IOError:
            pass  # Silently fail on file write errors


# Global logger instance
logger = EventLogger()
