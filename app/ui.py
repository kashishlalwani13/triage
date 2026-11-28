"""Look and feel shared by every page: the brand styles, the app header and the status pills.

Kept apart from db.py so data access and appearance can change independently.
Colors come from one palette below; pages never hard-code a color.
"""

import html

import streamlit as st

PALETTE = {
    "cream": "#fcf1ee",
    "card": "#ffffff",   # pure white, so cards stand out from the cream page
    "chip": "#f6e3e1",
    "blush": "#f1d5d5",
    "line": "#e8cdbd",
    "ink": "#2a1418",
    "muted": "#6b4a50",
    "deep": "#1c110b",
    "burgundy": "#7d2a3a",
    "gold": "#d9b37c",
    "gold_soft": "#f3e4c8",
    "leaf": "#44583a",
    "leaf_soft": "#e7eedf",
    "parchment": "#f2e8d5",
}

# Pill colors (background, text) for request types, statuses and SLA flags.
# Urgent or late things are burgundy, waiting things are gold, healthy things are leaf green.
P = PALETTE
PILLS = {
    "STAT": (P["burgundy"], "#fffaf7"),
    "EMERGENCY_REPLENISHMENT": (P["gold"], P["deep"]),
    "REGULAR": (P["chip"], P["muted"]),
    "SUBMITTED": (P["chip"], P["muted"]),
    "PENDING_APPROVAL": (P["gold_soft"], "#6b4a1e"),
    "APPROVED": (P["leaf_soft"], P["leaf"]),
    "ACKNOWLEDGED": (P["gold_soft"], "#6b4a1e"),
    "EXPEDITED": (P["blush"], P["burgundy"]),
    "FULFILLED": (P["leaf"], "#fffaf7"),
    "REJECTED": (P["chip"], P["muted"]),
    "ON_TRACK": (P["leaf_soft"], P["leaf"]),
    "AT_RISK": (P["gold_soft"], "#6b4a1e"),
    "BREACHED": (P["burgundy"], "#fffaf7"),
    # Invoice match: exception status and reason codes.
    "OPEN": (P["gold_soft"], "#6b4a1e"),
    "HELD": (P["blush"], P["burgundy"]),
    "PRICE_VAR": (P["burgundy"], "#fffaf7"),
    "QTY_OVER_RECEIPT": (P["burgundy"], "#fffaf7"),
    "DUP_INVOICE": (P["burgundy"], "#fffaf7"),
    "NO_RECEIPT": (P["gold"], P["deep"]),
    "UOM_NO_CONVERSION": (P["gold"], P["deep"]),
    "UOM_CONVERTED": (P["leaf_soft"], P["leaf"]),
    "MATCHED": (P["leaf"], "#fffaf7"),
}
# Plain-English names for database codes. Anything not listed is shown in sentence case ("PENDING_APPROVAL" ->
# "Pending approval"), so screens never show raw codes.
LABELS = {
    "STAT": "STAT", "ON_TRACK": "On track", "AT_RISK": "At risk", "BREACHED": "Breached",
    "PRICE_VAR": "Price variance", "QTY_OVER_RECEIPT": "Billed over receipt", "DUP_INVOICE": "Duplicate invoice",
    "NO_RECEIPT": "No receipt", "UOM_NO_CONVERSION": "Unit not convertible", "UOM_CONVERTED": "Matched after conversion",
    "MATCHED": "Matched", "ON_CALL_ADMIN": "On-Call Admin", "AP_CLERK": "AP Clerk", "SYSTEM": "System",
    "CALL_CENTER_AGENT": "Call-Center Agent",
    # STAT audit: the nurse's reason and the Buyer's verdict.
    "PATIENT_WAITING": "Patient waiting now", "PROCEDURE_STARTING": "Procedure about to start",
    "CODE_OR_RAPID_RESPONSE": "Code or rapid response", "OTHER": "Other", "NOT_RECORDED": "Not recorded",
    "STAT_JUSTIFIED": "STAT justified", "STAT_NOT_JUSTIFIED": "Not STAT-worthy", "POST_REVIEW": "Reviewed",
    "REVIEW": "Review", "OK": "OK", "HIGH_SHARE": "High share: review more", "TOO_FEW": "Too few reviews",
    "MIXED": "Mixed", "DIRECT": "Form", "CALL_CENTER": "Phone (call center)",
}


