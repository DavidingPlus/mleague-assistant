# M.League 观赛手帖

一个专注于无剧透观赛体验的非官方 M.League 赛事助手，提供赛程、出场阵容、中文解说直播入口及回放查找。

**在线访问：[mleague.davidingplus.cn](https://mleague.davidingplus.cn/)**

## 页面功能

- **观赛日历**：按月、日期及 A/B 桌查看本赛季赛程。默认定位数据参考日当天或此前最近的比赛日；“回到今天”按日本日期定位。
- **按选手找回放**：鼠标移到战队标志上，悬浮展示该队四名选手，不推挤下方页面；手机上点击标志展开。点击选手，下方切换为其本赛季已公布的出场记录，可筛选“有回放”或加载更多比赛。点击“返回日历”恢复此前选择的日期与桌号；只展开战队不会切换日历。
- **高清选手照片**：40 位现役选手使用本地 640×960 肖像；待公布阵容、未知选手或加载失败时保留文字占位。
- **主播当前状态**：查询立直解说卡卡、优衣先辈和 Alisa丶sama 的固定斗鱼房间，展示直播、未开播、视频轮播或状态未知，可手动刷新。
- **回放入口**：按比赛关联展示三位解说的已核对资源，缺失时置灰。日历中同桌回放集中展示；选手视图按其具体出场列出入口。

选手检索仅匹配已公布的个人出场，不把战队参赛推断为个人出场。兼容官网数字选手 ID 与公布阵容接口的别名 ID。鼠标移出战队标志及名单区域后自动收起，从标志移入名单时保持展开。战队面板也支持键盘聚焦、Escape 收起及触控操作。

## 本地启动

需要 **Node.js 22.12+**。Windows 下直接双击根目录的 **[run.bat](run.bat)**：自动寻找 Node.js、首次安装缺少的依赖、启动服务并打开网页，**不需要 pnpm**。已有本站服务会复用，默认端口被其他程序占用时会依次尝试 5174–5193。保留启动窗口，按 Ctrl+C 停止。

也可以在项目根目录手动执行：

```powershell
npm.cmd install --no-package-lock
npm.cmd run dev
```

打开终端显示的地址，默认是 <http://127.0.0.1:5173/>。macOS / Linux 使用相同的 `npm` 命令，去掉 `.cmd` 即可。

更新本地副本时，在确认自己的修改已提交或妥善保存后执行：

```powershell
git pull --ff-only origin master
```

依赖声明有变化时重新执行安装命令；代码或数据更新后刷新网页。启动器不执行 `git pull`，本地页面也不会自动同步 GitHub。直接使用在线站点无需在本机安装或启动项目。

## 数据怎样更新

赛程、战队和出场阵容来自 [M.League 官网 JSON](https://m-league.jp/api/mleague/data?kind=games)。Python 采集脚本发现并核对三位主播的斗鱼回放，生成去除成绩和原始标题等字段的 `public/viewing.json`。

### 赛程和回放：GitHub 定时采集，再自动部署

```text
GitHub Actions 定时采集 / 手动采集
  → 校验并合并已核对的历史回放
  → 有内容变化时提交 public/viewing.json 到 master
  → GitHub 构建与单元测试 + EdgeOne Pages 自动部署
  → 用户打开或刷新网站，读取该次部署的 viewing.json
```

[Collect Viewing Data](.github/workflows/collect-viewing-data.yml) 的当前配置：

| 触发方式 | 行为 |
| --- | --- |
| 通常比赛日定时任务 | 周一、周二、周四、周五北京时间 14:00 至次日 00:50，每 10 分钟采集 |
| 每日补齐回放 | 北京时间每天 10:10 |
| Actions 手动运行，日期留空 | 按日本当天采集；在默认分支成功后可更新网站快照 |
| Actions 手动指定历史日期 | 生成可下载产物，不覆盖网站快照 |

采集工作流**不由代码推送触发**。采集失败保留原快照；成功但内容未变时不提交。增量采集保留先前已核对的本赛季历史回放，明确核对失败的入口会移除。诊断产物保留 14 天，不上传原始响应。

仓库需在 **Settings → Secrets and variables → Actions** 配置 `ACTIONS_PUSH_TOKEN`，使用具有该仓库内容写入权限的 token。工作流使用它推送快照，使数据提交也能触发后续构建与测试。token 只放在 GitHub Secret 中，不写入源码。GitHub 定时任务可能排队或延迟，发布还需要等待 EdgeOne 构建完成。

浏览器只在加载页面时读取**当前站点**的 `viewing.json`，不轮询 GitHub，不使用浏览器持久缓存覆盖站点数据。已打开的页面需要刷新才能读到新部署。线上自动部署和本地 `git pull` 是两个独立步骤。

### 当前直播状态：打开页面和手动刷新时查询

```text
浏览器 → 同域 GET /api/live-status/{roomId}
       → 本地 Vite 中间件 / EdgeOne 边缘函数 → 斗鱼房间信息
```

直播状态不等待 GitHub 采集，也不在后台定时轮询。接口只接受配置中的三个房间，仅返回房间号、状态和查询时间；上游失败或超过 10 秒超时，页面显示“状态未知”，不会误判成未开播。房间状态不表示正在转播 M.League 或所选的 A/B 桌，固定房间入口可自行进入核查。

本地 `dev`、`preview` 和启动器均提供同域接口。云端入口为 `edge-functions/api/live-status/[roomId].ts`，与本地共用 `scripts/live-status-handler.ts`。不代理视频，无需数据库、常驻后端或接口密钥。

## 为什么仍然使用 JSON

当前规模适合一次加载、在浏览器内存中按选手及比赛 ID 筛选。以 2026-12-10 本地快照为例：300 场比赛、40 位选手、125 条观看资源，JSON 约 322 KiB，gzip 后约 10.6 KiB。本机对各选手轮换检索 10,000 次，平均约 0.10 ms / 次（仅数据筛选，不含网络和渲染）。每次点击无需重新下载文件。

因此保留静态 JSON，避免为当前数据量增加数据库与查询服务。将来需要跨多年搜索、大规模数据或复杂组合查询时，再评估 SQLite 或其他后端存储。

## 构建、测试与部署

```powershell
npm.cmd test
npm.cmd run build
npm.cmd run preview
```

`test` 使用 Node 内置测试运行器，覆盖快照校验、选手 ID 合并、个人出场与准确回放关联、图片映射、直播状态接口、站点数据加载及启动器。`build` 先运行 Vue / TypeScript 检查，再生成 `dist/`；`preview` 默认使用 <http://127.0.0.1:4173/>。

采集脚本仅依赖 Python 3.11+ 标准库：

```powershell
python -m unittest discover -s scripts -p 'test_*.py' -v
python scripts/probe_douyu.py --season --previous public/viewing.json --output scripts/output/manual
```

成功产物位于指定输出目录；本地采集不会自动替换 `public/viewing.json`。历史回溯、匹配规则和诊断方法见 [采集说明](scripts/README.md)。

GitHub 的 [Build](.github/workflows/build.yml) 和 [Unit Test](.github/workflows/unit-test.yml) 在 push、pull request 和手动运行时执行，分别检查类型与生产构建，以及前端 / Python 单元测试。

在线站点使用 **EdgeOne Pages 导入 Git 仓库**，生产分支为 `master`。根目录 [edgeone.json](edgeone.json) 配置如下：

| 项目 | 配置 |
| --- | --- |
| Node.js | `22.21.1` |
| 安装命令 | `npm install` |
| 构建命令 | `npm run build` |
| 输出目录 | `dist` |
| 云端直播接口 | 同时部署仓库根目录的 `edge-functions/` |

只上传 `dist/` 不会包含边缘函数，直播状态会显示未知。当前接口按站点根路径部署，勿将 `/api/live-status/*` 重写为首页 HTML。重新配置与接口排查见 [EdgeOne 部署说明](docs/edgeone-deployment.md)，其中保留了早期验收记录。

## 目录结构

```text
src/
  App.vue                 # 日历、直播状态及页面状态切换
  TeamBrowser.vue         # 战队展开与队员选择
  PlayerMatches.vue       # 选手本赛季出场与回放列表
  players.ts              # 选手身份合并、战队名单与回放检索
  data.ts / snapshot.ts   # 去剧透字段校验与站点快照读取
  live.ts                 # 当前房间状态客户端
  portraits.json          # 官网选手 ID 与照片映射
  teams.json              # 战队标志配置
  commentators.json       # 三位主播及固定房间配置
public/                   # viewing.json、选手照片及联赛 / 战队图片
edge-functions/           # EdgeOne Pages 同域直播状态接口
scripts/                  # 采集、测试、直播转发与本地启动器
tests/                    # 前端与共享接口逻辑测试
docs/                     # 部署、数据来源与历史验证记录
.github/workflows/        # 定时采集、构建及单元测试
run.bat                   # Windows 一键启动
```

## 数据与展示边界

比赛日期按日本日期解释，房间查询时间显示为北京时间。阵容未公布时显示待定；页面不显示成绩，也不根据缺失入口推断比赛尚未开始或没有视频。

回放关联仅证明观看页元数据与赛事范围一致，不保证包含完整比赛、已定位到开赛片段或始终可播放。一个分段可能同时关联同桌两场比赛，在选手视图中会随相关场次出现；未分桌 / 双屏资源明确标注其范围。平台删除视频、访问权限及接口变更可能影响链接可用性。

选手照片来源及原图 URL、尺寸、取得时间见 [照片来源清单](public/players/sources.json)。照片和联赛 / 战队标志版权归原权利人所有。本项目为非官方球迷助手，链接收录不代表转播授权或完整覆盖保证。

更多背景：[数据实测记录](docs/douyu-results.md) · [项目路线图](docs/roadmap.md) · [历史验证](docs/.archived/phase1/phase1-results.md)。
