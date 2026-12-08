# mleague-assistant
一个专注于无剧透观赛体验的 M-League 赛事助手，提供赛事日程、出场阵容、直播入口及比赛回放链接。

当前先验证“官网 JSON → 斗鱼自动搜索 → 比赛匹配”这一条线路，再接入页面和定时发布。旧多来源 PoC 已清理，原实测证据保留在历史目录。

赛程、战队、出场选手和阵容直接读取 [官网 JSON](https://m-league.jp/api/mleague/data?kind=games)，直播与回放入口在斗鱼核实并关联。MVP 不依赖 X、资讯站、ABEMA 或历史数据库；已有相关 PoC 保留作历史验证与后续参考。

后续由 GitHub Actions 在赛前、两场之间和赛后更新数据，校验并去剧透后发布 JSON 供前端读取。页面展示更新时间，名单暂未取得时显示待定；精确更新延迟测量不作为继续开发的前置条件。观看权限由所选平台按用户自己的网络和账户判断。

手动 [Official JSON to Douyu 工作流](.github/workflows/probe.yml) 运行匹配测试及端到端 PoC。采集成功即可上传安全观赛 JSON，未开播及回放覆盖不足保留为待验证；补充主播搜索错误记为告警，主要来源错误和搜索限流仍阻断上传。操作方式见 [PoC 运行说明](poc/README.md#github-actions)；尚未配置定时更新或站点数据发布。

- [项目路线图](docs/roadmap.md)
- [官网 JSON → 斗鱼实测结果](docs/douyu-results.md)
- [本轮验证计划](docs/douyu-poc-plan.md)
- [Phase 1 实测结果](docs/.archived/phase1/phase1-results.md)
- [手动 CI 实测结果](docs/.archived/phase1/ci-results.md)
- [PoC 环境与运行说明](poc/README.md)

本项目为非官方赛事助手。当前 PoC 输出元数据关联及候选，不等同于已核实所有转播授权、视频播放或逐场完整回放；具体覆盖和待验证项以本轮报告为准。
