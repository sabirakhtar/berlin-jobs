import datetime
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import classify as c        # noqa: E402
import pipeline             # noqa: E402

TODAY = datetime.date(2026, 12, 12)


@pytest.mark.parametrize("title,family", [
    ("Machine Learning Engineer (m/w/d)", "ml engineer"),
    ("MLOps Engineer", "mlops"),
    ("LLM Engineer / RAG Specialist", "genai / llm"),
    ("Applied Scientist, Machine Learning", "ai research"),
    ("KI-Berater Digitalisierung", "ai consultant"),
    ("KI-Entwickler (m/w/d)", "ai engineer"),
    ("Projektmanager KI", "ai (other)"),
    ("Data Engineer AI Platform", "data engineer"),
    ("Business Intelligence Developer", "bi developer"),
    ("Werkstudent AI Engineering", "entry programme"),
    ("Controlling Specialist AI", "finance"),
    ("Rechenzentrum Techniker", "data centre"),
    ("Versicherungsagent", "other"),
])
def test_classify(title, family):
    assert c.classify(title) == family


@pytest.mark.parametrize("text,expected", [
    ("Data Engineer (Remote)", True),
    ("Arbeite 100% im Homeoffice", True),
    ("We are a remote-first company", True),
    ("Arbeite ortsunabhängig", True),
    ("Hybrid, 2 Tage Homeoffice pro Woche", False),
    ("Remote Sensing Data Scientist", False),
])
def test_says_remote(text, expected):
    assert c.says_remote(text, "") is expected


def test_city_of():
    assert c.city_of(["Deutschland", "Berlin", "Mitte"]) == "berlin"
    assert c.city_of(["Deutschland", "Bayern", "München"]) == "muenchen"
    assert c.city_of(["Deutschland"]) == "unknown"


def raw(i, city, title="Data Engineer", desc="Python und SQL"):
    area = ["Deutschland", city] if city == "Berlin" \
        else ["Deutschland", "Bayern", city]
    return {"id": i, "title": title, "description": desc,
            "company": {"display_name": f"Firma {i}"},
            "location": {"area": area}, "created": "2026-12-01T10:00:00Z",
            "redirect_url": f"https://example.com/{i}"}


def test_scope_keeps_berlin_and_remote_only():
    rows = [
        ("berlin", raw(1, "Berlin")),
        ("berlin", raw(2, "Potsdam")),          # in radius, not Berlin
        ("remote", raw(3, "München")),          # keyword in the full ad
        ("remote", raw(1, "Berlin")),           # same advert twice
        ("berlin", raw(4, "Berlin", title="Office Manager")),
    ]
    posts, rejected = pipeline.clean(rows, TODAY)
    assert sorted((p["company"], p["country"], p["remote"])
                  for p in posts) == [
        ("Firma 1", "be", "mentioned"), ("Firma 3", "rm", "mentioned")]
    assert rejected == 0


def test_advert_listed_in_many_cities_counts_once():
    ad = dict(company={"display_name": "Acme"}, title="Data Engineer (Remote)")
    rows = [("remote", raw(i, city) | ad)
            for i, city in enumerate(["München", "Berlin", "Essen"])]
    posts, _ = pipeline.clean(rows, TODAY)
    assert [(p["city"], p["country"], p["remote"]) for p in posts] == [
        ("berlin", "be", "stated")]


def test_publish_writes_every_file_and_reruns_cleanly(tmp_path):
    rows = [("berlin", raw(i, "Berlin")) for i in range(60)]
    posts, rejected = pipeline.clean(rows, TODAY)
    data, state = tmp_path / "data", tmp_path / "registry.json"
    pipeline.publish(posts, rejected, TODAY, data, state)
    first = json.loads((data / "history.json").read_text())
    pipeline.publish(posts, rejected, TODAY, data, state)
    assert json.loads((data / "history.json").read_text()) == first
    assert len(list(data.glob("*.json"))) == 16
    daily = json.loads((data / "new_postings_daily.json").read_text())
    assert sum(r["n"] for r in daily) == 60


def test_publish_refuses_a_thin_run(tmp_path):
    posts, rejected = pipeline.clean([("berlin", raw(1, "Berlin"))], TODAY)
    with pytest.raises(SystemExit):
        pipeline.publish(posts, rejected, TODAY,
                         tmp_path / "d", tmp_path / "r.json")
