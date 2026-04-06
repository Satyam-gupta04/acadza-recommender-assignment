
import json
import re
import os


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")


def normalize_marks(raw) -> dict:
    """ clean dict:
        {
            "net_marks":   float,   
            "max_marks":   float or None,
            "percentage":  float or None,
            "raw_format":  str     
        }

    Formats handled:
        "68/100"            → net=68,  max=100, pct=68.0
        "28/75 (37.3%)"     → net=28,  max=75,  pct=37.3   
        "34/75 (45.3%)"     → net=34,  max=75,  pct=45.3
        "+52 -8"            → net=44,  max=None, pct=None   
        "+52 -12"           → net=40,  max=None, pct=None
        "28"  or  72        → net=28,  max=None, pct=None   
        "72"                → net=72,  max=None, pct=None
    """
    raw_str = str(raw).strip()

    result = {
        "net_marks":  None,
        "max_marks":  None,
        "percentage": None,
        "raw_format": raw_str,
    }


    pct_match = re.search(r'([\d.]+)\s*%', raw_str)
    if pct_match:
        result["percentage"] = float(pct_match.group(1))
        
        frac_match = re.search(r'([\d.]+)\s*/\s*([\d.]+)', raw_str)
        if frac_match:
            result["net_marks"] = float(frac_match.group(1))
            result["max_marks"] = float(frac_match.group(2))
        else:
            result["net_marks"] = result["percentage"]
        return result

    
    frac_match = re.search(r'([\d.]+)\s*/\s*([\d.]+)', raw_str)
    if frac_match:
        num = float(frac_match.group(1))
        den = float(frac_match.group(2))
        result["net_marks"]  = num
        result["max_marks"]  = den
        result["percentage"] = round((num / den) * 100, 2) if den else None
        return result

    
    plus_minus = re.search(r'\+\s*([\d.]+)\s*-\s*([\d.]+)', raw_str)
    if plus_minus:
        positive = float(plus_minus.group(1))
        negative = float(plus_minus.group(2))
        result["net_marks"] = positive - negative
        return result

    
    bare = re.search(r'^[\+\-]?\s*([\d.]+)$', raw_str)
    if bare:
        result["net_marks"] = float(bare.group(1))
        return result

    
    return result


def normalize_question_id(raw_id) -> str:
    """
    Handles both _id formats:
        {"$oid": "5fca00cece6b0b0563640a51"}  → "5fca00cece6b0b0563640a51"
        "5fca00cece6b0b0563640a51"             → "5fca00cece6b0b0563640a51"
    Always returns a plain string.
    """
    if isinstance(raw_id, dict):
        return str(raw_id.get("$oid", "")).strip()
    return str(raw_id).strip()


def get_question_answer(question: dict) -> str | None:
    """
    Pull the answer out of whichever sub-dict exists.
    question types: scq, mcq, integerQuestion
    """
    for qtype in ("scq", "mcq", "integerQuestion"):
        sub = question.get(qtype)
        if isinstance(sub, dict):
            ans = sub.get("answer")
            if ans is not None and str(ans).strip() != "":
                return str(ans).strip()
    return None


def get_question_difficulty(question: dict):
    """ int/float, or None """
    d = question.get("difficulty")
    if d is None:
        return None
    try:
        return float(d)
    except (TypeError, ValueError):
        return None



