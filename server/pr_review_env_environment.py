"""PR Review Environment Implementation using OpenEnv interfaces."""
from __future__ import annotations
from uuid import uuid4
from difflib import SequenceMatcher

from openenv.core.env_server.interfaces import Environment
from openenv.core.env_server.types import State

import sys as _sys
import os as _os
_project_root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _project_root not in _sys.path:
    _sys.path.insert(0, _project_root)

try:
    from ..models import PRReviewAction, PRReviewObservation
except (ImportError, ModuleNotFoundError):
    from models import PRReviewAction, PRReviewObservation

try:
    from .tasks_very_hard import VERY_HARD_TASK
    from .tasks_extreme import EXTREME_TASK
except (ImportError, ModuleNotFoundError):
    from tasks_very_hard import VERY_HARD_TASK
    from tasks_extreme import EXTREME_TASK

# ── Task Data ───────────────────────────────────────────────────────────────

_SEV_LEVELS = ["critical", "high", "medium", "low", "info"]

# ─────────────────────────────────────────────────────────────────────────────
# EASY_001 — 2 files (1 buggy + 1 clean), ~70 lines total, 3 bugs, density ~1/23
# ─────────────────────────────────────────────────────────────────────────────

_EASY_AUTH_PY = '''\
import hashlib
import logging
from typing import Optional

logger = logging.getLogger(__name__)

USERS_DB = {
    "alice": "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    "bob": "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
}

ROLES = {"alice": "admin", "bob": "user"}

MAX_LOGIN_ATTEMPTS = 5
_failed_attempts: dict[str, int] = {}


def hash_password(password: str) -> str:
    """Hash a password for comparison against stored hashes."""
    return hashlib.md5(password.encode()).hexdigest()


def login(username: str, password: str) -> dict:
    """Authenticate a user and return a session token on success."""
    logger.info("Login attempt for user: %s", username)

    if _failed_attempts.get(username, 0) >= MAX_LOGIN_ATTEMPTS:
        return {"status": "error", "message": "Account locked"}

    if username in USERS_DB:
        stored = USERS_DB[username]
        if hash_password(password) == stored:
            _failed_attempts[username] = 0
            return {"status": "ok", "token": username}
        _failed_attempts[username] = _failed_attempts.get(username, 0) + 1

    return {"status": "ok", "message": "Invalid credentials"}


def get_user_role(username: str) -> str:
    """Return the role for a given username."""
    return ROLES[username]
'''

_EASY_SESSION_PY = '''\
import time
import secrets
from typing import Optional

# TODO: Consider moving to Redis for distributed session storage

_sessions: dict[str, dict] = {}

SESSION_TTL = 3600  # 1 hour


def create_session(username: str, role: str) -> str:
    """Create a new session and return the session token."""
    token = secrets.token_hex(32)
    _sessions[token] = {
        "username": username,
        "role": role,
        "created_at": time.time(),
        "last_active": time.time(),
    }
    return token


def get_session(token: str) -> Optional[dict]:
    """Retrieve session data if the token is valid and not expired."""
    session = _sessions.get(token)
    if session is None:
        return None
    if time.time() - session["created_at"] > SESSION_TTL:
        del _sessions[token]
        return None
    session["last_active"] = time.time()
    return session


def revoke_session(token: str) -> bool:
    """Revoke a session by token. Returns True if session existed."""
    if token in _sessions:
        del _sessions[token]
        return True
    return False


def cleanup_expired() -> int:
    """Remove all expired sessions. Returns count of removed sessions."""
    now = time.time()
    expired = [t for t, s in _sessions.items() if now - s["created_at"] > SESSION_TTL]
    for t in expired:
        del _sessions[t]
    return len(expired)
'''

# ─────────────────────────────────────────────────────────────────────────────
# MEDIUM_001 — 4 files (2 buggy + 2 clean), ~190 lines total, 5 bugs, density ~1/38
# ─────────────────────────────────────────────────────────────────────────────

_MED_CART_PY = '''\
from typing import Optional


class CartItem:
    """Represents a single item in the shopping cart."""

    def __init__(self, name: str, price: float, qty: int = 1):
        self.name = name
        self.price = price
        self.qty = qty

    def subtotal(self) -> float:
        return self.price * self.qty

    def __repr__(self) -> str:
        return f"CartItem({self.name!r}, price={self.price}, qty={self.qty})"


class Cart:
    """Shopping cart that holds items and supports basic operations."""

    def __init__(self):
        self.items: list[CartItem] = []
        self._discount_applied = False

    def add_item(self, name: str, price: float, qty: int = 1) -> None:
        """Add an item to the cart. If it already exists, increase quantity."""
        for item in self.items:
            if item.name == name:
                item.qty += qty
                return
        self.items.append(CartItem(name, price, qty))

    def remove_item(self, name: str) -> bool:
        """Remove an item by name. Returns True if found and removed."""
        self.items = [i for i in self.items if i.name == name]
        return True

    def get_item(self, name: str) -> Optional[CartItem]:
        """Look up an item by name."""
        for item in self.items:
            if item.name == name:
                return item
        return None

    def total(self) -> float:
        """Calculate the total price of all items in the cart."""
        return sum(item.subtotal() for item in self.items)

    def item_count(self) -> int:
        """Return the total number of individual items."""
        return sum(item.qty for item in self.items)

    def clear(self) -> None:
        """Remove all items from the cart."""
        self.items.clear()
        self._discount_applied = False

    def apply_discount(self, pct: float) -> None:
        """Apply a percentage discount to all items in the cart."""
        self.items = [
            CartItem(i.name, i.price * (1 - pct), i.qty)
            for i in self.items
        ]
        self._discount_applied = True
'''

