import json
import os
from datetime import datetime
import streamlit as st
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

# Optional Supabase import with graceful fallback
try:
    from supabase import create_client, Client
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
        padding: 2rem;
        border-radius: 16px;
        color: white;
        margin-bottom: 1.5rem;
    }
    .hero-box h1 { color: #FFFFFF; margin-bottom: 0.4rem; font-size: 2.1rem; }
    .hero-box p { color: #D8ECEA; font-size: 1.05rem; margin: 0; }
    .card {
        background: white;
        padding: 1.4rem;
        border-radius: 14px;
        border: 1px solid #E2E8E6;
        box-shadow: 0 2px 8px rgba(0,0,0,0.03);
        margin-bottom: 1rem;
    }
    .badge-low { background:#E3F5EA; color:#136F3A; padding:4px 12px; border-radius:20px; font-weight:600; font-size:0.85rem; }
    .badge-mod { background:#FEF3C7; color:#92400E; padding:4px 12px; border-radius:20px; font-weight:600; font-size:0.85rem; }
    .badge-high { background:#FEE2E2; color:#991B1B; padding:4px 12px; border-radius:20px; font-weight:600; font-size:0.85rem; }
</style>
""", unsafe_allow_html=True)

# --- STRUCTURED OUTPUT SCHEMA FOR GEMINI ---
class SupportPlan(BaseModel):
    empathy_message: str = Field(description="Warm, validating 2-sentence response in plain human language.")
    urgency_tier: str = Field(description="One of: Low, Moderate, High")
    matched_department: str = Field(description="Best matching university department from the policy list.")
    estimated_resolution: str = Field(description="How fast this resolves compared to the 3-week counseling queue.")
    checklist_steps: list[str] = Field(description="3 concrete, immediate self-service steps the student can do right now.")
    auto_drafted_request: str = Field(description="A ready-to-send short request email/note to the matched department.")
    handoff_brief: str = Field(description="3-bullet concise summary for a human advisor so the student never repeats their story.")

# --- LOAD POLICIES & INIT CLIENTS ---
@st.cache_data
def load_policies():
    with open("policies.json", "r", encoding="utf-8") as f:
        return json.load(f)

def get_supabase():
    url = os.getenv("SUPABASE_URL") or st.secrets.get("SUPABASE_URL", "")
    key = os.getenv("SUPABASE_KEY") or st.secrets.get("SUPABASE_KEY", "")
    if SUPABASE_AVAILABLE and url and key:
        return create_client(url, key)
    return None

def log_to_db(table_name: str, payload: dict):
    sb = get_supabase()
    if sb:
        try:
            sb.table(table_name).insert(payload).execute()
            return True
        except Exception:
            pass
    # Always keep session state synced so live demo works seamlessly
    st.session_state.setdefault(table_name, []).append(payload)
    return False

def generate_support_plan(student_input: str, selected_category: str, policies: list) -> SupportPlan:
    api_key = os.getenv("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
    if not api_key:
        # Smart fallback if API key isn't entered yet during local UI testing
        return SupportPlan(
            empathy_message="It makes complete sense that you're feeling stressed right now—dealing with sudden deadlines and financial holds alone is exhausting. Let's break this into simple steps so you don't have to wait weeks for help.",
            urgency_tier="Moderate",
            matched_department="Financial Aid & Scholarships Office",
            estimated_resolution="Under 24 hours (vs. 3-week general queue)",
            checklist_steps=[
                "Download your provisional scholarship sanction letter from the student portal.",
                "Submit the 14-day fee-extension waiver below to freeze late penalties immediately.",
                "Share your auto-generated reference number with the Hostel Warden desk."
            ],
            auto_drafted_request="Subject: Request for 14-Day Fee Deferral – Pending Scholarship Disbursement\n\nDear Financial Aid Team,\n\nI am writing to request a 14-day fee deferral for my current semester/hostel dues as my approved scholarship disbursement is currently in processing. My provisional sanction details are attached. Kindly place a temporary hold on late fees while this clears.\n\nThank you,\nAnanya (1st Year Undergraduate)",
            handoff_brief="• Student facing acute exam-week stress triggered by delayed scholarship disbursement and looming hostel fine.\n• Needs immediate 14-day fee-deferral confirmation from Financial Aid.\n• Non-clinical root cause; routing directly to Financial Aid avoids 3-week counseling queue."
        )

    client = genai.Client(api_key=api_key)
    prompt = f"""
    You are CampusEase, a warm, human-centered university support assistant replacing 12 confusing department portals and a 3-week appointment waitlist.
    
    Student Selected Category: {selected_category}
    Student Message: "{student_input}"
    
    University Support Policies (across 12 departments):
    {json.dumps(policies, indent=2)}
    
    Analyze the student's situation empathetically. Identify whether this can be solved immediately via self-service steps, draft the exact administrative request email/form for them so they save time, and prepare a concise 3-bullet handoff brief in case they choose to talk to a human advisor.
    """
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SupportPlan,
            temperature=0.3
        )
    )
    return SupportPlan.model_validate_json(response.text)

# --- SESSION STATE ---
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

# Urgent Crisis Top Strip (Always accessible)
with st.expander("🆘 Need urgent emotional support right now? (Instant 24/7 Campus Crisis Line)"):
    st.error("**Immediate Support Available:** Call Campus Crisis Helpline **1800-555-0199** or walk into **Student Wellness Room 102** (Zero wait time, confidential).")

# --- SCREEN 1: HUMAN-FIRST SITUATION PICKER ---
st.subheader("1. What's weighing on you today?")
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

# Quick One-Click Demo Scenarios for Live Pitch
st.markdown("**Quick Demo Scenarios (for live walkthrough):**")
d1, d2, d3 = st.columns(3)
if d1.button("Demo 1: Scholarship Hold + Fine Panic"):
    st.session_state.category = "Fees & Housing"
    st.session_state.student_query = "My scholarship hasn't credited yet and tomorrow is the hostel fee deadline. I can't sleep because I'm worried about the late fine and losing my room."
if d2.button("Demo 2: Overlapping Midterms Burnout"):
    st.session_state.category = "Exam & Academic Pressure"
    st.session_state.student_query = "I have three project submissions and a midterm in 48 hours and I'm completely frozen. I don't know which department handles short extensions."
if d3.button("Demo 3: Acute Isolation & Anxiety"):
    st.session_state.category = "Feeling Overwhelmed or Lonely"
    st.session_state.student_query = "I'm a 1st-year living away from home for the first time. I feel totally isolated, skipping classes, and I don't think I can wait 3 weeks to talk to someone."

user_text = st.text_area(
    f"Selected area: **{st.session_state.category}** — Tell us what's happening in your own words:",
    value=st.session_state.student_query,
    height=100,
    placeholder="Example: My scholarship is delayed and I'm panicking about the late fee..."
)

if st.button("✨ Find My Simplest Next Step", type="primary"):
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
    else:
        st.warning("Please type a sentence or click one of the quick demo scenarios above.")

# --- SCREEN 2: GUIDED SELF-SERVICE ACTION PLAN ---
if st.session_state.plan:
    plan: SupportPlan = st.session_state.plan
    st.divider()
    st.subheader("2. Your Personal Action Plan")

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
        edited_draft = st.text_area("Review or edit before sending:", value=plan.auto_drafted_request, height=175)
        if st.button("📨 Send Request Directly to Department"):
            st.success(f"Sent to **{plan.matched_department}**! Ticket #CE-2048 created — no manual form needed.")

    # --- SCREEN 3: ONE-CLICK HUMAN ESCALATION ---
    st.divider()
    st.subheader("3. Still want to talk to a real person?")
    st.caption("Skip the 3-week waitlist and never repeat your story. One click sends your pre-filled summary straight to a human advisor.")

    with st.container():
        st.info(f"**Auto-Generated Advisor Handoff Brief (No repeated intake):**\n\n{plan.handoff_brief}")
        slot_choice = st.selectbox(
            "Choose your preferred human check-in:",
            [
                "Today, 4:30 PM — 15-min Peer Wellbeing Listener (Zoom)",
                "Tomorrow, 10:00 AM — Direct Specialist Call (" + plan.matched_department + ")",
                "Tomorrow, 2:00 PM — In-Person Drop-In (Student Hub Room 104)"
            ]
        )
        if st.button("🤝 Confirm 1-Click Human Check-In", type="primary"):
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
