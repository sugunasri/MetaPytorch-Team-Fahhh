"""Baseline inference script for PR Review Environment.
Uses OpenAI client with API_BASE_URL, MODEL_NAME, HF_TOKEN.
Strict [START]/[STEP]/[END] log format.
"""
import os
import json
import textwrap
import requests
from typing import Optional, List
from openai import OpenAI

API_BASE_URL = os.getenv("API_BASE_URL")  # None means use OpenAI default
MODEL_NAME = os.getenv("MODEL_NAME") or "gpt-4o-mini"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") or os.getenv("HF_TOKEN") or ""
ENV_URL = os.getenv("ENV_URL") or "https://sugunasri-pr-review-env.hf.space"
BENCHMARK = os.getenv("PR_REVIEW_ENV_BENCHMARK", "pr_review_env")
MAX_STEPS = 40
TEMPERATURE = 0.2
MAX_TOKENS = 512
SUCCESS_SCORE_THRESHOLD = 0.1


def clamp_score(score: float) -> float:
    """Ensure score is strictly between 0 and 1 (exclusive)."""
    if score <= 0.0 or score >= 1.0:
        return min(0.999, max(0.001, score))
    return score

# Only pass base_url when using a non-OpenAI provider (e.g. Groq)
if API_BASE_URL:
    client = OpenAI(base_url=API_BASE_URL, api_key=OPENAI_API_KEY)
else:
    client = OpenAI(api_key=OPENAI_API_KEY)

SYSTEM_PROMPT = textwrap.dedent("""
    You are an expert code reviewer. You review pull requests and identify bugs.
    You MUST respond with a single JSON object (no markdown) matching one of:
    - {"type":"suggest_fix","file":"<filename>","line":<int>,"description":"<issue>","fix_patch":"<fix>","severity":"<critical|high|medium|low|info>"}
    - {"type":"mark_bug","file":"<filename>","line":<int>,"description":"<issue>","severity":"<critical|high|medium|low|info>"}
    - {"type":"add_comment","description":"<feedback>"}
    - {"type":"finish_review"}
    RULES:
    1. NEVER report the same bug twice, even at a different line number. If you already reported a bug in a function, do NOT report it again.
    2. Each action MUST target a DIFFERENT function/method in a DIFFERENT file than your previous actions.
    3. If your previous action got reward <= 0 (WRONG), move to a COMPLETELY DIFFERENT file and function.
    4. Look for: security flaws, logic errors, race conditions, edge cases, performance issues, cross-file issues.
    5. Prefer suggest_fix over mark_bug — it earns more reward. Always include fix_patch.
    6. Some files may be bug-free. Do not force bugs where none exist.
    7. Call finish_review when you cannot find any NEW bugs in DIFFERENT locations.
    Respond with JSON only.
""").strip()


def log_start(task: str, env: str, model: str) -> None:
    print(f"[START] task={task} env={env} model={model}", flush=True)


def log_step(step: int, action: str, reward: float, done: bool, error: Optional[str]) -> None:
    error_val = error if error else "null"
    done_val = str(done).lower()
    print(f"[STEP] step={step} action={action} reward={reward:.2f} done={done_val} error={error_val}", flush=True)


def log_end(success: bool, steps: int, score: float, rewards: List[float]) -> None:
    rewards_str = ",".join(f"{r:.2f}" for r in rewards)
    print(f"[END] success={str(success).lower()} steps={steps} score={score:.3f} rewards={rewards_str}", flush=True)


def build_user_prompt(obs: dict, step: int) -> str:
    parts = [f"# PR: {obs.get('pr_title','')}\nDifficulty: {obs.get('difficulty','')}\n{obs.get('pr_description','')}\n"]
    for f in obs.get("files", []):
        parts.append(f"## File: {f['filename']} ({f['language']}, {f['line_count']} lines)\n```\n{f['full_content']}\n```\n")
    if obs.get("prior_comments"):
        parts.append("## Prior Comments:\n")
        for c in obs["prior_comments"]:
            loc = f" ({c.get('file','')}:{c.get('line','')})" if c.get("file") else ""
            parts.append(f"- {c['author']}{loc}: {c['body']}")
    if obs.get("agent_actions"):
        parts.append(f"\n## YOUR PREVIOUS ACTIONS (DO NOT REPEAT):\n")
        reported = []
        for a in obs["agent_actions"]:
            act = a["action"]
            loc = f" {act.get('file','')}:{act.get('line','')}" if act.get("file") else ""
            rn = "CORRECT" if a["reward"] > 0 else "WRONG"
            parts.append(f"- Step {a['step']}: {act['type']}{loc} - {rn} (reward={a['reward']})")
            if act.get("file") and act.get("line"):
                reported.append(f"{act['file']}:{act['line']}")
        if reported:
            parts.append(f"\nAlready reported: {', '.join(reported)}. Find DIFFERENT bugs.")
    parts.append(f"\nStep {step}/{obs.get('max_steps',20)} | Bugs found: {obs.get('bugs_found_count',0)}")
    parts.append("Next action? JSON only:")
    return "\n".join(parts)