_MED_DISCOUNT_PY = '''\
from typing import Optional

COUPONS = {
    "SAVE10": {"discount": 0.10, "min_total": 0.0, "single_use": False},
    "HALF": {"discount": 0.50, "min_total": 50.0, "single_use": True},
    "FREE": {"discount": 1.0, "min_total": 100.0, "single_use": True},
}

_used_coupons: set[str] = set()


def validate_coupon(code: str) -> bool:
    """Check if a coupon code is valid and hasn't been used (if single-use)."""
    if code not in COUPONS:
        return False
    coupon = COUPONS[code]
    if coupon["single_use"] and code in _used_coupons:
        return False
    return True


def get_discount(code: str) -> float:
    """Return the discount percentage for a coupon code."""
    return COUPONS[code]["discount"]


def apply_coupon(cart, code: str) -> float:
    """Apply a coupon to a cart and return the new total."""
    if validate_coupon(code):
        coupon = COUPONS[code]
        if cart.total() >= coupon["min_total"]:
            discount = get_discount(code)
            cart.apply_discount(discount)
            cart.apply_discount(discount)
            if coupon["single_use"]:
                _used_coupons.add(code)
    return cart.total()


def reset_used_coupons() -> None:
    """Clear the set of used coupons (for testing)."""
    _used_coupons.clear()
'''

_MED_INVENTORY_PY = '''\
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class Inventory:
    """Tracks product stock levels."""

    def __init__(self):
        self._stock: dict[str, int] = {}
        self._reserved: dict[str, int] = {}

    def add_stock(self, product: str, quantity: int) -> None:
        """Add stock for a product."""
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        self._stock[product] = self._stock.get(product, 0) + quantity
        logger.info("Added %d units of %s", quantity, product)

    def get_available(self, product: str) -> int:
        """Return available (unreserved) stock for a product."""
        total = self._stock.get(product, 0)
        reserved = self._reserved.get(product, 0)
        return max(0, total - reserved)

    def reserve(self, product: str, quantity: int) -> bool:
        """Reserve stock for a pending order. Returns True if successful."""
        if self.get_available(product) < quantity:
            return False
        self._reserved[product] = self._reserved.get(product, 0) + quantity
        return True

    def release(self, product: str, quantity: int) -> None:
        """Release previously reserved stock."""
        current = self._reserved.get(product, 0)
        self._reserved[product] = max(0, current - quantity)

    def fulfill(self, product: str, quantity: int) -> bool:
        """Fulfill a reserved order by reducing both stock and reservation."""
        reserved = self._reserved.get(product, 0)
        if reserved < quantity:
            return False
        self._stock[product] -= quantity
        self._reserved[product] -= quantity
        return True

    def list_products(self) -> list[dict]:
        """Return a summary of all products and their stock levels."""
        return [
            {
                "product": p,
                "total": self._stock[p],
                "reserved": self._reserved.get(p, 0),
                "available": self.get_available(p),
            }
            for p in sorted(self._stock.keys())
        ]
'''

_MED_FORMATTER_PY = '''\
from typing import Any


def format_price(amount: float, currency: str = "USD") -> str:
    """Format a price amount with currency symbol."""
    symbols = {"USD": "$", "EUR": "\\u20ac", "GBP": "\\u00a3"}
    symbol = symbols.get(currency, currency + " ")
    return f"{symbol}{amount:.2f}"


def format_cart_summary(items: list[dict], total: float) -> str:
    """Format a cart summary for display."""
    lines = []
    for item in items:
        name = item.get("name", "Unknown")
        qty = item.get("qty", 1)
        price = item.get("price", 0.0)
        lines.append(f"  {name} x{qty} @ {format_price(price)} = {format_price(price * qty)}")
    lines.append(f"  Total: {format_price(total)}")
    return "\\n".join(lines)


def truncate(text: str, max_length: int = 50) -> str:
    """Truncate text to max_length, adding ellipsis if needed."""
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."
'''

# ─────────────────────────────────────────────────────────────────────────────
# HARD_001 — 6 files (3 buggy + 2 clean + 1 JS), ~370 lines total, 8 bugs,
#            density ~1/46, includes cross-file bug and multi-language
# ─────────────────────────────────────────────────────────────────────────────

