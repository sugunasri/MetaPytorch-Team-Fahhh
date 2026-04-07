"""Inference script: LLM-driven PR review agent. Works with any OpenAI-compatible API.

Supported providers (set via env vars):
  Groq (free):    OPENAI_BASE_URL=https://api.groq.com/openai/v1  OPENAI_API_KEY=gsk_...  MODEL_NAME=llama-3.3-70b-versatile
  OpenAI:         OPENAI_API_KEY=sk-...  MODEL_NAME=gpt-4o-mini
  Together AI:    OPENAI_BASE_URL=https://api.together.xyz/v1  OPENAI_API_KEY=...  MODEL_NAME=meta-llama/Llama-3-70b-chat-hf
"""
import os
import json
import requests
from openai import OpenAI

API_BASE_URL = os.environ.get("API_BASE_URL", "http://localhost:7860")
MODEL_NAME = os.environ.get("MODEL_NAME", "llama-3.3-70b-versatile")

client = OpenAI(
    base_url=os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1"),
    api_key=os.environ.get("OPENAI_API_KEY", ""),
)

SYSTEM_PROMPT = """You are an expert code reviewer. You review pull requests and identify bugs.

You MUST respond with a single JSON object (no markdown, no extra text) matching one of:
- {"type":"mark_bug","file":"<filename>","line":<int>,"description":"<what's wrong>","severity":"<critical|high|medium|low|info>"}
- {"type":"suggest_fix","file":"<filename>","line":<int>,"description":"<what's wrong>","fix_patch":"<corrected code>","severity":"<critical|high|medium|low|info>"}
- {"type":"add_comment","description":"<general feedback>"}
- {"type":"finish_review"}

CRITICAL RULES:
1. NEVER report the same bug twice. Check "Your Actions So Far" before each action.
2. If a bug at a file:line was already reported, move on to find a DIFFERENT bug.
3. Look for ALL categories: security flaws, logic errors, race conditions, edge cases, off-by-one errors, performance issues.
4. Prefer suggest_fix over mark_bug when you can provide corrected code.
5. Set severity: critical (security/data loss), high (broken logic), medium (edge cases), low (style).
6. Call finish_review ONLY after finding all bugs. Do NOT finish early.

Respond with JSON only. No explanation outside the JSON."""


def build_user_prompt(obs: dict) -> str:
    parts = [f"# PR: {obs['pr_title']}\n**Difficulty:** {obs['difficulty']}\n{obs['pr_description']}\n"]
    for f in obs["files"]:
        parts.append(f"## File: {f['filename']} ({f['language']}, {f['line_count']} lines)\n```\n{f['full_content']}\n```\n**Diff:**\n```diff\n{f['diff']}\n```\n")
    if obs["prior_comments"]:
        parts.append("## Prior Review Comments:\n")
        for c in obs["prior_comments"]:
            loc = f" ({c['file']}:{c['line']})" if c.get("file") else ""
            parts.append(f"- **{c['author']}**{loc}: {c['body']}")
    if obs["agent_actions"]:
        parts.append(f"\n## YOUR PREVIOUS ACTIONS (DO NOT REPEAT THESE):\n")
        reported = []
        for a in obs["agent_actions"]:
            act = a["action"]
            loc = f" {act.get('file','')}:{act.get('line','')}" if act.get("file") else ""
            reward_note = "CORRECT" if a["reward"] > 0 else "WRONG/DUPLICATE"
            parts.append(f"- Step {a['step']}: {act['type']}{loc} - {reward_note} (reward={a['reward']})")
            if act.get("file") and act.get("line"):
                reported.append(f"{act['file']}:{act['line']}")
        if reported:
            parts.append(f"\nAlready reported locations: {', '.join(reported)}")
            parts.append("You MUST find a bug at a DIFFERENT file:line than the ones above.")
    parts.append(f"\n**Step {obs['step_count'] + 1}/{obs['max_steps']}** | Bugs found: {obs['bugs_found_count']}")
    parts.append("\nFind the NEXT unreported bug, or finish_review if you've found them all. JSON only:")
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
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end])
            except json.JSONDecodeError:
                pass
        return {"type": "add_comment", "description": text[:200]}


def call_llm(obs: dict) -> dict:
    resp = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(obs)},
        ],
        temperature=0.2,
        max_tokens=512,
    )
    return parse_action(resp.choices[0].message.content)


def run_task(task_id: str) -> dict:
    print(f"\n{'='*60}")
    print(f"[START] task={task_id}")

    r = requests.post(f"{API_BASE_URL}/reset", json={"task_id": task_id})
    r.raise_for_status()
    obs = r.json()

    step_count = 0
    info = {}
    seen_actions = set()

    while not obs.get("done", False):
        action = call_llm(obs)
        step_count += 1

        # Client-side dedup: if same file:line reported twice, force finish
        action_key = f"{action.get('file')}:{action.get('line')}:{action.get('type')}"
        if action_key in seen_actions and action.get("type") in ("mark_bug", "suggest_fix"):
            print(f"[STEP] task={task_id} step={step_count} DEDUP detected, forcing finish_review")
            action = {"type": "finish_review"}
        seen_actions.add(action_key)

        print(f"[STEP] task={task_id} step={step_count} action={json.dumps(action)}")

        r = requests.post(f"{API_BASE_URL}/step", json=action)
        r.raise_for_status()
        result = r.json()

        obs = result["observation"]
        reward = result["reward"]
        done = result["done"]
        info = result.get("info", {})

        print(f"[STEP] task={task_id} step={step_count} reward={reward['value']} done={done}")

        if done:
            if "grade" in info:
                g = info["grade"]
                print(f"[STEP] task={task_id} GRADE: final_score={g['final_score']} "
                      f"precision={g['precision']} recall={g['recall']} f1={g['f1']} "
                      f"fix_score={g['fix_score']} severity_acc={g['severity_accuracy']}")
            break

    print(f"[END] task={task_id}")
    return info.get("grade", {})


def main():
    task_ids = requests.get(f"{API_BASE_URL}/tasks").json()["tasks"]
    results = {}

    for task_id in task_ids:
        results[task_id] = run_task(task_id)

    print(f"\n{'='*60}")
    print("BASELINE RESULTS SUMMARY")
    print(f"{'='*60}")
    for task_id, g in results.items():
        if g:
            print(f"  {task_id}: score={g.get('final_score', 'N/A')} "
                  f"(P={g.get('precision','?')} R={g.get('recall','?')} F1={g.get('f1','?')})")
        else:
            print(f"  {task_id}: no grade returned")


if __name__ == "__main__":
    main()
