import json
import os
from datetime import datetime
import streamlit as st
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

try:
    from supabase import create_client
    SUPABASE_AVAILABLE = True
except ImportError:
    SUPABASE_AVAILABLE = False

# --- PAGE CONFIG & CALM HUMAN-FIRST STYLING ---
st.set_page_config(
    page_title="CampusEase | Human-First Student Support",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .main { background-color: #F7F9F8; }
    .hero-box {
        background: linear-gradient(135deg, #1E3A3A 0%, #2C5E5A 100%);
        padding: 1.6rem 2rem;
        border-radius: 16px;
        color: white;
        margin-bottom: 1.2rem;
    }
    .hero-box h1 { color: #FFFFFF; margin-bottom: 0.3rem; font-size: 2rem; }
    .hero-box p { color: #D8ECEA; font-size: 1rem; margin: 0; }
    .card {
        background: white;
        padding: 1.4rem;
        border-radius: 14px;
        border: 1px solid #E2E8E6;
        box-shadow: 0 2px 8px rgba(0,0,0,0.03);
        margin-bottom: 1rem;
    }
    .kb-card {
        background: #FFFFFF;
        padding: 1rem 1.2rem;
        border-radius: 12px;
        border: 1px solid #E2E8E6;
        margin-bottom: 0.8rem;
    }
    .step-pill-active {
        background: #1E3A3A; color: white; padding: 8px 14px;
        border-radius: 10px; font-weight: 600; text-align: center;
    }
    .step-pill-inactive {
        background: #E6ECEA; color: #4B5E5A; padding: 8px 14px;
        border-radius: 10px; font-weight: 500; text-align: center;
    }
    .badge-low { background:#E3F5EA; color:#136F3A; padding:4px 12px; border-radius:20px; font-weight:600; font-size:0.85rem; }
    .badge-mod { background:#FEF3C7; color:#92400E; padding:4px 12px; border-radius:20px; font-weight:600; font-size:0.85rem; }
    .badge-high { background:#FEE2E2; color:#991B1B; padding:4px 12px; border-radius:20px; font-weight:600; font-size:0.85rem; }
</style>
""", unsafe_allow_html=True)

# --- STRUCTURED OUTPUT SCHEMA ---
class SupportPlan(BaseModel):
    empathy_message: str = Field(description="Warm, validating 2-sentence response in plain human language.")
    urgency_tier: str = Field(description="One of: Low, Moderate, High")
    matched_department: str = Field(description="Best matching university department from the policy list.")
    estimated_resolution: str = Field(description="How fast this resolves compared to the 3-week counseling queue.")
    checklist_steps: list[str] = Field(description="3 concrete, immediate self-service steps the student can do right now.")
    auto_drafted_request: str = Field(description="A ready-to-send short request email/note to the matched department.")
    handoff_brief: str = Field(description="3-bullet concise summary for a human advisor so the student never repeats their story.")

@st.cache_data
def load_policies():
    with open("policies.json", "r", encoding="utf-8") as f:
        return json.load(f)

def get_secret(name: str) -> str:
    val = os.getenv(name, "")
    if not val:
        try:
            val = st.secrets.get(name, "")
        except Exception:
            val = ""
    return str(val).strip()

def get_supabase():
    url = get_secret("SUPABASE_URL")
    key = get_secret("SUPABASE_KEY")
    if SUPABASE_AVAILABLE and url and key:
        try:
            return create_client(url, key)
        except Exception:
            return None
    return None

def log_to_db(table_name: str, payload: dict):
    sb = get_supabase()
    if sb:
        try:
            sb.table(table_name).insert(payload).execute()
            return True
        except Exception:
            pass
    st.session_state.setdefault(table_name, []).append(payload)
    return False

def fallback_plan(student_input: str, selected_category: str, policies: list) -> SupportPlan:
    text = student_input.lower()
    keyword_map = {
        "visa": "11. International",
        "frro": "11. International",
        "homesick": "11. International",
        "international": "11. International",
        "harass": "12. Campus Safety",
        "unsafe": "12. Campus Safety",
        "bully": "12. Campus Safety",
        "threat": "12. Campus Safety",
        "adhd": "9. Accessibility",
        "disability": "9. Accessibility",
        "extra time": "9. Accessibility",
        "placement": "10. Career Services",
        "interview": "10. Career Services",
        "career": "10. Career Services",
        "hostel": "3. Hostel",
        "roommate": "3. Hostel",
        "sleep": "8. Campus Health",
        "fatigue": "8. Campus Health",
        "counsel": "6. Student Counseling",
        "lonely": "7. Peer Support",
        "isolated": "7. Peer Support",
        "midterm": "5. Examination Cell",
        "extension": "5. Examination Cell",
    }
    matched = None
    for kw, dept_prefix in keyword_map.items():
        if kw in text:
            matched = next((p for p in policies if p["department"].startswith(dept_prefix)), None)
            if matched:
                break
    if not matched:
        matched = next((p for p in policies if p["category"] == selected_category), policies[0])

    urgency = "High" if any(w in text for w in ["unsafe", "harass", "crisis", "panic", "isolated", "threat"]) else "Moderate"
    return SupportPlan(
        empathy_message="It makes complete sense that you're stressed right now—navigating university procedures on top of everything else is exhausting. Let's get this routed to the right team immediately.",
        urgency_tier=urgency,
        matched_department=matched["department"],
        estimated_resolution=f"{matched['sla']} (vs. 3-week general queue)",
        checklist_steps=matched["steps"],
        auto_drafted_request=(
            f"Subject: Priority Support Request – {matched['policy_title']}\n\n"
            f"Dear {matched['department']} Team,\n\n"
            f"I am reaching out regarding {matched['policy_title'].lower()} ({student_input.strip()}). "
            f"Could you kindly review my request and guide me on the immediate next step?\n\n"
            f"Thank you,\nAnanya (1st Year Undergraduate)"
        ),
        handoff_brief=(
            f"• Student requested urgent assistance: \"{student_input.strip()}\".\n"
            f"• Auto-routed to {matched['department']} under {matched['policy_title']}.\n"
            f"• Pre-triaged via CampusEase to bypass the 3-week general counseling queue."
        )
    )

def generate_support_plan(student_input: str, selected_category: str, policies: list) -> SupportPlan:
    api_key = get_secret("GEMINI_API_KEY")
    if not api_key:
        return fallback_plan(student_input, selected_category, policies)

    client = genai.Client(api_key=api_key)
    prompt = f"""
    You are CampusEase, a warm, human-centered university support assistant replacing 12 confusing department portals and a 3-week appointment waitlist.

    Student Selected Category: {selected_category}
    Student Message: "{student_input}"

    University Support Policies (across 12 departments):
    {json.dumps(policies, indent=2)}

    Analyze the student's situation empathetically. Identify whether this can be solved immediately via self-service steps, draft the exact administrative request email/form for them so they save time, and prepare a concise 3-bullet handoff brief in case they choose to talk to a human advisor.
    """

    for model_name in ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=SupportPlan,
                    temperature=0.3
                )
            )
            return SupportPlan.model_validate_json(response.text)
        except Exception:
            continue

    return fallback_plan(student_input, selected_category, policies)

# --- SESSION STATE ---
if "step" not in st.session_state:
    st.session_state.step = 1
if "plan" not in st.session_state:
    st.session_state.plan = None
if "student_query" not in st.session_state:
    st.session_state.student_query = ""
if "category" not in st.session_state:
    st.session_state.category = "Fees & Housing"
if "escalated" not in st.session_state:
    st.session_state.escalated = False

policies = load_policies()

# --- TOP BANNER ---
st.markdown("""
<div class="hero-box">
    <h1>🌿 CampusEase</h1>
    <p>One simple, human place to get unstuck — no department guesswork, no 3-week waitlists.</p>
</div>
""", unsafe_allow_html=True)

with st.expander("🆘 Need urgent emotional support right now? (Instant 24/7 Campus Crisis Line)"):
    st.error("**Immediate Support Available:** Call Campus Crisis Helpline **1800-555-0199** or walk into **Student Wellness Room 102** (Zero wait time, confidential).")

# --- STEP NAVIGATION BAR ---
nav1, nav2, nav3 = st.columns(3)
with nav1:
    cls1 = "step-pill-active" if st.session_state.step == 1 else "step-pill-inactive"
    st.markdown(f'<div class="{cls1}">Step 1: Share Your Situation</div>', unsafe_allow_html=True)
    if st.session_state.step > 1:
        if st.button("← Edit Issue", key="nav_btn_1", use_container_width=True):
            st.session_state.step = 1
            st.rerun()

with nav2:
    cls2 = "step-pill-active" if st.session_state.step == 2 else "step-pill-inactive"
    st.markdown(f'<div class="{cls2}">Step 2: Instant Self-Service Plan</div>', unsafe_allow_html=True)
    if st.session_state.plan and st.session_state.step != 2:
        if st.button("View Action Plan", key="nav_btn_2", use_container_width=True):
            st.session_state.step = 2
            st.rerun()

with nav3:
    cls3 = "step-pill-active" if st.session_state.step == 3 else "step-pill-inactive"
    st.markdown(f'<div class="{cls3}">Step 3: 1-Click Human Check-In</div>', unsafe_allow_html=True)
    if st.session_state.plan and st.session_state.step != 3:
        if st.button("Talk to Human →", key="nav_btn_3", use_container_width=True):
            st.session_state.step = 3
            st.rerun()

st.write("")

# ==========================================
# SCREEN 1: HUMAN-FIRST SITUATION PICKER + SELF-BROWSE KB
# ==========================================
if st.session_state.step == 1:
    st.subheader("What's weighing on you today?")
    st.caption("Pick what feels closest, or just type in your own words below.")

    c1, c2, c3, c4 = st.columns(4)
    if c1.button("📚 Exam & Academic Pressure", use_container_width=True):
        st.session_state.category = "Exam & Academic Pressure"
    if c2.button("💳 Fees, Aid & Housing", use_container_width=True):
        st.session_state.category = "Fees & Housing"
    if c3.button("💛 Feeling Overwhelmed / Lonely", use_container_width=True):
        st.session_state.category = "Feeling Overwhelmed or Lonely"
    if c4.button("😴 Health & Sleep Burnout", use_container_width=True):
        st.session_state.category = "Health & Sleep"

    st.markdown("**Quick Demo Scenarios (for live walkthrough):**")
    d1, d2, d3 = st.columns(3)
    if d1.button("Demo 1: Scholarship Hold + Fine Panic", use_container_width=True):
        st.session_state.category = "Fees & Housing"
        st.session_state.student_query = "My scholarship hasn't credited yet and tomorrow is the hostel fee deadline. I can't sleep because I'm worried about the late fine and losing my room."
    if d2.button("Demo 2: Overlapping Midterms Burnout", use_container_width=True):
        st.session_state.category = "Exam & Academic Pressure"
        st.session_state.student_query = "I have three project submissions and a midterm in 48 hours and I'm completely frozen. I don't know which department handles short extensions."
    if d3.button("Demo 3: Acute Isolation & Anxiety", use_container_width=True):
        st.session_state.category = "Feeling Overwhelmed or Lonely"
        st.session_state.student_query = "I'm a 1st-year living away from home for the first time. I feel totally isolated, skipping classes, and I don't think I can wait 3 weeks to talk to someone."

    user_text = st.text_area(
        f"Selected area: **{st.session_state.category}** — Tell us what's happening in your own words:",
        value=st.session_state.student_query,
        height=110,
        placeholder="Example: My scholarship is delayed and I'm panicking about the late fee..."
    )

    if st.button("✨ Find My Simplest Next Step →", type="primary"):
        if user_text.strip():
            st.session_state.student_query = user_text
            st.session_state.escalated = False
            with st.spinner("Matching campus policies & preparing your personal action plan..."):
                plan = generate_support_plan(user_text, st.session_state.category, policies)
                st.session_state.plan = plan
                log_to_db("self_service_plans", {
                    "timestamp": datetime.utcnow().isoformat(),
                    "category": st.session_state.category,
                    "query": user_text,
                    "department": plan.matched_department,
                    "urgency": plan.urgency_tier
                })
            st.session_state.step = 2
            st.rerun()
        else:
            st.warning("Please type a sentence or click one of the quick demo scenarios above.")

    # --- SELF-BROWSE 12-DEPARTMENT KNOWLEDGE BASE ---
    st.divider()
    with st.expander("📚 Prefer to figure it out yourself? Browse all 12 Departments & Self-Service Policies"):
        st.caption("All 12 university departments and their instant self-service checklists unified in one place:")
        kb_filter = st.selectbox(
            "Filter by support area:",
            ["All 12 Departments", "Fees & Housing", "Exam & Academic Pressure", "Feeling Overwhelmed or Lonely", "Health & Sleep"]
        )
        filtered_policies = (
            policies if kb_filter == "All 12 Departments"
            else [p for p in policies if p["category"] == kb_filter]
        )
        for p in filtered_policies:
            steps_html = "".join([f"<li>{s}</li>" for s in p["steps"]])
            st.markdown(f"""
            <div class="kb-card">
                <strong>{p['department']}</strong> &nbsp;•&nbsp; <span style="color:#2C5E5A; font-weight:600;">{p['policy_title']}</span>
                <span style="float:right; background:#EEF4F2; padding:2px 10px; border-radius:12px; font-size:0.8rem;">SLA: {p['sla']}</span>
                <ul style="margin-top:0.5rem; margin-bottom:0.2rem; color:#374151;">{steps_html}</ul>
            </div>
            """, unsafe_allow_html=True)

# ==========================================
# SCREEN 2: GUIDED SELF-SERVICE ACTION PLAN
# ==========================================
elif st.session_state.step == 2 and st.session_state.plan:
    plan: SupportPlan = st.session_state.plan
    st.subheader("Your Personal Self-Service Action Plan")

    badge_class = "badge-low" if plan.urgency_tier == "Low" else ("badge-mod" if plan.urgency_tier == "Moderate" else "badge-high")
    st.markdown(f"""
    <div class="card">
        <span class="{badge_class}">Urgency: {plan.urgency_tier}</span>
        &nbsp;&nbsp;<strong>Direct Match:</strong> {plan.matched_department}
        &nbsp;&nbsp;|&nbsp;&nbsp;<strong>Expected Resolution:</strong> {plan.estimated_resolution}
        <p style="margin-top: 0.9rem; font-size: 1.05rem; color: #1F2937;">{plan.empathy_message}</p>
    </div>
    """, unsafe_allow_html=True)

    col_left, col_right = st.columns([1, 1])

    with col_left:
        st.markdown("#### ✅ Instant Self-Service Checklist")
        st.caption("Complete these steps right now without waiting in a queue:")
        for idx, step in enumerate(plan.checklist_steps, 1):
            st.checkbox(f"**Step {idx}:** {step}", key=f"step_{idx}")

    with col_right:
        st.markdown("#### ✉️ Auto-Drafted Request (Ready to Send)")
        st.caption("We pre-wrote this for you based on university policy:")
        st.text_area("Review or edit before sending:", value=plan.auto_drafted_request, height=175)
        if st.button("📨 Send Request Directly to Department"):
            st.success(f"Sent to **{plan.matched_department}**! Ticket #CE-2048 created — no manual form needed.")

    st.divider()
    b1, b2 = st.columns([1, 2])
    with b1:
        if st.button("← Back to Edit Issue", use_container_width=True):
            st.session_state.step = 1
            st.rerun()
    with b2:
        if st.button("🤝 Still want to talk to a real person? Book 1-Click Check-In →", type="primary", use_container_width=True):
            st.session_state.step = 3
            st.rerun()

# ==========================================
# SCREEN 3: ONE-CLICK HUMAN ESCALATION
# ==========================================
elif st.session_state.step == 3 and st.session_state.plan:
    plan: SupportPlan = st.session_state.plan
    st.subheader("1-Click Human Advisor Check-In")
    st.caption("Skip the 3-week waitlist and never repeat your story. One click sends your pre-filled summary straight to a human advisor.")

    st.info(f"**Auto-Generated Advisor Handoff Brief (No repeated intake):**\n\n{plan.handoff_brief}")

    slot_choice = st.selectbox(
        "Choose your preferred human check-in:",
        [
            "Today, 4:30 PM — 15-min Peer Wellbeing Listener (Zoom)",
            "Tomorrow, 10:00 AM — Direct Specialist Call (" + plan.matched_department + ")",
            "Tomorrow, 2:00 PM — In-Person Drop-In (Student Hub Room 104)"
        ]
    )

    c_back, c_confirm = st.columns([1, 2])
    with c_back:
        if st.button("← Back to Action Plan", use_container_width=True):
            st.session_state.step = 2
            st.rerun()
    with c_confirm:
        if st.button("🤝 Confirm 1-Click Human Check-In", type="primary", use_container_width=True):
            st.session_state.escalated = True
            log_to_db("escalated_cases", {
                "timestamp": datetime.utcnow().isoformat(),
                "department": plan.matched_department,
                "urgency": plan.urgency_tier,
                "slot": slot_choice,
                "handoff_brief": plan.handoff_brief
            })

    if st.session_state.escalated:
        st.success(f"✅ **Confirmed!** Your slot (**{slot_choice}**) is booked, and your brief has been shared with **{plan.matched_department}** so you don't have to explain everything from scratch.")
        if st.button("Start a New Support Request"):
            st.session_state.step = 1
            st.session_state.plan = None
            st.session_state.student_query = ""
            st.session_state.escalated = False
            st.rerun()
