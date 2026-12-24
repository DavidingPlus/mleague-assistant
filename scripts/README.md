# 数据采集脚本：官网 JSON → 斗鱼入口

## 脚本用途

| 文件 | 用途 |
| --- | --- |
| `probe_douyu.py` | 采集官网赛程与斗鱼观看入口；服务器采集入口调用 |
| `replays.py` | 斗鱼场次、分段发现、证据分级与增量复核 |
| `replay_coverage.py` | 根据同轮快照和私有状态离线导出完赛日覆盖表 |
| `collect-server.sh` | 手动触发服务器采集 |
| `collect_server.py` | 跨平台互斥采集、合并历史快照并在校验通过后原子发布 |
| `data-service.ts` | 本地和服务器共用的数据接口与启动采集逻辑 |
| `validate-snapshot.mjs` | 用前端的解析规则校验待发布快照 |
| `server.mjs` | 服务器或 Docker 中提供前端、数据及直播状态接口 |
| `live-status.ts` | 为本地 Vite 与服务器提供直播状态 HTTP 中间件 |
| `live-status-handler.ts` | 为中间件和 EdgeOne 边缘函数提供共享的斗鱼状态查询逻辑 |
| `start.mjs` | Windows `run.bat` 调用的本地启动器 |

采集与发布的测试位于 `tests/`。`samples/viewing-2026-12-08-season.json` 是前端测试使用的数据样本；历史实测报告和请求记录位于 [归档目录](../docs/.archived/douyu-2026-12-08/samples/)。`output/` 是被 Git 忽略的本地采集输出。

读取官网 JSON 中的真实比赛，查询 `src/commentators.json` 中三位指定主播的已核实房间、回放列表与视频搜索结果，核对日期、桌号、战队和场次，再检查候选观看页元数据。其他主播不会进入输出，不会请求视频流。

旧 ABEMA、X、资讯站和历史库 PoC 脚本及依赖已删除，原实测报告与样本移入 [历史目录](../docs/.archived/phase1/)。采集主要使用 Python 标准库，无须 yt-dlp 或 BeautifulSoup；Windows 系统证书库解析失败时可安装 `certifi` 作为可信 CA 证书链。

## 本地运行

```powershell
conda activate mleague-assistant
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/probe_douyu.py --date 2026-12-08 --season --output scripts/output/douyu-2026-12-08
```

`--date` 默认为日本当天，`--season` 保留官网返回的整个赛季；不传该选项时仍为前后各七天窗口。输出目录位于 Git 忽略的 `scripts/output/`。

生产补录使用下文的持锁入口。独立环境的小批验证可用以下命令，每次使用独立目录，先看上一轮退出码、阻断及告警。与生产共享出口时也要遵守冷却期，不并行运行。

```powershell
$env:REPLAY_SEARCH_PAGES = "0"
$env:REPLAY_REQUEST_INTERVAL_MS = "1500"
$env:REPLAY_REQUEST_BUDGET = "45"
$env:REPLAY_MAX_SHOW_CHECKS = "6"
$env:REPLAY_MAX_PAGE_CHECKS = "20"
python scripts/probe_douyu.py --season --history-pages 1 --output scripts/output/batch1
# 仅在上一轮成功后继续
python scripts/probe_douyu.py --season --previous scripts/output/batch1/viewing.json --state scripts/output/batch1/replay-state.json --output scripts/output/batch2
```

按主播逐页读取回放，遇到空页、重复页或早于本季开始的页面时停止，不下载视频。存在旧快照时可增加 `--previous data/viewing.json`，合并之前已核实且仍属于本季的回放；首次采集无需该参数。服务启动时自动采集并发布到 `data/viewing.json`。

| 文件 | 用途 |
| --- | --- |
| `viewing.json` | 安全比赛字段及观看页元数据一致的关联资源；仍须查看资源粒度和验证边界 |
| `report.json` | 发现数量、候选及已关联资源、覆盖结论、请求问题和采样上限 |
| `replay-state.json` | 仅供采集器使用的本季场次、分段、来源、证据和检查时间。不要发布 |
| `requests.json` | 实际请求 URL、开始时间、耗时、响应字节、HTTP 状态及响应摘要 |
| `summary.md` | 运行摘要 |
| `raw/` | 可能包含成绩或原始标题的响应，仅作本地核对，不进入公开产物 |