def parse_action(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        s, e = text.find("{"), text.rfind("}") + 1
        if s >= 0 and e > s:
            try:
                return json.loads(text[s:e])
            except json.JSONDecodeError:
                pass
        return {"type": "add_comment", "description": text[:200]}


def get_model_action(obs: dict, step: int) -> dict:
    import time
    for attempt in range(5):
        try:
            resp = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(obs, step)},
                ],
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                stream=False,
            )
            return parse_action(resp.choices[0].message.content or "")
        except Exception as exc:
            err_str = str(exc)
            if "429" in err_str or "rate" in err_str.lower() or "quota" in err_str.lower():
                wait = 15 * (attempt + 1)
                print(f"[DEBUG] Rate limited, waiting {wait}s (attempt {attempt+1}/5)", flush=True)
                time.sleep(wait)
            else:
                print(f"[DEBUG] Model request failed: {exc}", flush=True)
                return {"type": "finish_review"}
    print("[DEBUG] All retries exhausted", flush=True)
    return {"type": "finish_review"}


def run_task(task_id: str, seed: int) -> dict:
    log_start(task=task_id, env=BENCHMARK, model=MODEL_NAME)

    r = requests.post(f"{ENV_URL}/reset", json={"seed": seed})
    r.raise_for_status()
    resp = r.json()
    obs = resp.get("observation", resp)

    rewards = []
    seen = set()
    step = 0
    done = False
    score = 0.001
    consecutive_wrong = 0

    while not done and step < MAX_STEPS:
        step += 1
        action = get_model_action(obs, step)

        # Track original action type before dedup may change it
        original_type = action.get("type")

        # Dedup: treat any bug within ±10 lines of a previously reported bug on the same file as a duplicate
        if original_type in ("mark_bug", "suggest_fix") and action.get("file") and action.get("line"):
            dominated = False
            for sf, sl in seen:
                if sf == action["file"] and abs(sl - action["line"]) <= 10:
                    dominated = True
                    break
            if dominated:
                action = {"type": "finish_review"}
            else:
                seen.add((action["file"], action["line"]))

        action_str = json.dumps(action, separators=(",", ":"))

        try:
            r = requests.post(f"{ENV_URL}/step", json={"action": action})
            r.raise_for_status()
            result = r.json()

            obs = result.get("observation", result)
            reward = result.get("reward", obs.get("reward", 0.0))
            done = result.get("done", obs.get("done", False))
            rewards.append(reward)

            log_step(step=step, action=action_str, reward=reward, done=done, error=None)

            # Bail out after 3 consecutive wrong answers to avoid wasting steps
            if reward <= 0 and original_type in ("mark_bug", "suggest_fix"):
                consecutive_wrong += 1
            else:
                consecutive_wrong = 0
            if consecutive_wrong >= 3 and not done:
                # Force finish
                try:
                    r = requests.post(f"{ENV_URL}/step", json={"action": {"type": "finish_review"}})
                    r.raise_for_status()
                    result = r.json()
                    obs = result.get("observation", result)
                    fin_reward = result.get("reward", obs.get("reward", 0.0))
                    rewards.append(fin_reward)
                    done = True
                    step += 1
                    log_step(step=step, action='{"type":"finish_review"}', reward=fin_reward, done=True, error=None)
                    grade_info = obs.get("grade_info", {})
                    score = grade_info.get("final_score", 0.001)
                except Exception:
                    done = True

            if done:
                grade_info = obs.get("grade_info", {})
                score = grade_info.get("final_score", 0.001)
        except Exception as exc:
            rewards.append(0.0)
            log_step(step=step, action=action_str, reward=0.0, done=False, error=str(exc))

    score = clamp_score(score)
    success = score > SUCCESS_SCORE_THRESHOLD
    log_end(success=success, steps=step, score=score, rewards=rewards)
    return {"task_id": task_id, "score": score}


def main():
    task_configs = [
        ("easy_001", 0),
        ("medium_001", 1),
        ("hard_001", 2),
        ("very_hard_001", 3),
        ("extreme_001", 4),
    ]

    results = []
    for task_id, seed in task_configs:
        result = run_task(task_id, seed)
        results.append(result)

    print(f"\n{'='*60}", flush=True)
    print("BASELINE RESULTS SUMMARY", flush=True)
    print(f"{'='*60}", flush=True)
    for r in results:
        print(f"  {r['task_id']}: score={r['score']:.3f}", flush=True)


if __name__ == "__main__":
    main()
