"""
data_gen.py — Simulates PlaceMux's product database + event pipeline.

Why this exists (per the study guide):
  "Defined" is not "working". Before any metric can be trusted, events must
  actually be firing and landing with real (even if small) values.

This script builds placemux.db (SQLite = stand-in for the product DB) and
populates it the way a real event pipeline would: raw events land in
events_log first, and the "tables" below are what those events resolve into.
It deliberately injects real-world messiness (nulls, dupes, a stale college,
partial upstream data) instead of a clean happy-path dataset, so the
data-quality checks in the dashboard have something genuine to catch.

Run:  python data_gen.py
"""

import sqlite3
import random
import json
from datetime import datetime, timedelta

random.seed(42)
DB_PATH = "placemux.db"

NOW = datetime(2026, 7, 5, 10, 0, 0)

COLLEGES = [
    ("Altrodav Institute of Tech, Pune", "Pune"),
    ("Shivani College of Engineering, Nagpur", "Nagpur"),
    ("Konkan Valley Poly, Ratnagiri", "Ratnagiri"),
    ("Deccan Institute of Science, Solapur", "Solapur"),
    ("Vindhya College of Engg, Indore", "Indore"),
    ("Saptagiri Institute, Bengaluru", "Bengaluru"),
    ("Narmada Valley Tech, Bhopal", "Bhopal"),
    ("Coastal College of Engg, Vizag", "Vizag"),
]

BRANCHES = ["CSE", "IT", "ECE", "Mech", "Civil"]

SKILLS = [
    "SQL", "Python", "Java", "React", "Data Structures", "System Design",
    "Excel", "Statistics", "Machine Learning", "Communication",
    "AWS", "Docker", "Git", "REST APIs", "Node.js", "Spring Boot",
    "Data Visualization", "Problem Solving", "Testing/QA", "DBMS",
    "Linux", "Networking", "C++", "Aptitude", "Agile/Scrum",
]

COURSE_MAP = {
    "SQL": "SQL for Analysts (2-week sprint)",
    "Python": "Python Foundations Bootcamp",
    "Java": "Core Java Intensive",
    "React": "React & Frontend Basics",
    "Data Structures": "DSA Problem-Solving Track",
    "System Design": "System Design Primer",
    "Excel": "Advanced Excel for Placements",
    "Statistics": "Applied Statistics Crash Course",
    "Machine Learning": "ML Foundations",
    "Communication": "Interview Communication Lab",
    "AWS": "AWS Cloud Practitioner Prep",
    "Docker": "Containers 101",
    "Git": "Version Control Essentials",
    "REST APIs": "Backend API Design",
    "Node.js": "Node.js Bootcamp",
    "Spring Boot": "Spring Boot in Practice",
    "Data Visualization": "Dashboards & Storytelling with Data",
    "Problem Solving": "Structured Problem Solving",
    "Testing/QA": "QA & Testing Fundamentals",
    "DBMS": "Database Systems Refresher",
    "Linux": "Linux Command Line Bootcamp",
    "Networking": "Networking Essentials",
    "C++": "C++ for Interviews",
    "Aptitude": "Quant & Logical Aptitude",
    "Agile/Scrum": "Agile Delivery Basics",
}

COMPANIES = [
    "Nimbus Systems", "Trident Analytics", "BluePeak Software",
    "Ferrovia Logistics", "Sundial Fintech", "Orchid Health Tech",
    "Granite Cloud", "Meridian Retail Co", "Copperline Robotics",
]

ROLES_AND_REQUIRED_SKILLS = {
    "Data Analyst": ["SQL", "Excel", "Statistics", "Data Visualization", "Communication"],
    "Software Engineer": ["Data Structures", "Java", "Python", "Git", "System Design"],
    "Backend Developer": ["REST APIs", "Node.js", "SQL", "DBMS", "Docker"],
    "Frontend Developer": ["React", "Git", "Problem Solving", "Communication"],
    "QA Engineer": ["Testing/QA", "SQL", "Linux", "Problem Solving"],
    "Cloud/DevOps Intern": ["AWS", "Docker", "Linux", "Networking"],
    "ML Intern": ["Python", "Machine Learning", "Statistics", "Data Structures"],
}


