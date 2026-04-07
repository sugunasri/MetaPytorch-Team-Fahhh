---
title: PR Review Environment
emoji: 🔍
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
tags:
  - openenv
pinned: false
---

# PR Review Environment (OpenEnv-Compliant)

An RL-style environment where an AI agent reviews pull requests, identifies bugs, and suggests fixes. Implements the full OpenEnv spec: typed Pydantic models, `reset()`/`step(action)`/`state()` API, dense reward signals, and deterministic grading.

## Motivation

Code review is a real-world task that every software team performs daily. Automating it requires an agent that can:
- Parse code diffs and understand context
- Identify bugs across multiple categories (security, logic, performance, concurrency)
- Suggest concrete fixes
- Prioritize findings by severity
- Work efficiently within step/time budgets

This environment provides a standardized, graded benchmark for training and evaluating such agents.

## Observation Space

| Field | Type | Description |
|-------|------|-------------|
| `task_id` | string | Current task identifier |
| `difficulty` | string | easy / medium / hard |
| `pr_title` | string | Pull request title |
| `pr_description` | string | Pull request description |
| `files` | list[FileDiff] | Code diffs with `filename`, `language`, `diff`, `full_content`, `line_count` |
| `prior_comments` | list[PriorComment] | Existing review comments with `author`, `body`, optional `file`/`line` |
| `agent_actions` | list[AgentActionRecord] | Actions taken so far with `step`, `action`, `reward`, `cumulative_reward` |
| `step_count` | int | Current step number |
| `max_steps` | int | Maximum steps allowed |
| `done` | bool | Whether episode is complete |
| `bugs_found_count` | int | Number of bugs reported so far |
| `comments_made_count` | int | Number of comments made |
| `time_remaining_pct` | float | Fraction of time budget remaining (0.0–1.0) |

## Action Space

| Action | Parameters | Description |
|--------|-----------|-------------|
| `mark_bug` | file, line, description, severity | Flag a bug at a specific location |
| `suggest_fix` | file, line, description, fix_patch, severity | Flag a bug and propose a fix |
| `add_comment` | description | Leave general feedback |
| `request_context` | file, line | Ask for more context around a line |
| `finish_review` | — | End the review |

Severity levels: `critical`, `high`, `medium`, `low`, `info`

## Reward Design

Dense reward signal with per-step feedback:

| Event | Reward | Signal Type |
|-------|--------|-------------|
| Correct bug detection | +0.3 | Detection |
| Good fix suggestion | +0.0 to +0.3 (similarity-scaled) | Fix quality |
| Correct severity | +0.0 to +0.1 | Severity accuracy |
| Hard bug bonus | +0.0 to +0.1 (difficulty-scaled) | Novelty |
| False positive | −0.2 | Penalty |
| Missed bug (on finish) | −0.15 per bug | Penalty |
| Efficiency bonus (finish) | +0.0 to +0.15 | Efficiency |
| General comment | +0.05 | Engagement |
| Context request (first) | +0.02 | Exploration |
| Context request (duplicate) | −0.05 | Penalty |

## Scoring (Grading)

Final score: `0.35 × F1 + 0.30 × recall + 0.20 × fix_quality + 0.15 × severity_accuracy` → [0.0, 1.0]

## Tasks

| ID | Difficulty | Files | Bugs | Categories | Description |
|----|-----------|-------|------|------------|-------------|
| `easy_001` | Easy | 1 | 2 | security, edge_case | Auth endpoint: MD5/SHA-256 mismatch, KeyError |
| `medium_001` | Medium | 2 | 4 | logic, edge_case | Shopping cart: inverted filter, double discount, no validation, KeyError |
| `hard_001` | Hard | 3 | 5 | race_condition, performance, logic, edge_case | Task queue: unprotected state, unbounded threads, off-by-one, silent exceptions |

## Setup

```bash
pip install -r requirements.txt
python server.py
```

## API Endpoints

```
GET  /health  → {"status": "ok"}
GET  /tasks   → {"tasks": ["easy_001", "medium_001", "hard_001"]}
POST /reset   → {"task_id": "easy_001"} → Observation
POST /step    → Action → StepResult {observation, reward, done, info}
GET  /state   → Observation
```

## Inference

```bash
export API_BASE_URL=http://localhost:7860
export MODEL_NAME=gpt-4o-mini
export OPENAI_API_KEY=your-key
python inference.py
```

## Docker

```bash
docker build -t pr-review-env .
docker run -p 7860:7860 pr-review-env
```

## Project Structure

```
├── environment/
│   ├── schemas.py          # OpenEnv Pydantic models
│   └── env.py              # Core environment (reset/step/state + dense reward)
├── tasks/
│   └── task_definitions.py # 3 tasks with ground-truth annotations
├── grader/
│   └── grader.py           # Deterministic grading
├── server.py               # FastAPI server
├── inference.py             # LLM baseline inference
├── openenv.yaml            # OpenEnv configuration
├── Dockerfile
└── requirements.txt
```
