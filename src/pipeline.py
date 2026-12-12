"""Daily run: fetch from Adzuna, clean, aggregate, write docs/data/*.json.

    ADZUNA_APP_ID=... ADZUNA_APP_KEY=... python src/pipeline.py

The dashboard's "country" field carries the scope of a posting:
    "be" - listed in Berlin
    "rm" - elsewhere in Germany and remote
"""

import datetime
import hashlib
import json
import os
import pathlib
import random
import statistics
import sys
import time
from collections import Counter, defaultdict

import requests

import classify as c
from matcher import categorise, extract

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
STATE = ROOT / "state" / "registry.json"

BASE = "https://api.adzuna.com/v1/api/jobs/de/search"

ROLES = [
    "data engineer", "data analyst", "data scientist",
    "analytics engineer", "bi developer", "machine learning engineer",
    "ai engineer", "data architect", "etl developer",
    "mlops engineer", "data warehouse",
]

# Two narrow searches instead of one nationwide pull: it keeps the call
# count inside the free API quota, and Adzuna matches the keywords
# against the full advert, not just the 500 characters it returns.
QUERIES = {
    "berlin": {"where": "berlin", "distance": 30},
    "remote": {"what_or": "remote ortsunabhängig"},
}

MAX_PAGES = 20
PACE = 2.5          # seconds between calls (free tier: 25 per minute)
RETRIES = 6
MAX_AGE_DAYS = 365
MIN_POSTINGS = 50   # publish nothing if a run comes back smaller
MIN_FAMILY = 20     # smallest role family that gets a skill breakdown


# ---------------------------------------------------------------- fetch

def get_page(params, page, app_id, app_key):
    for attempt in range(RETRIES):
        wait = min(60, 5 * 2 ** attempt) * (0.5 + random.random())
        try:
            r = requests.get(
                f"{BASE}/{page}", timeout=30,
                params={**params, "app_id": app_id, "app_key": app_key,
                        "results_per_page": 50,
                        "content-type": "application/json"})
        except requests.exceptions.RequestException as e:
            # never print the exception itself: its URL holds the key
            print(f"  {type(e).__name__}, retrying in {wait:.0f}s")
            time.sleep(wait)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            print(f"  HTTP {r.status_code}, retrying in {wait:.0f}s")
            time.sleep(wait)
            continue
        if r.status_code == 410:            # past the last page
            return []
        if not r.ok:
            raise SystemExit(f"Adzuna answered HTTP {r.status_code}")
        time.sleep(PACE)
        return r.json().get("results", [])
    raise SystemExit("Adzuna kept failing, giving up")


def fetch(app_id, app_key):
    rows, calls = [], 0
    for source, extra in QUERIES.items():
        for role in ROLES:
            found = 0
            for page in range(1, MAX_PAGES + 1):
                batch = get_page({"what": role, **extra}, page,
                                 app_id, app_key)
                calls += 1
                found += len(batch)
                rows += [(source, r) for r in batch]
                if len(batch) < 50:
                    break
            else:
                print(f"  note: {source}/{role} hit the {MAX_PAGES}-page cap")
            print(f"{source:7} {role:28} {found:5}")
    print(f"API calls this run: {calls}")
    return rows


# ---------------------------------------------------------------- clean

