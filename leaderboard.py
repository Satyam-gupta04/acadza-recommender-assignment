"""
leaderboard.py
Ranks all 10 students using a weighted scoring formula.

Score = (avg_accuracy × 0.40)
      + (completion_rate × 0.20)
      + (improvement_bonus × 0.20)
      + (consistency × 0.10)
      + (speed_score × 0.10)

All components normalised to 0-100 before weighting.
"""

from analyzer import analyze_student


def _improvement_bonus(trend: str, accuracy: float) -> float:
    """0-100 bonus. Improving trend + decent accuracy = high score."""
    base = {"improving": 80, "stable": 50, "declining": 20}.get(trend, 50)

    return min(100, base + accuracy * 0.2)


def _consistency_score(breakdown: dict) -> float:
    """
    Measures how consistent a student is across chapters.
    Low variance in per-chapter accuracy = high consistency.
    Returns 0-100.
    """
    accs = [
        info["avg_accuracy"]
        for info in breakdown.values()
        if info.get("avg_accuracy") is not None
    ]
    if len(accs) < 2:
        return 50.0
    mean = sum(accs) / len(accs)
    variance = sum((a - mean) ** 2 for a in accs) / len(accs)

    consistency = max(0, 100 - (variance / 10))
    return round(consistency, 2)


def _speed_score(avg_time_sec: float | None) -> float:
    """
    Convert avg time per question (seconds) to a 0-100 score.
    ≤60s → 100,  120s → 70,  180s → 40,  ≥300s → 0
    """
    if avg_time_sec is None:
        return 50.0
    if avg_time_sec <= 60:
        return 100.0
    if avg_time_sec >= 300:
        return 0.0

    return round(100 - ((avg_time_sec - 60) / 240) * 100, 2)


def _completion_rate(breakdown: dict) -> float:
    """Average completion rate across all chapters, as 0-100."""
    rates = [
        info["completion_rate"]
        for info in breakdown.values()
        if info.get("completion_rate") is not None
    ]
    if not rates:
        return 50.0
    return round((sum(rates) / len(rates)) * 100, 2)


def build_leaderboard(students: list[dict]) -> list[dict]:
    """
    Analyse all students and return a ranked leaderboard list.
    """
    rows = []

    for student in students:
        analysis = analyze_student(student)
        sid = analysis["student_id"]

        accuracy    = analysis["overall_accuracy"] or 0.0
        trend       = analysis["overall_trend"]
        breakdown   = analysis["chapter_breakdown"]
        avg_time    = analysis["overall_avg_time_sec"]
        strengths   = analysis["strengths"]
        weaknesses  = analysis["weaknesses"]


        comp_accuracy    = accuracy
        comp_completion  = _completion_rate(breakdown)
        comp_improvement = _improvement_bonus(trend, accuracy)
        comp_consistency = _consistency_score(breakdown)
        comp_speed       = _speed_score(avg_time)


        total_score = round(
            comp_accuracy    * 0.40 +
            comp_completion  * 0.20 +
            comp_improvement * 0.20 +
            comp_consistency * 0.10 +
            comp_speed       * 0.10,
            2
        )


        if weaknesses:
            focus_area = f"Improve {weaknesses[0]}"
        elif analysis.get("chapters_need_data"):
            focus_area = f"Explore {analysis['chapters_need_data'][0]}"
        else:
            focus_area = f"Maintain {strengths[0]}" if strengths else "Balanced practice"

        rows.append({
            "student_id":      sid,
            "total_score":     total_score,
            "accuracy":        accuracy,
            "completion_rate": comp_completion,
            "trend":           trend,
            "top_strength":    strengths[0] if strengths else "None yet",
            "top_weakness":    weaknesses[0] if weaknesses else "None",
            "focus_area":      focus_area,
            "score_breakdown": {
                "accuracy":    round(comp_accuracy    * 0.40, 2),
                "completion":  round(comp_completion  * 0.20, 2),
                "improvement": round(comp_improvement * 0.20, 2),
                "consistency": round(comp_consistency * 0.10, 2),
                "speed":       round(comp_speed       * 0.10, 2),
            },
        })


    rows.sort(key=lambda r: r["total_score"], reverse=True)
    for i, row in enumerate(rows):
        row["rank"] = i + 1

    return rows


if __name__ == "__main__":
    from data_loader import load_all

    students, _, _ = load_all()
    board = build_leaderboard(students)

    print(f"\n{'RANK':<6}{'STUDENT':<12}{'SCORE':<8}{'ACCURACY':<12}"
          f"{'TREND':<12}{'STRENGTH':<24}{'WEAKNESS':<24}{'FOCUS'}")
    print("-" * 110)
    for row in board:
        print(f"  {row['rank']:<4}{row['student_id']:<12}{row['total_score']:<8}"
              f"{str(row['accuracy'])+'%':<12}{row['trend']:<12}"
              f"{row['top_strength']:<24}{row['top_weakness']:<24}{row['focus_area']}")
