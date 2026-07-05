"""
metrics.py — Every metric here follows: EVENT -> METRIC -> DECISION.

Each function's docstring states, in the format the founder / evaluator will
ask for on demo day:
  SOURCE   : which raw events / tables it is computed from
  DECISION : what action a person takes differently because of this number

If you can't fill in DECISION for a metric, per the study guide it's a
vanity metric and doesn't belong on the dashboard.
"""

import sqlite3
import pandas as pd

DB_PATH = "placemux.db"


def _conn():
    return sqlite3.connect(DB_PATH)


# ---------------------------------------------------------------------------
# FRESHNESS / SANITY (Stage B.3 — "Validate data is really flowing")
# ---------------------------------------------------------------------------

def freshness_by_college() -> pd.DataFrame:
    """
    SOURCE: events_log.ingested_at (event_type='skill_assessment_recorded')
            joined through student_skills -> students -> colleges.
    DECISION: If a college's last-ingested event is >72h old, the placement
    cell escalates to that college's data coordinator instead of trusting a
    stale dashboard — this is the "caught by you, not the founder" check.
    """
    q = """
    SELECT c.name AS college, MAX(e.ingested_at) AS last_event_ingested_at,
           COUNT(*) AS events_seen
    FROM events_log e
    JOIN student_skills ss ON json_extract(e.payload_json,'$.student_id') = ss.student_id
                            AND e.event_type = 'skill_assessment_recorded'
    JOIN students s ON s.student_id = ss.student_id
    JOIN colleges c ON c.college_id = s.college_id
    GROUP BY c.name
    ORDER BY last_event_ingested_at ASC
    """
    with _conn() as conn:
        df = pd.read_sql(q, conn)
    return df


def data_quality_report() -> dict:
    """
    SOURCE: student_skills (nulls, dupes, out-of-range proficiency),
            placement_outcomes (out-of-range scores, unknown result values).
    DECISION: If any count here is > 0, the dashboard flags it in the banner
    instead of silently averaging bad rows into a metric — this is the
    difference between "defined" and "actually trustworthy".
    """
    with _conn() as conn:
        null_prof = conn.execute(
            "SELECT COUNT(*) FROM student_skills WHERE proficiency IS NULL"
        ).fetchone()[0]
        out_of_range_prof = conn.execute(
            "SELECT COUNT(*) FROM student_skills WHERE proficiency IS NOT NULL AND (proficiency < 0 OR proficiency > 100)"
        ).fetchone()[0]
        dup_assessments = conn.execute(
            """SELECT COUNT(*) FROM (
                 SELECT student_id, skill_id, assessed_at, COUNT(*) c
                 FROM student_skills GROUP BY student_id, skill_id, assessed_at
                 HAVING c > 1
               )"""
        ).fetchone()[0]
        out_of_range_score = conn.execute(
            "SELECT COUNT(*) FROM placement_outcomes WHERE score < 0 OR score > 100"
        ).fetchone()[0]
        bad_result_values = conn.execute(
            "SELECT COUNT(*) FROM placement_outcomes WHERE result NOT IN ('placed','rejected','pending')"
        ).fetchone()[0]
        students_missing_outcome = conn.execute(
            """SELECT COUNT(*) FROM students s
               WHERE NOT EXISTS (SELECT 1 FROM placement_outcomes o WHERE o.student_id = s.student_id)"""
        ).fetchone()[0]
        total_students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]

    return {
        "null_proficiency_rows": null_prof,
        "out_of_range_proficiency_rows": out_of_range_prof,
        "duplicate_assessment_rows": dup_assessments,
        "out_of_range_score_rows": out_of_range_score,
        "invalid_result_rows": bad_result_values,
        "students_missing_outcome_data": students_missing_outcome,
        "total_students": total_students,
        "pct_students_missing_outcome": round(100 * students_missing_outcome / total_students, 1),
    }


# ---------------------------------------------------------------------------
# CORE DELIVERABLE: SKILL-GAP ANALYTICS
# ---------------------------------------------------------------------------

