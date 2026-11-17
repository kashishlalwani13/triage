"""Render the Mermaid diagrams in docs/*.md to SVG images in docs/diagrams/.

Run:  python src/render_diagrams.py      (needs Google Chrome installed; re-run after editing a diagram)

The docs keep each diagram as Mermaid text (the source, which GitHub also draws). The app shows the pre-rendered
SVGs instead of drawing diagrams in the visitor's browser, so nothing depends on a script loading at view time.
Output: docs/diagrams/<doc name>_<n>.svg, numbered in the order the diagrams appear.
"""

import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DOCS = Path("docs")
OUT = DOCS / "diagrams"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
MERMAID_JS = "https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"
MERMAID_BLOCK = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
SVG = re.compile(r"<svg\b.*?</svg>", re.DOTALL)

# Brand palette, matching app/ui.py.
THEME = """{
  startOnLoad: true, theme: "base",
  flowchart: { htmlLabels: false, curve: "basis", nodeSpacing: 40, rankSpacing: 50 },
  state: { useMaxWidth: true },
  themeVariables: {
    fontFamily: "Helvetica, Arial, sans-serif", fontSize: "20px",
    primaryColor: "#fffaf7", primaryBorderColor: "#7d2a3a", primaryTextColor: "#2a1418",
    lineColor: "#6b4a50", secondaryColor: "#f6e3e1", tertiaryColor: "#fcf1ee"
  }
}"""


def render(diagram: str) -> str:
    """Draw one diagram in headless Chrome and return the resulting SVG."""
    page = (f'<html><body><pre class="mermaid">{html.escape(diagram)}</pre>'
            f'<script src="{MERMAID_JS}"></script><script>mermaid.initialize({THEME});</script></body></html>')
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
        f.write(page)
    dom = subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=8000", "--dump-dom", f"file://{f.name}"],
        capture_output=True, text=True, check=True,
    ).stdout
    svg = SVG.search(dom)
    if not svg or 'aria-roledescription="error"' in svg.group(0):
        sys.exit(f"Mermaid could not draw this diagram:\n{diagram}")
    return html.unescape(svg.group(0)) if "&lt;svg" in svg.group(0) else svg.group(0)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for doc in sorted(DOCS.glob("*.md")):
        for n, block in enumerate(MERMAID_BLOCK.finditer(doc.read_text()), start=1):
            path = OUT / f"{doc.stem}_{n}.svg"
            path.write_text(render(block.group(1)))
            print(f"Rendered {path}")


if __name__ == "__main__":
    main()
