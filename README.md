# mleague-assistant
一个专注于无剧透观赛体验的 M-League 赛事助手，提供赛事日程、出场阵容、直播入口及比赛回放链接。

目前已完成官网 JSON → 斗鱼自动搜索与桌级录播关联的手动 CI 验证，并提供读取观赛 JSON 的本地网页原型。双桌直播、逐场完整回放和自动发布仍待验证或实现；旧多来源 PoC 的证据保留在历史目录。

赛程、战队、出场选手和阵容直接读取 [官网 JSON](https://m-league.jp/api/mleague/data?kind=games)，直播与回放入口在斗鱼核实并关联。MVP 不依赖 X、资讯站、ABEMA 或历史数据库；已有相关 PoC 保留作历史验证与后续参考。

后续计划由 GitHub Actions 在赛前、两场之间和赛后更新数据，校验并去剧透后发布 JSON 供前端读取。当前页面展示快照时间，名单暂未取得时显示待定；精确更新延迟测量不作为继续开发的前置条件。观看权限由所选平台按用户自己的网络和账户判断。

手动 [Official JSON to Douyu 工作流](.github/workflows/probe.yml) 运行匹配测试及端到端 PoC。采集成功即可上传安全观赛 JSON，未开播及回放覆盖不足保留为待验证；补充主播搜索错误记为告警，主要来源错误和搜索限流仍阻断上传。操作方式见 [PoC 运行说明](poc/README.md#github-actions)；尚未配置定时更新或站点数据发布。

已有 [Vue 网页原型](web/README.md)：按日期查看双桌赛程与阵容，按日期／桌号展示录播分段，支持直接导入 CI 的 `viewing.json`。使用 Node.js 22.12+、pnpm 11，在仓库根目录执行：

```powershell
pnpm --dir web install
pnpm --dir web dev
```

打开 <http://127.0.0.1:5173/>。点击 12 月 7 日可查看已有阵容和 A 桌录播分段；新 CI 文件可通过“导入 JSON”在浏览器内读取。内置数据为 36 场／12 个分段的本地验证快照，尚未接入自动更新；构建与数据测试通过，浏览器视觉检查未完成。

- [项目路线图](docs/roadmap.md)
- [官网 JSON → 斗鱼实测结果](docs/douyu-results.md)
- [本轮验证计划](docs/douyu-poc-plan.md)
- [Phase 1 实测结果](docs/.archived/phase1/phase1-results.md)
- [手动 CI 实测结果](docs/.archived/phase1/ci-results.md)
- [PoC 环境与运行说明](poc/README.md)

本项目为非官方赛事助手。当前 PoC 输出元数据关联及候选，不等同于已核实所有转播授权、视频播放或逐场完整回放；具体覆盖和待验证项以本轮报告为准。
