# mleague-assistant
一个专注于无剧透观赛体验的 M-League 赛事助手，提供赛事日程、出场阵容、直播入口及比赛回放链接。

项目主体是 Vue 3 + TypeScript + Vite 单页应用，源码、静态资源和构建配置直接位于仓库根目录；`scripts/` 提供数据采集验证，`docs/` 保存计划与实测记录。

## 启动与构建

使用 Node.js 22.12+、pnpm 11，在仓库根目录执行：

```powershell
pnpm install
pnpm dev
```

打开 <http://127.0.0.1:5173/>。页面显示官方选手高清照片，以及立直猫头鹰、优衣先辈、Alisa丶sama 三位主播的直播／回放入口；找不到对应资源时按钮置灰。新 CI 文件也可通过“导入 JSON”读取。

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
└── .github/workflows/      # 手动及定时数据采集
```

## 验证 JSON

页面直接读取静态 JSON，不请求官网或斗鱼 API。

- 内置 [viewing.json](public/viewing.json) 为 2026-12-08 重新采集的 36 场赛程快照，仅包含三位指定主播的核实入口。历史采集文件导入时也会过滤其他主播。
- 初始选择 JSON 的参考日，切换历史日期查看对应回放，不把当前直播间绑定到历史比赛。
- 点击“导入 JSON”选择新的 CI `viewing.json`（最多 2 MB），直接在浏览器内读取，不上传文件。也可替换 `public/viewing.json` 后刷新。
- 可切换日期、筛选 A/B 桌。无比赛日期显示空状态。
- 导入会检查版本、采集状态、比赛身份、斗鱼链接和资源关联，非法文件不覆盖当前数据。前端只保留展示字段，忽略成绩、原始标题等额外字段。
- 每分钟检查网站快照更新，保留所选日期和手动导入的数据。直播只在日本当日且采集时间未超过 15 分钟时可用；过期后回退至已匹配的回放，否则置灰。

## 选手照片

40 位现役选手均使用 640×960 本地肖像，位于 `public/players/`，不依赖图片外链。`src/portraits.json` 兼容官网数字 ID 和阵容公布接口的别名 ID；未知选手、待公布阵容及图片加载失败保留文字占位。

照片来自キンマweb（竹书房）的选手资料，原图 URL、尺寸与取得时间记录在 [来源清单](public/players/sources.json)。照片版权归原权利人所有，不因收录进代码仓库而改变。

## 展示与验证边界

比赛日期按日本日期解释，采集和官网快照时间显示为北京时间。JSON 没有开赛时间，页面不编造时间；空选手显示待公布，入口缺失不推断为比赛未开始或没有资源。

录播按“日期＋桌号＋主播”展示，不在两场下面重复列出；同一主播有当前直播时优先显示直播。白桌对应 A，黑桌对应 B；只有赛事日期、没有桌号的官方入口和双屏入口明确标为“未分桌 / 双屏”。关联只说明当日赛事范围，不保证完整覆盖所列场次。点击链接会新窗口打开斗鱼。

- `pnpm test`：5 项测试，覆盖 40 张高清照片及 ID 映射、三位主播入口、过期直播、历史回放、字段白名单、非法导入和错误链接拒绝。
- `pnpm build`：Vue／TypeScript 类型检查与生产构建。TypeScript 固定在 5.9 系列，与当前 `vue-tsc` 兼容，依赖版本由 `pnpm-lock.yaml` 锁定。
- `python -m unittest discover -s scripts -p 'test_*.py' -v`：13 项采集与匹配测试。

本次浏览器控制未能连接最小化窗口，桌面／移动端视觉和交互验收未完成；斗鱼实际播放未核验。没有新增部署、账户、收藏或观看记录。

## 数据采集与后续计划

采集工作流在通常比赛日北京时间 16:00 至次日 00:50 每 10 分钟更新，另于每天 10:10 补齐回放；默认分支采集成功后写回 `public/viewing.json`，失败保留上次数据。手动指定历史日期只上传产物，不替换网站快照。GitHub 定时任务可能延迟；需默认分支允许 Actions 写入，且静态托管端使用新构建才会更新线上站点。此工作流不部署网站，新增定时写回尚未在 GitHub 上实跑。

赛程、战队、出场选手和阵容直接读取 [官网 JSON](https://m-league.jp/api/mleague/data?kind=games)，直播与回放入口在斗鱼核实并关联。MVP 不依赖 X、资讯站、ABEMA 或历史数据库；已有相关 PoC 保留作历史验证与后续参考。

后续计划由 GitHub Actions 在赛前、两场之间和赛后更新数据，校验并去剧透后发布 JSON 供前端读取。当前页面展示快照时间，名单暂未取得时显示待定；精确更新延迟测量不作为继续开发的前置条件。观看权限由所选平台按用户自己的网络和账户判断。

[Collect Viewing Data 工作流](.github/workflows/collect-viewing-data.yml) 运行匹配测试及采集。视频搜索作为补充发现来源，普通错误记为告警；官网、固定房间、回放列表、观看页错误和搜索限流仍阻断网站快照更新。操作方式见 [采集脚本运行说明](scripts/README.md#github-actions)。

- [项目路线图](docs/roadmap.md)
- [官网 JSON → 斗鱼实测结果](docs/douyu-results.md)
- [本轮验证计划](docs/douyu-poc-plan.md)
- [Phase 1 实测结果](docs/.archived/phase1/phase1-results.md)
- [手动 CI 实测结果](docs/.archived/phase1/ci-results.md)
- [采集脚本环境与运行说明](scripts/README.md)

本项目为非官方赛事助手。当前 PoC 输出元数据关联及候选，不等同于已核实所有转播授权、视频播放或逐场完整回放；具体覆盖和待验证项以本轮报告为准。
