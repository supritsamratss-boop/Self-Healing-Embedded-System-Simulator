"""
Healing Strategist — Adaptive Recovery Strategy
=================================================
Learns from past recovery outcomes to improve future
fault recovery decisions. Uses weighted scoring based
on historical success rates for each fault-type/action pair.
"""

from collections import defaultdict
from config import (
    RecoveryAction, FaultType, Severity, RECOVERY_HISTORY_SIZE
)
from core.event_logger import logger


class HealingStrategist:
    """
    Adaptive recovery strategy engine.
    
    Tracks success/failure of past recovery actions per fault type
    and recommends the action with the highest historical success rate.
    Falls back to default strategies for new/unseen scenarios.
    """

    def __init__(self):
        # Track outcomes: {fault_type: {action: {"success": n, "failure": n}}}
        self.outcome_history = defaultdict(lambda: defaultdict(lambda: {"success": 0, "failure": 0}))

        # Default action preferences per fault type (fallback order)
        self.default_preferences = {
            FaultType.CRASH:    [RecoveryAction.RESTART, RecoveryAction.KILL],
            FaultType.OVERLOAD: [RecoveryAction.THROTTLE, RecoveryAction.PREEMPT,
                                 RecoveryAction.REDISTRIBUTE, RecoveryAction.KILL],
            FaultType.TIMEOUT:  [RecoveryAction.RESTART, RecoveryAction.THROTTLE,
                                 RecoveryAction.KILL],
            FaultType.DEADLOCK: [RecoveryAction.KILL, RecoveryAction.PREEMPT],
        }

        # Minimum samples before trusting historical data
        self.min_samples = 3

        # Strategy evolution log
        self.strategy_changes = []
        self.recommendations_made = 0

    def recommend_action(self, fault, tasks, resource_monitor):
        """
        Recommend the best recovery action based on historical data.
        
        Args:
            fault: FaultEvent to recover from
            tasks: Dict of all tasks
            resource_monitor: ResourceMonitor instance
            
        Returns:
            str: Recommended RecoveryAction, or None to use default
        """
        self.recommendations_made += 1
        fault_type = fault.fault_type
        history = self.outcome_history[fault_type]

        # Check if we have enough historical data
        total_samples = sum(
            h["success"] + h["failure"]
            for h in history.values()
        )

        if total_samples < self.min_samples:
            # Not enough data — use default
            return self._get_default_action(fault, tasks, resource_monitor)

        # Score each action based on success rate
        scores = {}
        for action, outcomes in history.items():
            total = outcomes["success"] + outcomes["failure"]
            if total > 0:
                success_rate = outcomes["success"] / total
                # Weight by sample size (more samples = more confidence)
                confidence = min(1.0, total / 10.0)
                scores[action] = success_rate * confidence

        if not scores:
            return self._get_default_action(fault, tasks, resource_monitor)

        # Select highest scoring action
        best_action = max(scores, key=scores.get)
        best_score = scores[best_action]

        # Context-aware adjustments
        best_action = self._apply_context(
            best_action, best_score, fault, tasks, resource_monitor
        )

        logger.debug("HealingStrategist",
                     f"Recommended {best_action} for {fault_type} "
                     f"(score={best_score:.2f}, samples={total_samples})")

        return best_action

    def record_outcome(self, recovery_event):
        """
        Record the outcome of a recovery action to improve future decisions.
        
        Args:
            recovery_event: RecoveryEvent with action, fault, and success
        """
        if not recovery_event.fault:
            return

        fault_type = recovery_event.fault.fault_type
        action = recovery_event.action

        if recovery_event.success:
            self.outcome_history[fault_type][action]["success"] += 1
        else:
            self.outcome_history[fault_type][action]["failure"] += 1

        # Log strategy evolution
        self._check_strategy_evolution(fault_type)

    def _get_default_action(self, fault, tasks, resource_monitor):
        """Get default action based on fault type and context."""
        preferences = self.default_preferences.get(fault.fault_type, [RecoveryAction.KILL])

        for action in preferences:
            if action == RecoveryAction.RESTART:
                # Only suggest restart if tasks can be restarted
                if any(t.can_restart() for t in fault.affected_tasks):
                    return action
            elif action == RecoveryAction.THROTTLE:
                return action
            elif action == RecoveryAction.PREEMPT:
                return action
            elif action == RecoveryAction.REDISTRIBUTE:
                return action
            elif action == RecoveryAction.KILL:
                return action

        return RecoveryAction.KILL

    def _apply_context(self, action, score, fault, tasks, resource_monitor):
        """Apply context-aware adjustments to the recommended action."""

        # If memory is critically high, prefer KILL over THROTTLE
        if (resource_monitor.memory_utilization > 0.95 and
                action == RecoveryAction.THROTTLE):
            logger.debug("HealingStrategist",
                         "Overriding THROTTLE -> KILL due to critical memory")
            return RecoveryAction.KILL

        # If a crashed task has exceeded max restarts, force KILL
        if action == RecoveryAction.RESTART:
            if not any(t.can_restart() for t in fault.affected_tasks):
                logger.debug("HealingStrategist",
                             "Overriding RESTART -> KILL (max restarts exceeded)")
                return RecoveryAction.KILL

        # If score is very low, try the next best default
        if score < 0.3:
            logger.debug("HealingStrategist",
                         f"Low confidence ({score:.2f}), reverting to default")
            return self._get_default_action(fault, tasks, resource_monitor)

        return action

    def _check_strategy_evolution(self, fault_type):
        """Check if the preferred strategy has changed for a fault type."""
        history = self.outcome_history[fault_type]
        if not history:
            return

        best_action = None
        best_rate = 0

        for action, outcomes in history.items():
            total = outcomes["success"] + outcomes["failure"]
            if total >= self.min_samples:
                rate = outcomes["success"] / total
                if rate > best_rate:
                    best_rate = rate
                    best_action = action

        if best_action:
            # Check if this is a change from previous
            prev = None
            for change in reversed(self.strategy_changes):
                if change["fault_type"] == fault_type:
                    prev = change["action"]
                    break

            if prev != best_action:
                change = {
                    "fault_type": fault_type,
                    "action": best_action,
                    "success_rate": best_rate,
                    "samples": sum(
                        h["success"] + h["failure"]
                        for h in history.values()
                    ),
                }
                self.strategy_changes.append(change)
                logger.info("HealingStrategist",
                            f"Strategy evolved for {fault_type}: "
                            f"now preferring {best_action} "
                            f"(success rate: {best_rate:.0%})")

    def get_stats(self):
        """Get strategy statistics."""
        return {
            "recommendations_made": self.recommendations_made,
            "outcome_history": {
                ft: {
                    action: dict(outcomes)
                    for action, outcomes in actions.items()
                }
                for ft, actions in self.outcome_history.items()
            },
            "strategy_changes": self.strategy_changes[-10:],
            "current_preferred": {
                ft: self._get_current_preferred(ft)
                for ft in self.outcome_history
            },
        }

    def _get_current_preferred(self, fault_type):
        """Get the currently preferred action for a fault type."""
        history = self.outcome_history[fault_type]
        best_action = None
        best_rate = 0

        for action, outcomes in history.items():
            total = outcomes["success"] + outcomes["failure"]
            if total > 0:
                rate = outcomes["success"] / total
                if rate > best_rate:
                    best_rate = rate
                    best_action = action

        return {"action": best_action, "success_rate": round(best_rate, 2)} if best_action else None
