"""Task definitions: easy, medium, hard with ground-truth annotations."""
from environment.schemas import TaskDefinition, FileDiff, PriorComment, BugAnnotation

TASKS: dict[str, TaskDefinition] = {}

# ── EASY: single file, 2 obvious bugs ──────────────────────────────────────

_auth_content = """\
import hashlib

USERS_DB = {
    "alice": "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    "bob": "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
}

def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()

def login(username, password):
    if username in USERS_DB:
        stored = USERS_DB[username]
        if hash_password(password) == stored:
            return {"status": "ok", "token": username}
    return {"status": "ok", "message": "Invalid credentials"}

def get_user_role(username):
    roles = {"alice": "admin", "bob": "user"}
    return roles[username]
"""

_auth_diff = """\
@@ -0,0 +1,20 @@
+import hashlib
+
+USERS_DB = {
+    "alice": "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
+    "bob": "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
+}
+
+def hash_password(password):
+    return hashlib.md5(password.encode()).hexdigest()
+
+def login(username, password):
+    if username in USERS_DB:
+        stored = USERS_DB[username]
+        if hash_password(password) == stored:
+            return {"status": "ok", "token": username}
+    return {"status": "ok", "message": "Invalid credentials"}
+
+def get_user_role(username):
+    roles = {"alice": "admin", "bob": "user"}
+    return roles[username]
"""

TASKS["easy_001"] = TaskDefinition(
    task_id="easy_001",
    difficulty="easy",
    pr_title="Add user authentication endpoint",
    pr_description="Adds /login endpoint with password checking and role lookup.",
    files=[
        FileDiff(filename="auth.py", language="python", diff=_auth_diff,
                 full_content=_auth_content, line_count=20),
    ],
    prior_comments=[
        PriorComment(author="reviewer1", body="Please double-check the hashing approach."),
    ],
    ground_truth_bugs=[
        BugAnnotation(
            file="auth.py", line=9,
            description="Uses MD5 for hashing but DB stores SHA-256 hashes, so login always fails.",
            severity="critical", category="security",
            fix='return hashlib.sha256(password.encode()).hexdigest()',
            difficulty=0.3,
        ),
        BugAnnotation(
            file="auth.py", line=20,
            description="get_user_role raises KeyError for unknown usernames instead of returning a default.",
            severity="medium", category="edge_case",
            fix='return roles.get(username, "guest")',
            difficulty=0.2,
        ),
    ],
    max_steps=10,
    time_limit_seconds=300,
)

# ── MEDIUM: multi-file, 4 bugs ─────────────────────────────────────────────

_cart_content = """\
class Cart:
    def __init__(self):
        self.items = []

    def add_item(self, name, price, qty=1):
        self.items.append({"name": name, "price": price, "qty": qty})

    def remove_item(self, name):
        self.items = [i for i in self.items if i["name"] == name]

    def total(self):
        return sum(i["price"] * i["qty"] for i in self.items)

    def apply_discount(self, pct):
        self.items = [
            {**i, "price": i["price"] * (1 - pct)}
            for i in self.items
        ]
"""

_cart_diff = """\
@@ -0,0 +1,18 @@
+class Cart:
+    def __init__(self):
+        self.items = []
+
+    def add_item(self, name, price, qty=1):
+        self.items.append({"name": name, "price": price, "qty": qty})
+
+    def remove_item(self, name):
+        self.items = [i for i in self.items if i["name"] == name]
+
+    def total(self):
+        return sum(i["price"] * i["qty"] for i in self.items)
+
+    def apply_discount(self, pct):
+        self.items = [
+            {**i, "price": i["price"] * (1 - pct)}
+            for i in self.items
+        ]
"""

_discount_content = """\
COUPONS = {
    "SAVE10": 0.10,
    "HALF": 0.50,
    "FREE": 1.0,
}

def validate_coupon(code):
    return code in COUPONS

def get_discount(code):
    return COUPONS[code]

def apply_coupon(cart, code):
    if validate_coupon(code):
        discount = get_discount(code)
        cart.apply_discount(discount)
        cart.apply_discount(discount)
    return cart.total()
"""

_discount_diff = """\
@@ -0,0 +1,18 @@
+COUPONS = {
+    "SAVE10": 0.10,
+    "HALF": 0.50,
+    "FREE": 1.0,
+}
+
+def validate_coupon(code):
+    return code in COUPONS
+
+def get_discount(code):
+    return COUPONS[code]
+
+def apply_coupon(cart, code):
+    if validate_coupon(code):
+        discount = get_discount(code)
+        cart.apply_discount(discount)
+        cart.apply_discount(discount)
+    return cart.total()
"""