def parse(source, raw, today):
    """One API result as a posting dict, or None if it fails a rule."""
    title = (raw.get("title") or "").strip()
    company = ((raw.get("company") or {}).get("display_name") or "").strip()
    desc = raw.get("description") or ""
    url = raw.get("redirect_url") or ""
    family = c.classify(title)
    try:
        created = datetime.date.fromisoformat(str(raw.get("created"))[:10])
    except ValueError:
        return None
    age = (today - created).days
    lo, hi = raw.get("salary_min"), raw.get("salary_max")
    if (len(title) <= 3 or len(company) <= 1 or not url
            or family == "invalid" or age < 0
            or created < datetime.date(2024, 1, 1)
            or (lo is not None and not 12000 <= lo <= 400000)
            or (lo is not None and hi is not None and hi < lo)):
        return None

    city = c.city_of((raw.get("location") or {}).get("area"))
    stated = c.says_remote(title, desc)
    remote = stated or source == "remote"
    return {
        "posting_id": hashlib.sha256("|".join(
            [title.lower(), company.lower(), desc.lower()[:200]]
        ).encode()).hexdigest(),
        "title": title,
        "company": company,
        "city": city,
        "country": "be" if city == "berlin" else "rm",
        "remote": ("stated" if stated else "mentioned") if remote else "",
        "role_group": c.role_group(family),
        "role_family": family,
        "seniority": c.seniority(title),
        "language": c.language(desc),
        "is_agency": c.is_agency(company),
        "age_days": age,
        "created_date": created.isoformat(),
        "url": url,
        "skills": extract(f"{title} . {desc}"),
        "has_salary": lo is not None,
        "truncated": desc.endswith("…"),
    }


def clean(rows, today):
    """Returns (in-scope postings, number of rows that failed a rule)."""
    seen, rejected = {}, set()
    for source, raw in rows:
        p = parse(source, raw, today)
        if p is None:
            rejected.add(raw.get("id"))
            continue
        old = seen.get(p["posting_id"])
        if old is None:
            seen[p["posting_id"]] = p
            continue
        # One advert, found twice or listed city by city: count it once.
        # A Berlin copy wins, and the stronger remote evidence is kept.
        rank = {"": 0, "mentioned": 1, "stated": 2}
        remote = max(old["remote"], p["remote"], key=rank.get)
        if p["city"] == "berlin" and old["city"] != "berlin":
            seen[p["posting_id"]] = old = p
        old["remote"] = remote

    keep = [p for p in seen.values()
            if p["role_family"] in c.KEEP
            and p["age_days"] <= MAX_AGE_DAYS
            and (p["city"] == "berlin" or p["remote"])]
    keep.sort(key=lambda p: (p["created_date"], p["posting_id"]),
              reverse=True)
    return keep, len(rejected)


# ------------------------------------------------------------ aggregate

def group(rows, *keys):
    out = defaultdict(list)
    for r in rows:
        out[tuple(r[k] for k in keys)].append(r)
    return out


def mean_age(rows):
    return round(statistics.mean(r["age_days"] for r in rows), 1)


def median_age(rows):
    return statistics.median_low(r["age_days"] for r in rows)


def pct(rows, test, of=None):
    total = len(rows) if of is None else of
    return round(100 * sum(1 for r in rows if test(r)) / max(total, 1), 1)


def over(days):
    return lambda r: r["age_days"] > days


english = lambda r: r["language"] == "en"     # noqa: E731
agency = lambda r: r["is_agency"]             # noqa: E731


def employers(rows):
    return len({r["company"] for r in rows})


BUCKETS = [(7, "0-7 days"), (14, "8-14 days"), (30, "15-30 days"),
           (60, "31-60 days"), (90, "61-90 days"), (180, "91-180 days"),
           (MAX_AGE_DAYS, "181-365 days")]


def skill_counts(rows):
    out = defaultdict(list)
    for r in rows:
        for s in r["skills"]:
            out[s].append(r)
    return sorted(out.items(), key=lambda kv: (-len(kv[1]), kv[0]))


