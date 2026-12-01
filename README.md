# g1k-daily

每日推荐 20 个 GitHub 热门项目，发布到 https://g1k.aabbbcc.cc.cd （Cloudflare Pages 项目 `github1k`）。

## 数据怎么来

- 数据源：10 个专门收集/追踪优质仓库的项目（HelloGitHub、GitHub Explore、best-of-lists、bonfy/github-trending、chinese-independent-developer、pawelborkar/awesome-repos、taishi-i/awesome-ChatGPT-repositories、GitHubTrendingRSS、vitalets/github-trending-repos、daily-stars-explorer）。
- 管线 `pipeline/run_daily.py`：逐源解析候选仓库 → 合并去重 → GitHub API 查元数据（排除已归档/fork）→ 30 天内不重复推荐 → 按来源权威度与星数精选 20 个 → 仓库英文描述经 Cloudflare Workers AI 翻译成中文。
- 不做涨幅统计、不存星数快照、不做排名榜，只做每日推荐。

## 运行

- GitHub Actions `daily.yml` 每天北京时间 09:30 自动跑管线，数据（`data/`）与去重状态（`state/`）提交回本仓库。
- 部署：助手侧驱动定时拉本仓库，完整性守卫（最新一期 = 20 条）通过后构建 `_site/` 并直传部署到 CF Pages。
- 翻译服务：Worker `g1k-translate`（Workers AI 绑定），地址与密钥存于仓库 Secrets `G1K_TRANSLATE_URL` / `G1K_TRANSLATE_TOKEN`。

## 本地运行

```bash
G1K_TRANSLATE_URL=<worker url> G1K_TRANSLATE_TOKEN=<token> python3 pipeline/run_daily.py
python3 pipeline/build_site.py   # 生成 _site/
```