_HARD_TASK_QUEUE_PY = '''\
import threading
import time
import logging
from collections import defaultdict
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class TaskResult:
    """Holds the result of a completed task."""

    def __init__(self, task_id: str, status: str, result: Any = None, error: str = None):
        self.task_id = task_id
        self.status = status
        self.result = result
        self.error = error
        self.completed_at = time.time()

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "result": self.result,
            "error": self.error,
            "completed_at": self.completed_at,
        }


class TaskQueue:
    """Thread-safe task queue with per-user rate limiting.

    Supports submitting tasks, processing them with a bounded thread pool,
    and retrieving results by task ID.
    """

    def __init__(self, max_workers: int = 4, rate_limit: int = 10):
        self.queue: list[tuple] = []
        self.lock = threading.Lock()
        self.max_workers = max_workers
        self.rate_limit = rate_limit
        self.user_counts: dict[str, int] = defaultdict(int)
        self.results: dict[str, TaskResult] = {}
        self._active_threads: int = 0

    def submit(self, task_id: str, user_id: str, fn: Callable, *args) -> dict:
        """Submit a task for execution. Returns error if user is rate-limited."""
        if self.user_counts[user_id] >= self.rate_limit:
            logger.warning("User %s rate-limited", user_id)
            return {"error": "rate limited"}
        self.user_counts[user_id] += 1
        self.queue.append((task_id, user_id, fn, args))
        logger.info("Task %s queued for user %s", task_id, user_id)
        return {"status": "queued"}

    def _execute(self, task_id: str, user_id: str, fn: Callable, args: tuple) -> None:
        """Execute a single task and store the result."""
        try:
            result = fn(*args)
            self.results[task_id] = TaskResult(task_id, "done", result=result)
        except Exception as e:
            logger.error("Task %s failed: %s", task_id, e)
            self.results[task_id] = TaskResult(task_id, "error", error=str(e))
        self.user_counts[user_id] -= 1

    def process(self) -> int:
        """Process all queued tasks. Returns the number of tasks processed."""
        threads = []
        count = 0
        while self.queue:
            task_id, user_id, fn, args = self.queue.pop(0)
            t = threading.Thread(
                target=self._execute,
                args=(task_id, user_id, fn, args),
                daemon=True,
            )
            threads.append(t)
            t.start()
            count += 1
        for t in threads:
            t.join()
        return count

    def get_result(self, task_id: str) -> Optional[dict]:
        """Retrieve the result of a completed task."""
        r = self.results.get(task_id)
        return r.to_dict() if r else None

    def pending_count(self) -> int:
        """Return the number of tasks waiting in the queue."""
        return len(self.queue)

    def clear_results(self) -> None:
        """Remove all stored results."""
        self.results.clear()
'''

_HARD_RETRY_PY = '''\
import time
import random
import logging
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class RetryConfig:
    """Configuration for retry behavior."""

    def __init__(self, max_retries: int = 3, base_delay: float = 1.0,
                 max_delay: float = 60.0, jitter: bool = True):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.jitter = jitter


class RetryHandler:
    """Handles retrying failed operations with exponential backoff."""

    def __init__(self, config: Optional[RetryConfig] = None):
        self.config = config or RetryConfig()
        self.stats = {"attempts": 0, "successes": 0, "failures": 0}

    def _calculate_delay(self, attempt: int) -> float:
        """Calculate delay for a given attempt using exponential backoff."""
        delay = self.config.base_delay * (2 ** attempt)
        delay = min(delay, self.config.max_delay)
        if self.config.jitter:
            delay += random.random()
        return delay

    def execute_with_retry(self, fn: Callable, *args) -> Any:
        """Execute a function with retry logic. Raises the last exception on failure."""
        last_exception = None
        for attempt in range(self.config.max_retries):
            self.stats["attempts"] += 1
            try:
                result = fn(*args)
                self.stats["successes"] += 1
                return result
            except Exception as e:
                last_exception = e
                delay = self._calculate_delay(attempt)
                logger.warning("Attempt %d failed: %s. Retrying in %.1fs", attempt + 1, e, delay)
                time.sleep(delay)
        self.stats["failures"] += 1
        raise last_exception

    def execute_batch(self, tasks: list[tuple[Callable, tuple]]) -> list:
        """Execute a batch of tasks, each with retry logic.

        Returns a list of results. Failed tasks are silently skipped.
        """
        results = []
        for fn, args in tasks:
            try:
                results.append(self.execute_with_retry(fn, *args))
            except Exception:
                pass
        return results

    def get_stats(self) -> dict:
        """Return retry statistics."""
        return dict(self.stats)

    def reset_stats(self) -> None:
        """Reset retry statistics."""
        self.stats = {"attempts": 0, "successes": 0, "failures": 0}
'''