完整缓存可以用同一目录离线复现：

```powershell
python scripts/probe_douyu.py --date 2026-12-08 --output scripts/output/douyu-2026-12-08 --offline
```

离线运行保留原采集时间和请求记录，不代表重新联网验证。查询逻辑改变后可能需要新的缓存。

## 回放采集与增量更新

1. 读取官网赛程并按日本时间取比赛日。未来、明确未完赛且队伍列表为空的占位比赛等名单齐全后再纳入。当天和历史比赛缺队、部分缺队、未知桌别或轮次仍拒绝发布。校验固定房间、昵称和上传者身份。独立的网页直播状态查询逻辑保持原状。
2. 按主播读取 `authorShowVideoList`。先按房间和 `show_id` 分组，再按视频 ID 去重。若 `re_num` 与可用数量不符，用同场已知分段的 `vid`、`up_id` 请求 `getShowReplayList`，只接收同一场次和作者的记录。视频搜索用于补充发现。列表为空、重复、越过目标时间范围或超出预算即停止翻页。
3. 所有新链接必须通过观看页结构化身份核对。原始标题仅用于提取日期、赛事、桌、队伍、选手和排除信号。白桌对应 A，黑桌对应 B。短名 ML、AB 需满足英文边界。录像上传日期、直播开始时间、录像开始时间和比赛日分别处理。自动标题中的“点场”不表示第几场比赛。
4. `confirmed` 才可新增公开入口。四队吻合或赛事与桌别一致可关联桌级 `recording_part`。单场 `match` 需要明确场次证据。`event_session` 对应未分桌或双屏。`high`、`pending`、`conflict`、`non_target` 只用于诊断。查看 `report.json` 的 `sessions`，按 `expected / found / verified / linked / retained` 区分平台申报、发现、核验、确认关联和仅历史保留。完整性有 `complete`、`partial`、`generating`、`unverified`、`unknown` 五种状态。
5. 旧版成功快照可直接传入 `--previous`。服务自动管理 `--state`。有状态时每天首次扫描历史，其余轮次读取各主播首页。最近两周场次优先补录，缺段场次一般隔 30 分钟再查，旧缺口按天复查。无变化且已校时的链接通常隔 14 天重新核对。临时失败保留旧链接，明确 404、410、身份冲突或复盘等证据会隔离相应资源。缺时间的旧分段保留“顺序待核”提示。

### 请求上限

命令行参数也可通过同名大写环境变量配置，前缀为 `REPLAY_`，连字符改为下划线，例如 `REPLAY_MAX_PAGE_CHECKS=30`。服务端会继承进程环境。

| 参数 | 默认值 | 作用 |
| --- | ---: | --- |
| `--history-pages` | 整季 12，窗口 1 | 每位主播的历史页上限 |
| `--search-pages` | 2 | 每位主播补充搜索页上限，0 完全关闭 |
| `--request-interval-ms` | 300 | 发起下一次请求前等待的毫秒数，搜索至少等 3 秒 |
| `--max-show-checks` | 40 | 每轮同场分段查询上限，0 关闭 |
| `--max-page-checks` | 60 | 每轮观看页检查上限 |
| `--request-budget` | 180 | 全部网络请求上限，含重试 |
| `--time-budget` | 780 | 整轮软上限，秒 |
| `--timeout` | 15 | 单次请求超时，秒 |
| `--retries` | 0 | 可选请求的临时超时、连接错误和 502/503/504 最多退避重试 2 次 |

### 退出与发布

- 官网无效、核心来源整体不可用或上游阻断时不发布。单个观看页、补充查询或局部主播请求失败记告警，有效资源仍可合并。到达软预算后停止请求，保留可校验结果。详细规则和回滚见[实测报告](../docs/replay-acceptance.md)。
- `collection.status` 决定退出码，服务端还要验证赛程未缩水、身份、粒度、公开字段和 5 MiB 上限。`validation.status` 仅描述双桌直播和历史回放覆盖，不证明播放、授权或整季完整性。
- `--offline` 只读本地缓存，不请求网络。应沿用原来的日期、分页上限、旧快照和状态输入。它会重写输出目录里的结果文件，保留原请求日志。缺少缓存记为离线错误或告警。