def skill_gap_by_college_and_skill(college_id: int | None = None) -> pd.DataFrame:
    """
    SOURCE: student_skills (what a student can actually do, from real
            assessment events) LEFT-matched against job_requirements
            (what companies are actually asking for, from real JD-posting
            events), scoped per college.
    Definition: a student "has a gap" on a skill if the company's
    min_proficiency for that skill exceeds the student's most recent
    measured proficiency (or the student was never assessed on it at all).
    DECISION: For each (college, skill) row with gap% above threshold, the
    placement cell decides whether to run a training batch on that skill
    before the next hiring drive — this feeds recommendation v1 below.
    """
    q = """
    WITH demanded AS (
        SELECT DISTINCT skill_id, MIN(min_proficiency) AS min_proficiency
        FROM job_requirements GROUP BY skill_id
    ),
    latest_assessment AS (
        SELECT student_id, skill_id, MAX(assessed_at) AS assessed_at
        FROM student_skills WHERE proficiency IS NOT NULL
        GROUP BY student_id, skill_id
    ),
    student_best AS (
        SELECT la.student_id, la.skill_id, ss.proficiency
        FROM latest_assessment la
        JOIN student_skills ss
          ON ss.student_id = la.student_id AND ss.skill_id = la.skill_id
             AND ss.assessed_at = la.assessed_at
    )
    SELECT c.college_id, c.name AS college, sk.skill_name,
           COUNT(DISTINCT s.student_id) AS students_needing_skill,
           SUM(CASE WHEN sb.proficiency IS NULL OR sb.proficiency < d.min_proficiency THEN 1 ELSE 0 END) AS students_with_gap,
           ROUND(100.0 * SUM(CASE WHEN sb.proficiency IS NULL OR sb.proficiency < d.min_proficiency THEN 1 ELSE 0 END)
                 / COUNT(DISTINCT s.student_id), 1) AS gap_pct
    FROM students s
    JOIN colleges c ON c.college_id = s.college_id
    CROSS JOIN demanded d
    JOIN skills sk ON sk.skill_id = d.skill_id
    LEFT JOIN student_best sb ON sb.student_id = s.student_id AND sb.skill_id = d.skill_id
    WHERE (:college_id IS NULL OR c.college_id = :college_id)
    GROUP BY c.college_id, c.name, sk.skill_name
    HAVING students_needing_skill > 0
    ORDER BY gap_pct DESC
    """
    with _conn() as conn:
        df = pd.read_sql(q, conn, params={"college_id": college_id})
    return df


def student_level_gap_detail(college_id: int, skill_name: str) -> pd.DataFrame:
    """
    SOURCE: drill-down of skill_gap_by_college_and_skill — the exact rows
    that produced one aggregate number, so any figure on the dashboard can
    be defended live ("here are the 14 students behind this 62%").
    DECISION: gives the college coordinator a call-list for who to enroll
    in the recommended training batch.
    """
    q = """
    WITH demanded AS (
        SELECT skill_id, MIN(min_proficiency) AS min_proficiency
        FROM job_requirements GROUP BY skill_id
    ),
    latest_assessment AS (
        SELECT student_id, skill_id, MAX(assessed_at) AS assessed_at
        FROM student_skills WHERE proficiency IS NOT NULL
        GROUP BY student_id, skill_id
    ),
    student_best AS (
        SELECT la.student_id, la.skill_id, ss.proficiency
        FROM latest_assessment la
        JOIN student_skills ss
          ON ss.student_id = la.student_id AND ss.skill_id = la.skill_id
             AND ss.assessed_at = la.assessed_at
    )
    SELECT s.student_id, s.name AS student, s.branch,
           COALESCE(sb.proficiency, 0) AS current_proficiency,
           d.min_proficiency AS required_proficiency
    FROM students s
    JOIN skills sk ON sk.skill_name = :skill_name
    JOIN demanded d ON d.skill_id = sk.skill_id
    LEFT JOIN student_best sb ON sb.student_id = s.student_id AND sb.skill_id = sk.skill_id
    WHERE s.college_id = :college_id
      AND (sb.proficiency IS NULL OR sb.proficiency < d.min_proficiency)
    ORDER BY current_proficiency ASC
    """
    with _conn() as conn:
        df = pd.read_sql(q, conn, params={"college_id": college_id, "skill_name": skill_name})
    return df


