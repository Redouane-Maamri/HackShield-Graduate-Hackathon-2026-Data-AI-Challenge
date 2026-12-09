"""Genere le PDF du rapport a partir de rapport.html (Edge ou Chrome en mode headless).

    python docs/rapport/build_pdf.py

- docs/rapport/ATLASMIND_VeriClaim_Rapport.pdf : version publique, versionnee, SANS adresses e-mail ;
- docs/rapport/private/ATLASMIND_VeriClaim_Rapport_complet.pdf : version a remettre aux organisateurs,
  AVEC les adresses lues dans docs/rapport/private/emails.json (dossier ignore par git).

Format de private/emails.json : {"email-redouane": "...", "email-fatima": "..."}
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome", "chromium", "msedge",
]


def browser() -> str:
    for b in BROWSERS:
        if Path(b).is_file() or shutil.which(b):
            return b
    sys.exit("Aucun navigateur Chromium trouve (Edge ou Chrome).")


def render(html: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "rapport.html"
        # base : les images (../screenshots/...) se resolvent depuis docs/rapport/
        src.write_text(html.replace("<head>", f'<head><base href="{HERE.as_uri()}/">', 1), "utf-8")
        subprocess.run([browser(), "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/profile",
                        "--no-pdf-header-footer", f"--print-to-pdf={out}", src.as_uri()],
                       check=True, capture_output=True, timeout=120)
    print(f"{out.relative_to(HERE.parents[1])} ({out.stat().st_size // 1024} Ko)")


def main() -> None:
    html = (HERE / "rapport.html").read_text("utf-8")
    render(html, HERE / "ATLASMIND_VeriClaim_Rapport.pdf")
    secrets = HERE / "private" / "emails.json"
    if secrets.is_file():
        emails = json.loads(secrets.read_text("utf-8"))
        full = re.sub(r'<td data-private="([\w-]+)">[^<]*</td>',
                      lambda m: f"<td>{emails.get(m.group(1), m.group(0))}</td>", html)
        render(full, HERE / "private" / "ATLASMIND_VeriClaim_Rapport_complet.pdf")
    else:
        print("private/emails.json absent : seule la version publique est generee.")


if __name__ == "__main__":
    main()
