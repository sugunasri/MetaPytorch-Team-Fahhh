---
title: PR Review Environment
emoji: 🔍
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 8000
tags:
  - openenv
pinned: false
---

# PR Review Environment (OpenEnv)

An RL-style environment where an AI agent reviews pull requests, identifies bugs, and suggests fixes. Full OpenEnv spec compliance with typed models, `step()`/`reset()`/`state()` API, dense rewards, and deterministic grading.

## Motivation

Code review is a real-world task every software team does daily. This environment benchmarks AI agents on their ability to find bugs, suggest fixes, and prioritize by severity across increasing difficulty levels.

## Observation Space

The agent receives: `task_id`, `difficulty`, `pr_title`, `pr_description`, `files` (with diffs and full content), `prior_comments`, `agent_actions` (history with rewards), `step_count`, `max_steps`, `bugs_found_count`, `done`.

## Action Space

| Action | Parameters | Description |
|--------|-----------|-------------|
| `mark_bug` | file, line, description, severity | Flag a bug |
| `suggest_fix` | file, line, description, fix_patch, severity | Flag bug + propose fix |
| `add_comment` | description | General feedback |
| `finish_review` | — | End review |

## Tasks

| ID | Difficulty | Files | Buggy / Clean | Total Lines | Bugs | Bug Density | Categories |
|----|-----------|-------|---------------|-------------|------|-------------|------------|
| `easy_001` | Easy | 2 | 1 / 1 | ~84 | 3 | ~1/28 | security, edge_case, logic |
| `medium_001` | Medium | 4 | 2 / 2 | ~181 | 5 | ~1/36 | logic, edge_case |
| `hard_001` | Hard | 6 | 3 / 2 + 1 JS | ~401 | 8 | ~1/50 | race_condition, performance, logic, edge_case, cross_file |
| `very_hard_001` | Very Hard | 8 | 4 / 3 + 1 YAML | ~509 | 10 | ~1/50 | security, error_handling, logic, edge_case |
| `extreme_001` | Extreme | 10 | 5 / 3 + 1 SQL + 1 TS | ~729 | 13 | ~1/56 | race_condition, security, logic, financial, data_integrity, cross_file, type_safety, error_handling |

## Reward Design

- Correct bug: +0.3 base + difficulty bonus
- Good fix: up to +0.3 (similarity-scaled)
- Correct severity: up to +0.1
- False positive: -0.2
- Missed bug on finish: -0.15 each
- Efficiency bonus: up to +0.15

Scoring: `0.35×F1 + 0.30×recall + 0.20×fix_quality + 0.15×severity_accuracy` → [0.0, 1.0]

## Baseline Scores (gpt-4o-mini via OpenAI)

_Run `python inference.py` to reproduce. Scores may vary slightly due to LLM non-determinism._

| Task | Score |
|------|-------|
| easy_001 | 0.568 |
| medium_001 | 0.338 |
| hard_001 | 0.423 |
| very_hard_001 | TBD |
| extreme_001 | TBD |

## Setup

```bash
pip install openenv-core[core]
cd server && uvicorn app:app --host 0.0.0.0 --port 8000
```

## Inference

```bash
export OPENAI_API_KEY=your-openai-api-key
export ENV_URL=https://sugunasri-pr-review-env.hf.space
python inference.py
```

Optionally override model/provider:

```bash
# Use a different model
export MODEL_NAME=gpt-4o

# Use Groq instead of OpenAI
export API_BASE_URL=https://api.groq.com/openai/v1
export MODEL_NAME=llama-3.3-70b-versatile
```

## Docker

```bash
cd server
docker build -t pr-review-env .
docker run -p 8000:8000 pr-review-env
```