TASKS["medium_001"] = TaskDefinition(
    task_id="medium_001",
    difficulty="medium",
    pr_title="Add shopping cart with discount logic",
    pr_description="Implements cart operations and coupon-based discounts.",
    files=[
        FileDiff(filename="cart.py", language="python", diff=_cart_diff,
                 full_content=_cart_content, line_count=18),
        FileDiff(filename="discount.py", language="python", diff=_discount_diff,
                 full_content=_discount_content, line_count=18),
    ],
    prior_comments=[
        PriorComment(author="dev_lead", body="Make sure discount can't go negative."),
        PriorComment(author="qa", body="Edge case: what if qty is 0?", file="cart.py", line=5),
    ],
    ground_truth_bugs=[
        BugAnnotation(
            file="cart.py", line=9,
            description="remove_item keeps items matching name instead of removing them (== should be !=).",
            severity="high", category="logic",
            fix='self.items = [i for i in self.items if i["name"] != name]',
            difficulty=0.3,
        ),
        BugAnnotation(
            file="cart.py", line=14,
            description="apply_discount does not validate pct range; values >1 cause negative prices.",
            severity="medium", category="edge_case",
            fix="pct = max(0.0, min(1.0, pct))",
            difficulty=0.4,
        ),
        BugAnnotation(
            file="discount.py", line=17,
            description="apply_coupon calls apply_discount twice, doubling the discount.",
            severity="high", category="logic",
            fix="Remove the duplicate cart.apply_discount(discount) call.",
            difficulty=0.3,
        ),
        BugAnnotation(
            file="discount.py", line=10,
            description="get_discount raises KeyError for invalid codes; should handle missing keys.",
            severity="medium", category="edge_case",
            fix="return COUPONS.get(code, 0.0)",
            difficulty=0.4,
        ),
    ],
    max_steps=15,
    time_limit_seconds=600,
)

# ── HARD: complex PR, subtle bugs ──────────────────────────────────────────

_tq_content = """\
import threading
import time
from collections import defaultdict

class TaskQueue:
    def __init__(self, max_workers=4, rate_limit=10):
        self.queue = []
        self.lock = threading.Lock()
        self.max_workers = max_workers
        self.rate_limit = rate_limit
        self.user_counts = defaultdict(int)
        self.results = {}

    def submit(self, task_id, user_id, fn, *args):
        if self.user_counts[user_id] >= self.rate_limit:
            return {"error": "rate limited"}
        self.user_counts[user_id] += 1
        self.queue.append((task_id, user_id, fn, args))
        return {"status": "queued"}

    def _execute(self, task_id, user_id, fn, args):
        try:
            result = fn(*args)
            self.results[task_id] = {"status": "done", "result": result}
        except Exception as e:
            self.results[task_id] = {"status": "error", "error": str(e)}
        self.user_counts[user_id] -= 1

    def process(self):
        threads = []
        while self.queue:
            task_id, user_id, fn, args = self.queue.pop(0)
            t = threading.Thread(target=self._execute, args=(task_id, user_id, fn, args))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()

    def get_result(self, task_id):
        return self.results.get(task_id)
"""

_tq_diff = """\
@@ -0,0 +1,40 @@
+import threading
+import time
+from collections import defaultdict
+
+class TaskQueue:
+    def __init__(self, max_workers=4, rate_limit=10):
+        self.queue = []
+        self.lock = threading.Lock()
+        self.max_workers = max_workers
+        self.rate_limit = rate_limit
+        self.user_counts = defaultdict(int)
+        self.results = {}
+
+    def submit(self, task_id, user_id, fn, *args):
+        if self.user_counts[user_id] >= self.rate_limit:
+            return {"error": "rate limited"}
+        self.user_counts[user_id] += 1
+        self.queue.append((task_id, user_id, fn, args))
+        return {"status": "queued"}
+
+    def _execute(self, task_id, user_id, fn, args):
+        try:
+            result = fn(*args)
+            self.results[task_id] = {"status": "done", "result": result}
+        except Exception as e:
+            self.results[task_id] = {"status": "error", "error": str(e)}
+        self.user_counts[user_id] -= 1
+
+    def process(self):
+        threads = []
+        while self.queue:
+            task_id, user_id, fn, args = self.queue.pop(0)
+            t = threading.Thread(target=self._execute, args=(task_id, user_id, fn, args))
+            threads.append(t)
+            t.start()
+        for t in threads:
+            t.join()
+
+    def get_result(self, task_id):
+        return self.results.get(task_id)
"""

_retry_content = """\
import time
import random

class RetryHandler:
    def __init__(self, max_retries=3, base_delay=1.0):
        self.max_retries = max_retries
        self.base_delay = base_delay

    def execute_with_retry(self, fn, *args):
        last_exception = None
        for attempt in range(self.max_retries):
            try:
                return fn(*args)
            except Exception as e:
                last_exception = e
                delay = self.base_delay * (2 ** attempt) + random.random()
                time.sleep(delay)
        raise last_exception

    def execute_batch(self, tasks):
        results = []
        for fn, args in tasks:
            try:
                results.append(self.execute_with_retry(fn, *args))
            except Exception:
                pass
        return results
"""