def aggregate(posts, today):
    """Every table the dashboard reads, except history and the registry."""
    n = len(posts)
    stamp = today.isoformat()
    t = {}

    t["market_summary"] = [{
        "snapshot_date": stamp, "live_postings": n,
        "employers": employers(posts), "avg_age_days": mean_age(posts),
        "median_age_days": median_age(posts),
        **{f"pct_over_{d}d": pct(posts, over(d)) for d in (7, 30, 60, 90)},
        "pct_agency": pct(posts, agency),
        "pct_english": pct(posts, english)}]

    buckets = defaultdict(int)
    for p in posts:
        buckets[next(i for i, (hi, _) in enumerate(BUCKETS)
                     if p["age_days"] <= hi)] += 1
    t["age_distribution"] = [
        {"bucket": BUCKETS[i][1], "sort_key": i + 1, "n_postings": k,
         "pct": round(100 * k / n, 1)}
        for i, k in sorted(buckets.items())]

    stale = [{"company": co, "is_agency": ag, "n_postings": len(g),
              "avg_age_days": mean_age(g),
              "oldest_days": max(r["age_days"] for r in g),
              "pct_over_60d": pct(g, over(60))}
             for (co, ag), g in group(posts, "company", "is_agency").items()
             if len(g) >= 5]
    t["stale_by_company"] = sorted(
        stale, key=lambda r: -r["avg_age_days"])[:60]

    t["agency_comparison"] = [
        {"poster_type": "Recruitment agency" if ag else "Direct employer",
         "n_postings": len(g), "pct": round(100 * len(g) / n, 1),
         "avg_age_days": mean_age(g), "median_age_days": median_age(g),
         "pct_over_60d": pct(g, over(60))}
        for (ag,), g in group(posts, "is_agency").items()]

    t["role_breakdown"] = sorted([
        {"country": co, "role_group": rg, "role_family": rf,
         "seniority": sen, "n_postings": len(g),
         "avg_age_days": mean_age(g), "median_age_days": median_age(g),
         **{f"pct_over_{d}d": pct(g, over(d)) for d in (7, 30, 60, 90)},
         "pct_english": pct(g, english)}
        for (co, rg, rf, sen), g in group(
            posts, "country", "role_group", "role_family", "seniority"
        ).items()], key=lambda r: -r["n_postings"])

    def place(keys):
        return sorted([
            {**dict(zip(keys, k)), "n_postings": len(g),
             "avg_age_days": mean_age(g), "pct_english": pct(g, english),
             "pct_agency": pct(g, agency)}
            for k, g in group(posts, *keys).items()],
            key=lambda r: -r["n_postings"])

    t["city_breakdown"] = place(["country", "city"])
    t["city_role_breakdown"] = place(["country", "city", "role_family"])

    t["country_breakdown"] = sorted([
        {"country": co, "n_postings": len(g), "employers": employers(g),
         "avg_age_days": mean_age(g), "median_age_days": median_age(g),
         **{f"pct_over_{d}d": pct(g, over(d)) for d in (30, 60, 90)},
         "pct_english": pct(g, english),
         "pct_with_salary": pct(g, lambda r: r["has_salary"]),
         "pct_agency": pct(g, agency)}
        for (co,), g in group(posts, "country").items()],
        key=lambda r: -r["n_postings"])

    t["skill_demand"] = [
        {"skill": s, "skill_category": categorise(s), "n_postings": len(g),
         "pct_postings": round(100 * len(g) / n, 1),
         "avg_age_days": mean_age(g), "snapshot_date": stamp}
        for s, g in skill_counts(posts)]

    by_role, by_ai = [], []
    for (rf,), fam in sorted(group(posts, "role_family").items()):
        if len(fam) < MIN_FAMILY:
            continue
        for s, g in skill_counts(fam):
            if len(g) < 3:
                continue
            share = round(100 * len(g) / len(fam), 1)
            base = {"role_family": rf, "skill": s,
                    "skill_category": categorise(s), "n_postings": len(g),
                    "snapshot_date": stamp}
            by_role.append({**base, "role_postings": len(fam),
                            "pct_role_postings": share,
                            "avg_age_days": mean_age(g)})
            if rf in c.AI_FAMILIES:
                by_ai.append({**base, "pct_of_family": share})
    t["skill_by_role"] = by_role
    t["ai_skill_by_family"] = by_ai

    ai = [p for p in posts if p["role_group"] == "ai"]
    t["ai_breakdown"] = sorted([
        {"role_family": rf, "n_postings": len(g),
         "pct_of_ai": round(100 * len(g) / len(ai), 1),
         "pct_of_market": round(100 * len(g) / n, 1),
         "employers": employers(g), "avg_age_days": mean_age(g),
         "median_age_days": median_age(g),
         "pct_over_60d": pct(g, over(60)),
         "pct_junior": pct(g, lambda r: r["seniority"] == "junior"),
         "pct_english": pct(g, english), "pct_agency": pct(g, agency),
         "snapshot_date": stamp}
        for (rf,), g in group(ai, "role_family").items()],
        key=lambda r: -r["n_postings"])
    return t


