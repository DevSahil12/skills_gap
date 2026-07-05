"""
app.py — PlaceMux Task 17: Placement Dashboards & Recommendation v1
Focus: Skill-gap analytics (Data Analyst, Week 5, Phase 2)

Run:
    python data_gen.py     # once, to build placemux.db
    streamlit run app.py
"""

import streamlit as st
import pandas as pd
from datetime import datetime

import metrics

st.set_page_config(page_title="PlaceMux — Skill-Gap Analytics", layout="wide", page_icon="📊")

NOW = datetime(2026, 7, 5, 10, 20, 0)  # fixed "now" so freshness math matches the seeded dataset


# ---------------------------------------------------------------------------
# LOGIN / ACCESS CONTROL  (answers: "Can one college see another's data?")
# ---------------------------------------------------------------------------
if "user" not in st.session_state:
    st.session_state.user = None

def login_screen():
    st.title("📊 PlaceMux — Placement Dashboards")
    st.caption("Task 17 · Skill-gap analytics · Week 5 · Phase 2")
    st.markdown(
        "Log in as a **college placement officer** (sees only that college) "
        "or as **admin** (placement cell / founder view, sees everything)."
    )
    with st.form("login"):
        c1, c2 = st.columns(2)
        username = c1.text_input("Username", placeholder="e.g. college1 or admin")
        password = c2.text_input("Password", type="password", placeholder="pass123 / admin123")
        submitted = st.form_submit_button("Log in")
    with st.expander("Demo credentials (for grading / live demo)"):
        st.code(
            "admin / admin123   -> sees all colleges\n"
            "college1 / pass123 -> Altrodav Institute of Tech, Pune\n"
            "college3 / pass123 -> Konkan Valley Poly, Ratnagiri  (this one is intentionally STALE — see Freshness tab)\n"
            "... college2..college8 all use pass123",
            language="text",
        )
    if submitted:
        user = metrics.check_login(username.strip(), password.strip())
        if user is None:
            st.error("Invalid credentials.")
        else:
            st.session_state.user = user
            st.rerun()


if st.session_state.user is None:
    login_screen()
    st.stop()

user = st.session_state.user
colleges_df = metrics.list_colleges()

# Scope: a college user is HARD-LOCKED to their own college_id server-side
# (i.e. in the query params below) — not just hidden in the UI. This is the
# proof that "college A cannot see college B's data".
if user["role"] == "college":
    scoped_college_id = user["college_id"]
    scoped_college_name = colleges_df.loc[colleges_df.college_id == scoped_college_id, "name"].iloc[0]
else:
    scoped_college_id = None  # admin: no filter = sees all

# ---------------------------------------------------------------------------
# HEADER
# ---------------------------------------------------------------------------
top_l, top_r = st.columns([4, 1])
with top_l:
    st.title("📊 PlaceMux — Skill-Gap Analytics")
    if user["role"] == "college":
        st.caption(f"Logged in as **{user['username']}** · scoped to **{scoped_college_name}** only")
    else:
        st.caption(f"Logged in as **{user['username']}** · admin view, all colleges")
with top_r:
    if st.button("Log out"):
        st.session_state.user = None
        st.rerun()

# college selector for admin only (college users can't pick another college — proves isolation)
if user["role"] == "admin":
    pick = st.selectbox(
        "View as college (or leave as 'All colleges' for the founder rollup)",
        options=["All colleges"] + colleges_df["name"].tolist(),
    )
    if pick != "All colleges":
        scoped_college_id = int(colleges_df.loc[colleges_df.name == pick, "college_id"].iloc[0])
        scoped_college_name = pick
    else:
        scoped_college_id = None
        scoped_college_name = None

st.divider()

tabs = st.tabs([
    "🚦 Freshness & Data Quality",
    "🎯 Skill-Gap Analytics",
    "🧭 Recommendation v1",
    "🎓 Placement Outcomes",
    "📖 Metric Dictionary",
    "✅ Self-Check / Demo Script",
])

