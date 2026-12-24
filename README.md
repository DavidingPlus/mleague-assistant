# M.League 观赛手帖

一个专注于无剧透观赛体验的非官方 M.League 赛事助手，提供赛程、出场阵容、中文解说直播入口及回放查找。

**在线访问：[mleague.davidingplus.cn](https://mleague.davidingplus.cn/)**

## 页面功能

- **观赛日历**：按月、日期及 A/B 桌查看本赛季赛程。默认定位数据参考日当天或此前最近的比赛日；“回到今天”按日本日期定位。
- **按选手找回放**：鼠标移到战队标志上，悬浮展示该队四名选手，不推挤下方页面；手机上点击标志展开。点击选手，下方切换为其本赛季已公布的出场记录，可筛选“有回放”或加载更多比赛。点击“返回日历”恢复此前选择的日期与桌号；只展开战队不会切换日历。
- **高清选手照片**：40 位现役选手使用本地 640×960 肖像；待公布阵容、未知选手或加载失败时保留文字占位。
- **主播当前状态**：查询立直解说卡卡、优衣先辈和 Alisa丶sama 的固定斗鱼房间，展示直播、未开播、视频轮播或状态未知，可手动刷新。
- **回放入口**：按比赛关联展示三位解说的已核对资源，缺失时置灰。日历和选手页按直播场次与录像起始时间排列。旧分段缺少时间或时间相同会标明“顺序待核”。桌级或双屏分段可能不含指定选手的对局。

选手检索仅匹配已公布的个人出场，不把战队参赛推断为个人出场。兼容官网数字选手 ID 与公布阵容接口的别名 ID。鼠标移出战队标志及名单区域后立即收起，从标志移入名单时保持展开。战队面板也支持键盘聚焦、Escape 收起及触控操作。

## 本地启动

需要 **Node.js 22.12+ 和 Python 3.10+**。Windows 下直接双击根目录的 **[run.bat](run.bat)**：自动寻找 Node.js、首次安装缺少的依赖、启动服务并打开网页，**不需要 pnpm**。已有本站服务会复用，默认端口被其他程序占用时会依次尝试 5174–5193。保留启动窗口，按 Ctrl+C 停止。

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

赛程、战队和出场阵容来自 [M.League 官网 JSON](https://m-league.jp/api/mleague/data?kind=games)，Python 脚本发现并核对斗鱼回放，输出去除成绩与原始标题的观赛 JSON。

服务器启动后立即后台采集一次，后续由项目服务自动定时采集，无需配置 1Panel 计划任务。数据保存在服务器 `data/viewing.json`，前端通过同源 `/api/viewing` 动态读取，不需要提交 Git 或重新构建网站。首次没有数据时页面提示等待并自动重试；采集失败保留已有快照。采集器按直播场次补查缺段，分批校正旧回放顺序，保留此前核验的有效链接。证据不足的候选只留在服务器私有状态中。首次采集受请求预算限制，详见[回放设计与实测](docs/replay-acceptance.md)。部署与定时配置见 [服务器部署说明](docs/server-deployment.md)。

直播状态由同源 `/api/live-status/{roomId}` 独立查询，只接受配置中的三个房间；上游失败显示状态未知，不等同于未开播。房间状态不证明正在转播 M-League 或指定牌桌。EdgeOne 单独部署前端时需要将数据接口接入服务器，具体见 [EdgeOne 部署说明](docs/edgeone-deployment.md)。

JSON 仍适合当前数据规模，浏览器内存中按选手和比赛 ID 筛选；无需为此引入额外数据库。

## 构建、测试与部署

```powershell
npm.cmd test
npm.cmd run build
npm.cmd run preview
```

`test` 使用 Node 内置测试运行器，覆盖快照校验、选手 ID 合并、个人出场与准确回放关联、图片映射、直播状态接口、站点数据加载及启动器。`build` 先运行 Vue / TypeScript 检查，再生成 `dist/`；`preview` 默认使用 <http://127.0.0.1:4173/>。

采集脚本主要使用 Python 标准库；Windows 系统证书库解析失败时可安装 `certifi` 作为可信 CA 证书链，HTTPS 校验保持启用：

```powershell
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/probe_douyu.py --season --output scripts/output/manual
```

成功产物位于指定输出目录；服务使用 `data/viewing.json`。历史回溯、匹配规则和诊断方法见 [采集说明](scripts/README.md)。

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
public/                   # 选手照片及联赛 / 战队图片
edge-functions/           # EdgeOne Pages 同域直播状态接口
scripts/                  # 采集、服务、直播转发与本地启动器
tests/                    # 前端、采集与服务测试
docs/                     # 部署、数据来源与历史验证记录
.github/workflows/        # 构建及单元测试
run.bat                   # Windows 一键启动
```

## 数据与展示边界

比赛日期按日本日期解释，房间查询时间显示为北京时间。阵容未公布时显示待定；页面不显示成绩，也不根据缺失入口推断比赛尚未开始或没有视频。

回放关联仅证明观看页元数据与赛事范围一致，不保证包含完整比赛、已定位到开赛片段或始终可播放。一个分段可能同时关联同桌两场比赛，在选手视图中会随相关场次出现；未分桌 / 双屏资源明确标注其范围。平台删除视频、访问权限及接口变更可能影响链接可用性。

选手照片来源及原图 URL、尺寸、取得时间见 [照片来源清单](public/players/sources.json)。照片和联赛 / 战队标志版权归原权利人所有。本项目为非官方球迷助手，链接收录不代表转播授权或完整覆盖保证。

更多背景：[数据实测记录](docs/douyu-results.md) · [项目路线图](docs/roadmap.md) · [历史验证](docs/.archived/phase1/phase1-results.md)。
