# 错误复盘

更新日期：2026-08-11

本文件是项目唯一错误整理入口。只记录影响、根因、纠正、预防、状态和必要证据；不复制命令日志和过程叙述。

| ID | 问题与影响 | 根因 | 纠正与预防 | 状态 / 依据 |
|---|---|---|---|---|
| E-001 | V3.2 与全 Theory 重复执行，同次变更约耗时一小时 | 全 Theory 已包含全部 V3.2，runner、aggregate 和测试合同仍强制串行两套 | 本地宽计划按 test ID 去重且只执行全集一次；旧双门 writer 在两层入口均失败关闭；旧 reader 只服务冻结历史 | `MITIGATED`；静态计划 `819 ⊂ 1,650`、suite 数 `1`，旧全套未重跑 |
| E-002 | 同一提交更换 run/qualification ID 后重新回归 | 代码能力结果同时绑定 commit/runtime 和实验身份，唯一性只在 qualification namespace | 本地缓存只绑定 commit/tree、Python、固定环境和 catalog，不含 run ID；新建旧 qualification 在写入前退役 | `MITIGATED`；磁盘复用与失效合同已聚焦验证，正式新 qualification evidence 尚未实现 |
| E-003 | Q0–Q8、43→196 文件闭包和全 loader 每轮重放 | 资格、发布和实验运行混成一条链 | COLD 新热路径移除 qualification/target 中心，只保留公开数据、Agent、outcome、review 和权限边界 | `CLOSED`（COLD）；依赖边界与唯一离线 E2E 已通过，旧 reader 只读保留 |
| E-004 | 四套状态头、跨层 binding 和大量小工件使恢复与修改互相阻断 | 多模块共同拥有同一运行事实 | `CycleService` 独占逻辑 RunState，Repository 独占物理写入；cycle 只暴露五类工件 | `CLOSED`（COLD）；CAS、head/history/intents 与恢复合同已验证 |
| E-005 | 四个模块合计约 13,096 行且职责混合 | transport、解析、业务、状态、资格和呈现未分层 | 新 COLD 路径按四层和 owner 拆分；旧入口不再拥有新功能 | `MITIGATED`；新路径完成，旧 V3.2/V3.1 closure 尚未获批删除 |
| E-006 | source 时间倒置、相同微秒严格顺序等问题反复阻塞 | 把不同小数精度的 ISO 文本按字符串比较，且物理时钟与领域时序混用 | 解析为真实 UTC 时刻比较；领域接收显式时间，设施负责时钟 | `CLOSED`（COLD）；相关 owning/合同验证已纳入 68/68 PASS |
| E-007 | 任意秒 decision 与 outcome 格点冲突，过期窗口永久卡死 | outcome 从交易所 K 线格点而非封存决策时刻建模 | outcome 以 sealed decision + horizon/tolerance 定义；缺失或过期形成 typed terminal 并继续 Review | `CLOSED`（COLD）；合同、public-data 与离线 E2E 已通过 |
| E-008 | Agent 后数据过旧、材料化耗尽窗口、阶段拆分等待过多 | 材料过大且 qualification/wake 反复切换 | COLD 使用有界 named fragments、单阶段 Agent 和一次 cycle 状态机；可选数据降级 UNKNOWN | `MITIGATED`；系统路径完成，真实端到端速度仍待 U-SPEED 市场窗口 |
| E-009 | 并发进程重复推进并写出相互冲突状态 | 缺少 cycle 级唯一 owner，调用端把超时 yield 当完成 | cycle lock、CAS、pending intent 与 forward-only RunState；运行中不得第二次 advance | `CLOSED`（COLD）；并发、stale state 与恢复合同已通过 |
| E-010 | 外部接口连续失败后仍批量尝试，浪费时间且没有新增证据 | 没有耐久 attempt claim、主/备路线和明确停止条件 | 每个公开请求先耐久认领并 raw-first 封存，崩溃恢复不得重发；两路失败停止或转人工 | `MITIGATED`；COLD 单路线恢复已通过，manual intake 尚未实现 |
| E-011 | 根目录 74 份 Markdown、巨型需求和 README 混合历史与当前状态 | 没有文档 owner、唯一入口、生命周期和退出规则 | 当前入口、正文、历史和冻结证据分流；旧路径用映射表和原提交解释 | `CLOSED`：根目录只剩 3 个入口；旧需求、理论、审计、日志、实验和用户副本均已分类 |
| E-012 | 市场理论和治理在正式 Baseline 前持续扩张，正式 V3.2 Cycle 仍为零 | 工程完备度代替市场实验产出 | Baseline 前冻结理论；只修运行阻塞；结果出现后再迭代 | 已成为当前硬规则，Baseline 未开始 |
| E-013 | 将 adapter 存在、API 可达或旧工件误写成当前数据能力 | “理论可接入”和“当前已获取”未分层 | collector 输出必须绑定 raw bundle 并由 Repository 复验；缺失保持 UNKNOWN | `MITIGATED`；核心价格与首批 OKX optional adapter 已离线实现但未实采，实际覆盖仍 UNKNOWN |
| E-014 | V3.2 单项平均耗时显著高于其余 Theory，去重后仍会慢 | 每方法重建 Git/临时目录/大型 authority，并沿 lifecycle/acceptance 重复 canonicalize 与完整 replay | 复用只读夹具并保持每次 wake 隔离；移除旧根历史 replay；聚焦目录仅运行精确 owner，慢 materializer E2E 改为人工升级 | `MITIGATED`；semantic compiler `92.758→73.518s`、cycle acceptance `44.721→11.869s`、market graph `80.460→37.410s`、target-wake `50.389→45.629s`；materializer `>117s` 保留为人工升级限制 |
| E-015 | 单点 runner 首次直接执行时 17 个 selector 全部导入失败，业务测试未启动 | 脚本从 `tools/` 启动时未把项目根目录加入 Python 导入路径 | 启动时显式加入精确项目根；合同测试固定该路径；随后同一精确入口运行成功 | `CLOSED`；runner/fixture 8 项 `0.096s` PASS，owner 9 项 `27.506s` PASS |
| E-016 | Agent 迟到或仓位计划在 outcome due 后仍可能封存，造成前瞻污染 | prospective deadline 只在部分阶段检查，seal 前没有统一失败关闭 | Agent delivery 与 BehaviorPlan 都必须在 due 前完成；迟到形成终态失败，不回写旧 cycle | `CLOSED`；受影响五 target 合计 68/68 PASS |
| E-017 | 崩溃窗口可能在公网请求已发出后丢失 attempt 身份并再次请求 | 请求认领未先于网络持久化，恢复无法区分未发与已发 | 请求前写 durable attempt binding；恢复只重放同一 raw response，indeterminate attempt 关闭旧 cycle | `CLOSED`；无二次网络、binding drift 和 crash recovery 合同已通过 |
| E-018 | 顶层工件摘要正确时，嵌套 raw ref 缺失或篡改仍可能被继续使用 | Repository 只验证直接 artifact，没有递归验证 raw bundle | 写入、读取、恢复和继续前统一复验所有嵌套 raw path/size/SHA-256 | `CLOSED`；缺失、损坏和 outcome raw 的生产 Repository 合同已通过 |
| E-019 | Agent 缺失、重复或未知的 lead/runner-up/OTHER 选择可能泄漏裸 `StopIteration` | 归一化过程先做查找，未在领域边界验证 supplied hypothesis IDs | 先验证三项存在、互异且均指向 supplied hypotheses；统一抛出合同错误并终态 `ANALYSIS_FAILED` | `CLOSED`；contracts/core E2E 已纳入最终 75/75 PASS |
| E-020 | 三个连续 Agent proposal 被逐层隐藏的格式约束拒绝，且部分 delivery 已写入后才失败；旧 run 无有效 HypothesisRecord/BehaviorPlan | Agent 可见 schema 不完整，Primary 手写重复合同，deliver 与 next 使用不同强度校验，合同没有单一事实源 | Domain `AgentProposalContractV1` 成为唯一机器 owner；packet disclosure、service-lock 写前校验和 next 复用同一 validator，旧 mailbox 活动写入口退出 | `CLOSED`（工程）；27/27 精确 selectors PASS；旧 run `SYSTEM_UNSTABLE_CLOSED`，修复后必须新 run；市场与四性质仍未评价 |
| E-021 | 替代 run 第 11 槽使用冻结集合外 lifecycle `RETAINED`，机器预检通过；Primary 写入前拒绝但系统无公开 typed-close 入口 | 唯一 `AgentProposalContractV1` 未描述/校验首槽与续槽的 `candidate_lifecycle`，Controller task 又漏列精确枚举；Application 缺少无 delivery 时的受锁失败关闭 | Proposal schema 2.0.0 强制两种 exact shape、七个 token 和续槽 ID 唯一；新增 `controller-reject-agent`，同 code 幂等且 sidecar/错 stage/异 code fail-closed | `CLOSED`（工程）；28/28 精确 selectors PASS；旧 run 10 Review 后关闭且第 11 槽无 delivery；新实现/run 身份必需，四性质与市场结果仍未评价 |
| E-022 | 严格语义 schema 与确定性 planner 取代交易 Agent，造成格式事故，并使最终动作、点位和仓位能力不可观察 | 把记录编码器与确定性 baseline 错设为市场决策 authority，而非辅助 Agent 的工具 | Agent 独占最终不可执行参考决策；原文先封存、索引非权威；格式/语义缺口进入质量证据而非系统终态；planner 只作计算或隔离对照 | `CLOSED`（工程）；Agent-first 双原文往返、PIT 记忆、外部 run 身份锚和唯一离线完整 E2E 已通过；市场能力仍未评价 |
| E-023 | 固定 00/30 唤醒错过任意秒 Outcome，且 task 写入后无 dispatch ACK 导致 Worker 未启动 | 缺少三类 Worker 共用的耐久 earliest-event/dispatch 状态、hard-stop admission 和无 task 的到期关闭 | 唯一非业务 sidecar 记录 wake ACK 与 PREPARED→SPAWN_REQUESTED→DISPATCHED→终态；迟到 Decision/Review 写前关闭，无 PREPARED 的 Decision 按 sealed request 到期；CLOSED 只读身份稳定 | `CLOSED`（工程）；Primary 复算实现 `36c3edd4…`，独立静态 P0/P1=0，changed-path 39/39 PASS；事故 run 不恢复，新 run 必需 |
| E-024 | 合法 Worker 原文已在期限内交付，但因未重复回显 task 的 `available_at` 而无法完成 cycle | Controller 把系统自有 PIT 元数据也纳入 result 全对象逐字相等硬门 | task 继续独占校验 `available_at`；result 只强绑定同序 `role/path/SHA`，主动回显的 `available_at` 仍须一致；正文、期限和 transport 原样绑定不放宽 | `CLOSED`（工程）；33/33 最小 owning/核心 E2E PASS；事故 run 已关闭，新实现/run 身份必需 |

## 新错误记录格式

新增错误只追加一行，并满足：

- 一个根因只建一个 ID；相同根因的后续表现更新原行。
- 状态只允许 `OPEN / MITIGATED / CLOSED / ACCEPTED_LIMITATION`。
- 只有修复已实现且相关最小验证通过，才能标记 `CLOSED`。
- 错误详情若必须保留，链接结构化证据或精确源码；不新建叙事型复盘文档。
