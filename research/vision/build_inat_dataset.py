import argparse
import concurrent.futures as cf
import csv
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG = ROOT / "research/vision/config/classes.json"
OUT = ROOT / "data/raw/inat"
API = "https://api.inaturalist.org/v1/observations"
UA = {"User-Agent": "understory-research"}
API_DELAY_S = 1.05


def get_json(url, tries=6):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            wait = 5 * (attempt + 1)
            print(f"  ! {e!r}; retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"failed after {tries} tries: {url}")


def annotations(obs):
    out = {}
    for a in obs.get("annotations") or []:
        out[str(a.get("controlled_attribute_id"))] = a.get("controlled_value_id")
    return out


def to_record(cls, obs):
    photo = obs["photos"][0]
    lat = lng = None
    if obs.get("location"):
        lat, lng = map(float, obs["location"].split(","))
    return {
        "class": cls["key"],
        "group": cls["group"],
        "obs_id": obs["id"],
        "photo_id": photo["id"],
        "photo_url": photo["url"].replace("/square.", "/large."),
        "license": photo.get("license_code"),
        "attribution": photo.get("attribution"),
        "taxon_id": obs["taxon"]["id"],
        "taxon_name": obs["taxon"]["name"],
        "observed_on": obs.get("observed_on"),
        "lat": lat,
        "lng": lng,
        "positional_accuracy": obs.get("positional_accuracy"),
        "obscured": obs.get("obscured"),
        "user_id": (obs.get("user") or {}).get("id"),
        "annotations": annotations(obs),
        "n_photos": len(obs["photos"]),
    }


def fetch_month(cls, cfg, month, want, seen):
    r = cfg["region"]
    params = {
        "taxon_id": cls["taxon_id"], "quality_grade": "research", "photos": "true",
        "photo_license": ",".join(cfg["licenses"]), "month": month,
        "swlat": r["swlat"], "swlng": r["swlng"], "nelat": r["nelat"], "nelng": r["nelng"],
        "order_by": "id", "order": "desc", "per_page": 200,
    }
    if "term_id" in cls:
        params["term_id"], params["term_value_id"] = cls["term_id"], cls["term_value_id"]
    got, id_below = [], None
    while len(got) < want:
        q = dict(params)
        if id_below:
            q["id_below"] = id_below
        data = get_json(API + "?" + urllib.parse.urlencode(q))
        time.sleep(API_DELAY_S)
        rows = data.get("results", [])
        if not rows:
            break
        for obs in rows:
            if obs["id"] in seen or not obs.get("photos"):
                continue
            if obs["photos"][0].get("license_code") not in cfg["licenses"]:
                continue
            seen.add(obs["id"])
            got.append(to_record(cls, obs))
            if len(got) >= want:
                break
        id_below = rows[-1]["id"]
    return got


def fetch_class(cls, cfg):
    meta_path = OUT / "meta" / f"{cls['key']}.jsonl"
    done_flag = meta_path.with_suffix(".done")
    if done_flag.exists():
        return [json.loads(l) for l in meta_path.open()]
    cap, seen, records = cls["cap"], set(), []
    per_month = -(-cap // 12)
    shortfall = 0
    for m in range(1, 13):
        recs = fetch_month(cls, cfg, m, per_month, seen)
        records += recs
        shortfall += per_month - len(recs)
        print(f"  {cls['key']:22s} month {m:2d}: {len(recs):4d}", flush=True)
    if len(records) < cap and shortfall > 0:
        for m in (9, 10, 8, 7, 6, 5, 11, 4):
            if len(records) >= cap:
                break
            records += fetch_month(cls, cfg, m, min(cap - len(records), 1000), seen)
    records = records[:cap]
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    with meta_path.open("w") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")
    done_flag.touch()
    return records


def download(rec):
    url = rec["photo_url"]
    ext = url.rsplit(".", 1)[-1].lower()
    dest = OUT / "images" / f"{rec['photo_id']}.{ext}"
    if dest.exists() and dest.stat().st_size > 0:
        return "skip"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                tmp = dest.with_suffix(".part")
                tmp.write_bytes(r.read())
                tmp.rename(dest)
                return "ok"
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError) and e.code == 404:
                return "missing"
            time.sleep(2 * (attempt + 1))
    return "fail"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--workers", type=int, default=24)
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text())
    classes = [c for c in cfg["classes"] if not args.only or c["key"] in args.only.split(",")]
    (OUT / "images").mkdir(parents=True, exist_ok=True)

    pool = cf.ThreadPoolExecutor(max_workers=args.workers)
    futures, all_records = [], []
    t0 = time.time()
    for i, cls in enumerate(classes, 1):
        print(f"[{i}/{len(classes)}] {cls['key']} (cap {cls['cap']})", flush=True)
        recs = fetch_class(cls, cfg)
        all_records += recs
        futures += [pool.submit(download, r) for r in recs]
        print(f"  -> {len(recs)} observations; {time.time() - t0:.0f}s elapsed", flush=True)

    stats = {}
    for n, fut in enumerate(cf.as_completed(futures), 1):
        stats[fut.result()] = stats.get(fut.result(), 0) + 1
        if n % 5000 == 0:
            print(f"  images: {n}/{len(futures)} {stats}", flush=True)
    pool.shutdown()

    with (OUT / "attributions.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["photo_id", "obs_id", "class", "license", "attribution", "observation_url"])
        for r in all_records:
            w.writerow([r["photo_id"], r["obs_id"], r["class"], r["license"], r["attribution"],
                        f"https://www.inaturalist.org/observations/{r['obs_id']}"])
    print(f"DONE {len(all_records)} records, images {stats}, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
