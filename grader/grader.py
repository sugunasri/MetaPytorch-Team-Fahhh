"""Grader: compares agent actions against ground-truth bug annotations."""
from __future__ import annotations
from difflib import SequenceMatcher
from environment.schemas import Action, BugAnnotation, GradeResult, SEVERITY_ORDER

LINE_TOLERANCE = 3

_SEV_LEVELS = ["critical", "high", "medium", "low", "info"]


def _bug_matches(action: Action, bug: BugAnnotation) -> bool:
    if action.file is None or action.line is None:
        return False
    if action.file != bug.file:
        return False
    return abs(action.line - bug.line) <= LINE_TOLERANCE


def _fix_similarity(action: Action, bug: BugAnnotation) -> float:
    if bug.fix is None:
        return 0.0
    candidate = action.fix_patch or action.description or ""
    if not candidate:
        return 0.0
    return SequenceMatcher(None, candidate.lower(), bug.fix.lower()).ratio()


def _severity_match_score(action: Action, bug: BugAnnotation) -> float:
    if action.severity is None:
        return 0.25
    try:
        a_idx = _SEV_LEVELS.index(action.severity)
        b_idx = _SEV_LEVELS.index(bug.severity)
    except ValueError:
        return 0.0
    diff = abs(a_idx - b_idx)
    if diff == 0:
        return 1.0
    if diff == 1:
        return 0.5
    return 0.0


def grade(actions: list[Action], ground_truth: list[BugAnnotation]) -> GradeResult:
    bug_actions = [a for a in actions if a.type in ("mark_bug", "suggest_fix")]

    if not ground_truth:
        return GradeResult(precision=1.0, recall=1.0, f1=1.0, fix_score=1.0,
                           severity_accuracy=1.0, final_score=1.0, details={})

    matched_bugs: set[int] = set()
    true_positives = 0
    fix_scores: list[float] = []
    severity_scores: list[float] = []

    for action in bug_actions:
        best_idx, best_sim = -1, -1.0
        for idx, bug in enumerate(ground_truth):
            if idx in matched_bugs:
                continue
            if _bug_matches(action, bug):
                sim = _fix_similarity(action, bug) if action.type == "suggest_fix" else 0.5
                if sim > best_sim:
                    best_idx, best_sim = idx, sim
        if best_idx >= 0:
            matched_bugs.add(best_idx)
            true_positives += 1
            fix_scores.append(best_sim)
            severity_scores.append(_severity_match_score(action, ground_truth[best_idx]))

    fp = len(bug_actions) - true_positives
    missed = len(ground_truth) - true_positives

    precision = true_positives / len(bug_actions) if bug_actions else 0.0
    recall = true_positives / len(ground_truth)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fix_score = sum(fix_scores) / len(fix_scores) if fix_scores else 0.0
    severity_accuracy = sum(severity_scores) / len(severity_scores) if severity_scores else 0.0

    final_score = 0.35 * f1 + 0.30 * recall + 0.20 * fix_score + 0.15 * severity_accuracy
    final_score = round(min(1.0, max(0.0, final_score)), 4)

    return GradeResult(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        fix_score=round(fix_score, 4),
        severity_accuracy=round(severity_accuracy, 4),
        final_score=final_score,
        details={
            "true_positives": true_positives,
            "false_positives": fp,
            "missed_bugs": missed,
            "total_ground_truth": len(ground_truth),
            "total_agent_bugs": len(bug_actions),
        },
    )
