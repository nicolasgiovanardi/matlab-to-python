"""The static demo for a free Hugging Face static Space: recorded runs replayed in the browser."""
import json
from pathlib import Path

from app.replay import _normalise
from app.static_site import build

ROOT = Path(__file__).resolve().parent.parent


def test_build_writes_a_self_contained_site(tmp_path):
    build(tmp_path, repo_url="https://github.com/someone/matlab-migrator")
    names = {p.name for p in tmp_path.iterdir()}
    assert {"index.html", "app.js", "style.css", "demo.json", "README.md"} <= names
    html = (tmp_path / "index.html").read_text()
    assert '<meta name="mm-mode" content="replay">' in html
    assert "/static/" not in html and "./app.js" in html and "./style.css" in html


def test_page_says_clearly_it_is_a_recording(tmp_path):
    build(tmp_path, repo_url="https://github.com/someone/matlab-migrator")
    html = (tmp_path / "index.html").read_text()
    assert "Recorded demo" in html and "replayed" in html
    assert "https://github.com/someone/matlab-migrator" in html


def test_demo_contains_recorded_examples_with_their_events(tmp_path):
    build(tmp_path)
    demo = json.loads((tmp_path / "demo.json").read_text())
    assert len(demo["examples"]) >= 3
    for ex in demo["examples"]:
        assert ex["events"][-1]["stage"] == "verdict"
        src = (ROOT / "benchmark" / "scripts" / f"{ex['id']}.m").read_text()
        assert _normalise(ex["source"]) == _normalise(src)
        assert {"title", "description"} <= set(ex)


def test_examples_without_a_recording_are_left_out(tmp_path):
    rec = tmp_path / "rec"
    rec.mkdir()
    out = tmp_path / "out"
    build(out, recordings=rec)
    assert json.loads((out / "demo.json").read_text())["examples"] == []


def test_space_card_is_a_static_space(tmp_path):
    build(tmp_path)
    header = (tmp_path / "README.md").read_text().split("---")[1]
    assert "sdk: static" in header and "app_port" not in header


def test_frontend_replays_without_a_server():
    js = (ROOT / "app" / "static" / "app.js").read_text()
    assert "demo.json" in js and "mm-mode" in js
