# mleague-assistant
一个专注于无剧透观赛体验的 M-League 赛事助手，提供赛事日程、出场阵容、直播入口及比赛回放链接。

项目主体是 Vue 3 + TypeScript + Vite 单页应用，源码、静态资源和构建配置直接位于仓库根目录；`scripts/` 提供数据采集验证，`docs/` 保存计划与实测记录。

## 启动与构建

使用 Node.js 22.12+、pnpm 11，在仓库根目录执行：

```powershell
pnpm install
pnpm dev
```

打开 <http://127.0.0.1:5173/>。点击 12 月 7 日可查看已有阵容和 A 桌录播分段；新 CI 文件可通过“导入 JSON”在浏览器内读取。内置数据为 36 场／12 个分段的本地验证快照，尚未接入自动更新；构建与数据测试通过，浏览器视觉检查未完成。

```powershell
pnpm test
pnpm build
pnpm preview
```

`build` 先运行 Vue／TypeScript 检查，再生成 `dist/`；`preview` 默认使用 4173 端口。构建使用相对资源路径，可用于子目录静态托管，目前尚未部署。

## 目录结构

```text
mleague-assistant/
├── src/                    # 网页源码
├── public/                 # 静态资源与观赛 JSON
├── tests/                  # 前端数据测试
├── index.html              # 页面入口
├── package.json            # 依赖与开发命令
├── pnpm-lock.yaml
├── tsconfig.json
├── vite.config.ts
├── scripts/                # 数据采集脚本、测试与样本
├── docs/                   # 计划、实测记录与历史证据
└── .github/workflows/      # 手动数据采集验证
```

## 验证 JSON

页面直接读取静态 JSON，不请求官网或斗鱼 API。

- 内置 [viewing.json](public/viewing.json) 与仓库已有的 [验证样本](scripts/samples/viewing-2026-12-08-douyu.json) 一致：36 场、12 个桌级录播分段；采集于北京时间 2026-12-08 10:50:33，官网快照为 10:34:45。这是本地 PoC 快照，未自动替换为新 CI 产物。
- 初始选择 JSON 的参考日。点击 12 月 7 日可查看已公布阵容与 A 桌录播分段；参考日 12 月 8 日展示待公布阵容与待确认入口。
- 点击“导入 JSON”选择新的 CI `viewing.json`（最多 2 MB），直接在浏览器内读取，不上传文件。也可替换 `public/viewing.json` 后刷新。
- 可切换日期、筛选 A/B 桌。无比赛日期显示空状态。
- 导入会检查版本、采集状态、比赛身份、斗鱼链接和资源关联，非法文件不覆盖当前数据。前端只保留展示字段，忽略成绩、原始标题等额外字段。

## 展示与验证边界

比赛日期按日本日期解释，采集和官网快照时间显示为北京时间。JSON 没有开赛时间，页面不编造时间；空选手显示待公布，入口缺失不推断为比赛未开始或没有资源。

录播按“日期＋桌号”列出一次，不在第一、第二场下面重复列出。同一分段关联两场记录，不代表包含两场完整比赛。只将元数据验证过的资源显示为链接，点击后新窗口打开斗鱼；未检测实际播放与授权，第三方页面可能包含本页不展示的信息。

- `pnpm test`：3 项数据测试，覆盖真实样本、待公布名单、桌级资源分组、字段白名单、非法导入和错误链接拒绝。
- `pnpm build`：Vue／TypeScript 类型检查与生产构建。TypeScript 固定在 5.9 系列，与当前 `vue-tsc` 兼容，依赖版本由 `pnpm-lock.yaml` 锁定。
- 已有本地预览的首页及 `/viewing.json` HTTP 请求验证，确认可取得 36 场／12 分段的样本。

浏览器控制连接失败，尚未完成日期点击、文件导入等浏览器交互与桌面／移动端视觉验收；数据单测不代替这些检查。斗鱼实际播放及转播授权也未核验。目前不包含定时更新、部署、账户、收藏或观看记录，内置 JSON 是快照而非实时数据。

## 数据采集与后续计划

目前已完成官网 JSON → 斗鱼自动搜索与桌级录播关联的手动 CI 验证。双桌直播、逐场完整回放和自动发布仍待验证或实现；旧多来源 PoC 的证据保留在历史目录。

赛程、战队、出场选手和阵容直接读取 [官网 JSON](https://m-league.jp/api/mleague/data?kind=games)，直播与回放入口在斗鱼核实并关联。MVP 不依赖 X、资讯站、ABEMA 或历史数据库；已有相关 PoC 保留作历史验证与后续参考。

后续计划由 GitHub Actions 在赛前、两场之间和赛后更新数据，校验并去剧透后发布 JSON 供前端读取。当前页面展示快照时间，名单暂未取得时显示待定；精确更新延迟测量不作为继续开发的前置条件。观看权限由所选平台按用户自己的网络和账户判断。

手动 [Collect Viewing Data 工作流](.github/workflows/collect-viewing-data.yml) 运行匹配测试及端到端 PoC。采集成功即可上传安全观赛 JSON，未开播及回放覆盖不足保留为待验证；补充主播搜索错误记为告警，主要来源错误和搜索限流仍阻断上传。操作方式见 [采集脚本运行说明](scripts/README.md#github-actions)；尚未配置定时更新或站点数据发布。

- [项目路线图](docs/roadmap.md)
- [官网 JSON → 斗鱼实测结果](docs/douyu-results.md)
- [本轮验证计划](docs/douyu-poc-plan.md)
- [Phase 1 实测结果](docs/.archived/phase1/phase1-results.md)
- [手动 CI 实测结果](docs/.archived/phase1/ci-results.md)
- [采集脚本环境与运行说明](scripts/README.md)

本项目为非官方赛事助手。当前 PoC 输出元数据关联及候选，不等同于已核实所有转播授权、视频播放或逐场完整回放；具体覆盖和待验证项以本轮报告为准。
