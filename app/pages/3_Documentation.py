"""Documentation page: shows the files in docs/, so the app and the repo share one source.

Diagrams are written in the docs as Mermaid text (a text format for flowcharts, which GitHub also draws).
The app shows pre-rendered SVG images of them from docs/diagrams/ (made by src/render_diagrams.py),
so nothing has to load or draw in the visitor's browser.
"""

import re
from pathlib import Path

import streamlit as st

from db import setup_page

DOCS = Path(__file__).resolve().parents[2] / "docs"
TABS = {
    "Requirements": "01_requirements.md",
    "Design": "02_design.md",
    "User guide": "03_user_guide.md",
    "Testing": "04_testing.md",
    "Setup & deployment": "05_setup_and_deployment.md",
    "Status & roadmap": "06_status_and_roadmap.md",
}
MERMAID_BLOCK = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)

setup_page("Documentation")
st.write("How Triage was specified, designed, built, tested and deployed: one document per stage of the software development life cycle.")

# Spec-style typography for this page only: modest headings, compact tables.
st.markdown(
    """
    <style>
    div.st-key-doc h1 { font-size: 1.6rem; font-weight: 700; margin-top: 0.6rem; }
    div.st-key-doc h2 { font-size: 1.2rem; font-weight: 700; margin-top: 1.4rem;
        padding-bottom: 0.3rem; border-bottom: 1px solid #e8cdbd; }
    div.st-key-doc h3 { font-size: 1.0rem; font-weight: 700; margin-top: 1rem; }
    div.st-key-doc p, div.st-key-doc li { font-size: 0.93rem; line-height: 1.55; }
    div.st-key-doc table { font-size: 0.85rem; }
    div.st-key-doc th { text-transform: uppercase; font-size: 0.72rem; letter-spacing: 0.04em; }
    div.st-key-doc td, div.st-key-doc th { padding: 0.35rem 0.6rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


VIEWBOX = re.compile(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"')


def show_diagram(svg: str) -> None:
    """Show at natural size, so diagram text matches across diagrams; wider than the page shrinks to fit."""
    width = float(VIEWBOX.search(svg).group(1))
    st.image(svg, width=int(width))


def show_doc(filename: str) -> None:
    """Render one markdown file, showing each Mermaid block as its pre-rendered image."""
    text = (DOCS / filename).read_text()
    text = re.sub(r"\]\((0\d_[a-z_&]+)\.md\)", r"](#)", text)   # links between files become plain text in the app
    position = 0
    for n, block in enumerate(MERMAID_BLOCK.finditer(text), start=1):
        st.markdown(text[position:block.start()])
        show_diagram((DOCS / "diagrams" / f"{Path(filename).stem}_{n}.svg").read_text())
        position = block.end()
    st.markdown(text[position:])


# One document at a time, chosen with a switcher.
choice = st.segmented_control("Document", list(TABS), default="Requirements", key="doc_choice",
                              label_visibility="collapsed") or "Requirements"
with st.container(key="doc"):
    show_doc(TABS[choice])
