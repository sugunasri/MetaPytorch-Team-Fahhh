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

| ID | Difficulty | Files | Bugs | Categories |
|----|-----------|-------|------|------------|
| `easy_001` | Easy | 1 | 2 | security, edge_case |
| `medium_001` | Medium | 2 | 4 | logic, edge_case |
| `hard_001` | Hard | 3 | 5 | race_condition, performance, logic, edge_case |

## Reward Design

- Correct bug: +0.3 base + difficulty bonus
- Good fix: up to +0.3 (similarity-scaled)
- Correct severity: up to +0.1
- False positive: -0.2
- Missed bug on finish: -0.15 each
- Efficiency bonus: up to +0.15

Scoring: `0.35×F1 + 0.30×recall + 0.20×fix_quality + 0.15×severity_accuracy` → [0.0, 1.0]

## Baseline Scores (Llama 3.3 70B via Groq)

| Task | Score | Precision | Recall | F1 |
|------|-------|-----------|--------|----|
| easy_001 | 0.667 | 0.20 | 1.00 | 0.333 |
| medium_001 | 0.746 | 0.50 | 1.00 | 0.667 |
| hard_001 | 0.619 | 0.29 | 0.80 | 0.421 |

## Setup

```bash
pip install openenv-core[core]
cd server && uvicorn app:app --host 0.0.0.0 --port 8000
```

## Inference

```bash
export API_BASE_URL=https://api.groq.com/openai/v1
export MODEL_NAME=llama-3.3-70b-versatile
export HF_TOKEN=your-api-key
export ENV_URL=https://sugunasri-pr-review-env.hf.space
python inference.py
```

## Docker

```bash
cd server
docker build -t pr-review-env .
docker run -p 8000:8000 pr-review-env
```
