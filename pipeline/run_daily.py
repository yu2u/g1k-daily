#!/usr/bin/env python3
"""g1k-daily pipeline: collect candidate repos from the 10 curated sources,
dedupe, enrich via GitHub API, pick 20, translate descriptions via the
g1k-translate Worker (Cloudflare Workers AI), emit data/recommend-<date>.json.

Env:
  GITHUB_TOKEN         optional; raises GitHub API rate limit (Actions provides it)
  G1K_TRANSLATE_URL    e.g. https://g1k-translate.ban0203.workers.dev/translate
  G1K_TRANSLATE_TOKEN  shared secret for the translate Worker
  G1K_DATE             override date (YYYY-MM-DD), default today (Asia/Shanghai)
  G1K_META_LIMIT       max GitHub API metadata lookups (default 45 unauth / 150 with token)
"""
import json, os, re, sys, math, time, datetime, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
STATE_PATH = os.path.join(ROOT, "state", "recommended.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
GH_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
DATE = os.environ.get("G1K_DATE") or datetime.datetime.now(
    datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d")
META_LIMIT = int(os.environ.get("G1K_META_LIMIT", "150" if GH_TOKEN else "45"))

# name -> (repo, authority weight, kind)
SOURCES = [
    ("HelloGitHub", "521xueweihan/HelloGitHub", 5, "tree_md"),
    ("GitHub Explore", "github/explore", 5, "tree_md"),
    ("best-of-lists", "best-of-lists/best-of", 4, "readme"),
    ("bonfy/github-trending", "bonfy/github-trending", 4, "daily_file"),
    ("chinese-independent-developer", "1c7/chinese-independent-developer", 3, "readme"),
    ("pawelborkar/awesome-repos", "pawelborkar/awesome-repos", 3, "readme"),
    ("taishi-i/awesome-ChatGPT-repositories", "taishi-i/awesome-ChatGPT-repositories", 3, "readme"),
    ("GitHubTrendingRSS", "mshibanami/GitHubTrendingRSS", 3, "rss"),
    ("vitalets/github-trending-repos", "vitalets/github-trending-repos", 2, "readme"),
    ("daily-stars-explorer", "emanuelef/daily-stars-explorer", 2, "readme"),
]
SOURCE_REPOS = {repo.lower() for _, repo, _, _ in SOURCES}
REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
BARE_RE = re.compile(r"^\s*-\s*([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)\s*$", re.M)
BAD_OWNERS = {"user-attachments", "topics", "collections", "explore", "features", "about", "pricing",
              "login", "join", "settings", "orgs", "users", "search", "marketplace",
              "sponsors", "notifications", "new", "account", "site", "github"}
BAD_NAMES = {"readme", "awesome", "license", "contributing", "code-of-conduct"}

log_lines = []
def log(msg):
    print(msg, flush=True)
    log_lines.append(msg)

def fetch(url, api=False, timeout=30):
    headers = {"User-Agent": UA}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        if GH_TOKEN:
            headers["Authorization"] = f"Bearer {GH_TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")

def gh_api(path):
    return json.loads(fetch(f"https://api.github.com{path}", api=True))

def extract_repos(text):
    out = []
    pairs = REPO_RE.findall(text or "") + BARE_RE.findall(text or "")
    for owner, name in pairs:
        name = name.rstrip(").,").removesuffix(".git")
        full = f"{owner}/{name}"
        low = full.lower()
        if owner.lower() in BAD_OWNERS or name.lower() in BAD_NAMES:
            continue
        if low in SOURCE_REPOS or owner.startswith("best-of-") and False:
            continue
        out.append(full)
    return out

def default_branch(repo):
    return gh_api(f"/repos/{repo}")["default_branch"]

def collect_readme(repo):
    br = default_branch(repo)
    for fname in ("README.md", "readme.md", "Readme.md"):
        try:
            return fetch(f"https://raw.githubusercontent.com/{repo}/{br}/{fname}")
        except Exception:
            continue
    return ""

def collect_tree_md(repo, max_files):
    """Fetch up to max_files markdown files from the repo tree (prefer recent-looking paths)."""
    br = default_branch(repo)
    tree = gh_api(f"/repos/{repo}/git/trees/{br}?recursive=1")
    paths = [t["path"] for t in tree.get("tree", []) if t["path"].endswith(".md")]
    if repo == "github/explore":
        paths = [p for p in paths if p.startswith("collections/")]
    if repo == "521xueweihan/HelloGitHub":
        paths = [p for p in paths if p.startswith("content/")]
    paths.sort(reverse=True)  # numbered issue files: newest first
    texts = []
    for p in paths[:max_files]:
        try:
            texts.append(fetch(f"https://raw.githubusercontent.com/{repo}/{br}/{p}"))
        except Exception as e:
            log(f"  tree file fail {repo}:{p}: {e}")
    return "\n".join(texts)

def collect_daily_file(repo):
    """bonfy/github-trending: one root file per day named YYYY-MM-DD.md; try today, then step back."""
    br = default_branch(repo)
    base = datetime.date.fromisoformat(DATE)
    for back in range(0, 4):
        d = (base - datetime.timedelta(days=back)).isoformat()
        try:
            text = fetch(f"https://raw.githubusercontent.com/{repo}/{br}/{d}.md")
            if back:
                log(f"  bonfy: no file for {DATE}, using {d}")
            return text
        except Exception:
            continue
    log("  bonfy: no daily file in last 4 days, falling back to README")
    return collect_readme(repo)

def collect_rss(repo):
    urls = [
        "https://mshibanami.github.io/GitHubTrendingRSS/daily/all.xml",
        "https://mshibanami.github.io/GitHubTrendingRSS/daily.xml",
    ]
    for u in urls:
        try:
            return fetch(u)
        except Exception:
            continue
    log("  RSS feed unreachable, falling back to README")
    return collect_readme(repo)

def collect():
    cand = {}  # full_name -> {"sources": {name: weight}}
    for name, repo, weight, kind in SOURCES:
        try:
            if kind == "readme":
                text = collect_readme(repo)
            elif kind == "tree_md":
                text = collect_tree_md(repo, max_files=6)
            elif kind == "rss":
                text = collect_rss(repo)
            elif kind == "daily_file":
                text = collect_daily_file(repo)
            else:
                text = ""
        except Exception as e:
            log(f"source {name} FAILED: {e}")
            continue
        found = extract_repos(text)
        uniq = sorted(set(found))
        log(f"source {name}: {len(uniq)} candidate repos")
        for full in uniq:
            e = cand.setdefault(full, {"sources": {}})
            e["sources"][name] = weight
    return cand

def load_state():
    try:
        return json.load(open(STATE_PATH, encoding="utf-8"))
    except Exception:
        return {}

def recent_recommended(state, days=30):
    cutoff = (datetime.date.fromisoformat(DATE) - datetime.timedelta(days=days)).isoformat()
    return {k for k, v in state.items() if v >= cutoff}

def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    cand = collect()
    log(f"total candidates after merge: {len(cand)}")
    state = load_state()
    recent = recent_recommended(state)
    for full in list(cand):
        if full.lower() in {r.lower() for r in recent}:
            del cand[full]
    log(f"after 30d dedupe: {len(cand)}")

    # Pre-rank by source authority sum, then look up metadata for the top slice.
    def pre_score(item):
        return sum(item[1]["sources"].values())
    ranked = sorted(cand.items(), key=pre_score, reverse=True)
    picked, checked = [], 0
    for full, info in ranked:
        if len(picked) >= 20 or checked >= META_LIMIT:
            break
        checked += 1
        try:
            m = gh_api(f"/repos/{full}")
        except Exception as e:
            log(f"meta fail {full}: {e}")
            continue
        if m.get("archived") or m.get("fork"):
            continue
        desc = (m.get("description") or "").strip()
        src_names = sorted(info["sources"], key=lambda s: -info["sources"][s])
        picked.append({
            "repo": m["full_name"],
            "url": m["html_url"],
            "description_en": desc,
            "stars": m.get("stargazers_count", 0),
            "language": m.get("language") or "",
            "topics": m.get("topics") or [],
            "sources": src_names,
            "source": src_names[0],
            "_score": sum(info["sources"].values()) * 10 + math.log10(m.get("stargazers_count", 0) + 1),
        })
        time.sleep(0.2)
    log(f"metadata checked: {checked}, picked: {len(picked)}")
    picked.sort(key=lambda x: -x["_score"])
    picked = picked[:20]
    if len(picked) < 20:
        log(f"WARNING: only {len(picked)} items today (candidate pool too small after filters)")

    # Translation via Worker (fallback sentence for empty descriptions).
    texts, fallback_flags = [], []
    for p in picked:
        if p["description_en"]:
            texts.append(p["description_en"])
            fallback_flags.append(False)
        else:
            topics = ", ".join(p["topics"][:5])
            texts.append(f"{p['repo']}: an open-source {p['language']} project. {('Topics: ' + topics) if topics else ''}".strip())
            fallback_flags.append(True)
    translations = [""] * len(texts)
    turl, ttok = os.environ.get("G1K_TRANSLATE_URL", ""), os.environ.get("G1K_TRANSLATE_TOKEN", "")
    if turl and texts:
        for i in range(0, len(texts), 5):
            chunk = texts[i:i + 5]
            body = json.dumps({"texts": chunk}).encode()
            last_err = None
            for attempt in range(3):
                try:
                    req = urllib.request.Request(turl, data=body, method="POST", headers={
                        "Content-Type": "application/json", "x-g1k-token": ttok, "User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=180) as r:
                        translations[i:i + 5] = json.load(r)["translations"]
                    last_err = None
                    break
                except Exception as e:
                    last_err = e
                    log(f"translate chunk {i // 5 + 1} attempt {attempt + 1} failed: {e}")
                    time.sleep(5)
            if last_err:
                raise RuntimeError(f"translation failed after retries: {last_err}")
            log(f"translated chunk {i // 5 + 1}: {len(chunk)} items")
    else:
        log("WARNING: translate env missing, descriptions_zh left empty")

    out_items = []
    for p, zh, fb in zip(picked, translations, fallback_flags):
        p.pop("_score", None)
        p["intro_zh"] = zh
        p["intro_fallback"] = fb
        out_items.append(p)
    out = {"date": DATE, "count": len(out_items), "items": out_items, "log": log_lines}
    path = os.path.join(DATA_DIR, f"recommend-{DATE}.json")
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    for p in out_items:
        state[p["repo"]] = DATE
    json.dump(state, open(STATE_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    log(f"wrote {path} with {len(out_items)} items")
    return 0 if len(out_items) == 20 else 2

if __name__ == "__main__":
    sys.exit(main())
