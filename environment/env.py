"""Core PR Review Environment with reset/step/state and dense reward shaping."""
from __future__ import annotations
import time
from environment.schemas import (
    Action, ActionType, Observation, Reward, RewardBreakdown,
    StepResult, AgentActionRecord, Severity, SEVERITY_ORDER,
)
from tasks.task_definitions import get_task, TaskDefinition
from grader.grader import grade, _bug_matches, _fix_similarity, _severity_match_score


class PRReviewEnv:
    def __init__(self):
        self._task: TaskDefinition | None = None
        self._obs: Observation | None = None
        self._matched_bugs: set[int] = set()
        self._cumulative_reward: float = 0.0
        self._start_time: float = 0.0
        self._context_requests: set[str] = set()

    def reset(self, task_id: str) -> Observation:
        self._task = get_task(task_id)
        self._matched_bugs = set()
        self._cumulative_reward = 0.0
        self._start_time = time.time()
        self._context_requests = set()
        self._obs = Observation(
            task_id=task_id,
            difficulty=self._task.difficulty,
            pr_title=self._task.pr_title,
            pr_description=self._task.pr_description,
            files=self._task.files,
            prior_comments=self._task.prior_comments,
            agent_actions=[],
            step_count=0,
            max_steps=self._task.max_steps,
            done=False,
            bugs_found_count=0,
            comments_made_count=0,
            time_remaining_pct=1.0,
        )
        return self._obs

    def state(self) -> Observation:
        if self._obs is None:
            raise RuntimeError("Environment not initialized. Call reset() first.")
        return self._obs

    def step(self, action: Action) -> StepResult:
        if self._obs is None:
            raise RuntimeError("Call reset() first.")
        if self._obs.done:
            raise RuntimeError("Episode is done. Call reset().")

        reward_obj = self._compute_reward(action)
        self._cumulative_reward += reward_obj.value

        self._obs.step_count += 1
        self._obs.agent_actions.append(
            AgentActionRecord(
                step=self._obs.step_count,
                action=action,
                reward=reward_obj.value,
                cumulative_reward=round(self._cumulative_reward, 4),
            )
        )

        # Update counters
        if action.type in (ActionType.MARK_BUG, ActionType.SUGGEST_FIX):
            self._obs.bugs_found_count += 1
        if action.type == ActionType.ADD_COMMENT:
            self._obs.comments_made_count += 1

        # Update time remaining
        elapsed = time.time() - self._start_time
        self._obs.time_remaining_pct = round(
            max(0.0, 1.0 - elapsed / self._task.time_limit_seconds), 4
        )

        done = (
            action.type == ActionType.FINISH_REVIEW
            or self._obs.step_count >= self._obs.max_steps
            or self._obs.time_remaining_pct <= 0.0
        )
        self._obs.done = done

        info: dict = {"action_type": action.type}
        if done:
            all_actions = [r.action for r in self._obs.agent_actions]
            grade_result = grade(all_actions, self._task.ground_truth_bugs)
            info["grade"] = grade_result.model_dump()
            info["cumulative_reward"] = round(self._cumulative_reward, 4)

        return StepResult(
            observation=self._obs,
            reward=reward_obj,
            done=done,
            info=info,
        )

    def _compute_reward(self, action: Action) -> Reward:
        gt = self._task.ground_truth_bugs
        bd = RewardBreakdown()

        if action.type == ActionType.ADD_COMMENT:
            bd.detection_reward = 0.05
            return Reward(value=0.05, breakdown=bd, message="Comment noted.")

        if action.type == ActionType.REQUEST_CONTEXT:
            key = f"{action.file}:{action.line}"
            if key in self._context_requests:
                bd.penalty = -0.05
                return Reward(value=-0.05, breakdown=bd, message="Duplicate context request.")
            self._context_requests.add(key)
            bd.novelty_reward = 0.02
            return Reward(value=0.02, breakdown=bd, message="Context request noted.")

        if action.type == ActionType.FINISH_REVIEW:
            missed = len(gt) - len(self._matched_bugs)
            bd.penalty = -0.15 * missed
            # Efficiency bonus: finishing with fewer steps
            steps_used_pct = self._obs.step_count / self._obs.max_steps
            bd.efficiency_bonus = round(max(0, 0.15 * (1 - steps_used_pct)), 4)
            total = round(bd.penalty + bd.efficiency_bonus, 4)
            msg = f"Review complete. Missed {missed} bug(s). Efficiency bonus: {bd.efficiency_bonus}"
            return Reward(value=total, breakdown=bd, message=msg)

        # mark_bug or suggest_fix
        if action.type in (ActionType.MARK_BUG, ActionType.SUGGEST_FIX):
            best_idx, best_det, best_fix, best_sev = -1, 0.0, 0.0, 0.0
            for idx, bug in enumerate(gt):
                if idx in self._matched_bugs:
                    continue
                if _bug_matches(action, bug):
                    det = 0.3
                    fix = 0.0
                    if action.type == ActionType.SUGGEST_FIX:
                        fix = round(0.3 * _fix_similarity(action, bug), 4)
                    sev = round(0.1 * _severity_match_score(action, bug), 4)
                    # Bonus for harder bugs
                    difficulty_bonus = round(0.1 * bug.difficulty, 4)
                    total_candidate = det + fix + sev + difficulty_bonus
                    if total_candidate > (best_det + best_fix + best_sev):
                        best_idx = idx
                        best_det = det + difficulty_bonus
                        best_fix = fix
                        best_sev = sev

            if best_idx >= 0:
                self._matched_bugs.add(best_idx)
                bd.detection_reward = best_det
                bd.fix_reward = best_fix
                bd.severity_reward = best_sev
                total = round(best_det + best_fix + best_sev, 4)
                return Reward(value=total, breakdown=bd,
                              message=f"Correct bug found in {action.file}:{action.line}")

            # False positive
            bd.penalty = -0.2
            return Reward(value=-0.2, breakdown=bd,
                          message=f"No matching bug at {action.file}:{action.line}")

        return Reward(value=0.0, breakdown=bd, message="Unknown action.")
