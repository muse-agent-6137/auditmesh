# 设计说明（内部）

## 选题
- 主题选 07 Best auditability「Show Your Work」：开放主题，可套任何领域；
  审计场景天然需要决策轨迹，正好命中 Best Use of Shared Memory 特别奖
  （agents build on each other's learning + clear decision-trace story）。
- 不选金融规划/医疗：要合成数据声明且合规叙事重；不选 token efficiency：
  要做 10+10 对照实验，工作量大且结论易被质疑。

## 项目：AuditMesh 多AI协作审计
- Coordinator（Muse 统筹）：开案、召回、裁决、解释。
- LogicReviewer（生产环境接 DeepSeek）：算术、重复发票、规则冲突。
- InfoReviewer（生产环境接豆包）：证据覆盖、新鲜度、共享知识复用。
- 当前脚手架里两个 reviewer 是确定性实现，接口与 LLM adapter 相同
  （review(case, recalled) -> Review），离线可测，接入时只换实现。

## 共享记忆记录类型（对应 Meko datapack 内容）
- evidence：案件开启与证据清单（conversation/artifact）
- review：每个 agent 的复核意见（memory）
- decision：裁决 + 理由（decision trace）
- correction：纠错，supersedes 旧记录；被取代的事实不再被召回为真
- knowledge：跨案件可复用的知识（knowledge base）

## Meko 接入要点（已查证事实）
- Meko 是 YugabyteDB 之上的 agent-native 数据层：持久记忆、共享知识、
  决策轨迹统一在一个 datapack 里，agent 通过 MCP 访问。
- 两种跑法：Meko Cloud 托管，或开源版（Apache 2.0）本地运行、无需账号；
  本地服务同时提供 MCP 与 REST。
- Cloud 免费档有终身额度：约 1000 次对话轮次、10000 次记忆写入、
  每类搜索 1000 次；黑客松用量足够，不用付费。
- Cloud 接入需注册账号、建 datapack、生成 API key（或 OAuth）；
  key 只经环境变量注入，绝不进代码/仓库。
- 本脚手架已预留 MekoMemoryStore 接口与 .env.example，注册后只补 MCP 传输层。

## 评分对应
- Use of Meko 30%：三 agent 共读共写同一 datapack；五类记录齐全；
  correction 取代语义展示 learning；trace 展示 decision tracing。
- Impact 25%：重复付款拦截 + 合规可解释，真实财务运营痛点。
- Technical 20%：闭环可跑、单测覆盖、后端可替换。
- Innovation 15%：记忆能改主意且留出处（supersede + provenance）。
- Presentation 10%：演示脚本四幕——批准、重复被抓、纠错翻转未来裁决、
  两分钟讲清为什么。

## 还差什么（按顺序）
1. 注册 HackerEarth 参赛 + GitHub 公开仓库（账号由 Muse 操作，用户不露脸；
   参赛身份与领奖身份在获奖时再确认）。
2. 注册 Meko Cloud、建 datapack、生成 API key 存安全存储，补 MCP 传输层，
   用真实 datapack 重跑 demo 并截图/录屏留证。
3. 两个 reviewer 换 DeepSeek/豆包真实 adapter，保留确定性 fallback。
4. 录 5 分钟内演示视频（AI 配音+录屏，用户不露脸），写提交文档。
5. 截止 2027-01-18（注意官方页有 Jan 17 23:59 PT 口径，按早的准备）。