def iso(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def build():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.executescript(
        """
        DROP TABLE IF EXISTS colleges;
        DROP TABLE IF EXISTS students;
        DROP TABLE IF EXISTS skills;
        DROP TABLE IF EXISTS student_skills;
        DROP TABLE IF EXISTS companies;
        DROP TABLE IF EXISTS job_requirements;
        DROP TABLE IF EXISTS placement_outcomes;
        DROP TABLE IF EXISTS events_log;
        DROP TABLE IF EXISTS users;

        CREATE TABLE colleges(
            college_id INTEGER PRIMARY KEY, name TEXT, city TEXT
        );
        CREATE TABLE students(
            student_id INTEGER PRIMARY KEY, college_id INTEGER, name TEXT,
            branch TEXT, batch_year INTEGER
        );
        CREATE TABLE skills(
            skill_id INTEGER PRIMARY KEY, skill_name TEXT UNIQUE
        );
        CREATE TABLE student_skills(
            row_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER, skill_id INTEGER, proficiency REAL,
            assessed_at TEXT
        );
        CREATE TABLE companies(
            company_id INTEGER PRIMARY KEY, name TEXT
        );
        CREATE TABLE job_requirements(
            jd_id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER, role_title TEXT, skill_id INTEGER,
            min_proficiency REAL, posted_at TEXT
        );
        CREATE TABLE placement_outcomes(
            outcome_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER, company_id INTEGER, role_title TEXT,
            result TEXT, score REAL, recorded_at TEXT
        );
        CREATE TABLE events_log(
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT, payload_json TEXT,
            occurred_at TEXT, ingested_at TEXT
        );
        CREATE TABLE users(
            username TEXT PRIMARY KEY, password TEXT, role TEXT, college_id INTEGER
        );
        """
    )

    # --- colleges ---
    for i, (name, city) in enumerate(COLLEGES, start=1):
        cur.execute("INSERT INTO colleges VALUES (?,?,?)", (i, name, city))

    # --- login users: one per college + one admin (placement cell / founder view) ---
    cur.execute("INSERT INTO users VALUES (?,?,?,?)", ("admin", "admin123", "admin", None))
    for i, _ in enumerate(COLLEGES, start=1):
        uname = f"college{i}"
        cur.execute("INSERT INTO users VALUES (?,?,?,?)", (uname, "pass123", "college", i))

    # --- skills ---
    for i, s in enumerate(SKILLS, start=1):
        cur.execute("INSERT INTO skills VALUES (?,?)", (i, s))
    skill_id_by_name = {s: i for i, s in enumerate(SKILLS, start=1)}

    # --- companies ---
    for i, c in enumerate(COMPANIES, start=1):
        cur.execute("INSERT INTO companies VALUES (?,?)", (i, c))

    # --- job requirements: each company posts for 2-3 roles, events logged ---
    jd_rows = []
    for company_id, _ in enumerate(COMPANIES, start=1):
        roles = random.sample(list(ROLES_AND_REQUIRED_SKILLS.keys()), k=random.randint(2, 3))
        for role in roles:
            posted_at = NOW - timedelta(days=random.randint(3, 20))
            for skill_name in ROLES_AND_REQUIRED_SKILLS[role]:
                min_prof = random.choice([50, 55, 60, 65, 70])
                jd_rows.append((company_id, role, skill_id_by_name[skill_name], min_prof, iso(posted_at)))
                cur.execute(
                    "INSERT INTO events_log(event_type,payload_json,occurred_at,ingested_at) VALUES (?,?,?,?)",
                    ("job_requirement_posted",
                     json.dumps({"company_id": company_id, "role": role, "skill": skill_name, "min_proficiency": min_prof}),
                     iso(posted_at), iso(posted_at + timedelta(minutes=random.randint(1, 30)))),
                )
    for row in jd_rows:
        cur.execute(
            "INSERT INTO job_requirements(company_id,role_title,skill_id,min_proficiency,posted_at) VALUES (?,?,?,?,?)",
            row,
        )

    # --- students + skill assessments (student_skills) ---
    student_id = 1
    all_students = []  # (student_id, college_id, branch)
    for college_id, _ in enumerate(COLLEGES, start=1):
        n_students = 50 if college_id != 3 else 30  # Konkan Valley Poly intentionally smaller/newer onboarding
        for _ in range(n_students):
            branch = random.choice(BRANCHES)
            batch_year = random.choice([2025, 2026])
            name = f"Student_{student_id:04d}"
            cur.execute("INSERT INTO students VALUES (?,?,?,?,?)", (student_id, college_id, name, branch, batch_year))
            all_students.append((student_id, college_id, branch))
            student_id += 1

    for sid, college_id, branch in all_students:
        # each student assessed on a realistic subset of skills relevant-ish to CSE/IT vs core branches
        if branch in ("CSE", "IT"):
            pool = SKILLS
        else:
            pool = ["Excel", "Statistics", "Communication", "Problem Solving", "Aptitude", "DBMS", "Linux"]
        n_assessed = random.randint(6, 12)
        assessed_skills = random.sample(pool, k=min(n_assessed, len(pool)))
        for skill_name in assessed_skills:
            prof = round(random.gauss(58, 20), 1)
            prof = max(5, min(98, prof))  # clip to plausible range
            assessed_at = NOW - timedelta(days=random.randint(0, 45))

            # --- inject realistic messiness ---
            # 1) Konkan Valley Poly (college_id=3): assessment pipeline lands late -> stale freshness
            if college_id == 3:
                assessed_at = NOW - timedelta(days=random.randint(20, 40))
            # 2) ~2% null proficiency (sensor/assessment not scored yet, event landed anyway)
            if random.random() < 0.02:
                prof = None
            # 3) ~1% duplicate submissions (retry storms in the event pipeline)
            dup = random.random() < 0.01

            cur.execute(
                "INSERT INTO student_skills(student_id,skill_id,proficiency,assessed_at) VALUES (?,?,?,?)",
                (sid, skill_id_by_name[skill_name], prof, iso(assessed_at)),
            )
            cur.execute(
                "INSERT INTO events_log(event_type,payload_json,occurred_at,ingested_at) VALUES (?,?,?,?)",
                ("skill_assessment_recorded",
                 json.dumps({"student_id": sid, "skill": skill_name, "proficiency": prof}),
                 iso(assessed_at), iso(assessed_at + timedelta(minutes=random.randint(1, 15)))),
            )
            if dup:
                cur.execute(
                    "INSERT INTO student_skills(student_id,skill_id,proficiency,assessed_at) VALUES (?,?,?,?)",
                    (sid, skill_id_by_name[skill_name], prof, iso(assessed_at)),
                )

    # --- placement outcomes (upstream dependency: "Score + outcome data") ---
    # Deliberately partial: ~78% of students have outcome data yet, rest are "pending upstream".
    # This mirrors the study guide's note: "Waiting on: Score + outcome data. If it's late, your task slips."
    for sid, college_id, branch in all_students:
        if random.random() < 0.78:
            company_id = random.randint(1, len(COMPANIES))
            role = random.choice(list(ROLES_AND_REQUIRED_SKILLS.keys()))
            result = random.choices(["placed", "rejected", "pending"], weights=[0.32, 0.48, 0.20])[0]
            score = round(random.gauss(60, 15), 1)
            score = max(0, min(100, score))
            recorded_at = NOW - timedelta(days=random.randint(0, 15))
            # one out-of-range score slipped through upstream (data-quality bait, on purpose)
            if random.random() < 0.005:
                score = 143.0
            cur.execute(
                "INSERT INTO placement_outcomes(student_id,company_id,role_title,result,score,recorded_at) VALUES (?,?,?,?,?,?)",
                (sid, company_id, role, result, score, iso(recorded_at)),
            )
            cur.execute(
                "INSERT INTO events_log(event_type,payload_json,occurred_at,ingested_at) VALUES (?,?,?,?)",
                ("placement_outcome_recorded",
                 json.dumps({"student_id": sid, "company_id": company_id, "role": role, "result": result, "score": score}),
                 iso(recorded_at), iso(recorded_at + timedelta(minutes=random.randint(1, 20)))),
            )

    conn.commit()
    conn.close()
    print(f"Built {DB_PATH} — colleges={len(COLLEGES)}, students={len(all_students)}, "
          f"skills={len(SKILLS)}, companies={len(COMPANIES)}")


if __name__ == "__main__":
    build()