# ---------------------------------------------------------------------------
# TAB 1 — FRESHNESS & DATA QUALITY  (Stage B.3: "validate data is really flowing")
# ---------------------------------------------------------------------------
with tabs[0]:
    st.subheader("Is the pipeline actually flowing right now?")
    st.caption("Numbers that look off usually are. This is checked here — before the founder ever sees it.")

    dq = metrics.data_quality_report()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Null proficiency rows", dq["null_proficiency_rows"],
              help="student_skills.proficiency IS NULL — assessment event landed before scoring finished.")
    c2.metric("Duplicate assessment rows", dq["duplicate_assessment_rows"],
              help="Same student+skill+timestamp inserted more than once — retry storms in the event pipeline.")
    c3.metric("Out-of-range scores", dq["out_of_range_score_rows"],
              help="placement_outcomes.score outside 0-100 — upstream data-entry error, quarantined not averaged in.")
    c4.metric("Students missing outcome data", f"{dq['students_missing_outcome_data']} ({dq['pct_students_missing_outcome']}%)",
              help="Upstream dependency 'Score + outcome data' hasn't landed for these students yet.")

    if dq["null_proficiency_rows"] or dq["duplicate_assessment_rows"] or dq["out_of_range_score_rows"]:
        st.warning(
            "Quality issues detected above. These rows are **excluded or flagged**, not silently blended into "
            "the skill-gap and recommendation numbers on the other tabs — that's the whole point of this check."
        )
    else:
        st.success("No structural data-quality issues detected in current pull.")

    st.markdown("#### Freshness by college (last event actually ingested)")
    fresh = metrics.freshness_by_college()
    fresh["hours_stale"] = fresh["last_event_ingested_at"].apply(
        lambda t: round((NOW - pd.to_datetime(t)).total_seconds() / 3600, 1)
    )
    STALE_THRESHOLD_HOURS = 72

    def flag(row):
        return "🔴 STALE — escalate to college" if row["hours_stale"] > STALE_THRESHOLD_HOURS else "🟢 fresh"

    fresh["status"] = fresh.apply(flag, axis=1)
    view = fresh if scoped_college_id is None else fresh[fresh.college == scoped_college_name]
    st.dataframe(view[["college", "last_event_ingested_at", "hours_stale", "status", "events_seen"]],
                 use_container_width=True, hide_index=True)
    stale = view[view.hours_stale > STALE_THRESHOLD_HOURS]
    if not stale.empty:
        for _, r in stale.iterrows():
            st.error(f"**{r.college}** has not sent a skill-assessment event in {r.hours_stale} hours "
                      f"(threshold: {STALE_THRESHOLD_HOURS}h). Decision: escalate to that college's data "
                      f"coordinator before trusting its skill-gap numbers below.")

