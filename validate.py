"""Comprehensive pre-deployment validation for OpenEnv compliance."""
import sys
import time
import json
import subprocess
import signal

def section(title):
    print(f"\n{'='*60}\n  {title}\n{'='*60}")

def check(name, condition, detail=""):
    status = "✅ PASS" if condition else "❌ FAIL"
    print(f"  {status}: {name}" + (f" ({detail})" if detail else ""))
    if not condition:
        global failures
        failures += 1

failures = 0

# ── 1. Schema & Import Validation ──────────────────────────────────────────
section("1. Schema & Import Validation")
try:
    from environment.schemas import (
        Action, ActionType, Observation, Reward, RewardBreakdown,
        StepResult, BugAnnotation, TaskDefinition, GradeResult,
        Severity, SEVERITY_ORDER, FileDiff, PriorComment, AgentActionRecord,
    )
    check("All schemas import", True)
except Exception as e:
    check("All schemas import", False, str(e))
    sys.exit(1)

try:
    from environment.env import PRReviewEnv
    check("PRReviewEnv imports", True)
except Exception as e:
    check("PRReviewEnv imports", False, str(e))

try:
    from tasks.task_definitions import list_tasks, get_task, TASKS
    check("Task definitions import", True)
except Exception as e:
    check("Task definitions import", False, str(e))

try:
    from grader.grader import grade, _bug_matches, _fix_similarity, _severity_match_score
    check("Grader imports", True)
except Exception as e:
    check("Grader imports", False, str(e))

# ── 2. Task Validation ─────────────────────────────────────────────────────
section("2. Task Validation")
tasks = list_tasks()
check("At least 3 tasks", len(tasks) >= 3, f"found {len(tasks)}")

difficulties_found = set()
for tid in tasks:
    t = get_task(tid)
    check(f"Task {tid} loads", True)
    check(f"Task {tid} has ground truth", len(t.ground_truth_bugs) > 0, f"{len(t.ground_truth_bugs)} bugs")
    check(f"Task {tid} has files", len(t.files) > 0, f"{len(t.files)} files")
    check(f"Task {tid} has max_steps > 0", t.max_steps > 0)
    difficulties_found.add(t.difficulty)

check("Difficulty range covers easy/medium/hard",
      {"easy", "medium", "hard"}.issubset(difficulties_found),
      f"found: {difficulties_found}")

# ── 3. Environment Lifecycle ───────────────────────────────────────────────
section("3. Environment Lifecycle (all tasks)")
env = PRReviewEnv()

for tid in tasks:
    task = get_task(tid)
    obs = env.reset(tid)

    check(f"[{tid}] reset() returns Observation", isinstance(obs, Observation))
    check(f"[{tid}] initial step_count=0", obs.step_count == 0)
    check(f"[{tid}] initial done=False", obs.done is False)
    check(f"[{tid}] state() matches", env.state() == obs)

    # Step: correct bug detection
    bug = task.ground_truth_bugs[0]
    a = Action(type="suggest_fix", file=bug.file, line=bug.line,
               description=bug.description, fix_patch=bug.fix, severity=bug.severity)
    r = env.step(a)
    check(f"[{tid}] step() returns StepResult", isinstance(r, StepResult))
    check(f"[{tid}] correct bug gets positive reward", r.reward.value > 0, f"reward={r.reward.value}")
    check(f"[{tid}] reward has breakdown", isinstance(r.reward.breakdown, RewardBreakdown))
    check(f"[{tid}] reward has message", len(r.reward.message) > 0)
    check(f"[{tid}] observation updated", r.observation.step_count == 1)
    check(f"[{tid}] bugs_found_count incremented", r.observation.bugs_found_count == 1)

    # Step: false positive
    a_fp = Action(type="mark_bug", file=bug.file, line=999, description="fake bug", severity="low")
    r_fp = env.step(a_fp)
    check(f"[{tid}] false positive gets negative reward", r_fp.reward.value < 0, f"reward={r_fp.reward.value}")

    # Step: comment
    a_c = Action(type="add_comment", description="Looks good overall")
    r_c = env.step(a_c)
    check(f"[{tid}] comment gets small positive reward", r_c.reward.value > 0, f"reward={r_c.reward.value}")
    check(f"[{tid}] comments_made_count incremented", r_c.observation.comments_made_count == 1)

    # Step: request_context
    a_ctx = Action(type="request_context", file=bug.file, line=1)
    r_ctx = env.step(a_ctx)
    check(f"[{tid}] context request gets small reward", r_ctx.reward.value > 0)

    # Duplicate context request
    r_ctx2 = env.step(a_ctx)
    check(f"[{tid}] duplicate context request penalized", r_ctx2.reward.value < 0)

    # Finish
    a_fin = Action(type="finish_review")
    r_fin = env.step(a_fin)
    check(f"[{tid}] finish sets done=True", r_fin.done is True)
    check(f"[{tid}] finish returns grade", "grade" in r_fin.info)
    g = r_fin.info["grade"]
    check(f"[{tid}] grade has final_score", "final_score" in g)
    check(f"[{tid}] final_score in [0,1]", 0.0 <= g["final_score"] <= 1.0, f"score={g['final_score']}")
    check(f"[{tid}] grade has details", "details" in g)

    # Verify done state blocks further steps
    try:
        env.step(Action(type="add_comment", description="test"))
        check(f"[{tid}] done state blocks step()", False, "should have raised")
    except RuntimeError:
        check(f"[{tid}] done state blocks step()", True)

