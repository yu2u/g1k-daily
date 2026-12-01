#!/bin/bash
# g1k-daily 部署驱动：拉取 GitHub 仓库，有新提交且最新一期完整（20 条）时构建并部署到 CF Pages 项目 github1k。
# 输出约定：NOOP / GUARD-SKIP = 静默无事；DEPLOYED <date> = 已部署新一期；失败时非零退出。
set -u
CLONE="$HOME/workspace/g1k-daily-deploy"
STATE="$CLONE/.deployed-head"
VENV_PY="$HOME/workspace/g1k-daily/.venv/bin/python"
DEPLOY="$HOME/workspace/g1k-daily/scripts/deploy_pages.py"

mkdir -p "$CLONE"
if [ ! -d "$CLONE/.git" ]; then
  rm -rf "$CLONE"
  git clone -q https://github.com/yu2u/g1k-daily.git "$CLONE" || { echo "CLONE-FAIL"; exit 1; }
else
  git -C "$CLONE" pull -q --ff-only || { echo "PULL-FAIL"; exit 1; }
fi

HEAD=$(git -C "$CLONE" rev-parse HEAD 2>/dev/null || echo "none")
if [ "$HEAD" = "none" ]; then echo "GUARD-SKIP empty-repo"; exit 0; fi
if [ -f "$STATE" ] && [ "$(cat "$STATE")" = "$HEAD" ]; then echo "NOOP"; exit 0; fi

# 完整性守卫：最新一期 JSON 必须存在且条数=20
LATEST=$(ls "$CLONE"/data/recommend-*.json 2>/dev/null | sort | tail -1)
if [ -z "$LATEST" ]; then echo "GUARD-SKIP no-data"; exit 0; fi
python3 - "$LATEST" <<'PYEOF' || { echo "GUARD-SKIP incomplete-issue"; exit 0; }
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
items = d.get("items") or []
assert d.get("count") == 20 and len(items) == 20, "count != 20"
assert all(i.get("repo") and i.get("url") and (i.get("intro_zh") or i.get("description_en")) for i in items)
print(d["date"])
PYEOF

NEWDATE=$(python3 -c "import json; print(json.load(open('$LATEST'))['date'])")
# 在克隆内建站（克隆自带 pipeline/，ROOT 按脚本自身位置解析，作用于克隆的数据）
python3 "$CLONE/pipeline/build_site.py" || { echo "BUILD-FAIL"; exit 1; }
"$VENV_PY" "$DEPLOY" github1k "$CLONE/_site" > /tmp/g1k-deploy.log 2>&1 || { echo "DEPLOY-FAIL"; tail -3 /tmp/g1k-deploy.log; exit 1; }
echo "$HEAD" > "$STATE"
echo "DEPLOYED $NEWDATE"