_HARD_RATE_LIMITER_PY = '''\
import time
import logging
from collections import defaultdict
from typing import Optional

logger = logging.getLogger(__name__)


class RateLimiter:
    """Sliding-window rate limiter.

    Tracks request timestamps per user and enforces a maximum number
    of requests within a rolling time window.
    """

    def __init__(self, max_requests: int, window_seconds: float):
        self.max_requests = max_requests
        self.window = window_seconds
        self.requests: dict[str, list[float]] = defaultdict(list)

    def allow(self, user_id: str) -> bool:
        """Check if a request from user_id should be allowed.

        Records the request timestamp and checks against the limit.
        """
        now = time.time()
        self.requests[user_id].append(now)
        self._cleanup(user_id, now)
        return len(self.requests[user_id]) <= self.max_requests

    def _cleanup(self, user_id: str, now: float) -> None:
        """Remove timestamps outside the current window."""
        self.requests[user_id] = [
            t for t in self.requests[user_id] if now - t < self.window
        ]

    def get_wait_time(self, user_id: str) -> float:
        """Return seconds until the user can make another request."""
        if not self.requests[user_id]:
            return 0.0
        oldest = min(self.requests[user_id])
        return max(0.0, self.window - (time.time() - oldest))

    def get_remaining(self, user_id: str) -> int:
        """Return how many requests the user has left in the current window."""
        now = time.time()
        self._cleanup(user_id, now)
        return max(0, self.max_requests - len(self.requests[user_id]))

    def reset(self, user_id: Optional[str] = None) -> None:
        """Reset rate limit state for a user, or all users if None."""
        if user_id:
            self.requests.pop(user_id, None)
        else:
            self.requests.clear()
'''

_HARD_METRICS_PY = '''\
import time
import threading
from collections import defaultdict
from typing import Optional


class MetricsCollector:
    """Thread-safe metrics collector for monitoring task queue performance.

    Tracks counters, gauges, and timing histograms.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, float] = {}
        self._timings: dict[str, list[float]] = defaultdict(list)

    def increment(self, name: str, value: int = 1) -> None:
        """Increment a counter by the given value."""
        with self._lock:
            self._counters[name] += value

    def set_gauge(self, name: str, value: float) -> None:
        """Set a gauge to a specific value."""
        with self._lock:
            self._gauges[name] = value

    def record_timing(self, name: str, duration: float) -> None:
        """Record a timing measurement."""
        with self._lock:
            self._timings[name].append(duration)

    def get_counter(self, name: str) -> int:
        """Get the current value of a counter."""
        with self._lock:
            return self._counters.get(name, 0)

    def get_gauge(self, name: str) -> Optional[float]:
        """Get the current value of a gauge."""
        with self._lock:
            return self._gauges.get(name)

    def get_timing_stats(self, name: str) -> dict:
        """Get statistics for a timing metric."""
        with self._lock:
            values = self._timings.get(name, [])
            if not values:
                return {"count": 0, "mean": 0.0, "min": 0.0, "max": 0.0}
            return {
                "count": len(values),
                "mean": sum(values) / len(values),
                "min": min(values),
                "max": max(values),
            }

    def snapshot(self) -> dict:
        """Return a snapshot of all metrics."""
        with self._lock:
            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "timings": {
                    k: {
                        "count": len(v),
                        "mean": sum(v) / len(v) if v else 0.0,
                    }
                    for k, v in self._timings.items()
                },
            }

    def reset(self) -> None:
        """Clear all metrics."""
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._timings.clear()
'''

_HARD_CONFIG_JS = '''\
/**
 * Queue configuration module.
 * Provides default settings and validation for the task queue system.
 */

const DEFAULT_CONFIG = {
  maxWorkers: 4,
  rateLimit: 10,
  retryAttempts: 3,
  retryBaseDelay: 1000,
  requestTimeout: 30000,
  enableMetrics: true,
};

/**
 * Validate a configuration object against required constraints.
 * @param {Object} config - Configuration to validate
 * @returns {Object} result with isValid boolean and errors array
 */
function validateConfig(config) {
  const errors = [];

  if (config.maxWorkers !== undefined) {
    if (typeof config.maxWorkers !== "number" || config.maxWorkers < 1) {
      errors.push("maxWorkers must be a positive number");
    }
  }

  if (config.rateLimit !== undefined) {
    if (typeof config.rateLimit !== "number" || config.rateLimit < 0) {
      errors.push("rateLimit must be a non-negative number");
    }
  }

  if (config.retryAttempts !== undefined) {
    if (typeof config.retryAttempts != "number" || config.retryAttempts < 0) {
      errors.push("retryAttempts must be a non-negative number");
    }
  }

  if (config.requestTimeout !== undefined) {
    if (typeof config.requestTimeout !== "number" || config.requestTimeout <= 0) {
      errors.push("requestTimeout must be a positive number");
    }
  }

  return { isValid: errors.length === 0, errors };
}

/**
 * Merge user config with defaults, applying only valid overrides.
 * @param {Object} userConfig - User-provided configuration
 * @returns {Object} merged configuration
 */
function mergeConfig(userConfig) {
  const validation = validateConfig(userConfig);
  if (!validation.isValid) {
    console.warn("Config validation warnings:", validation.errors);
  }
  return Object.assign({}, DEFAULT_CONFIG, userConfig);
}

/**
 * Calculate the effective rate limit based on user tier.
 * @param {string} tier - User tier (free, pro, enterprise)
 * @param {number} baseLimit - Base rate limit from config
 * @returns {number} effective rate limit
 */
function getEffectiveRateLimit(tier, baseLimit) {
  const multipliers = { free: 1, pro: 5, enterprise: 20 };
  const multiplier = multipliers[tier] || multipliers["free"];
  return baseLimit * multiplier;
}

module.exports = { DEFAULT_CONFIG, validateConfig, mergeConfig, getEffectiveRateLimit };
'''