## 搜索被限流时

请求头参考 [Simple Live 的搜索实现](https://github.com/xiaoyaocz/dart_simple_live/blob/master/simple_live_core/lib/src/douyu_site.dart)：完整浏览器 User-Agent，以及同一轮运行固定的匿名 `dy_did`／`acf_did`。不需要登录 Cookie，设备标识不写入报告，也不在被拦截后轮换。

每次搜索前等待 3 秒；这是保守的客户端间隔，不是斗鱼公布的安全频率。遇到业务错误 8／9 或 HTTP 401、403、429 就停止本轮全部后续请求，不重试。服务端写入冷却标记并跳过一小时内的启动和定时采集；`discovery.status`、跳过次数及原始错误码写入报告和摘要。HTTP 200 的业务错误也会在请求诊断中记录，不能因为 HTTP 成功或发现数量为 0 就判为没有资源。

2026-12-08 用户首次提供的 GitHub runner 摘要显示，9 条搜索均返回错误 9。请求头修正后的一轮摘要已取得 232 个视频、6 个房间及 9 个观看页元数据一致的录播分段，仅一次补充主播搜索返回错误 1。退出规则调整后的最新一轮附件已核对：39 次请求均为 HTTP 200，无错误或告警，输出 36 场及 12 个录播分段，历史 A/B 桌均有关联。采集成功不代表接口长期稳定；若以后首条请求仍被阻断，应先核对本地与 runner 的访问差异，不依赖反复重跑 CI 恢复访问。

## 服务器定时采集

服务器启动时会在后台运行一次采集，后续由项目服务调度。启动和定时任务共用文件锁，采集成功并通过校验才替换服务器数据；配置与验收方式见 [服务器部署说明](../docs/server-deployment.md)。GitHub Actions 只运行构建和测试。

Compose 覆盖了独立探针的默认值。生产禁用补充搜索，串行间隔 1500 毫秒，每轮至多 12 次同场查询、32 次观看页、60 次总请求，软预算 210 秒。生产补录与定时任务共用 `docker compose exec -T app sh scripts/collect-server.sh`。每轮优先最近两周的直播，已验证且元数据未变的历史分段不会逐轮重查。无需另设后台循环。一次任务失败后等下一次调度，检查 `data/diagnostics` 中的 `routes`、`failed_routes`、`added`、`removed` 和 `legacy_remaining`。

### 覆盖表和复核

从项目根目录运行 `python3 scripts/replay_coverage.py --data-dir data --output scripts/output/coverage.csv`。脚本无需联网，只读取时间戳一致的两个文件。完赛范围依据私有 `completed_match_ids`。同桌多次开播分行，`*` 为赛事级，`?` 为桌别不明或节目混合，`-` 为排除项。没有桌级资源时仅记录 `not_found`。平台申报为零的场次单列 `not_public`，仍可能在生成。不能按空白格推算缺失量。字段和统计口径见[生产验收](../docs/replay-production-acceptance.md)。

复核文件是私有的 `data/replay-reviews.json`，独立探针可用 `--reviews`。键为 `房间号/show_id`，值包含 `decision`（`pending`、`confirm` 或 `reject`）、`up_id`、`date`、`table`、完整视频 ID 数组 `ids`、`reviewer` 和非空证据来源 `evidence`。审核时记录观看页、封面或其他来源与官方赛程的具体对应关系，复核材料留在私有目录。用临时文件校验后原子替换，下一轮采集生效。

只对缺赛事证据的 `high` 桌级候选应用复核。要求房间、上传者、直播、日期、桌别、视频全集一致，申报数与逐页核验数相等，分段都有时间。拒绝和待核均不新增公开链接，证据矛盾或分段变化不沿用确认。不得将视频 ID 写入自动匹配逻辑。

当前结果见[生产部署及全赛季补录验收](../docs/replay-production-acceptance.md)，另有[回放采集设计与离线验收](../docs/replay-acceptance.md)和[早期验证记录](../docs/douyu-results.md)。
