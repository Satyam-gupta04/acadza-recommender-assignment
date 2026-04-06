"""
recommender.py
Builds a step-by-step DOST plan for a student based on their analysis.

Decision logic:
  1. Pull weaknesses + behavioral flags from analyzer output
  2. For each weak chapter, pick the right DOST type using signal rules
  3. Attach real question IDs from question_bank matching chapter + difficulty
  4. Order steps: foundation first (formula/concept) → practice → speed/simulation
"""

import re
from collections import defaultdict
from analyzer import analyze_student
from data_loader import load_all


def _normalise_topic(name: str) -> str:
    return name.lower().replace(" ", "_").replace("-", "_")


def _topic_matches_chapter(q_topic: str, chapter: str) -> bool:
    """
    Returns True if the question's topic field loosely matches the chapter name.
    e.g.  q_topic="kinematics"  chapter="Kinematics"  → True
          q_topic="projectile_motion"  chapter="Kinematics"  → True (substring)
    """
    q_norm  = _normalise_topic(q_topic)
    ch_norm = _normalise_topic(chapter)

    if q_norm == ch_norm:
        return True

    if ch_norm in q_norm or q_norm in ch_norm:
        return True
    return False


def _diff_label(q: dict) -> str:
    d = q.get("difficulty", 3)
    try:
        d = float(d)
    except (TypeError, ValueError):
        return "medium"
    if d <= 2:
        return "easy"
    if d <= 3:
        return "medium"
    return "hard"


def _filter_questions(questions: list[dict], chapter: str,
                       difficulty: str = "easy",
                       q_type: str | None = None,
                       limit: int = 5) -> list[str]:
    """
    Return up to `limit` question IDs matching chapter + difficulty (+ optional type).
    Falls back to any difficulty if not enough questions found.
    """
    def matches(q):
        if not _topic_matches_chapter(q.get("topic", ""), chapter):
            return False
        if q_type and q.get("questionType") != q_type:
            return False
        return True

    pool = [q for q in questions if matches(q)]


    by_diff = [q for q in pool if _diff_label(q) == difficulty]
    if len(by_diff) >= limit:
        return [q["_id"] for q in by_diff[:limit]]


    return [q["_id"] for q in pool[:limit]]


def _pick_dost(chapter: str, ch_info: dict, flags: list[str],
               sessions: int) -> list[tuple]:
    """
    Returns an ordered list of (dost_type, difficulty, reasoning) tuples
    representing the recommended steps for this chapter.
    Callers convert these into full step dicts.
    """
    acc       = ch_info.get("avg_accuracy") or 0
    skip_rt   = ch_info.get("skip_rate", 0)
    avg_time  = ch_info.get("avg_time_per_q_sec") or 0
    comp_rt   = ch_info.get("completion_rate", 1)
    trend     = ch_info.get("trend", "stable")
    attempts  = ch_info.get("attempts", 0)

    slow_flag      = any("slow on" in f and chapter in f for f in flags)
    high_skip_flag = any("high skip" in f and chapter in f for f in flags)

    steps = []


    if attempts <= 1 or acc < 30:
        steps.append(("formula",
                       None,
                       f"Accuracy of {acc}% in {chapter} indicates weak foundation. "
                       f"Start with formula revision before attempting problems."))
        steps.append(("concept",
                       None,
                       f"After formula review, strengthen conceptual understanding of {chapter}."))
        steps.append(("practiceAssignment",
                       "easy",
                       f"Reinforce concepts with easy practice problems in {chapter}."))
        return steps


    if acc < 50 and high_skip_flag:
        steps.append(("concept",
                       None,
                       f"High skip rate ({round(skip_rt*100)}%) in {chapter} suggests "
                       f"uncertainty. Review theory before practising."))
        steps.append(("pickingPower",
                       None,
                       f"Practice MCQ elimination in {chapter} to reduce blind skipping."))
        steps.append(("practiceAssignment",
                       "easy",
                       f"Build confidence with untimed easy problems in {chapter}."))
        return steps


    if acc < 50:
        steps.append(("practiceAssignment",
                       "easy",
                       f"Accuracy is {acc}% in {chapter}. Focused easy assignment "
                       f"to solidify basics."))
        if trend == "declining":
            steps.append(("revision",
                           None,
                           f"Declining trend in {chapter}. Multi-day revision plan "
                           f"to consolidate learning."))
        return steps


    if 50 <= acc < 70 and (slow_flag or avg_time > 150):
        steps.append(("clickingPower",
                       None,
                       f"Accuracy is acceptable at {acc}% but avg time "
                       f"({round(avg_time)}s/q) is high in {chapter}. Speed drill needed."))
        steps.append(("practiceAssignment",
                       "medium",
                       f"Medium difficulty assignment to push accuracy higher in {chapter}."))
        return steps


    if 50 <= acc < 70 and trend == "declining":
        steps.append(("revision",
                       None,
                       f"Accuracy in {chapter} is {acc}% but declining. "
                       f"Structured revision to stop the slide."))
        steps.append(("practiceAssignment",
                       "medium",
                       f"Follow up revision with medium-difficulty practice."))
        return steps


    if acc >= 70 and (slow_flag or avg_time > 150):
        steps.append(("speedRace",
                       None,
                       f"Strong accuracy ({acc}%) in {chapter} but speed is low "
                       f"({round(avg_time)}s/q). Competitive speed race to sharpen response time."))
        return steps


    if acc >= 70:
        steps.append(("practiceTest",
                       "medium",
                       f"Strong chapter ({acc}% accuracy). Full mock test to "
                       f"simulate exam pressure on {chapter}."))
        return steps


    steps.append(("practiceAssignment",
                   "easy",
                   f"General practice assignment for {chapter}."))
    return steps



