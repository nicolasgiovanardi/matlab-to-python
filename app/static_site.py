"""Build the static demo: recorded runs replayed in the browser, no server.

Why: new Docker Spaces on Hugging Face need a paid plan (since mid-2026); static Spaces are free.
A static page can't run Octave or call the API, so it replays real recorded runs of the tool,
and says so plainly. The live tool runs locally or from the Docker image.

    python -m app.static_site dist/ [--repo-url https://github.com/...]

The output folder is the whole Space: index.html, app.js, style.css, demo.json, README.md.
"""
from __future__ import annotations

import argparse
import json
import shutil
from html import escape
from pathlib import Path

from app.replay import recording_key
from app.server import EXAMPLES

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
RECORDINGS = ROOT / "app" / "recordings"


def _banner(repo_url: str | None) -> str:
    where = (f'<a href="{escape(repo_url, quote=True)}">instructions on GitHub</a>' if repo_url
             else "instructions in the project's README")
    return ('  <div class="demo-banner" role="note"><strong>Recorded demo.</strong> These are real runs '
            "of the tool, recorded and replayed in your browser: Codestral translated, GNU&nbsp;Octave "
            "checked every value, and Mistral Large repaired what differed. To check your own MATLAB, "
            f"run the tool on your computer: {where}.</div>\n")


def build(out: Path, recordings: Path = RECORDINGS, repo_url: str | None = None) -> Path:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    html = (STATIC / "index.html").read_text()
    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n  <meta name="mm-mode" content="replay">', 1)
    html = html.replace("/static/", "./")
    html = html.replace("<body>\n", "<body>\n" + _banner(repo_url), 1)
    (out / "index.html").write_text(html)
    for name in ("app.js", "style.css"):
        shutil.copyfile(STATIC / name, out / name)

    examples = []
    for ex_id, title, description in EXAMPLES:
        path = Path(recordings) / f"{recording_key((ROOT / 'benchmark' / 'scripts' / f'{ex_id}.m').read_text(), 'agent')}.json"
        if path.exists():
            rec = json.loads(path.read_text())
            examples.append({"id": ex_id, "title": title, "description": description,
                             "source": rec["source"], "events": rec["events"]})
    (out / "demo.json").write_text(json.dumps({"examples": examples}))
    shutil.copyfile(ROOT / "space" / "README.md", out / "README.md")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m app.static_site")
    ap.add_argument("out", type=Path)
    ap.add_argument("--repo-url", default=None)
    args = ap.parse_args()
    print(build(args.out, repo_url=args.repo_url))