def load_student_performance() -> list[dict]:
    """
    Returns a list of student records, each containing a list of attempts.
    """
    path = os.path.join(DATA_DIR, "student_performance.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, list):
        
        if data and "attempts" in data[0]:
            
            students = data
            for student in students:
                for attempt in student.get("attempts", []):
                    attempt["marks_clean"] = normalize_marks(attempt.get("marks", ""))
        else:
            
            for attempt in data:
                attempt["marks_clean"] = normalize_marks(attempt.get("marks", ""))
            students = _group_attempts_by_student(data)
    elif isinstance(data, dict):
        
        students = []
        for sid, attempts in data.items():
            for attempt in attempts:
                attempt["marks_clean"] = normalize_marks(attempt.get("marks", ""))
            students.append({"student_id": sid, "attempts": attempts})
    else:
        raise ValueError(f"Unexpected format in student_performance.json")

    return students


def _group_attempts_by_student(flat_attempts: list[dict]) -> list[dict]:
    """Group a flat list of attempt dicts by student_id."""
    groups: dict[str, list] = {}
    for attempt in flat_attempts:
        sid = attempt.get("student_id", "UNKNOWN")
        groups.setdefault(sid, []).append(attempt)
    return [{"student_id": sid, "attempts": atts} for sid, atts in groups.items()]


def load_question_bank() -> list[dict]:
    """
    Load question_bank.json.
    Cleans _id, drops bad rows, deduplicates.
    Returns a list of clean question dicts.
    """
    path = os.path.join(DATA_DIR, "question_bank.json")
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    questions = raw if isinstance(raw, list) else list(raw.values())

    cleaned = []
    seen_ids = set()
    stats = {"total": len(questions), "no_difficulty": 0, "no_answer": 0, "duplicate": 0, "kept": 0}

    for q in questions:
        
        q["_id"] = normalize_question_id(q.get("_id", ""))

        if get_question_difficulty(q) is None:
            stats["no_difficulty"] += 1
            continue
        
        answer = get_question_answer(q)
        if answer is None:
            stats["no_answer"] += 1
            continue

        q["_answer"] = answer

        if q["_id"] in seen_ids:
            stats["duplicate"] += 1
            continue

        seen_ids.add(q["_id"])
        cleaned.append(q)
        stats["kept"] += 1

    print(f"[data_loader] Question bank: {stats}")
    return cleaned

def load_dost_config() -> dict:
    """Load dost_config.json as-is — no cleaning needed."""
    path = os.path.join(DATA_DIR, "dost_config.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_all():
    """
    (students, questions, dost_config) 
    results analyzer / recommender.
    """
    students    = load_student_performance()
    questions   = load_question_bank()
    dost_config = load_dost_config()
    return students, questions, dost_config


if __name__ == "__main__":
    print("Testing normalize_marks")
    test_cases = [
        ("68/100",          {"net": 68.0,  "max": 100.0, "pct": 68.0}),
        ("28/75 (37.3%)",   {"net": 28.0,  "max": 75.0,  "pct": 37.3}),
        ("34/75 (45.3%)",   {"net": 34.0,  "max": 75.0,  "pct": 45.3}),
        ("+52 -8",          {"net": 44.0,  "max": None,  "pct": None}),
        ("+52 -12",         {"net": 40.0,  "max": None,  "pct": None}),
        ("28",              {"net": 28.0,  "max": None,  "pct": None}),
        (72,                {"net": 72.0,  "max": None,  "pct": None}),
    ]
    all_ok = True
    for raw, expected in test_cases:
        result = normalize_marks(raw)
        ok = (
            result["net_marks"]  == expected["net"] and
            result["max_marks"]  == expected["max"] and
            result["percentage"] == expected["pct"]
        )
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
        print(f"  [{status}]  input={repr(raw):<22}  "
              f"net={result['net_marks']}  max={result['max_marks']}  pct={result['percentage']}")

    print()
    print("Testing normalize_question_id")
    id_tests = [
        ({"$oid": "5fca00cece6b0b0563640a51"}, "5fca00cece6b0b0563640a51"),
        ("5fca00cece6b0b0563640a51",            "5fca00cece6b0b0563640a51"),
    ]
    for raw, expected in id_tests:
        result = normalize_question_id(raw)
        ok = result == expected
        print(f"  [{'PASS' if ok else 'FAIL'}]  input={raw}  →  {result}")

    print()
    print("Loading all data")
    try:
        students, questions, dost_config = load_all()
        print(f"  Students loaded:  {len(students)}")
        print(f"  Questions clean:  {len(questions)}")
        print(f"  DOST types:       {list(dost_config.keys())}")
        print()
        
        first_student = students[0]
        print(f"  Sample student:  {first_student['student_id']}")
        first_attempt = first_student["attempts"][0]
        print(f"  First attempt marks raw:   {first_attempt.get('marks')}")
        print(f"  First attempt marks clean: {first_attempt.get('marks_clean')}")
    except Exception as e:
        print(f"  ERROR: {e}")
        raise