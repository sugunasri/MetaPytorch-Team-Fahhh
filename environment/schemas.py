"""OpenEnv-compliant typed schemas for the PR Review Environment."""
from __future__ import annotations
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ── Enums ───────────────────────────────────────────────────────────────────

class ActionType(str, Enum):
    MARK_BUG = "mark_bug"
    SUGGEST_FIX = "suggest_fix"
    ADD_COMMENT = "add_comment"
    REQUEST_CONTEXT = "request_context"
    FINISH_REVIEW = "finish_review"


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


SEVERITY_ORDER = {
    Severity.CRITICAL: 4,
    Severity.HIGH: 3,
    Severity.MEDIUM: 2,
    Severity.LOW: 1,
    Severity.INFO: 0,
}


# ── Data Models ─────────────────────────────────────────────────────────────

class FileDiff(BaseModel):
    filename: str
    language: str
    diff: str
    full_content: str
    line_count: int


class PriorComment(BaseModel):
    author: str
    body: str
    file: Optional[str] = None
    line: Optional[int] = None


# ── Action (agent input) ───────────────────────────────────────────────────

class Action(BaseModel):
    type: ActionType
    file: Optional[str] = None
    line: Optional[int] = None
    description: Optional[str] = None
    fix_patch: Optional[str] = None
    severity: Optional[Severity] = None

    class Config:
        use_enum_values = True


# ── Observation (agent sees this) ──────────────────────────────────────────

class AgentActionRecord(BaseModel):
    step: int
    action: Action
    reward: float
    cumulative_reward: float


class Observation(BaseModel):
    task_id: str
    difficulty: str
    pr_title: str
    pr_description: str
    files: list[FileDiff]
    prior_comments: list[PriorComment]
    agent_actions: list[AgentActionRecord]
    step_count: int
    max_steps: int
    done: bool
    bugs_found_count: int = 0
    comments_made_count: int = 0
    time_remaining_pct: float = 1.0


# ── Reward (returned each step) ────────────────────────────────────────────

class RewardBreakdown(BaseModel):
    detection_reward: float = 0.0
    fix_reward: float = 0.0
    severity_reward: float = 0.0
    novelty_reward: float = 0.0
    penalty: float = 0.0
    efficiency_bonus: float = 0.0


class Reward(BaseModel):
    value: float
    breakdown: RewardBreakdown
    message: str


# ── Step result ─────────────────────────────────────────────────────────────

class StepResult(BaseModel):
    observation: Observation
    reward: Reward
    done: bool
    info: dict


# ── Ground truth & grading ──────────────────────────────────────────────────

class BugAnnotation(BaseModel):
    file: str
    line: int
    description: str
    severity: Severity = Severity.MEDIUM
    category: str = "logic"
    fix: Optional[str] = None
    difficulty: float = 0.5

    class Config:
        use_enum_values = True


class TaskDefinition(BaseModel):
    task_id: str
    difficulty: str
    pr_title: str
    pr_description: str
    files: list[FileDiff]
    prior_comments: list[PriorComment]
    ground_truth_bugs: list[BugAnnotation]
    max_steps: int = 20
    time_limit_seconds: int = 600


class GradeResult(BaseModel):
    precision: float
    recall: float
    f1: float
    fix_score: float
    severity_accuracy: float
    final_score: float
    details: dict = {}
