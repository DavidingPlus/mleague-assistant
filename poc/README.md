# 官网 JSON → 斗鱼入口 PoC

当前只验证这一条线路：读取官网 JSON 中的真实比赛，自动搜索斗鱼直播间、主播及视频，核对日期、桌号、战队和场次，再检查候选观看页元数据。不会请求视频流。

旧 ABEMA、X、资讯站和历史库 PoC 脚本及依赖已删除，原实测报告与样本移入 [历史目录](../docs/.archived/phase1/)。当前脚本仅使用 Python 3.11 标准库，无须安装 yt-dlp、BeautifulSoup 或其他包。

## 本地运行

```powershell
conda activate mleague-assistant
python -m unittest discover -s poc -p 'test_*.py' -v
python poc/probe_douyu.py --date 2026-12-08 --output poc/output/douyu-2026-12-08
```

`--date` 默认为日本当天，官网比赛窗口为前后各七天及当天。输出目录位于 Git 忽略的 `poc/output/`。

| 文件 | 用途 |
| --- | --- |
| `viewing.json` | 安全比赛字段及观看页元数据一致的关联资源；仍须查看资源粒度和验证边界 |
| `report.json` | 发现数量、候选及已关联资源、覆盖结论、请求问题和采样上限 |
| `requests.json` | 实际请求 URL、开始时间、HTTP 状态及响应摘要 |
| `summary.md` | 运行摘要 |
| `raw/` | 可能包含成绩或原始标题的响应，仅作本地核对，不进入公开产物 |

完整缓存可以用同一目录离线复现：

```powershell
python poc/probe_douyu.py --date 2026-12-08 --output poc/output/douyu-2026-12-08 --offline
```

离线运行保留原采集时间和请求记录，不代表重新联网验证。查询逻辑改变后可能需要新的缓存。

## 匹配与退出规则

- 日期优先取原始标题明确的比赛／录播日期，不用上传日期替代；录播的“19 点场”不当作第一或第二场。
- 日期、桌号与赛事名一致，或四队信息能唯一确定桌号，才记录元数据关联；标题不足时只保留候选，冲突时不绑定。
- `table_metadata` 仅证明当日某桌的元数据关联；录播默认标为 `recording_part`，不声称包含完整比赛或已定位开赛片段。
- `match_metadata` 还需明确场次证据；同一房间按天切换 A/B 桌是允许的。
- 正在直播需要房间状态为开播且不是视频轮播；缺少标题日期时记录实际直播观察日，标题仍写过去日期时不绑定。未开播房间保持 `offline_candidate`，不证明当日直播关联。
- 当前采样每个关键词只取第一页，最多扩展 8 个主播、16 个房间、检查 24 个回放页；报告明确记录上限，不保证全站检索完整性。

只有当前比赛日 A/B 桌直播均取得元数据关联、窗口内历史 A/B 桌回放均取得至少一个元数据关联且无请求问题时，`validation.status` 才为 `passed`，脚本返回 0；否则记录 `partial` 并返回 1。搜索触发业务错误 8／9 或 HTTP 429 时单独标为 `blocked`，同样返回 1。该标准不表示所有比赛已覆盖，也不证明视频可播放、转播授权已核实或存在逐场独立回放。HTTP／JSON 请求错误同样保留在报告里。

## 搜索被限流时

请求头参考 [Simple Live 的搜索实现](https://github.com/xiaoyaocz/dart_simple_live/blob/master/simple_live_core/lib/src/douyu_site.dart)：完整浏览器 User-Agent，以及同一轮运行固定的匿名 `dy_did`／`acf_did`。不需要登录 Cookie，设备标识不写入报告，也不在被拦截后轮换。

每次搜索前等待 3 秒；这是保守的客户端间隔，不是斗鱼公布的安全频率。首次遇到业务错误 8／9 或 HTTP 429，就停止本轮剩余搜索，不重试；`discovery.status`、跳过次数及原始错误码写入报告和摘要。HTTP 200 的业务错误也会在请求诊断中记录，不能因为 HTTP 成功或发现数量为 0 就判为没有资源。

2026-12-08 用户提供的 GitHub runner 摘要显示，首条搜索及后续 8 条均返回错误 9。此前本地成功不能证明 runner 可用，当前也不能从该摘要断言是 IP、地区或请求头中的哪一项造成。上述修正尚需 runner 实测；若首条请求仍被阻断，应先在已有本地环境运行同一脚本核对访问差异，再决定采集的执行环境，不依赖反复重跑 CI 恢复访问。

## GitHub Actions

现有 [工作流](../.github/workflows/probe.yml) 已改为 **Official JSON to Douyu**，仅支持手动触发，运行上述新测试和新脚本。推送到默认分支后，通过 **Actions → Official JSON to Douyu → Run workflow** 选择日本日期。

诊断报告和摘要在部分验证、被阻断或失败时仍尽量上传；观赛 JSON 只有覆盖检查通过时上传。同一仓库的采集工作流串行运行，避免彼此叠加搜索请求；这不能控制其他仓库或其他用户的出口流量。原始响应不上传。没有新增定时任务、站点发布、前端或常驻服务。

验证计划见 [独立计划](../docs/douyu-poc-plan.md)，实测结果见 [当前实测记录](../docs/douyu-results.md)。
