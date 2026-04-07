"""PR Review Environment Implementation using OpenEnv interfaces."""
from __future__ import annotations
from uuid import uuid4
from difflib import SequenceMatcher

from openenv.core.env_server.interfaces import Environment
from openenv.core.env_server.types import State

try:
    from ..models import PRReviewAction, PRReviewObservation
except ImportError:
    from models import PRReviewAction, PRReviewObservation

# ── Task Data ───────────────────────────────────────────────────────────────

_SEV_LEVELS = ["critical", "high", "medium", "low", "info"]

TASKS = {
    "easy_001": {
        "difficulty": "easy",
        "pr_title": "Add user authentication endpoint",
        "pr_description": "Adds /login endpoint with password checking and role lookup.",
        "max_steps": 10,
        "files": [
            {
                "filename": "auth.py", "language": "python", "line_count": 20,
                "full_content": 'import hashlib\n\nUSERS_DB = {\n    "alice": "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",\n    "bob": "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",\n}\n\ndef hash_password(password):\n    return hashlib.md5(password.encode()).hexdigest()\n\ndef login(username, password):\n    if username in USERS_DB:\n        stored = USERS_DB[username]\n        if hash_password(password) == stored:\n            return {"status": "ok", "token": username}\n    return {"status": "ok", "message": "Invalid credentials"}\n\ndef get_user_role(username):\n    roles = {"alice": "admin", "bob": "user"}\n    return roles[username]\n',
                "diff": '@@ -0,0 +1,20 @@\n+import hashlib\n+\n+USERS_DB = {\n+    "alice": "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",\n+    "bob": "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",\n+}\n+\n+def hash_password(password):\n+    return hashlib.md5(password.encode()).hexdigest()\n+\n+def login(username, password):\n+    if username in USERS_DB:\n+        stored = USERS_DB[username]\n+        if hash_password(password) == stored:\n+            return {"status": "ok", "token": username}\n+    return {"status": "ok", "message": "Invalid credentials"}\n+\n+def get_user_role(username):\n+    roles = {"alice": "admin", "bob": "user"}\n+    return roles[username]\n',
            }
        ],
        "prior_comments": [{"author": "reviewer1", "body": "Please double-check the hashing approach."}],
        "ground_truth": [
            {"file": "auth.py", "line": 9, "severity": "critical", "category": "security", "fix": 'return hashlib.sha256(password.encode()).hexdigest()', "difficulty": 0.3, "description": "Uses MD5 but DB stores SHA-256 hashes"},
            {"file": "auth.py", "line": 20, "severity": "medium", "category": "edge_case", "fix": 'return roles.get(username, "guest")', "difficulty": 0.2, "description": "KeyError for unknown usernames"},
        ],
    },
    "medium_001": {
        "difficulty": "medium",
        "pr_title": "Add shopping cart with discount logic",
        "pr_description": "Implements cart operations and coupon-based discounts.",
        "max_steps": 15,
        "files": [
            {
                "filename": "cart.py", "language": "python", "line_count": 18,
                "full_content": 'class Cart:\n    def __init__(self):\n        self.items = []\n\n    def add_item(self, name, price, qty=1):\n        self.items.append({"name": name, "price": price, "qty": qty})\n\n    def remove_item(self, name):\n        self.items = [i for i in self.items if i["name"] == name]\n\n    def total(self):\n        return sum(i["price"] * i["qty"] for i in self.items)\n\n    def apply_discount(self, pct):\n        self.items = [\n            {**i, "price": i["price"] * (1 - pct)}\n            for i in self.items\n        ]\n',
                "diff": '@@ -0,0 +1,18 @@\n+class Cart:\n+    def __init__(self):\n+        self.items = []\n+\n+    def add_item(self, name, price, qty=1):\n+        self.items.append({"name": name, "price": price, "qty": qty})\n+\n+    def remove_item(self, name):\n+        self.items = [i for i in self.items if i["name"] == name]\n+\n+    def total(self):\n+        return sum(i["price"] * i["qty"] for i in self.items)\n+\n+    def apply_discount(self, pct):\n+        self.items = [\n+            {**i, "price": i["price"] * (1 - pct)}\n+            for i in self.items\n+        ]\n',
            },
            {
                "filename": "discount.py", "language": "python", "line_count": 18,
                "full_content": 'COUPONS = {\n    "SAVE10": 0.10,\n    "HALF": 0.50,\n    "FREE": 1.0,\n}\n\ndef validate_coupon(code):\n    return code in COUPONS\n\ndef get_discount(code):\n    return COUPONS[code]\n\ndef apply_coupon(cart, code):\n    if validate_coupon(code):\n        discount = get_discount(code)\n        cart.apply_discount(discount)\n        cart.apply_discount(discount)\n    return cart.total()\n',
                "diff": '@@ -0,0 +1,18 @@\n+COUPONS = {\n+    "SAVE10": 0.10,\n+    "HALF": 0.50,\n+    "FREE": 1.0,\n+}\n+\n+def validate_coupon(code):\n+    return code in COUPONS\n+\n+def get_discount(code):\n+    return COUPONS[code]\n+\n+def apply_coupon(cart, code):\n+    if validate_coupon(code):\n+        discount = get_discount(code)\n+        cart.apply_discount(discount)\n+        cart.apply_discount(discount)\n+    return cart.total()\n',
            },
        ],
        "prior_comments": [
            {"author": "dev_lead", "body": "Make sure discount can't go negative."},
            {"author": "qa", "body": "Edge case: what if qty is 0?", "file": "cart.py", "line": 5},
        ],
        "ground_truth": [
            {"file": "cart.py", "line": 9, "severity": "high", "category": "logic", "fix": 'self.items = [i for i in self.items if i["name"] != name]', "difficulty": 0.3, "description": "remove_item keeps matching items (== should be !=)"},
            {"file": "cart.py", "line": 14, "severity": "medium", "category": "edge_case", "fix": "pct = max(0.0, min(1.0, pct))", "difficulty": 0.4, "description": "apply_discount allows negative prices"},
            {"file": "discount.py", "line": 17, "severity": "high", "category": "logic", "fix": "Remove the duplicate cart.apply_discount(discount) call.", "difficulty": 0.3, "description": "apply_coupon calls apply_discount twice"},
            {"file": "discount.py", "line": 10, "severity": "medium", "category": "edge_case", "fix": "return COUPONS.get(code, 0.0)", "difficulty": 0.4, "description": "get_discount raises KeyError for invalid codes"},
        ],
    },
    "hard_001": {
        "difficulty": "hard",
        "pr_title": "Add concurrent task queue with rate limiting",
        "pr_description": "Implements an async task queue with per-user rate limiting and retry logic.",
        "max_steps": 25,
        "files": [
            {
                "filename": "task_queue.py", "language": "python", "line_count": 40,
                "full_content": 'import threading\nimport time\nfrom collections import defaultdict\n\nclass TaskQueue:\n    def __init__(self, max_workers=4, rate_limit=10):\n        self.queue = []\n        self.lock = threading.Lock()\n        self.max_workers = max_workers\n        self.rate_limit = rate_limit\n        self.user_counts = defaultdict(int)\n        self.results = {}\n\n    def submit(self, task_id, user_id, fn, *args):\n        if self.user_counts[user_id] >= self.rate_limit:\n            return {"error": "rate limited"}\n        self.user_counts[user_id] += 1\n        self.queue.append((task_id, user_id, fn, args))\n        return {"status": "queued"}\n\n    def _execute(self, task_id, user_id, fn, args):\n        try:\n            result = fn(*args)\n            self.results[task_id] = {"status": "done", "result": result}\n        except Exception as e:\n            self.results[task_id] = {"status": "error", "error": str(e)}\n        self.user_counts[user_id] -= 1\n\n    def process(self):\n        threads = []\n        while self.queue:\n            task_id, user_id, fn, args = self.queue.pop(0)\n            t = threading.Thread(target=self._execute, args=(task_id, user_id, fn, args))\n            threads.append(t)\n            t.start()\n        for t in threads:\n            t.join()\n\n    def get_result(self, task_id):\n        return self.results.get(task_id)\n',
                "diff": '@@ -0,0 +1,40 @@\n+import threading\n+import time\n+from collections import defaultdict\n+...(all lines with + prefix)',
            },
            {
                "filename": "retry.py", "language": "python", "line_count": 27,
                "full_content": 'import time\nimport random\n\nclass RetryHandler:\n    def __init__(self, max_retries=3, base_delay=1.0):\n        self.max_retries = max_retries\n        self.base_delay = base_delay\n\n    def execute_with_retry(self, fn, *args):\n        last_exception = None\n        for attempt in range(self.max_retries):\n            try:\n                return fn(*args)\n            except Exception as e:\n                last_exception = e\n                delay = self.base_delay * (2 ** attempt) + random.random()\n                time.sleep(delay)\n        raise last_exception\n\n    def execute_batch(self, tasks):\n        results = []\n        for fn, args in tasks:\n            try:\n                results.append(self.execute_with_retry(fn, *args))\n            except Exception:\n                pass\n        return results\n',
                "diff": '@@ -0,0 +1,27 @@\n+import time\n+import random\n+...(all lines with + prefix)',
            },
            {
                "filename": "rate_limiter.py", "language": "python", "line_count": 25,
                "full_content": 'import time\nfrom collections import defaultdict\n\nclass RateLimiter:\n    def __init__(self, max_requests, window_seconds):\n        self.max_requests = max_requests\n        self.window = window_seconds\n        self.requests = defaultdict(list)\n\n    def allow(self, user_id):\n        now = time.time()\n        self.requests[user_id].append(now)\n        self._cleanup(user_id, now)\n        return len(self.requests[user_id]) <= self.max_requests\n\n    def _cleanup(self, user_id, now):\n        self.requests[user_id] = [\n            t for t in self.requests[user_id] if now - t < self.window\n        ]\n\n    def get_wait_time(self, user_id):\n        if not self.requests[user_id]:\n            return 0\n        oldest = min(self.requests[user_id])\n        return max(0, self.window - (time.time() - oldest))\n',
                "diff": '@@ -0,0 +1,25 @@\n+import time\n+from collections import defaultdict\n+...(all lines with + prefix)',
            },
        ],
        "prior_comments": [
            {"author": "security_lead", "body": "Ensure thread safety on all shared state."},
            {"author": "perf_eng", "body": "Watch out for unbounded thread creation.", "file": "task_queue.py", "line": 33},
        ],
        "ground_truth": [
            {"file": "task_queue.py", "line": 15, "severity": "critical", "category": "race_condition", "fix": "Wrap the rate-limit check and increment in `with self.lock:`.", "difficulty": 0.7, "description": "Race condition: submit() not lock-protected"},
            {"file": "task_queue.py", "line": 27, "severity": "critical", "category": "race_condition", "fix": "Use `with self.lock:` around `self.user_counts[user_id] -= 1`.", "difficulty": 0.7, "description": "Race condition: _execute decrement not lock-protected"},
            {"file": "task_queue.py", "line": 31, "severity": "high", "category": "performance", "fix": "Use ThreadPoolExecutor(max_workers=self.max_workers).", "difficulty": 0.6, "description": "process() ignores max_workers, spawns unlimited threads"},
            {"file": "rate_limiter.py", "line": 11, "severity": "medium", "category": "logic", "fix": "Call _cleanup before appending the new timestamp.", "difficulty": 0.5, "description": "allow() appends before cleanup (off-by-one)"},
            {"file": "retry.py", "line": 25, "severity": "medium", "category": "edge_case", "fix": "results.append({'error': str(e)})", "difficulty": 0.5, "description": "execute_batch silently swallows exceptions"},
        ],
    },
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
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "fix_score": 1.0, "severity_accuracy": 1.0, "final_score": 1.0, "details": {}}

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
    final = round(min(1.0, max(0.0, 0.35 * f1 + 0.30 * recall + 0.20 * fix_score + 0.15 * sev_acc)), 4)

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