# ---------------------------------------------------------------------------
# RECOMMENDATION v1
# ---------------------------------------------------------------------------

def recommend_training_for_college(college_id: int, top_n: int = 3) -> pd.DataFrame:
    """
    SOURCE: skill_gap_by_college_and_skill() output, ranked.
    RULE (v1, deliberately simple & explainable — not a black box):
        rank skills by (gap_pct * students_with_gap), i.e. prioritize gaps
        that are both widespread (%) and large in absolute headcount.
    DECISION: this IS the decision artifact — the college gets a ranked
    list of "run a training batch on X, it affects Y students" they can
    action this week.
    """
    df = skill_gap_by_college_and_skill(college_id)
    if df.empty:
        return df
    df = df.copy()
    df["priority_score"] = df["gap_pct"] * df["students_with_gap"]
    df["recommended_course"] = df["skill_name"].map(
        lambda s: __import__("data_gen").COURSE_MAP.get(s, "General upskilling module")
    )
    return df.sort_values("priority_score", ascending=False).head(top_n)[
        ["skill_name", "gap_pct", "students_with_gap", "recommended_course"]
    ]


# ---------------------------------------------------------------------------
# UPSTREAM DEPENDENCY: SCORE + OUTCOME DATA (partial / late by design)
# ---------------------------------------------------------------------------

def outcome_summary(college_id: int | None = None) -> pd.DataFrame:
    """
    SOURCE: placement_outcomes (the "Score + outcome data" upstream
    dependency called out in the study guide as something to chase early).
    DECISION: tells the college whether their skill-gap remediation is
    actually translating into placement results, or whether the gap
    analysis and the outcome trend disagree (worth investigating).
    Handles the case where upstream data hasn't landed for a student yet —
    those students are counted separately, not silently dropped.
    """
    q = """
    SELECT c.college_id, c.name AS college,
           COUNT(DISTINCT s.student_id) AS total_students,
           COUNT(DISTINCT o.student_id) AS students_with_outcome_data,
           SUM(CASE WHEN o.result = 'placed' THEN 1 ELSE 0 END) AS placed,
           SUM(CASE WHEN o.result = 'rejected' THEN 1 ELSE 0 END) AS rejected,
           SUM(CASE WHEN o.result = 'pending' THEN 1 ELSE 0 END) AS pending_result,
           ROUND(AVG(o.score), 1) AS avg_score
    FROM students s
    JOIN colleges c ON c.college_id = s.college_id
    LEFT JOIN placement_outcomes o ON o.student_id = s.student_id
    WHERE (:college_id IS NULL OR c.college_id = :college_id)
    GROUP BY c.college_id, c.name
    """
    with _conn() as conn:
        df = pd.read_sql(q, conn, params={"college_id": college_id})
    df["students_missing_outcome"] = df["total_students"] - df["students_with_outcome_data"]
    return df


def list_colleges() -> pd.DataFrame:
    with _conn() as conn:
        return pd.read_sql("SELECT college_id, name, city FROM colleges ORDER BY name", conn)


def check_login(username: str, password: str):
    """
    SOURCE: users table.
    DECISION / PURPOSE: proves tenant isolation — a college login can only
    ever be scoped to its own college_id downstream, admin sees all.
    """
    with _conn() as conn:
        row = conn.execute(
            "SELECT username, role, college_id FROM users WHERE username=? AND password=?",
            (username, password),
        ).fetchone()
    if row is None:
        return None
    return {"username": row[0], "role": row[1], "college_id": row[2]}
