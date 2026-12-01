#!/usr/bin/env python3
"""Build the g1k static site from data/recommend-*.json into _site/.
Home page = latest issue; each issue also gets /d/<date>/ page; /archive.html lists all issues."""
import json, os, glob, html, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "_site")

CSS = """
*{box-sizing:border-box} body{margin:0;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;background:#f2f2f7;color:#1c1c1e}
.wrap{max-width:760px;margin:0 auto;padding:20px 14px 48px}
h1{font-size:24px;margin:10px 0 2px} .sub{color:#6e6e73;font-size:14px;margin-bottom:18px}
.card{background:#fff;border-radius:14px;padding:16px 18px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,.06)}
.card h2{font-size:17px;margin:0 0 6px;word-break:break-all}
.card h2 a{color:#007aff;text-decoration:none}
.intro{font-size:15px;line-height:1.55;margin:0 0 10px}
.meta{font-size:12.5px;color:#8e8e93}
.meta span{margin-right:12px}
.nav{margin:22px 0;font-size:14px} .nav a{color:#007aff;text-decoration:none;margin-right:14px}
footer{color:#aeaeb2;font-size:12px;margin-top:30px}
"""

def esc(s):
    return html.escape(str(s or ""))

def cards(items):
    out = []
    for it in items:
        meta = []
        meta.append(f"<span>★ {it.get('stars', 0):,}</span>")
        if it.get("language"):
            meta.append(f"<span>{esc(it['language'])}</span>")
        meta.append(f"<span>来源：{esc(it.get('source', ''))}</span>")
        out.append(
            f'<div class="card"><h2><a href="{esc(it["url"])}" target="_blank" rel="noopener">{esc(it["repo"])}</a></h2>'
            f'<p class="intro">{esc(it.get("intro_zh") or it.get("description_en"))}</p>'
            f'<div class="meta">{"".join(meta)}</div></div>')
    return "\n".join(out)

def page(title, body):
    return (f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><style>{CSS}</style></head>'
            f'<body><div class="wrap">{body}</div></body></html>')

def main():
    files = sorted(glob.glob(os.path.join(DATA_DIR, "recommend-*.json")))
    if not files:
        print("no data files", file=sys.stderr); return 1
    issues = [json.load(open(f, encoding="utf-8")) for f in files]
    issues.sort(key=lambda d: d["date"], reverse=True)
    os.makedirs(OUT, exist_ok=True)
    for iss in issues:
        d = os.path.join(OUT, "d", iss["date"])
        os.makedirs(d, exist_ok=True)
        body = (f'<div class="nav"><a href="/">← 最新一期</a><a href="/archive.html">全部期数</a></div>'
                f'<h1>每日推荐 · {iss["date"]}</h1><div class="sub">今天值得一看的 {iss["count"]} 个 GitHub 项目</div>'
                + cards(iss["items"]))
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(page(f'每日推荐 {iss["date"]} · g1k', body))
    latest = issues[0]
    body = (f'<h1>每日推荐</h1><div class="sub">{latest["date"]} · 今天值得一看的 {latest["count"]} 个 GitHub 项目</div>'
            + cards(latest["items"])
            + '<div class="nav"><a href="/archive.html">查看全部期数 →</a></div>'
            + '<footer>g1k · 每日推荐</footer>')
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(page("每日推荐 · g1k", body))
    links = "".join(f'<div class="card"><h2><a href="/d/{i["date"]}/">{i["date"]}</a></h2>'
                    f'<div class="meta"><span>{i["count"]} 个项目</span></div></div>' for i in issues)
    open(os.path.join(OUT, "archive.html"), "w", encoding="utf-8").write(
        page("全部期数 · g1k", '<div class="nav"><a href="/">← 最新一期</a></div><h1>全部期数</h1>' + links))
    print(f"built _site: {len(issues)} issues, latest {latest['date']} ({latest['count']} items)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
