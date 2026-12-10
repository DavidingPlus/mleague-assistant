# EdgeOne Pages 部署与直播状态验收

站点现已上线：[mleague.davidingplus.cn](https://mleague.davidingplus.cn/)。当前生产分支为 `master`，Git 推送后由 EdgeOne Pages 自动构建部署。下方 2026-12-09 的验收边界保留为历史记录，日常使用及最新数据更新流程见 [项目 README](../README.md)。

服务器采集与数据分离方案见 [服务器部署说明](server-deployment.md)。数据接口接入与部署状态需以实际上线结果为准。

## 已接入的链路

```text
浏览器 → 同域 /api/live-status/{roomId} → EdgeOne 边缘函数 → 斗鱼房间信息
```

网页仍为 Vue / Vite 静态应用。`edge-functions/api/live-status/[roomId].ts` 是云端入口，与本地 Vite 服务共用 `scripts/live-status-handler.ts`；无需数据库、常驻服务器或接口密钥。当前只查询配置中的三个房间，不代理视频。

- 仅接受 GET，其他方法返回 405，`Allow: GET`。
- 未配置的房间返回 404，不请求上游。
- 成功返回 `roomId`、`state`（`live` / `offline` / `loop`）、`checkedAt`。
- 上游 HTTP 错误、身份或状态字段异常、JSON 解析失败、网络错误及 10 秒超时返回 502，前端显示状态未知。
- 所有接口响应使用 `Cache-Control: no-store`；不返回房间标题、封面和成绩。查询时间是本次读取时间，不代表上游状态变化时间。

## 创建项目

在 [EdgeOne Pages 控制台](https://console.cloud.tencent.com/edgeone/pages) 选择「导入 Git 仓库」，授权并选择 `DavidingPlus/mleague-assistant`。

| 配置 | 值 |
| --- | --- |
| 项目名称 | `mleague-assistant` |
| 生产分支 | `master` |
| 框架预设 | Vite |
| 根目录 | `./` |
| 安装命令 | `npm install` |
| 构建命令 | `npm run build` |
| 输出目录 | `dist` |
| Node.js | `22.21.1` |
| 环境变量 | 本链路无需配置 |

根目录 `edgeone.json` 已固定安装命令、构建命令、输出目录和 Node.js 版本，优先于控制台对应设置。Node.js 22.11 不满足当前项目所需的 22.12+。

选择包含中国大陆的加速区域时，绑定的自定义域名需要备案；不含中国大陆的区域无需备案。系统提供的临时域名有访问与有效期限制，应从控制台取得当前有效的预览链接；长期访问使用自定义域名。规则以 [官方域名说明](https://edgeone.cloud.tencent.com/pages/document/175191784523485184) 为准。

控制台读取已推送至 GitHub 的 `master` 代码。Git 部署会处理仓库根目录的 `edge-functions/`；只上传普通 `npm run build` 生成的 `dist/` 不会包含函数。

赛程、阵容和回放数据需要接入服务器数据接口；仓库和构建产物不包含初始化快照。数据接入及部署方式见 [服务器部署说明](server-deployment.md)。

本项目按站点根路径部署。无需手动添加全站重写规则；不要把 `/api/live-status/*` 改写成 `index.html`。

## 部署后验收

1. 查看构建日志，确认 Node.js 版本、前端构建和边缘函数部署均成功。
2. 用有效预览链接或正式域名打开首页，确认赛程、阵容和图片正常展示；Network 中的数据请求应来自配置的数据接口，不应请求 GitHub 数据。
3. 在首页开发者工具 Network 面板检查三个 `/api/live-status/` 请求，正常情况返回 200 和 JSON；不应返回首页 HTML。
4. 点击「刷新直播状态」，确认重新查询。状态只表示主播房间是否开播，不表示正在转播 M-League。
5. 分别检查以下路径（使用正式域名，或保留平台要求的预览鉴权参数）：

   ```text
   /api/live-status/202437
   /api/live-status/12659282
   /api/live-status/2967459
   /api/live-status/999
   ```

   前三个应返回房间号一致的状态及有效时间，第四个应为 404 JSON。成功响应仅有三个公开字段，且响应头包含 `Cache-Control: no-store`。

如果返回 200 HTML / 404 HTML，先确认部署提交包含边缘函数且 API 未被重写；如果返回本项目的 502 JSON，说明函数已执行但查询斗鱼失败，需查看函数日志并核查云端访问上游的实际情况，不能据此判断主播未开播。若返回 401，先核对平台预览链接的鉴权和有效期。

## 本次验证边界（2026-12-09）

- `npm test`：19 项通过，含边缘入口的三个房间／状态、禁止额外字段、非法方法与房间、上游失败和超时，以及本地 HTTP 转发回归。
- `npm run build`：Vue / TypeScript 检查及生产构建通过；边缘函数已纳入类型检查。
- 使用现有 Vite 工具链单独打包边缘入口，输出约 1.8 KB，无外部模块引用；本地执行打包后的函数，三个房间均成功返回。此项不等于 EdgeOne 平台构建或云端运行验证。
- 北京时间 11:05 本机网络实查：`202437` 未开播，`12659282` 正在直播，`2967459` 未开播；状态可能随时变化，不作为部署后的预期固定值。本地生产预览 HTTP 接口亦返回成功。
- 尚未部署到 EdgeOne，云端节点访问斗鱼、真实浏览器交互、视频播放和实际开关播转换待上线后核查。

官方参考：[边缘函数路由与 Handler](https://pages.edgeone.ai/zh/document/edge-functions)、[edgeone.json 配置](https://cloud.tencent.com/document/product/1552/127389)、[CLI 部署及函数目录要求](https://edgeone.cloud.tencent.com/pages/document/162936923278893056)。