_retry_diff = """\
@@ -0,0 +1,27 @@
+import time
+import random
+
+class RetryHandler:
+    def __init__(self, max_retries=3, base_delay=1.0):
+        self.max_retries = max_retries
+        self.base_delay = base_delay
+
+    def execute_with_retry(self, fn, *args):
+        last_exception = None
+        for attempt in range(self.max_retries):
+            try:
+                return fn(*args)
+            except Exception as e:
+                last_exception = e
+                delay = self.base_delay * (2 ** attempt) + random.random()
+                time.sleep(delay)
+        raise last_exception
+
+    def execute_batch(self, tasks):
+        results = []
+        for fn, args in tasks:
+            try:
+                results.append(self.execute_with_retry(fn, *args))
+            except Exception:
+                pass
+        return results
"""

_rl_content = """\
import time
from collections import defaultdict

class RateLimiter:
    def __init__(self, max_requests, window_seconds):
        self.max_requests = max_requests
        self.window = window_seconds
        self.requests = defaultdict(list)

    def allow(self, user_id):
        now = time.time()
        self.requests[user_id].append(now)
        self._cleanup(user_id, now)
        return len(self.requests[user_id]) <= self.max_requests

    def _cleanup(self, user_id, now):
        self.requests[user_id] = [
            t for t in self.requests[user_id] if now - t < self.window
        ]

    def get_wait_time(self, user_id):
        if not self.requests[user_id]:
            return 0
        oldest = min(self.requests[user_id])
        return max(0, self.window - (time.time() - oldest))
"""

_rl_diff = """\
@@ -0,0 +1,25 @@
+import time
+from collections import defaultdict
+
+class RateLimiter:
+    def __init__(self, max_requests, window_seconds):
+        self.max_requests = max_requests
+        self.window = window_seconds
+        self.requests = defaultdict(list)
+
+    def allow(self, user_id):
+        now = time.time()
+        self.requests[user_id].append(now)
+        self._cleanup(user_id, now)
+        return len(self.requests[user_id]) <= self.max_requests
+
+    def _cleanup(self, user_id, now):
+        self.requests[user_id] = [
+            t for t in self.requests[user_id] if now - t < self.window
+        ]
+
+    def get_wait_time(self, user_id):
+        if not self.requests[user_id]:
+            return 0
+        oldest = min(self.requests[user_id])
+        return max(0, self.window - (time.time() - oldest))
"""

TASKS["hard_001"] = TaskDefinition(
    task_id="hard_001",
    difficulty="hard",
    pr_title="Add concurrent task queue with rate limiting",
    pr_description="Implements an async task queue with per-user rate limiting and retry logic.",
    files=[
        FileDiff(filename="task_queue.py", language="python", diff=_tq_diff,
                 full_content=_tq_content, line_count=40),
        FileDiff(filename="retry.py", language="python", diff=_retry_diff,
                 full_content=_retry_content, line_count=27),
        FileDiff(filename="rate_limiter.py", language="python", diff=_rl_diff,
                 full_content=_rl_content, line_count=25),
    ],
    prior_comments=[
        PriorComment(author="security_lead", body="Ensure thread safety on all shared state."),
        PriorComment(author="perf_eng", body="Watch out for unbounded thread creation.",
                     file="task_queue.py", line=33),
    ],
    ground_truth_bugs=[
        BugAnnotation(
            file="task_queue.py", line=15,
            description="Race condition: user_counts read/write in submit() not protected by lock.",
            severity="critical", category="race_condition",
            fix="Wrap the rate-limit check and increment in `with self.lock:`.",
            difficulty=0.7,
        ),
        BugAnnotation(
            file="task_queue.py", line=27,
            description="Race condition: user_counts decrement in _execute not lock-protected, can go negative.",
            severity="critical", category="race_condition",
            fix="Use `with self.lock:` around `self.user_counts[user_id] -= 1`.",
            difficulty=0.7,
        ),
        BugAnnotation(
            file="task_queue.py", line=31,
            description="process() ignores max_workers and spawns unlimited threads, causing resource exhaustion.",
            severity="high", category="performance",
            fix="Use a semaphore or ThreadPoolExecutor(max_workers=self.max_workers).",
            difficulty=0.6,
        ),
        BugAnnotation(
            file="rate_limiter.py", line=11,
            description="allow() appends BEFORE cleanup, so new request counted even if should be rejected (off-by-one).",
            severity="medium", category="logic",
            fix="Call _cleanup before appending the new timestamp.",
            difficulty=0.5,
        ),
        BugAnnotation(
            file="retry.py", line=25,
            description="execute_batch silently swallows exceptions; callers cannot distinguish success from failure.",
            severity="medium", category="edge_case",
            fix="Append a sentinel error value, e.g. results.append({'error': str(e)}).",
            difficulty=0.5,
        ),
    ],
    max_steps=25,
    time_limit_seconds=900,
)


def get_task(task_id: str) -> TaskDefinition:
    if task_id not in TASKS:
        raise ValueError(f"Unknown task: {task_id}. Available: {list(TASKS.keys())}")
    return TASKS[task_id]


def list_tasks() -> list[str]:
    return list(TASKS.keys())
