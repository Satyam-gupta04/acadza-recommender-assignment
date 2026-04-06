"""
analyzer.py
Analyses a student's full session history and returns structured insights:
  - per-chapter accuracy, speed, skip rate, completion rate
  - subject-level summary
  - trend (improving / declining / stable)
  - behavioral flags (overtime, high abort rate, etc.)
  - strengths and weaknesses lists
"""

from collections import defaultdict
from data_loader import load_all


def _safe_div(num, den, default=0.0):
    return round(num / den, 4) if den else default


def _get_net_marks(attempt: dict) -> float | None:
    """Return the best numeric mark we can get from an attempt."""
    mc = attempt.get("marks_clean", {})
    if mc.get("percentage") is not None:
        return mc["percentage"]
    if mc.get("net_marks") is not None:
        return mc["net_marks"]
    return None


def _accuracy_from_attempt(attempt: dict) -> float | None:
    """
    Return accuracy as a 0-100 float.
    Uses percentage if available, otherwise net/max, otherwise None.
    """
    mc = attempt.get("marks_clean", {})
    if mc.get("percentage") is not None:
        return mc["percentage"]
    net = mc.get("net_marks")
    mx  = mc.get("max_marks")
    if net is not None and mx and mx > 0:
        return round((net / mx) * 100, 2)
    return None


def _trend(values: list[float]) -> str:
    """
    Given a time-ordered list of numeric values, return
    'improving', 'declining', or 'stable'.
    Uses simple linear regression slope.
    """
    n = len(values)
    if n < 2:
        return "stable"
    xs = list(range(n))
    x_mean = sum(xs) / n
    y_mean = sum(values) / n
    num = sum((xs[i] - x_mean) * (values[i] - y_mean) for i in range(n))
    den = sum((xs[i] - x_mean) ** 2 for i in range(n))
    if den == 0:
        return "stable"
    slope = num / den
    if slope > 1.5:
        return "improving"
    if slope < -1.5:
        return "declining"
    return "stable"