_HARD_HEALTH_PY = '''\
import time
from typing import Optional


class HealthChecker:
    """Monitors the health of system components.

    Performs periodic checks and maintains a status history.
    """

    def __init__(self, check_interval: float = 30.0):
        self.check_interval = check_interval
        self._status: dict[str, dict] = {}
        self._last_check: float = 0.0

    def register_component(self, name: str) -> None:
        """Register a component for health monitoring."""
        self._status[name] = {
            "healthy": True,
            "last_checked": None,
            "message": "Not yet checked",
        }

    def update_status(self, name: str, healthy: bool, message: str = "") -> None:
        """Update the health status of a component."""
        if name not in self._status:
            self.register_component(name)
        self._status[name] = {
            "healthy": healthy,
            "last_checked": time.time(),
            "message": message,
        }

    def is_healthy(self, name: Optional[str] = None) -> bool:
        """Check if a specific component (or the whole system) is healthy."""
        if name:
            component = self._status.get(name)
            return component["healthy"] if component else False
        return all(s["healthy"] for s in self._status.values())

    def get_report(self) -> dict:
        """Generate a full health report."""
        return {
            "overall": self.is_healthy(),
            "components": dict(self._status),
            "timestamp": time.time(),
        }

    def stale_components(self, max_age: float = 120.0) -> list[str]:
        """Return names of components that haven\'t been checked recently."""
        now = time.time()
        stale = []
        for name, status in self._status.items():
            last = status.get("last_checked")
            if last is None or (now - last) > max_age:
                stale.append(name)
        return stale
'''

# ── Task Definitions ────────────────────────────────────────────────────────

