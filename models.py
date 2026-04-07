"""Data models for the PR Review Environment using OpenEnv base types."""
from __future__ import annotations
from typing import Optional
from pydantic import Field
from openenv.core.env_server.types import Action, Observation


class PRReviewAction(Action):
    """Action the agent takes during PR review."""
    type: str = Field(..., description="mark_bug|suggest_fix|add_comment|finish_review")
    file: Optional[str] = Field(None, description="Target filename")
    line: Optional[int] = Field(None, description="Target line number")
    description: Optional[str] = Field(None, description="Bug description or comment")
    fix_patch: Optional[str] = Field(None, description="Suggested fix code")
    severity: Optional[str] = Field(None, description="critical|high|medium|low|info")


class PRReviewObservation(Observation):
    """What the agent observes about the PR."""
    task_id: str = Field(default="", description="Current task ID")
    difficulty: str = Field(default="easy", description="Task difficulty")
    pr_title: str = Field(default="", description="PR title")
    pr_description: str = Field(default="", description="PR description")
    files: list = Field(default_factory=list, description="List of file diffs")
    prior_comments: list = Field(default_factory=list, description="Prior review comments")
    agent_actions: list = Field(default_factory=list, description="Actions taken so far")
    step_count: int = Field(default=0, description="Current step")
    max_steps: int = Field(default=20, description="Max steps allowed")
    bugs_found_count: int = Field(default=0, description="Bugs reported so far")
    grade_info: dict = Field(default_factory=dict, description="Grading results when episode ends")
