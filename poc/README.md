# Phase 1 数据源实验

只验证元数据与关联关系，不请求视频流，不包含正式 Provider 或 Web 前端。

后续方案已确定为 GitHub Actions 采集、校验并发布 JSON，国内观看入口优先斗鱼。**当前脚本与样本仍为 ABEMA／官网 PoC，已添加手动 CI 验证工作流，尚未接入斗鱼。** 现有样本可用于页面原型；待验证项及后续顺序见 [路线图](../docs/roadmap.md)。

## 环境与运行

以下命令保留用于本地复现实验（Python 3.11），CI 运行方式见下节：

```powershell
conda activate mleague-assistant
python -m pip install -r poc/requirements.txt
python poc/probe.py --date 2026-12-07
python poc/probe_history.py --date 2026-12-07
python -m unittest discover -s poc -p test_probe.py -v
```

`--date` 是日本赛事日期，主脚本默认取日本当天。窗口包含此前七天、当天及此后七天。历史补充脚本需要先运行主脚本。

输出位于 `poc/output/<date>/`，默认被 Git 忽略：

| 文件 | 内容 |
| --- | --- |
| `viewing.json` | 字段白名单生成的观赛样本；名单按战队 ID 固定排序 |
| `report.json` | 字段覆盖、分页、逐场核对、页面可访问性、问题列表 |
| `requests.json` | 请求 URL、时间、HTTP 状态、响应摘要；不记录认证请求体或令牌 |
| `announcements.json` | 解析后的官方 X 阵容公告及来源链接 |
| `mynavi.json` | 备用来源的日期、场次、战队及名单 |
| `program-ids.json` | 上一轮联网完整列表的 ID 集合，用于报告新增／移除；仍需全量分页，不检测同 ID 内容变更 |
| `raw/` | **可能包含剧透**的原始响应，仅用于本地核对 |
| `history-report.json` | 历史补充库的日期、场次、名单核对结果 |
| `history/` | 历史发布元数据和原始压缩包，可能含剧透 |

网络请求有超时，按顺序发出且间隔至少 0.2 秒，不作无限重试。上游报错后应检查报告；不要在限流时连续重跑。主脚本必需的官网数据不可用时直接失败，其他来源的失败记录在报告中。采集步骤日志同时输出 `issues` 的具体类型；存在阻断性的 `*_failed` 时脚本返回退出码 1，HTTP 状态与请求时间见 `requests.json` 或 CI 运行摘要。

X 用于补充核对官网阵容，无法获取或未解析出公告时记录 `x_probe_failed`，标注 `severity: warning`，继续使用官网及其他核对来源。已取得的公告若与官网名单不一致，仍记录阻断性的 `cross_check_failed`。其余未明确标为告警的问题继续阻止 CI 上传观赛 JSON；不会将来源无法核对记成名单核对通过。

本地已有完整原始响应时，可复现解析和核对而不联网：

```powershell
python poc/probe.py --date 2026-12-07 --offline
python poc/probe_history.py --date 2026-12-07 --offline
```

`--offline` 需要同一天的完整缓存；仓库不提供原始缓存。`samples/` 是经字段检查的实测快照，**不代表当前赛程或当前链接可播放**。正式采集、增量同步和站点数据发布机制留到后续阶段。

## GitHub Actions 手动验证

工作流为 [Metadata probe](../.github/workflows/probe.yml)。工作流推送到默认分支后，在仓库的 **Actions → Metadata probe → Run workflow** 手动触发（[GitHub 操作说明](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)）。`date` 可留空（日本当天），或指定 `YYYY-MM-DD`；窗口仍为前后各七天。

工作流使用 Ubuntu 和 Python 3.11，先运行离线测试，再运行主 PoC。不需要配置额外 Secret，仓库权限仅为读取。历史补充库及斗鱼未接入本轮工作流。

- 运行摘要和诊断步骤日志均显示采集结果、请求错误、官网快照年龄、匹配数量和问题列表。
- `probe-diagnostics-<date>-<attempt>` 保存 `report.json` 和 `requests.json`；采集或校验失败时仍尽量上传已生成的报告。官网等必需来源提前失败时，可能只有请求清单及步骤日志。
- `viewing-<date>-<attempt>` 仅在采集成功、报告无阻断问题且生成的观赛 JSON 通过现有字段白名单及日期检查后上传；X 告警保留在诊断报告及运行摘要中。
- 产物保留 14 天；不上传 `raw/`、历史压缩包或整个输出目录。运行失败会标红，不把诊断文件上传成功当作采集通过。

当前仅保存 Actions 产物，不写回仓库、不部署站点，也未配置定时触发。每次运行使用全新输出目录，不恢复跨运行 ID 状态，因此不能据此验证完整回放的增量发现或更新延迟。2026-12-08 用户提供的首次 runner 摘要记录了 76 次请求，唯一请求错误为 X HTTP 403；36 场窗口内关联 18 场直播和 12 场回放，官网快照年龄为 1731.06 秒。该次严格规则下运行失败；X 告警调整后的 CI 仍需重新运行确认，观看权限需单独在用户网络下验证。

## 已知边界

- ABEMA 通过 yt-dlp 的私有 `_call_api` 获取元数据，版本已固定。`MetadataIE` 限制可调用的 JSON 路径；不会调用 `extract_info()`、m3u8、媒体令牌或播放许可证接口。匿名设备令牌只存在于内存。
- 列表里混有花絮、高光等内容；本实验全量分页后筛选 `episodeGroupId=444-1_eg0`。没有以视频序号推断比赛。
- 回放通过赛季、标题中的日期与场次、四支战队唯一匹配；直播通过赛季、日期及四支战队匹配同桌两场。无法唯一匹配时不绑定。
- `start_at` 的 `broadcast_start` 仅表示第一场所在节目的开播时间，不代表真实起牌时刻。第二场保持待定，节目时长、比赛结束时间不进入观赛样本。
- `metadata_confirmed` 只表示元数据关联得到确认。观看仍由 ABEMA 判断地区和会员权限；HTTP 200 也可能是地区限制页面。
- 网页结构、接口、匿名认证和私有方法都可能变化。X 当前只验证公开返回的少量帖子，没有验证历史分页或长期无人值守访问。
- 未完成跨发布时间的新回放增量实测、阵容更新延迟测量及所有数据使用条件核验；不将本轮 PoC 当作这些项目的通过证明。
- 斗鱼当前只完成直播入口调研，未实测采集接口、双桌直播间和回放匹配；单场／整日录播粒度、时间定位及保存期限均需后续验证。
- CI 的网络可用性需在实际 runner 上确认，采集成功与用户能播放视频分别验收。CI 不会改变用户端的地区或会员条件。

完整结论及逐项证据见 [Phase 1 实测报告](../docs/phase1-results.md)。
