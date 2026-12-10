# 数据采集脚本：官网 JSON → 斗鱼入口

读取官网 JSON 中的真实比赛，查询 `src/commentators.json` 中三位指定主播的已核实房间、回放列表与视频搜索结果，核对日期、桌号、战队和场次，再检查候选观看页元数据。其他主播不会进入输出，不会请求视频流。

旧 ABEMA、X、资讯站和历史库 PoC 脚本及依赖已删除，原实测报告与样本移入 [历史目录](../docs/.archived/phase1/)。当前脚本仅使用 Python 3.11 标准库，无须安装 yt-dlp、BeautifulSoup 或其他包。

## 本地运行

```powershell
conda activate mleague-assistant
python -m unittest discover -s scripts -p 'test_*.py' -v
python scripts/probe_douyu.py --date 2026-12-08 --season --previous public/viewing.json --output scripts/output/douyu-2026-12-08
```

`--date` 默认为日本当天，`--season` 保留官网返回的整个赛季；不传该选项时仍为前后各七天窗口。输出目录位于 Git 忽略的 `scripts/output/`。

首次回溯整季历史可以运行：

```powershell
python scripts/probe_douyu.py --season --history-pages 12 --max-page-checks 600 --previous public/viewing.json --output scripts/output/full-season
```

按主播逐页读取回放，遇到空页、重复页或早于本季开始的页面时停止，不下载视频。`--previous` 合并之前已核实且仍属于本季的回放，丢弃旧直播和非指定主播；新发现的近期回放优先检查，避免重复核对旧分段占满检查额度。本地开发时可将采集成功的文件替换为 `public/viewing.json`，然后刷新网页。

| 文件 | 用途 |
| --- | --- |
| `viewing.json` | 安全比赛字段及观看页元数据一致的关联资源；仍须查看资源粒度和验证边界 |
| `report.json` | 发现数量、候选及已关联资源、覆盖结论、请求问题和采样上限 |
| `requests.json` | 实际请求 URL、开始时间、HTTP 状态及响应摘要 |
| `summary.md` | 运行摘要 |
| `raw/` | 可能包含成绩或原始标题的响应，仅作本地核对，不进入公开产物 |

完整缓存可以用同一目录离线复现：

```powershell
python scripts/probe_douyu.py --date 2026-12-08 --output scripts/output/douyu-2026-12-08 --offline
```

离线运行保留原采集时间和请求记录，不代表重新联网验证。查询逻辑改变后可能需要新的缓存。

## 匹配与退出规则

- 日期优先取原始标题明确的比赛／录播日期，不用上传日期替代；录播的“19 点场”不当作第一或第二场。
- 日期、桌号与赛事名一致，或四队信息能唯一确定桌号，才记录元数据关联；标题不足时只保留候选，冲突时不绑定。
- `table_metadata` 仅证明当日某桌的元数据关联；录播默认标为 `recording_part`，不声称包含完整比赛或已定位开赛片段。
- `match_metadata` 还需明确场次证据；同一房间按天切换 A/B 桌是允许的。
- 白桌／白卓对应 A，黑桌／黒卓对应 B。有赛事日期但无桌号的官方直播及双屏入口记录为 `event_metadata` / `event_session`，页面标明“未分桌 / 双屏”，不宣称具体桌级覆盖。
- 正在直播需要房间状态为开播且不是视频轮播；缺少标题日期时记录实际直播观察日，标题仍写过去日期时不绑定。未开播房间保持 `offline_candidate`，不证明当日直播关联。
- 当前只采集立直解说卡卡（202437）、优衣先辈（12659282）、Alisa丶sama（2967459）。默认每个账号读取第一页回放列表，并搜索第一页视频，最多核对 60 个观看页；历史回溯可显式增加分页和检查额度，报告记录上限。回放列表不依赖视频搜索是否命中。

采集结果与覆盖验证分别记录，观赛 JSON 也携带这两项状态：

