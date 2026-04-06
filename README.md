# Acadza Recommender System

## What This Project Does

This is a student performance recommender system built for Acadza, an EdTech platform for JEE and NEET preparation. The idea is simple: every student has a history of tests, assignments, and practice sessions. Instead of making them figure out what to study next on their own, this system reads their performance data and tells them exactly what to do — step by step, with specific questions pulled from the question bank.

The system exposes four API endpoints:
- `/analyze/{student_id}` — deep-dives into a student's full history and surfaces patterns, weaknesses, strengths, and behavioral flags
- `/recommend/{student_id}` — generates a step-by-step study plan with specific DOST activities and real question IDs
- `/question/{question_id}` — looks up any question and returns a clean, readable version
- `/leaderboard` — ranks all 10 students using a weighted scoring formula

---

## How I Approached the Build

The first thing I did was read all three data files carefully before writing a single line of code. The student performance data had messy marks, the question bank had two different `_id` formats and about 10% bad rows, and the DOST config defined what parameters each activity type accepts. Understanding the data first saved a lot of debugging later.

### Analyzing Student Performance

The analyzer loops through each student's sessions in chronological order and builds up per-chapter statistics — accuracy, average time per question, skip rate, and completion rate. For trend detection, I used a simple linear regression slope on the accuracy sequence across sessions. If the slope rises more than 1.5 points per session, the student is improving. If it drops more than that, they're declining. Otherwise stable.

Chapters are only classified as strengths or weaknesses if the student has attempted them at least twice — one session isn't enough data to be confident. Strengths are chapters above 70% accuracy, weaknesses are below 50%. The analyzer also flags behavioral patterns: if a student goes overtime on more than half their tests, or aborts more than 30% of sessions, or consistently skips questions in a chapter, those get flagged separately because they need different interventions than just low accuracy.

### Deciding Which DOST to Recommend

This was the core design challenge. I built a 7-rule decision tree that maps student signals to DOST types:

**Rule 1** — If accuracy is below 30% or the chapter has only been attempted once, the student has no foundation. Start with `formula` revision, then `concept` theory, then an easy `practiceAssignment`. No point throwing practice problems at someone who doesn't know the formulas yet.

**Rule 2** — If accuracy is below 50% AND the student has a high skip rate in that chapter, the issue isn't knowledge — it's confidence and uncertainty. Start with `concept` to rebuild confidence, then `pickingPower` to teach MCQ elimination, then easy practice.

**Rule 3** — If accuracy is below 50% without skip issues, the student just needs more reps. Give them a `practiceAssignment`, and if the trend is declining, add a `revision` plan to stop the slide.

**Rule 4** — If accuracy is 50–70% but the student is slow, they know the material but can't execute fast enough. `clickingPower` speed drill first, then medium difficulty practice.

**Rule 5** — If accuracy is 50–70% and declining, something is slipping. Structured `revision` followed by medium practice.

**Rule 6** — If accuracy is above 70% but they're slow, they're ready for competitive pressure. `speedRace` against a bot.

**Rule 7** — If accuracy is above 70% and speed is fine, simulate exam conditions with a `practiceTest`.

The ordering matters: foundation always comes before practice, and practice before simulation. Steps are capped at 5 chapters per student to keep the plan actionable rather than overwhelming.

---

## How I Handled the Marks Field

The marks field was intentionally inconsistent across attempts. I found four distinct formats:

**"68/100"** — straightforward fraction. Divide numerator by denominator, multiply by 100.

**"+52 -8"** — net marking format used in JEE. The +52 means 52 correct answers (at some positive mark each) and -8 means negative marks from wrong answers. I subtract to get a net score of 44.

**"34/75 (45.3%)"** — the percentage is already calculated inside the string. I extract it directly with regex rather than recomputing, since the percentage is the most reliable number here.

**"28" or 72** — bare numbers with no total. These get stored as raw scores. I can't compute a percentage without knowing the max, so I keep them as-is and use them for relative comparisons only.

I wrote a single `normalize_marks()` function that checks each pattern in order using regex and returns a dictionary with `net_marks`, `max_marks`, `percentage`, and `raw_format`. I kept the original value in `raw_format` so nothing is ever discarded — downstream code can always fall back to it.