def analyze_student(student: dict) -> dict:
    """
    Takes one student dict (with 'student_id' and 'attempts' keys).
    Returns a rich analysis dict.
    """
    sid      = student["student_id"]
    attempts = student.get("attempts", [])

    if not attempts:
        return {"student_id": sid, "error": "no attempts found"}

    attempts_sorted = sorted(attempts, key=lambda a: a.get("date", ""))

    chapter_data = defaultdict(lambda: {
        "attempts":          0,
        "completed":         0,
        "total_questions":   0,
        "attempted_q":       0,
        "skipped_q":         0,
        "accuracy_list":     [],   
        "time_list":         [],   
        "subjects":          set(),
    })

    subject_data = defaultdict(lambda: {
        "attempts":      0,
        "accuracy_list": [],
        "completed":     0,
    })

    session_accuracy   = []
    session_times      = []
    overtime_count     = 0
    abort_count        = 0
    total_tests        = 0

    for att in attempts_sorted:
        chapters  = att.get("chapters", [])
        subject   = att.get("subject", "Unknown")
        completed = att.get("completed", False)
        mode      = att.get("mode", "")

        total_q    = att.get("total_questions", 0) or 0
        attempted_q = att.get("attempted", 0) or 0
        skipped_q  = att.get("skipped", 0) or 0
        avg_time   = att.get("avg_time_per_question_seconds", None)
        duration   = att.get("duration_minutes", None)
        time_taken = att.get("time_taken_minutes", None)

        accuracy = _accuracy_from_attempt(att)

        if mode == "test" and duration and time_taken:
            total_tests += 1
            if time_taken > duration:
                overtime_count += 1

        if not completed:
            abort_count += 1

        if accuracy is not None:
            session_accuracy.append(accuracy)
        if avg_time is not None:
            session_times.append(avg_time)

        subject_data[subject]["attempts"] += 1
        if accuracy is not None:
            subject_data[subject]["accuracy_list"].append(accuracy)
        if completed:
            subject_data[subject]["completed"] += 1

        for chapter in (chapters if chapters else ["Unknown"]):
            cd = chapter_data[chapter]
            cd["attempts"]        += 1
            cd["total_questions"] += total_q
            cd["attempted_q"]     += attempted_q
            cd["skipped_q"]       += skipped_q
            cd["subjects"].add(subject)
            if completed:
                cd["completed"] += 1
            if accuracy is not None:
                cd["accuracy_list"].append(accuracy)
            if avg_time is not None:
                cd["time_list"].append(avg_time)

    chapter_breakdown = {}
    for chapter, cd in chapter_data.items():
        acc_list = cd["accuracy_list"]
        avg_acc  = round(sum(acc_list) / len(acc_list), 2) if acc_list else None
        avg_spd  = round(sum(cd["time_list"]) / len(cd["time_list"]), 1) if cd["time_list"] else None
        skip_rt  = _safe_div(cd["skipped_q"], cd["total_questions"])
        comp_rt  = _safe_div(cd["completed"], cd["attempts"])
        trend_ch = _trend(acc_list)

        chapter_breakdown[chapter] = {
            "attempts":          cd["attempts"],
            "avg_accuracy":      avg_acc,
            "avg_time_per_q_sec":avg_spd,
            "skip_rate":         skip_rt,
            "completion_rate":   comp_rt,
            "trend":             trend_ch,
            "subjects":          list(cd["subjects"]),
        }

    subject_summary = {}
    for subj, sd in subject_data.items():
        acc_list = sd["accuracy_list"]
        subject_summary[subj] = {
            "attempts":        sd["attempts"],
            "avg_accuracy":    round(sum(acc_list)/len(acc_list), 2) if acc_list else None,
            "completion_rate": _safe_div(sd["completed"], sd["attempts"]),
        }

    reliable = {
        ch: info for ch, info in chapter_breakdown.items()
        if info["attempts"] >= 2 and info["avg_accuracy"] is not None
    }

    strengths  = [ch for ch, info in reliable.items() if info["avg_accuracy"] >= 70]
    weaknesses = [ch for ch, info in reliable.items() if info["avg_accuracy"] <  50]

    strengths  = sorted(strengths,  key=lambda c: reliable[c]["avg_accuracy"], reverse=True)
    weaknesses = sorted(weaknesses, key=lambda c: reliable[c]["avg_accuracy"])

    single_attempt = [ch for ch, info in chapter_breakdown.items() if info["attempts"] == 1]

    flags = []
    n_att = len(attempts_sorted)

    if total_tests > 0 and overtime_count / total_tests >= 0.5:
        flags.append("frequently overtime on tests")
    if n_att > 0 and abort_count / n_att >= 0.3:
        flags.append("high abort rate")

    slow_chapters = [
        ch for ch, info in chapter_breakdown.items()
        if info["avg_time_per_q_sec"] and info["avg_time_per_q_sec"] > 180
    ]
    if slow_chapters:
        flags.append(f"slow on: {', '.join(slow_chapters)}")

    high_skip = [
        ch for ch, info in chapter_breakdown.items()
        if info["skip_rate"] > 0.25
    ]
    if high_skip:
        flags.append(f"high skip rate in: {', '.join(high_skip)}")

    overall_trend = _trend(session_accuracy)

    overall_accuracy = (
        round(sum(session_accuracy) / len(session_accuracy), 2)
        if session_accuracy else None
    )
    overall_avg_time = (
        round(sum(session_times) / len(session_times), 1)
        if session_times else None
    )

    return {
        "student_id":          sid,
        "sessions_analyzed":   n_att,
        "overall_accuracy":    overall_accuracy,
        "overall_avg_time_sec":overall_avg_time,
        "overall_trend":       overall_trend,
        "strengths":           strengths,
        "weaknesses":          weaknesses,
        "chapters_need_data":  single_attempt,
        "behavioral_flags":    flags,
        "chapter_breakdown":   chapter_breakdown,
        "subject_summary":     subject_summary,
    }


def analyze_all_students(students: list[dict]) -> dict[str, dict]:
    """
    Runs analyze_student on every student.
    Returns a dict keyed by student_id.
    """
    return {s["student_id"]: analyze_student(s) for s in students}


if __name__ == "__main__":
    import json

    students, questions, dost_config = load_all()
    results = analyze_all_students(students)

    for sid, analysis in results.items():
        print(f"\n{'='*60}")
        print(f"Student: {sid}")
        print(f"  Sessions:         {analysis['sessions_analyzed']}")
        print(f"  Overall accuracy: {analysis['overall_accuracy']}%")
        print(f"  Trend:            {analysis['overall_trend']}")
        print(f"  Strengths:        {analysis['strengths']}")
        print(f"  Weaknesses:       {analysis['weaknesses']}")
        print(f"  Flags:            {analysis['behavioral_flags']}")
        print(f"  Chapter count:    {len(analysis['chapter_breakdown'])}")

    sample_sid = list(results.keys())[0]
    with open("sample_analysis.json", "w") as f:
        json.dump(results[sample_sid], f, indent=2)
    print(f"\nSaved full analysis for {sample_sid} → sample_analysis.json")