def _build_params(dost_type: str, difficulty: str | None,
                  dost_config: dict) -> dict:
    """Fill in DOST params from dost_config, overriding difficulty if given."""
    config = dost_config.get(dost_type, {})
    raw_params = config.get("params", {})

    params = {}
    for key, spec in raw_params.items():
        params[key] = spec.get("default")

    if difficulty and "difficulty" in params:
        params["difficulty"] = difficulty

    return params


_MESSAGES = {
    "formula":            "Let's lock in your {chapter} formulas first — this makes everything easier.",
    "concept":            "Time to build a strong mental model of {chapter}. Theory now saves time later.",
    "practiceAssignment": "Here's a focused {difficulty} assignment on {chapter} — no timer, just accuracy.",
    "revision":           "Let's do a structured {chapter} revision over the next few days to consolidate your learning.",
    "clickingPower":      "Speed drill time! 10 quick {chapter} questions — trust your instincts.",
    "pickingPower":       "Let's sharpen your elimination skills on {chapter} MCQs — stop guessing, start eliminating.",
    "speedRace":          "Race against a bot on {chapter}. You know this material — now prove it under pressure.",
    "practiceTest":       "You're ready for a full mock test on {chapter}. Treat it like the real exam.",
}

def _student_message(dost_type: str, chapter: str, difficulty: str | None) -> str:
    template = _MESSAGES.get(dost_type, "Practice {chapter} with this activity.")
    return template.format(chapter=chapter, difficulty=difficulty or "")


def recommend_for_student(student: dict,
                           questions: list[dict],
                           dost_config: dict) -> dict:
    """
    Build a full step-by-step recommendation plan for one student.
    """
    analysis  = analyze_student(student)
    sid       = analysis["student_id"]
    flags     = analysis["behavioral_flags"]
    sessions  = analysis["sessions_analyzed"]
    breakdown = analysis["chapter_breakdown"]
    weaknesses = analysis["weaknesses"]

    priority_chapters = []

    
    weak_sorted = sorted(
        weaknesses,
        key=lambda c: breakdown[c].get("avg_accuracy") or 0
    )
    priority_chapters.extend(weak_sorted)

    
    for ch in analysis.get("chapters_need_data", []):
        if ch not in priority_chapters:
            priority_chapters.append(ch)

    
    for ch in analysis["strengths"]:
        if breakdown[ch].get("trend") == "declining" and ch not in priority_chapters:
            priority_chapters.append(ch)

    
    priority_chapters = priority_chapters[:5]

    plan = []
    step_num = 1

    for chapter in priority_chapters:
        ch_info = breakdown.get(chapter, {})
        dost_steps = _pick_dost(chapter, ch_info, flags, sessions)

        for dost_type, difficulty, reasoning in dost_steps:
            
            q_type = None
            if dost_type in ("pickingPower",):
                q_type = "mcq"
            elif dost_type in ("clickingPower", "speedRace"):
                q_type = "scq"

            question_ids = _filter_questions(
                questions, chapter,
                difficulty=difficulty or "easy",
                q_type=q_type,
                limit=5
            )

            params = _build_params(dost_type, difficulty, dost_config)
            message = _student_message(dost_type, chapter, difficulty)

            plan.append({
                "step":             step_num,
                "dost_type":        dost_type,
                "chapter":          chapter,
                "subject":          list(ch_info.get("subjects", ["Unknown"]))[0] if ch_info.get("subjects") else "Unknown",
                "params":           params,
                "question_ids":     question_ids,
                "reasoning":        reasoning,
                "message_to_student": message,
            })
            step_num += 1

    return {
        "student_id":         sid,
        "sessions_analyzed":  sessions,
        "overall_accuracy":   analysis["overall_accuracy"],
        "overall_trend":      analysis["overall_trend"],
        "focus_chapters":     priority_chapters,
        "total_steps":        len(plan),
        "plan":               plan,
    }


def recommend_all_students(students: list[dict],
                            questions: list[dict],
                            dost_config: dict) -> dict[str, dict]:
    return {
        s["student_id"]: recommend_for_student(s, questions, dost_config)
        for s in students
    }


if __name__ == "__main__":
    import json

    students, questions, dost_config = load_all()
    results = recommend_all_students(students, questions, dost_config)

    for sid, rec in results.items():
        print(f"\n{'='*60}")
        print(f"Student: {sid}  |  accuracy={rec['overall_accuracy']}%  |  trend={rec['overall_trend']}")
        print(f"Focus chapters: {rec['focus_chapters']}")
        print(f"Total steps: {rec['total_steps']}")
        for step in rec["plan"]:
            q_count = len(step["question_ids"])
            print(f"  Step {step['step']:>2}: [{step['dost_type']:<20}]  "
                  f"{step['chapter']:<28}  questions={q_count}")

    # Save sample
    sample_sid = list(results.keys())[0]
    with open("sample_recommendation.json", "w") as f:
        json.dump(results[sample_sid], f, indent=2)
    print(f"\nSaved full recommendation for {sample_sid} → sample_recommendation.json")