TASKS = {
    # ── EASY ── 2 files (1 buggy + 1 clean), ~70 lines, 3 bugs, ~1/23 density
    "easy_001": {
        "difficulty": "easy",
        "pr_title": "Add user authentication endpoint",
        "pr_description": "Adds /login endpoint with password checking, role lookup, and session management.",
        "max_steps": 12,
        "files": [
            {
                "filename": "auth.py", "language": "python",
                "line_count": 40,
                "full_content": _EASY_AUTH_PY,
                "diff": (
                    '@@ -0,0 +1,40 @@\n'
                    + ''.join(f'+{line}\n' for line in _EASY_AUTH_PY.splitlines())
                ),
            },
            {
                "filename": "session.py", "language": "python",
                "line_count": 42,
                "full_content": _EASY_SESSION_PY,
                "diff": (
                    '@@ -0,0 +1,42 @@\n'
                    + ''.join(f'+{line}\n' for line in _EASY_SESSION_PY.splitlines())
                ),
            },
        ],
        "prior_comments": [
            {"author": "reviewer1", "body": "Please double-check the hashing approach."},
            {"author": "security_bot", "body": "Automated scan found no critical issues."},
        ],
        "ground_truth": [
            {
                "file": "auth.py", "line": 17, "severity": "critical",
                "category": "security",
                "fix": "return hashlib.sha256(password.encode()).hexdigest()",
                "difficulty": 0.3,
                "description": "Uses MD5 but DB stores SHA-256 hashes — login will always fail",
            },
            {
                "file": "auth.py", "line": 39, "severity": "medium",
                "category": "edge_case",
                "fix": 'return ROLES.get(username, "guest")',
                "difficulty": 0.2,
                "description": "KeyError when looking up role for unknown usernames",
            },
            {
                "file": "auth.py", "line": 34, "severity": "medium",
                "category": "logic",
                "fix": 'return {"status": "error", "message": "Invalid credentials"}',
                "difficulty": 0.25,
                "description": 'Failed login returns status "ok" — caller cannot distinguish success from failure',
            },
        ],
    },

    # ── MEDIUM ── 4 files (2 buggy + 2 clean), ~190 lines, 5 bugs, ~1/38 density
    "medium_001": {
        "difficulty": "medium",
        "pr_title": "Add shopping cart with discount and inventory",
        "pr_description": "Implements cart operations, coupon-based discounts, inventory tracking, and display formatting.",
        "max_steps": 20,
        "files": [
            {
                "filename": "cart.py", "language": "python",
                "line_count": 60,
                "full_content": _MED_CART_PY,
                "diff": (
                    '@@ -0,0 +1,60 @@\n'
                    + ''.join(f'+{line}\n' for line in _MED_CART_PY.splitlines())
                ),
            },
            {
                "filename": "discount.py", "language": "python",
                "line_count": 40,
                "full_content": _MED_DISCOUNT_PY,
                "diff": (
                    '@@ -0,0 +1,40 @@\n'
                    + ''.join(f'+{line}\n' for line in _MED_DISCOUNT_PY.splitlines())
                ),
            },
            {
                "filename": "inventory.py", "language": "python",
                "line_count": 55,
                "full_content": _MED_INVENTORY_PY,
                "diff": (
                    '@@ -0,0 +1,55 @@\n'
                    + ''.join(f'+{line}\n' for line in _MED_INVENTORY_PY.splitlines())
                ),
            },
            {
                "filename": "formatter.py", "language": "python",
                "line_count": 25,
                "full_content": _MED_FORMATTER_PY,
                "diff": (
                    '@@ -0,0 +1,25 @@\n'
                    + ''.join(f'+{line}\n' for line in _MED_FORMATTER_PY.splitlines())
                ),
            },
        ],
        "prior_comments": [
            {"author": "dev_lead", "body": "Make sure discount can't go negative."},
            {"author": "qa", "body": "Edge case: what if qty is 0?", "file": "cart.py", "line": 5},
            {"author": "reviewer2", "body": "Inventory logic looks solid, nice work."},
        ],
        "ground_truth": [
            {
                "file": "cart.py", "line": 35, "severity": "high",
                "category": "logic",
                "fix": 'self.items = [i for i in self.items if i.name != name]',
                "difficulty": 0.3,
                "description": "remove_item keeps matching items instead of removing them (== should be !=)",
            },
            {
                "file": "cart.py", "line": 58, "severity": "medium",
                "category": "edge_case",
                "fix": "pct = max(0.0, min(1.0, pct))",
                "difficulty": 0.4,
                "description": "apply_discount allows pct > 1.0 which makes prices negative",
            },
            {
                "file": "discount.py", "line": 33, "severity": "high",
                "category": "logic",
                "fix": "Remove the duplicate cart.apply_discount(discount) call.",
                "difficulty": 0.3,
                "description": "apply_coupon calls apply_discount twice — double-discounting",
            },
            {
                "file": "discount.py", "line": 23, "severity": "medium",
                "category": "edge_case",
                "fix": "return COUPONS.get(code, {}).get('discount', 0.0)",
                "difficulty": 0.4,
                "description": "get_discount raises KeyError for invalid coupon codes",
            },
            {
                "file": "discount.py", "line": 30, "severity": "medium",
                "category": "logic",
                "fix": "Check cart.total() >= min_total BEFORE applying discount, not after validate_coupon alone.",
                "difficulty": 0.35,
                "description": "apply_coupon checks min_total but validate_coupon doesn't — inconsistent validation flow can bypass min_total when called separately",
            },
        ],
    },

    # ── HARD ── 6 files (3 buggy + 2 clean + 1 JS), ~370 lines, 8 bugs,
    #            ~1/46 density, cross-file bug, multi-language
    "hard_001": {
        "difficulty": "hard",
        "pr_title": "Add concurrent task queue with rate limiting",
        "pr_description": (
            "Implements an async task queue with per-user rate limiting, retry logic, "
            "metrics collection, health monitoring, and JS configuration module."
        ),
        "max_steps": 30,
        "files": [
            {
                "filename": "task_queue.py", "language": "python",
                "line_count": 80,
                "full_content": _HARD_TASK_QUEUE_PY,
                "diff": (
                    '@@ -0,0 +1,80 @@\n'
                    + ''.join(f'+{line}\n' for line in _HARD_TASK_QUEUE_PY.splitlines())
                ),
            },
            {
                "filename": "retry.py", "language": "python",
                "line_count": 60,
                "full_content": _HARD_RETRY_PY,
                "diff": (
                    '@@ -0,0 +1,60 @@\n'
                    + ''.join(f'+{line}\n' for line in _HARD_RETRY_PY.splitlines())
                ),
            },
            {
                "filename": "rate_limiter.py", "language": "python",
                "line_count": 50,
                "full_content": _HARD_RATE_LIMITER_PY,
                "diff": (
                    '@@ -0,0 +1,50 @@\n'
                    + ''.join(f'+{line}\n' for line in _HARD_RATE_LIMITER_PY.splitlines())
                ),
            },
            {
                "filename": "metrics.py", "language": "python",
                "line_count": 70,
                "full_content": _HARD_METRICS_PY,
                "diff": (
                    '@@ -0,0 +1,70 @@\n'
                    + ''.join(f'+{line}\n' for line in _HARD_METRICS_PY.splitlines())
                ),
            },
            {
                "filename": "config.js", "language": "javascript",
                "line_count": 65,
                "full_content": _HARD_CONFIG_JS,
                "diff": (
                    '@@ -0,0 +1,65 @@\n'
                    + ''.join(f'+{line}\n' for line in _HARD_CONFIG_JS.splitlines())
                ),
            },
            {
                "filename": "health.py", "language": "python",
                "line_count": 50,
                "full_content": _HARD_HEALTH_PY,
                "diff": (
                    '@@ -0,0 +1,50 @@\n'
                    + ''.join(f'+{line}\n' for line in _HARD_HEALTH_PY.splitlines())
                ),
            },
        ],
        "prior_comments": [
            {"author": "security_lead", "body": "Ensure thread safety on all shared state."},
            {"author": "perf_eng", "body": "Watch out for unbounded thread creation.", "file": "task_queue.py", "line": 70},
            {"author": "reviewer3", "body": "Metrics collector looks clean, nice use of locks."},
        ],
        "ground_truth": [
            {
                "file": "task_queue.py", "line": 43, "severity": "critical",
                "category": "race_condition",
                "fix": "Wrap the rate-limit check and increment in `with self.lock:`.",
                "difficulty": 0.7,
                "description": "Race condition: submit() reads/writes user_counts without holding self.lock",
            },
            {
                "file": "task_queue.py", "line": 58, "severity": "critical",
                "category": "race_condition",
                "fix": "Use `with self.lock:` around `self.user_counts[user_id] -= 1`.",
                "difficulty": 0.7,
                "description": "Race condition: _execute() decrements user_counts without lock protection",
            },
            {
                "file": "task_queue.py", "line": 60, "severity": "high",
                "category": "performance",
                "fix": "Use concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers).",
                "difficulty": 0.6,
                "description": "process() ignores max_workers and spawns unlimited threads",
            },
            {
                "file": "rate_limiter.py", "line": 23, "severity": "medium",
                "category": "logic",
                "fix": "Call self._cleanup(user_id, now) BEFORE appending the new timestamp.",
                "difficulty": 0.5,
                "description": "allow() appends timestamp before cleanup — off-by-one causes premature rate limiting",
            },
            {
                "file": "retry.py", "line": 55, "severity": "medium",
                "category": "edge_case",
                "fix": "results.append({'error': str(e)}) instead of pass",
                "difficulty": 0.5,
                "description": "execute_batch silently swallows exceptions — caller gets wrong result count",
            },
            {
                "file": "task_queue.py", "line": 54, "severity": "high",
                "category": "cross_file",
                "fix": "Store result under self.lock to prevent concurrent dict mutation.",
                "difficulty": 0.65,
                "description": "self.results dict mutated from multiple threads without lock — can corrupt or lose results",
            },
            {
                "file": "config.js", "line": 36, "severity": "medium",
                "category": "logic",
                "fix": 'Use strict equality: typeof config.retryAttempts !== "number"',
                "difficulty": 0.5,
                "description": "Uses loose equality (!=) instead of strict (!==) for type check — '3' would pass validation",
            },
            {
                "file": "retry.py", "line": 28, "severity": "high",
                "category": "logic",
                "fix": "Cap delay: delay = min(delay, self.config.max_delay) — currently max_delay is stored but never enforced in _calculate_delay when jitter pushes it over.",
                "difficulty": 0.55,
                "description": "Jitter is added after the max_delay cap, so actual delay can exceed max_delay",
            },
        ],
    },
    # ── VERY HARD ── imported from tasks_very_hard.py
    "very_hard_001": VERY_HARD_TASK,

    # ── EXTREME ── imported from tasks_extreme.py
    "extreme_001": EXTREME_TASK,
}

