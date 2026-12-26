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

## 进度（2026-12-27 更新）
- 已报名 HackerEarth，GitHub 公开仓库已上传脚手架（主 agent 统一上传）。
- MekoMemoryStore 真实 MCP 传输层已实现（tools/list 发现、schema 适配、
  本地开源版无账号 / 云端 key 两种配置），mock MCP 服务器测试通过。
- 2026-12-27 真实 Meko Cloud datapack `auditmesh` + 双模型全流程跑通，
  证据 evidence/demo_meko_live.txt：首单批准、重复发票被共享记忆拦截、
  correction 取代批准后新单被拒、trace 完整召回。实测发现语义搜索
  最终一致性延迟，召回已改混合式（语义 + memory_get_all 精确扫描）。
  云端 memory_add/search 必填 conversation_id，已支持
  MEKO_CONVERSATION_ID。
- DeepSeek/豆包真实 adapter 已接（确定性为底、失败 fallback），
  真实双路冒烟已留证 evidence/demo_llm_live.txt。
- 演示脚本 DEMO_SCRIPT.md + 字幕版视频 evidence/auditmesh_demo.mp4
  （约2:55，不露脸）；待办：最终版补 AI 配音轨、上传 GitHub、提交。
- 截止 2027-01-18（注意官方页有 Jan 17 23:59 PT 口径，按早的准备）。
