"""Baseline inference script for PR Review Environment.

Uses OpenAI client with API_BASE_URL, MODEL_NAME, HF_TOKEN as required.
Emits strict [START], [STEP], [END] structured logs.
"""
import os
import json
import textwrap
import requests
from typing import Optional, List
from openai import OpenAI

API_BASE_URL = os.getenv("API_BASE_URL") or "https://api.groq.com/openai/v1"
MODEL_NAME = os.getenv("MODEL_NAME") or "llama-3.3-70b-versatile"
HF_TOKEN = os.getenv("HF_TOKEN") or ""
ENV_URL = os.getenv("ENV_URL") or "https://sugunasri-pr-review-env.hf.space"
TASK_NAME = os.getenv("PR_REVIEW_ENV_TASK", "easy_001")
BENCHMARK = os.getenv("PR_REVIEW_ENV_BENCHMARK", "pr_review_env")
MAX_STEPS = 25
TEMPERATURE = 0.2
MAX_TOKENS = 512

client = OpenAI(base_url=API_BASE_URL, api_key=HF_TOKEN)

SYSTEM_PROMPT = textwrap.dedent("""
    You are an expert code reviewer. You review pull requests and identify bugs.
    You MUST respond with a single JSON object (no markdown) matching one of:
    - {"type":"mark_bug","file":"<filename>","line":<int>,"description":"<what's wrong>","severity":"<critical|high|medium|low|info>"}
    - {"type":"suggest_fix","file":"<filename>","line":<int>,"description":"<what's wrong>","fix_patch":"<corrected code>","severity":"<critical|high|medium|low|info>"}
    - {"type":"add_comment","description":"<general feedback>"}
    - {"type":"finish_review"}
    RULES:
    1. NEVER report the same bug twice. Check your previous actions.
    2. Look for: security flaws, logic errors, race conditions, edge cases, performance issues.
    3. Prefer suggest_fix over mark_bug. Set severity accurately.
    4. Call finish_review only after finding all bugs.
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


def build_user_prompt(obs: dict) -> str:
    parts = [f"# PR: {obs['pr_title']}\nDifficulty: {obs['difficulty']}\n{obs['pr_description']}\n"]
    for f in obs["files"]:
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
    parts.append(f"\nStep {obs['step_count'] + 1}/{obs['max_steps']} | Bugs found: {obs['bugs_found_count']}")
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


def get_model_action(obs: dict) -> dict:
    try:
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(obs)},
            ],
            temperature=TEMPERATURE,
            max_tokens=MAX_TOKENS,
            stream=False,
        )
        return parse_action(resp.choices[0].message.content or "")
    except Exception as exc:
        print(f"[DEBUG] Model request failed: {exc}", flush=True)
        return {"type": "finish_review"}


def run_task(task_id: str) -> dict:
    log_start(task=task_id, env=BENCHMARK, model=MODEL_NAME)

    r = requests.post(f"{ENV_URL}/reset", json={"task_id": task_id})
    r.raise_for_status()
    obs = r.json()

    rewards = []
    seen = set()
    step = 0
    done = False
    info = {}

    while not done and step < MAX_STEPS:
        action = get_model_action(obs)

        # Dedup
        akey = f"{action.get('file')}:{action.get('line')}:{action.get('type')}"
        if akey in seen and action.get("type") in ("mark_bug", "suggest_fix"):
            action = {"type": "finish_review"}
        seen.add(akey)

        step += 1
        action_str = json.dumps(action, separators=(",", ":"))

        try:
            r = requests.post(f"{ENV_URL}/step", json=action)
            r.raise_for_status()
            result = r.json()

            obs_data = result.get("observation", result)
            reward = obs_data.get("reward", 0.0)
            done = obs_data.get("done", False)
            info = obs_data.get("metadata", {})
            obs = obs_data
            rewards.append(reward)

            log_step(step=step, action=action_str, reward=reward, done=done, error=None)
        except Exception as exc:
            rewards.append(0.0)
            log_step(step=step, action=action_str, reward=0.0, done=False, error=str(exc))

    grade = info.get("grade", {})
    score = grade.get("final_score", 0.0)
    success = score > 0.1

    log_end(success=success, steps=step, score=score, rewards=rewards)
    return grade


def main():
    # Get available tasks
    try:
        task_ids = requests.get(f"{ENV_URL}/tasks").json().get("tasks", ["easy_001", "medium_001", "hard_001"])
    except Exception:
        task_ids = ["easy_001", "medium_001", "hard_001"]

    results = {}
    for tid in task_ids:
        results[tid] = run_task(tid)

    print(f"\n{'='*60}", flush=True)
    print("BASELINE RESULTS SUMMARY", flush=True)
    print(f"{'='*60}", flush=True)
    for tid, g in results.items():
        if g:
            print(f"  {tid}: score={g.get('final_score','N/A')} (P={g.get('precision','?')} R={g.get('recall','?')} F1={g.get('f1','?')})", flush=True)
        else:
            print(f"  {tid}: no grade", flush=True)


if __name__ == "__main__":
    main()