# ── 4. Grader Determinism ──────────────────────────────────────────────────
section("4. Grader Determinism")
task = get_task("easy_001")
actions = [
    Action(type="suggest_fix", file="auth.py", line=9, description="MD5 insecure",
           fix_patch='return hashlib.sha256(password.encode()).hexdigest()', severity="critical"),
    Action(type="mark_bug", file="auth.py", line=20, description="KeyError", severity="medium"),
]
g1 = grade(actions, task.ground_truth_bugs)
g2 = grade(actions, task.ground_truth_bugs)
check("Grader is deterministic", g1 == g2)
check("Grade score in [0,1]", 0.0 <= g1.final_score <= 1.0)
check("Grade has all fields", all(hasattr(g1, f) for f in
      ["precision", "recall", "f1", "fix_score", "severity_accuracy", "final_score", "details"]))

# ── 5. Perfect Score Test ──────────────────────────────────────────────────
section("5. Perfect Score Test (medium_001)")
env2 = PRReviewEnv()
obs = env2.reset("medium_001")
task = get_task("medium_001")
for bug in task.ground_truth_bugs:
    a = Action(type="suggest_fix", file=bug.file, line=bug.line,
               description=bug.description, fix_patch=bug.fix, severity=bug.severity)
    r = env2.step(a)
r_fin = env2.step(Action(type="finish_review"))
g = r_fin.info["grade"]
check("Perfect play gets score=1.0", g["final_score"] == 1.0, f"got {g['final_score']}")

# ── 6. Reward Signal Quality ──────────────────────────────────────────────
section("6. Reward Signal Quality")
env3 = PRReviewEnv()
env3.reset("easy_001")

# Correct detection
r1 = env3.step(Action(type="mark_bug", file="auth.py", line=9, description="bad hash", severity="critical"))
# Correct with fix
env3_b = PRReviewEnv()
env3_b.reset("easy_001")
r2 = env3_b.step(Action(type="suggest_fix", file="auth.py", line=9, description="bad hash",
                         fix_patch='return hashlib.sha256(password.encode()).hexdigest()', severity="critical"))
check("suggest_fix rewards more than mark_bug", r2.reward.value > r1.reward.value,
      f"fix={r2.reward.value} vs mark={r1.reward.value}")
check("fix_reward component > 0 for suggest_fix", r2.reward.breakdown.fix_reward > 0)

# ── 7. File Checks ─────────────────────────────────────────────────────────
section("7. Required Files")
import os
base = os.path.dirname(os.path.abspath(__file__))
required = ["Dockerfile", "requirements.txt", "openenv.yaml", "README.md",
            "server.py", "inference.py", ".gitignore"]
for f in required:
    check(f"File exists: {f}", os.path.isfile(os.path.join(base, f)))

# Check README has HF frontmatter
with open(os.path.join(base, "README.md")) as f:
    readme = f.read()
check("README has HF frontmatter", readme.startswith("---"))
check("README has sdk: docker", "sdk: docker" in readme)
check("README has openenv tag", "openenv" in readme)
check("README has app_port: 7860", "app_port: 7860" in readme)

# Check openenv.yaml
import yaml
with open(os.path.join(base, "openenv.yaml")) as f:
    cfg = yaml.safe_load(f)
check("openenv.yaml has environment section", "environment" in cfg)
check("openenv.yaml has api section", "api" in cfg)
check("openenv.yaml has tasks section", "tasks" in cfg)
check("openenv.yaml has action_space", "action_space" in cfg)
check("openenv.yaml has observation_space", "observation_space" in cfg)
check("openenv.yaml has reward section", "reward" in cfg)
check("openenv.yaml has scoring section", "scoring" in cfg)

# ── 8. Server Import Test ──────────────────────────────────────────────────
section("8. Server Import Test")
try:
    from server import app
    check("FastAPI app imports", True)
    routes = [r.path for r in app.routes]
    check("/health endpoint exists", "/health" in routes)
    check("/reset endpoint exists", "/reset" in routes)
    check("/step endpoint exists", "/step" in routes)
    check("/state endpoint exists", "/state" in routes)
    check("/tasks endpoint exists", "/tasks" in routes)
except Exception as e:
    check("FastAPI app imports", False, str(e))

# ── Summary ─────────────────────────────────────────────────────────────────
section("SUMMARY")
if failures == 0:
    print("  🎉 ALL CHECKS PASSED — Ready for deployment!")
else:
    print(f"  ⚠️  {failures} check(s) FAILED — fix before deploying")
sys.exit(failures)