- `collection.status` 决定退出码与 CI 产物：官网、固定房间、主播回放列表和观看页均无错误时为 `success`，返回 0。视频搜索只补充回放发现，普通错误记为告警；其他请求错误为 `error`，采集失败返回 1。
- `validation.status` 记录覆盖：当前比赛日 A/B 桌直播和历史 A/B 桌回放均取得至少一个元数据关联，且无阻断错误时为 `passed`；覆盖不足为 `partial`。房间未开播、未发现回放及匹配信息不足不单独导致 CI 失败。
- 任意搜索触发业务错误 8／9 或 HTTP 429，均标为 `blocked` 并阻断上传，即使来自补充主播搜索也不降级为告警。

采集成功不表示所有比赛已覆盖，也不证明视频可播放、转播授权已核实或存在逐场独立回放。没有验证身份的候选不会进入观赛资源，未验证的完整回放或当前直播覆盖不改为通过。所有请求错误与告警继续保留在诊断报告里。

## 搜索被限流时

请求头参考 [Simple Live 的搜索实现](https://github.com/xiaoyaocz/dart_simple_live/blob/master/simple_live_core/lib/src/douyu_site.dart)：完整浏览器 User-Agent，以及同一轮运行固定的匿名 `dy_did`／`acf_did`。不需要登录 Cookie，设备标识不写入报告，也不在被拦截后轮换。

每次搜索前等待 3 秒；这是保守的客户端间隔，不是斗鱼公布的安全频率。首次遇到业务错误 8／9 或 HTTP 429，就停止本轮剩余搜索，不重试；`discovery.status`、跳过次数及原始错误码写入报告和摘要。HTTP 200 的业务错误也会在请求诊断中记录，不能因为 HTTP 成功或发现数量为 0 就判为没有资源。

2026-12-08 用户首次提供的 GitHub runner 摘要显示，9 条搜索均返回错误 9。请求头修正后的一轮摘要已取得 232 个视频、6 个房间及 9 个观看页元数据一致的录播分段，仅一次补充主播搜索返回错误 1。退出规则调整后的最新一轮附件已核对：39 次请求均为 HTTP 200，无错误或告警，输出 36 场及 12 个录播分段，历史 A/B 桌均有关联。采集成功不代表接口长期稳定；若以后首条请求仍被阻断，应先核对本地与 runner 的访问差异，不依赖反复重跑 CI 恢复访问。

## GitHub Actions

现有 [工作流](../.github/workflows/collect-viewing-data.yml) 名为 **Collect Viewing Data**，支持手动触发和定时采集。合入默认分支后，可通过 **Actions → Collect Viewing Data → Run workflow** 选择日本日期。通常比赛日（周一、周二、周四、周五）北京时间 14:00 至次日 00:50 每 10 分钟采集，另于每天 10:10 更新回放。

诊断报告和摘要在部分验证、被阻断或失败时仍尽量上传；观赛 JSON 在采集成功且离线测试通过时上传，允许覆盖仍为 `partial`，告警会在 Actions 日志显示。同一仓库的采集工作流串行运行，避免彼此叠加搜索请求；这不能控制其他仓库或其他用户的出口流量。原始响应不上传，不包含前端构建或站点部署。

默认分支的定时任务或未指定历史日期的手动任务采集成功后，会在内容变化时提交新的 `public/viewing.json`；失败保留原快照。当前不由代码推送触发采集。仓库需配置具有内容写入权限的 Actions Secret `ACTIONS_PUSH_TOKEN`，使快照推送能触发后续构建与单元测试；EdgeOne Pages 监听 `master` 自动重新部署。网页只读取当前站点随构建发布的 `viewing.json`，不会直接同步 GitHub 或使用浏览器离线缓存。本地开发先拉取更新后的文件再刷新页面；线上需等待自动部署完成后刷新。本采集工作流自身不执行站点部署，也可下载成功产物后替换本地 `public/viewing.json`。

验证计划见 [独立计划](../docs/douyu-poc-plan.md)，实测结果见 [当前实测记录](../docs/douyu-results.md)。