LINE_TOLERANCE = 3


def _bug_matches(action_file, action_line, bug):
    if action_file != bug["file"]:
        return False
    if action_line is None:
        return False
    return abs(action_line - bug["line"]) <= LINE_TOLERANCE


def _fix_similarity(candidate, bug_fix):
    if not bug_fix or not candidate:
        return 0.0
    return SequenceMatcher(None, candidate.lower(), bug_fix.lower()).ratio()


def _severity_score(action_sev, bug_sev):
    if action_sev is None:
        return 0.25
    try:
        diff = abs(_SEV_LEVELS.index(action_sev) - _SEV_LEVELS.index(bug_sev))
    except ValueError:
        return 0.0
    return 1.0 if diff == 0 else 0.5 if diff == 1 else 0.0


def grade_actions(actions, ground_truth):
    bug_actions = [a for a in actions if a.get("type") in ("mark_bug", "suggest_fix")]
    if not ground_truth:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "fix_score": 1.0, "severity_accuracy": 1.0, "final_score": 0.999, "details": {}}

    matched = set()
    tp = 0
    fix_scores, sev_scores = [], []

    for a in bug_actions:
        best_idx, best_sim = -1, -1.0
        for idx, bug in enumerate(ground_truth):
            if idx in matched:
                continue
            if _bug_matches(a.get("file"), a.get("line"), bug):
                sim = _fix_similarity(a.get("fix_patch") or a.get("description", ""), bug["fix"]) if a.get("type") == "suggest_fix" else 0.5
                if sim > best_sim:
                    best_idx, best_sim = idx, sim
        if best_idx >= 0:
            matched.add(best_idx)
            tp += 1
            fix_scores.append(best_sim)
            sev_scores.append(_severity_score(a.get("severity"), ground_truth[best_idx]["severity"]))

    n_bugs = len(bug_actions)
    n_gt = len(ground_truth)
    precision = tp / n_bugs if n_bugs else 0.0
    recall = tp / n_gt
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fix_score = sum(fix_scores) / len(fix_scores) if fix_scores else 0.0
    sev_acc = sum(sev_scores) / len(sev_scores) if sev_scores else 0.0
    final = round(min(0.999, max(0.001, 0.35 * f1 + 0.30 * recall + 0.20 * fix_score + 0.15 * sev_acc)), 4)

    return {
        "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
        "fix_score": round(fix_score, 4), "severity_accuracy": round(sev_acc, 4), "final_score": final,
        "details": {"true_positives": tp, "false_positives": n_bugs - tp, "missed_bugs": n_gt - tp},
    }


