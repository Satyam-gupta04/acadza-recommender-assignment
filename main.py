"""
main.py
FastAPI application — 4 endpoints:
  POST /analyze/{student_id}
  POST /recommend/{student_id}
  GET  /question/{question_id}
  GET  /leaderboard
"""

import re
from fastapi import FastAPI, HTTPException
from data_loader import load_all
from analyzer import analyze_student, analyze_all_students
from recommender import recommend_for_student
from leaderboard import build_leaderboard

app = FastAPI(
    title="Acadza Recommender API",
    description="Analyses student performance and recommends personalised DOST study plans.",
    version="1.0.0",
)


students_list, questions_list, dost_config = load_all()


students_by_id  = {s["student_id"]: s for s in students_list}
questions_by_id = {q["_id"]: q for q in questions_list}


def _strip_html(text: str) -> str:
    """Remove HTML tags and collapse whitespace for plaintext preview."""
    clean = re.sub(r"<[^>]+>", " ", text or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean[:300] 


def _get_student_or_404(student_id: str) -> dict:
    student = students_by_id.get(student_id)
    if not student:
        raise HTTPException(
            status_code=404,
            detail=f"Student '{student_id}' not found. "
                   f"Available IDs: {list(students_by_id.keys())}"
        )
    return student



@app.post(
    "/analyze/{student_id}",
    summary="Analyse a student's full performance history",
    response_description="Per-chapter breakdown, strengths, weaknesses, trend, behavioral flags",
)
def analyze(student_id: str):
    """
    Analyses all recorded sessions for a student and returns:
    - overall accuracy and trend
    - per-chapter accuracy, speed, skip rate, completion rate
    - strengths (≥70% accuracy) and weaknesses (<50% accuracy)
    - behavioral flags (overtime, high abort rate, slow chapters)
    """
    student = _get_student_or_404(student_id)
    return analyze_student(student)


@app.post(
    "/recommend/{student_id}",
    summary="Get a step-by-step DOST study plan for a student",
    response_description="Ordered list of DOST steps with question IDs and reasoning",
)
def recommend(student_id: str):
    """
    Returns a personalised step-by-step study plan.
    Each step includes:
    - DOST type (formula / concept / practiceAssignment / revision /
      clickingPower / pickingPower / speedRace / practiceTest)
    - target chapter and subject
    - DOST parameters from config
    - specific question IDs from the question bank
    - reasoning explaining why this step was chosen
    - a motivational message for the student
    """
    student = _get_student_or_404(student_id)
    return recommend_for_student(student, questions_list, dost_config)


@app.get(
    "/question/{question_id}",
    summary="Look up a question by ID",
    response_description="Clean question data with plaintext preview",
)
def get_question(question_id: str):
    """
    Returns clean question data. Handles both _id formats:
    - plain string: "5fca00cece6b0b0563640a51"
    - MongoDB $oid: {"$oid": "5fca00cece6b0b0563640a51"}
    """
    question = questions_by_id.get(question_id.strip())
    if not question:
        raise HTTPException(
            status_code=404,
            detail=f"Question '{question_id}' not found."
        )

    q_type = question.get("questionType", "unknown")
    content_raw = ""
    solution_raw = ""
    answer = question.get("_answer", "")

    for key in ("scq", "mcq", "integerQuestion"):
        sub = question.get(key)
        if isinstance(sub, dict):
            content_raw  = sub.get("question", "")
            solution_raw = sub.get("solution", "")
            break

    return {
        "question_id":       question["_id"],
        "question_type":     q_type,
        "subject":           question.get("subject", ""),
        "topic":             question.get("topic", ""),
        "subtopic":          question.get("subtopic", ""),
        "difficulty":        question.get("difficulty"),
        "answer":            answer,
        "question_preview":  _strip_html(content_raw),
        "solution_preview":  _strip_html(solution_raw),
    }


@app.get(
    "/leaderboard",
    summary="Rank all students by composite performance score",
    response_description="Ranked list with scores, strengths, weaknesses, focus areas",
)
def leaderboard():
    """
    Ranks all students using a weighted formula:
      - Accuracy         40%
      - Completion rate  20%
      - Improvement trend 20%
      - Consistency      10%
      - Speed            10%

    Returns each student's rank, score breakdown, top strength,
    biggest weakness, and recommended focus area.
    """
    board = build_leaderboard(students_list)
    return {"leaderboard": board, "total_students": len(board)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