The key assumption I made: when a percentage is explicitly provided inside the string, I trust it over recomputing from the fraction, because the fraction and percentage sometimes don't match exactly due to rounding in the source data.

---

## The Debug Task

The debug file `recommender_buggy.py` ran without any errors and produced output that looked completely reasonable — scores, question IDs, topics, difficulty levels. Everything looked fine on the surface.

The bug was in the `recommend()` function. Here's what happened:

Line 1 correctly computed the student's personalised gap vector — how much worse this student is than the cohort average on each topic:
```python
student_profile = student_matrix[student_idx] - cohort_baseline
```

Then came lines 2 and 3, which were supposed to normalise that vector to unit length for cosine similarity:
```python
profile_norm = np.linalg.norm(cohort_baseline)          # BUG
student_profile = cohort_baseline / (profile_norm + 1e-10)  # BUG
```

The problem: `profile_norm` was computed from `cohort_baseline` instead of `student_profile`. And then `student_profile` was overwritten with the unit-normalised `cohort_baseline`. The personalised gap vector from line 1 was completely thrown away.

The result was that every single student — regardless of whether they were weak in Physics, Chemistry, or Maths — got the same profile vector fed into the cosine similarity. So naturally, all three students got almost identical recommendations.

The way I caught it was the overlap analysis at the bottom of the file. Arjun is weak in Physics, Priya in Chemistry, Rahul in Maths — they should have near-zero overlap. The buggy version showed 10/10 questions in common for every pair. That's impossible if personalisation is actually working.

The fix was two variable names:
```python
profile_norm = np.linalg.norm(student_profile)          # FIXED
student_profile = student_profile / (profile_norm + 1e-10)  # FIXED
```

After the fix, overlap dropped to 0/10 for all pairs.

What made this bug hard to catch is that line 1 is completely correct and draws your attention as the "important" line. Lines 2-3 look like a routine normalisation step — a very common pattern in ML code. You'd have to read all three lines together, notice the variable name switch, and reason about what it means to catch it. It's a well-designed trap.

---

## Leaderboard Scoring Formula

The leaderboard ranks students using a weighted composite score:

| Component | Weight | What it measures |
|---|---|---|
| Accuracy | 40% | Average accuracy across all sessions |
| Completion rate | 20% | How often they finish what they start |
| Improvement trend | 20% | Improving = 80pts, Stable = 50pts, Declining = 20pts |
| Consistency | 10% | Low variance in accuracy across chapters |
| Speed | 10% | Average time per question (≤60s = 100pts, ≥300s = 0pts) |

Accuracy gets the highest weight because it's the most direct signal of learning. Completion matters because a student who keeps aborting isn't getting the benefit of their sessions. Trend is heavily weighted because a student at 40% accuracy who is improving is more valuable than one at 50% who is declining.

---

## What I'd Improve With More Time

**Spaced repetition** — if a chapter was weak three sessions ago and hasn't been revisited, the system should automatically resurface it. Right now it only looks at the current weakness snapshot.

**Difficulty progression** — instead of always starting at easy, the system should track per-chapter improvement session by session and unlock medium then hard questions as accuracy crosses thresholds. A student who just hit 60% on easy Kinematics questions should automatically get medium ones next session.

**Session-length awareness** — if a student has a high abort rate, recommending a 60-minute `practiceTest` is setting them up to fail again. The system should detect this and recommend shorter activities first to rebuild the habit of completing things.

**Confidence scoring** — each recommendation should come with a confidence percentage based on how many sessions were observed. A recommendation based on 2 sessions should carry less weight than one based on 8.

**Cross-subject balancing** — right now the system can recommend 5 Physics chapters in a row if Physics has the most weaknesses. It should ensure the plan is balanced across subjects.

---

## Tech Stack

- **FastAPI** — API framework
- **Uvicorn** — ASGI server
- **NumPy / scikit-learn** — used in the debug recommender (cosine similarity, normalisation)
- **Python standard library** — `re`, `json`, `collections`, `os` for everything else in the main system

## AI Usage

I used Claude (Anthropic) to help build and debug this system. The assignment explicitly allows and encourages AI tool usage. All logic, design decisions, and this README were developed through active engagement with the problem — not copy-paste.