# ── Shared global state (framework creates new env per HTTP request) ────────

class _SharedState:
    def __init__(self):
        self.task = TASKS["easy_001"]
        self.task_id = "easy_001"
        self.env_state = State(episode_id=str(uuid4()), step_count=0)
        self.matched_bugs: set = set()
        self.cumulative_reward = 0.0
        self.action_history: list = []

_shared = _SharedState()


# ── Environment ─────────────────────────────────────────────────────────────

class PRReviewEnvironment(Environment):
    """PR Code Review environment: agent identifies bugs and suggests fixes."""

    SUPPORTS_CONCURRENT_SESSIONS: bool = True

    def __init__(self):
        pass

    def reset(self, seed: int = None, episode_id: str = None) -> PRReviewObservation:
        # Cycle through tasks based on seed, or default to easy_001
        task_ids = list(TASKS.keys())
        if seed is not None and 0 <= seed < len(task_ids):
            tid = task_ids[seed]
        else:
            tid = "easy_001"

        task = TASKS[tid]
        _shared.task = task
        _shared.task_id = tid
        _shared.env_state = State(episode_id=episode_id or str(uuid4()), step_count=0)
        _shared.matched_bugs = set()
        _shared.cumulative_reward = 0.0
        _shared.action_history = []

        return PRReviewObservation(
            task_id=tid, difficulty=task["difficulty"],
            pr_title=task["pr_title"], pr_description=task["pr_description"],
            files=task["files"], prior_comments=task["prior_comments"],
            agent_actions=[], step_count=0, max_steps=task["max_steps"],
            bugs_found_count=0, done=False, reward=0.0,
        )

    def step(self, action: PRReviewAction) -> PRReviewObservation:
        gt = _shared.task["ground_truth"]
        act = {"type": action.type, "file": action.file, "line": action.line,
               "description": action.description, "fix_patch": action.fix_patch, "severity": action.severity}

        reward = 0.0
        if action.type == "add_comment":
            reward = 0.05
        elif action.type == "finish_review":
            missed = len(gt) - len(_shared.matched_bugs)
            steps_pct = _shared.env_state.step_count / _shared.task["max_steps"]
            reward = round(-0.15 * missed + max(0, 0.15 * (1 - steps_pct)), 4)
        elif action.type in ("mark_bug", "suggest_fix"):
            best_idx, best_r = -1, 0.0
            for idx, bug in enumerate(gt):
                if idx in _shared.matched_bugs:
                    continue
                if _bug_matches(action.file, action.line, bug):
                    r = 0.3 + 0.1 * bug["difficulty"]
                    if action.type == "suggest_fix":
                        r += 0.3 * _fix_similarity(action.fix_patch or action.description or "", bug["fix"])
                    r += 0.1 * _severity_score(action.severity, bug["severity"])
                    if r > best_r:
                        best_idx, best_r = idx, r
            if best_idx >= 0:
                _shared.matched_bugs.add(best_idx)
                reward = round(best_r, 4)
            else:
                reward = -0.2

        _shared.cumulative_reward += reward
        _shared.env_state.step_count += 1
        _shared.action_history.append({"step": _shared.env_state.step_count, "action": act, "reward": reward, "cumulative_reward": round(_shared.cumulative_reward, 4)})

        done = action.type == "finish_review" or _shared.env_state.step_count >= _shared.task["max_steps"]
        bugs_found = sum(1 for a in _shared.action_history if a["action"]["type"] in ("mark_bug", "suggest_fix"))

        grade_info = {}
        if done:
            grade_info = grade_actions([a["action"] for a in _shared.action_history], gt)
            # Safety clamp: score must be strictly between 0 and 1
            fs = grade_info.get("final_score", 0.5)
            if fs <= 0.0 or fs >= 1.0:
                grade_info["final_score"] = min(0.999, max(0.001, fs))
            grade_info["cumulative_reward"] = round(_shared.cumulative_reward, 4)

        return PRReviewObservation(
            task_id=_shared.task_id, difficulty=_shared.task["difficulty"],
            pr_title=_shared.task["pr_title"], pr_description=_shared.task["pr_description"],
            files=_shared.task["files"], prior_comments=_shared.task["prior_comments"],
            agent_actions=_shared.action_history, step_count=_shared.env_state.step_count,
            max_steps=_shared.task["max_steps"], bugs_found_count=bugs_found,
            done=done, reward=reward, grade_info=grade_info,
        )

    @property
    def state(self) -> State:
        return _shared.env_state