def label(code) -> str:
    """'EMERGENCY_REPLENISHMENT' -> 'Emergency replenishment'. Empty values stay empty."""
    if code is None or code != code:   # None or NaN (pandas uses NaN for a missing value)
        return ""
    code = str(code)
    return LABELS.get(code, code.replace("_", " ").capitalize())


def minutes(value) -> str:
    """Minutes as people read them: 42 -> '42 min', 135 -> '2 h 15 min', 8305 -> '5 d 18 h'. Missing -> '-'."""
    if value is None or value != value:
        return "-"
    m = int(round(float(value)))
    if m < 60:
        return f"{m} min"
    if m < 24 * 60:
        return f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")
    return f"{m // (24 * 60)} d" + (f" {m % (24 * 60) // 60} h" if m % (24 * 60) // 60 else "")

CSS = f"""
<style>
/* Streamlit's own top bar: make it blend in. */
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 2.2rem; max-width: 1200px; }}

/* App header bar, like an ERP's: product name, breadcrumb, who is acting. */
.tri-bar {{
  background: {P["deep"]}; color: {P["parchment"]}; border-radius: 0.8rem;
  padding: 0.9rem 1.3rem; display: flex; align-items: center; justify-content: space-between;
  gap: 1rem; flex-wrap: wrap; margin-bottom: 0.4rem;
}}
.tri-brand {{ font-family: 'Manrope', sans-serif; font-size: 1.35rem; font-weight: 800;
  color: {P["gold"]}; line-height: 1; letter-spacing: -0.01em; }}
.tri-brand small {{ font-family: 'Manrope', sans-serif; font-size: 0.8rem; color: {P["parchment"]};
  opacity: 0.75; margin-left: 0.6rem; letter-spacing: 0.04em; text-transform: uppercase; }}
.tri-crumb {{ font-size: 0.85rem; opacity: 0.8; }}
.tri-role {{ border: 1px solid {P["gold"]}; color: {P["gold"]}; border-radius: 999px;
  padding: 0.25rem 0.8rem; font-size: 0.8rem; font-weight: 600; white-space: nowrap; }}
.tri-note {{ font-size: 0.78rem; color: {P["muted"]}; margin: 0 0 1rem 0.2rem; }}

/* Status pills. */
.tri-pill {{ display: inline-block; border-radius: 999px; padding: 0.12rem 0.65rem; font-size: 0.74rem;
  font-weight: 700; letter-spacing: 0.03em; margin-right: 0.3rem; white-space: nowrap; }}

/* KPI tiles (st.metric). */
div[data-testid="stMetric"] {{ background: {P["card"]}; border: 1px solid {P["line"]};
  border-radius: 0.8rem; padding: 0.8rem 1rem; }}
div[data-testid="stMetricLabel"] p {{ color: {P["muted"]}; font-size: 0.8rem; text-transform: uppercase;
  letter-spacing: 0.05em; }}

/* Bordered containers become cards. Board cards get a colored left edge by urgency. */
div[data-testid="stVerticalBlockBorderWrapper"] {{ background: {P["card"]}; }}
div[class*="st-key-card-STAT"] {{ border-left: 6px solid {P["burgundy"]} !important; }}
div[class*="st-key-card-EMERGENCY_REPLENISHMENT"] {{ border-left: 6px solid {P["gold"]} !important; }}
div[class*="st-key-card-REGULAR"] {{ border-left: 6px solid {P["line"]} !important; }}
div[class*="st-key-card-"] {{ background: {P["card"]}; border-radius: 0.8rem; }}

/* Color-coded panels: a container with key "type-STAT-..." (or EMERGENCY_REPLENISHMENT / REGULAR) is tinted by
   request type, so urgency reads at a glance. Path cards on the dashboard use "path-...". */
div[class*="st-key-type-STAT"] {{ background: {P["blush"]}; border-left: 6px solid {P["burgundy"]};
  border-radius: 0.8rem; padding: 0.9rem 1.1rem; }}
div[class*="st-key-type-EMERGENCY_REPLENISHMENT"] {{ background: {P["gold_soft"]}; border-left: 6px solid {P["gold"]};
  border-radius: 0.8rem; padding: 0.9rem 1.1rem; }}
div[class*="st-key-type-REGULAR"] {{ background: {P["card"]}; border-left: 6px solid {P["line"]};
  border-radius: 0.8rem; padding: 0.9rem 1.1rem; }}
div[class*="st-key-path-"] {{ background: {P["card"]}; border: 1px solid {P["line"]}; border-radius: 0.8rem;
  padding: 0.9rem 1.1rem; }}
div[class*="st-key-path-MIXED"] {{ border: 2px solid {P["leaf"]}; background: {P["leaf_soft"]}; }}

/* Section headings: smaller and calmer than Streamlit's defaults. */
div[data-testid="stMarkdownContainer"] h3 {{ font-size: 1.15rem; margin-top: 0.8rem; }}

/* Expanders ("How this works") look like quiet links until opened. */
div[data-testid="stExpander"] details {{ border: 1px solid {P["line"]}; border-radius: 0.6rem; background: transparent; }}
div[data-testid="stExpander"] summary p {{ font-size: 0.85rem; color: {P["muted"]}; }}

/* The request form sits in one white card, so it reads as a form and not as part of the page. */
div[class*="st-key-form-card"] {{ background: {P["card"]}; border: 1px solid {P["line"]}; border-radius: 1rem;
  padding: 1.3rem 1.5rem; box-shadow: 0 1px 4px rgba(42, 20, 24, 0.06); }}

/* Module tiles on the home page. A plain title (not a heading, which gets a link icon) and a fixed-height blurb,
   so the four "Open" links line up. */
.tri-tile-title {{ font-size: 1.2rem; font-weight: 700; color: {P["ink"]}; margin: 0 0 0.35rem 0; }}
.tri-tile p {{ color: {P["muted"]}; font-size: 0.88rem; margin: 0; min-height: 2.8em; line-height: 1.4; }}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.tri-tile) {{ box-shadow: 0 1px 4px rgba(42, 20, 24, 0.06); }}
</style>
"""


def apply_style() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, role_label: str, note: str) -> None:
    """The dark bar at the top of every page, then the simulated-data note."""
    crumb = "Home" if title == "Triage" else f"Home › {html.escape(title)}"
    st.markdown(
        f"""
        <div class="tri-bar">
          <div><span class="tri-brand">Triage<small>Supply requests</small></span></div>
          <div class="tri-crumb">{crumb}</div>
          <div class="tri-role">Acting as · {html.escape(role_label)}</div>
        </div>
        <div class="tri-note">{html.escape(note)}</div>
        """,
        unsafe_allow_html=True,
    )


def details(body: str, title: str = "How this works") -> None:
    """Explanations stay one click away instead of filling the screen."""
    with st.expander(title, icon=":material/info:"):
        st.markdown(body)


def pill(code) -> str:
    """HTML for one colored status pill, e.g. pill('STAT'). Unknown codes get the neutral style; empty gives nothing."""
    text = label(code)
    if not text:
        return ""
    background, color = PILLS.get(str(code), (P["chip"], P["muted"]))
    return f'<span class="tri-pill" style="background:{background};color:{color}">{html.escape(text)}</span>'