def history_rows(t, today):
    stamp = today.isoformat()

    def row(metric, dimension, value):
        return {"snapshot_date": stamp, "metric": metric,
                "dimension": dimension, "value": float(value)}

    s = t["market_summary"][0]
    out = [row(m, "all", s[m])
           for m in ("live_postings", "avg_age_days", "pct_over_60d")]
    out += [row("skill_pct", r["skill"], r["pct_postings"])
            for r in t["skill_demand"]]
    for (rf,), g in group(t["role_breakdown"], "role_family").items():
        total = sum(r["n_postings"] for r in g)
        out.append(row("role_count", rf, total))
        out.append(row("role_avg_age_days", rf, round(
            sum(r["avg_age_days"] * r["n_postings"] for r in g) / total, 1)))
    out += [row("ai_family_pct", r["role_family"], r["pct_of_ai"])
            for r in t["ai_breakdown"]]
    out.append(row("ai_share_of_market", "all", round(
        sum(r["pct_of_market"] for r in t["ai_breakdown"]), 1)))
    return out


# -------------------------------------------------------------- publish

def read_json(path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def write_json(path, obj, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(
        obj, ensure_ascii=False, indent=None if compact else 1,
        separators=(",", ":") if compact else None), "utf-8")


def publish(posts, rejected, today, data=DATA, state=STATE):
    if len(posts) < MIN_POSTINGS:
        raise SystemExit(
            f"only {len(posts)} postings, refusing to publish")
    rate = rejected / (len(posts) + rejected)
    stamp = today.isoformat()
    tables = aggregate(posts, today)

    history = [r for r in read_json(data / "history.json", [])
               if r["snapshot_date"][:10] != stamp]
    tables["history"] = history + history_rows(tables, today)

    # The registry remembers expired adverts, so "new per day" stays true.
    registry = read_json(state, {})
    for p in posts:
        registry.setdefault(p["posting_id"], [
            p["created_date"], p["country"], p["role_family"],
            p["seniority"]])
    write_json(state, registry, compact=True)
    daily = Counter(tuple(v) for v in registry.values())
    tables["new_postings_daily"] = [
        {"created_date": d, "country": co, "role_family": rf,
         "seniority": sen, "n": k}
        for (d, co, rf, sen), k in sorted(daily.items())]

    for name, rows in tables.items():
        write_json(data / f"{name}.json", rows)

    public = [{k: v for k, v in p.items()
               if k not in ("has_salary", "truncated")}
              | {"snapshot_date": stamp} for p in posts]
    write_json(data / "postings.json", public, compact=True)

    s = tables["market_summary"][0]
    write_json(data / "meta.json", {
        "updated": stamp,
        **{k: s[k] for k in ("live_postings", "employers", "avg_age_days",
                             "median_age_days", "pct_over_60d")},
        "quarantined": rejected,
        "quarantine_rate": round(rate, 4),
        "postings_published": len(public),
        "matcher_precision": None,
        "matcher_recall": None,
        "desc_truncated_pct": pct(posts, lambda r: r["truncated"]),
    })
    print(f"published {len(posts)} postings "
          f"(Berlin {sum(p['country'] == 'be' for p in posts)}, "
          f"remote {sum(p['country'] == 'rm' for p in posts)}), "
          f"{rejected} rejected")


def main():
    app_id = os.environ.get("ADZUNA_APP_ID")
    app_key = os.environ.get("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        sys.exit("Set ADZUNA_APP_ID and ADZUNA_APP_KEY first.")
    today = datetime.date.today()
    posts, rejected = clean(fetch(app_id, app_key), today)
    publish(posts, rejected, today)


if __name__ == "__main__":
    main()