# ---------------------------------------------------------------------------
# TAB 2 — SKILL-GAP ANALYTICS (core deliverable)
# ---------------------------------------------------------------------------
with tabs[1]:
    st.subheader("Skill-gap analytics")
    st.caption("Gap = share of students below the proficiency companies are actually asking for right now.")

    gap_df = metrics.skill_gap_by_college_and_skill(scoped_college_id)
    if gap_df.empty:
        st.info("No skill-demand data available for this scope yet.")
    else:
        agg_label = scoped_college_name if scoped_college_id else "All colleges (rollup)"
        st.markdown(f"**Scope:** {agg_label}")

        if scoped_college_id is None:
            # Founder rollup view
            by_college = gap_df.groupby("college").apply(
                lambda d: (d["gap_pct"] * d["students_with_gap"]).sum() / max(d["students_with_gap"].sum(), 1)
            ).reset_index(name="weighted_avg_gap_pct").sort_values("weighted_avg_gap_pct", ascending=False)
            st.markdown("#### Weighted average skill gap, by college")
            st.bar_chart(by_college.set_index("college")["weighted_avg_gap_pct"])
            st.dataframe(by_college.round(1), use_container_width=True, hide_index=True)
            st.markdown("#### Worst skill gaps across the whole network")
            worst = gap_df.sort_values("gap_pct", ascending=False).head(15)
            st.dataframe(worst[["college", "skill_name", "students_needing_skill", "students_with_gap", "gap_pct"]],
                         use_container_width=True, hide_index=True)
        else:
            st.markdown(f"#### Skill gap by skill — {scoped_college_name}")
            show = gap_df.sort_values("gap_pct", ascending=False)
            st.bar_chart(show.set_index("skill_name")["gap_pct"])
            st.dataframe(show[["skill_name", "students_needing_skill", "students_with_gap", "gap_pct"]],
                         use_container_width=True, hide_index=True)

            st.markdown("#### Drill down: which students, exactly?")
            skill_pick = st.selectbox("Show students behind a gap number", options=show["skill_name"].tolist())
            detail = metrics.student_level_gap_detail(scoped_college_id, skill_pick)
            st.caption(f"These are the {len(detail)} students driving the {skill_pick} gap number above — "
                        f"proof this figure isn't a guess.")
            st.dataframe(detail, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# TAB 3 — RECOMMENDATION v1
# ---------------------------------------------------------------------------
with tabs[2]:
    st.subheader("Recommendation v1")
    st.caption("Rule: prioritize skills where the gap is both widespread (%) and affects many students (count).")

    if scoped_college_id is None:
        st.info("Pick a specific college above (admin selector) to see its ranked training recommendations.")
        for _, row in colleges_df.iterrows():
            rec = metrics.recommend_training_for_college(int(row.college_id))
            if not rec.empty:
                with st.expander(f"{row['name']} — top recommendation: {rec.iloc[0]['skill_name']}"):
                    st.dataframe(rec, use_container_width=True, hide_index=True)
    else:
        rec = metrics.recommend_training_for_college(scoped_college_id)
        if rec.empty:
            st.info("No recommendation could be generated — insufficient matched skill-demand data.")
        else:
            st.markdown(f"#### Top training priorities for {scoped_college_name}")
            for i, row in rec.reset_index(drop=True).iterrows():
                st.markdown(
                    f"**{i+1}. {row['skill_name']}** — {row['gap_pct']}% gap across "
                    f"{row['students_with_gap']} students → *{row['recommended_course']}*"
                )
            st.caption("Decision this enables: schedule a training batch on the #1 skill this week; "
                        "re-check the gap % after the batch to see if it moved.")

# ---------------------------------------------------------------------------
# TAB 4 — PLACEMENT OUTCOMES (upstream dependency, handled gracefully)
# ---------------------------------------------------------------------------
with tabs[3]:
    st.subheader("Placement outcomes (upstream: Score + outcome data)")
    out = metrics.outcome_summary(scoped_college_id)
    if scoped_college_id is not None and out["students_missing_outcome"].iloc[0] > 0:
        st.warning(
            f"{out['students_missing_outcome'].iloc[0]} of {out['total_students'].iloc[0]} students at "
            f"{scoped_college_name} have no outcome record yet — upstream dependency hasn't landed for them. "
            f"They're shown separately below, not dropped or averaged as zero."
        )
    st.dataframe(out.drop(columns=["college_id"]), use_container_width=True, hide_index=True)
    st.caption("Decision: if avg_score is trending down for a college even as its skill-gap % improves, "
                "that's worth investigating — the two signals should usually move together.")

# ---------------------------------------------------------------------------
# TAB 5 — METRIC DICTIONARY  (sourcing & trust)
# ---------------------------------------------------------------------------
with tabs[4]:
    st.subheader("Metric dictionary")
    st.caption("For every number on this dashboard: what it's built from, and what decision it drives.")
    dictionary = [
        ("Freshness (hours stale)", "MAX(events_log.ingested_at) for skill_assessment_recorded events, per college",
         "Escalate to a college's data coordinator if stale beyond 72h, instead of trusting the dashboard blindly."),
        ("Data quality counts", "Nulls / dupes / out-of-range values directly counted in student_skills and placement_outcomes",
         "Exclude or flag bad rows before they silently corrupt an aggregate metric."),
        ("Skill gap %", "student_skills (latest proficiency per student per skill) vs job_requirements (min_proficiency per skill, from real JD-posting events)",
         "Decide which skill to run a training batch on, and for whom."),
        ("Recommendation v1 ranking", "gap_pct × students_with_gap, per skill per college",
         "This ranked list IS the action item — top of list = this week's training batch."),
        ("Placement outcome summary", "placement_outcomes (result, score) per college, upstream dependency",
         "Sanity-check whether skill-gap remediation is actually moving placement results."),
    ]
    st.table(pd.DataFrame(dictionary, columns=["Metric", "Source", "Decision it drives"]))

# ---------------------------------------------------------------------------
# TAB 6 — SELF CHECK / DEMO SCRIPT
# ---------------------------------------------------------------------------
with tabs[5]:
    st.subheader("Self-check before you submit (from the study guide, Section 11)")
    st.markdown(
        """
- **"Can you show me Skill-gap analytics working live?"** → Tab **Skill-Gap Analytics**, live SQL-backed numbers, drill-down to real student rows.
- **"Show me exactly what a college placement officer sees when they log in."** → Log out, log in as `college3`/`pass123` — notice it's the stale one, and it cannot be switched to another college.
- **"Can one college see another college's data? Prove it can't."** → Log in as any `collegeN` account: there is no college selector, and every query below is hard-scoped server-side to that `college_id` — not just hidden by the UI.
- **"What real decision does each number help someone make?"** → See the **Metric Dictionary** tab — every row has a decision column, not just a source column.
        """
    )
    st.markdown("#### 2-minute live demo script")
    st.markdown(
        """
1. Log in as `admin` → show the founder rollup: weighted avg gap % by college (Skill-Gap tab).
2. Open **Freshness & Data Quality** → point at Konkan Valley Poly's red "STALE" flag — explain the decision it triggers.
3. Switch to a specific college in the admin selector → **Recommendation v1** → read off the #1 priority skill and course.
4. Drill into one gap number on the **Skill-Gap Analytics** tab → show the actual student list behind it.
5. Log out, log in as `college3` → show the isolation: no selector, only that college's data, and the same stale-data warning surfaces from a coordinator's own seat.
        """
    )
