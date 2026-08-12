# 当前需求：V3.3.2 隔离系统开发与 V3.3.1 R4 保护

更新日期：2026-08-13

状态：部分完成 / V3.3.2 工程基础已实现、待用户审查 / V3.3.1 R4 独立运行

## 结论

用户已批准：先提交现有基线，再在独立分支与 sibling worktree 中全面开发和验证 V3.3.2，不能切换或修改 R4 所在原 checkout。V3.3.2 candidate.3 理论保持冻结；系统实现只能落在现有四层、系统蓝图和本目录系统计划中。

当前授权覆盖本地离线数据准入、Agent 注意力合同、模拟交易/仓位账本、只读工作台和无外部副作用测试。它不授权前向纸面实验、testnet/live、私有账户、凭据、订单或资金。

## 当前验收标准

1. 原工作区全部可提交内容形成可恢复基线；R4 的代码摘要、理论摘要、run 和原分支不变。
2. V3.3.2 使用独立 branch/worktree、theory identity、runtime contract identity 和运行根。
3. HYPE sealed raw 经强身份、闭合 K 线、PIT、freshness、单位和 typed UNKNOWN 准入同一 `MarketDataPort/InputSnapshot` 主路，无 BTC 回退或第二 raw store。
4. SNDK、SNDKx、Kraken spot 与 OKX derivative 保持分离；未证明的产品关系明确 `NOT_ADMITTED/UNKNOWN`。
5. HYPE/SNDK 逻辑 Agent 的请求、代际、恢复和日志隔离；监控层不能改写市场、动作、仓位或注意力判断。
6. 纸面账户支持 MARKET、LIMIT、SL、TP、REDUCE、LIMIT_REDUCE、CANCEL；命令、行情游标、成本、成交、仓位、保证金和对账可重放，歧义不得选择有利路径。
7. 六类只读视图分别从 attention/paper 账本与同一主 raw store 重建，不能成为第二写入 owner；显式 MARK 可计算未实现 P&L、净值、有效杠杆和观测点回撤，成本覆盖或风险参数不足时完整净值/清算缓冲保持 `UNKNOWN`。
8. 唯一双资产离线 E2E 贯通 V3.3.2 runtime 数据封存、当前 Agent 代际/决策绑定、HYPE paper、隔离账户和工作台；SNDK 因未准入而拒绝开户及命令；所有外部订单通道不存在。
9. 只运行 changed-path owning tests 与直接消费者；本地 PASS 不冒充预测、收益、实时稳定性或生产可用。

## 当前状态

| 状态 | 事项 |
|---|---|
| 已完成 | 基线提交 `421f4ad`；原 checkout 保持 `codex/s0-research-foundation`，开发 worktree 使用 `codex/v3.3.2-system-development`。 |
| 已完成 | V3.3.1 R4 冻结实现摘要与理论 manifest 在分支隔离前后保持不变。 |
| 已实现待验收 | V3.3.2 identity/runtime gate、HYPE 离线数据准入、SNDK 产品身份图、耐久 attention、当前代际/封存决策/准入行情绑定、纸面账本、只读估值与工作台。 |
| 已实现待验收 | HYPE 合约乘数由 admitted instrument raw 绑定；纸面 fill 分离 touch/mid/fee/spread/impact，资金费按有效时点仓位与 rate/mark 来源记账；未覆盖的 carry 不是零。 |
| 已验证局部 | HYPE 公共 OKX 数据可达；V3.3.2 主路可从 sealed raw 到 `InputSnapshot`，但连续前向采集尚未运行。 |
| 未准入 | SNDKUSDT 不是统一产品身份；当前只分离记录 SNDK 正股、Backed SNDKx、Kraken SNDKx/USD 和 OKX SNDK-USDT-SWAP。 |
| 未评价 | Agent 市场判断、动态仓位政策效果、注意力时机、真实成交成本、真实收益/回撤和路径利用率。 |

## 证据与权限边界

- 离线 fixture、mock dispatch、paper fill、API 可达与一次公开预检只证明各自局部事实。
- 完全 idle 后自动唤醒、长期 Goal 稳定性、WebSocket 连续 L2、真实 spread/impact/funding/borrow/fill 仍未证明；本轮只实现可重放的纸面模型和 `UNKNOWN` 边界。
- SNDK 若未完成 venue/product/basis 准入，不得用股票日线或同名 derivative 冒充目标资产。
- V3.3.1 R4 工件不解释为 V3.3.2 结果；V3.3.2 代码不回填原 checkout。

## 当前不做

- 不停止、接管、修改或解释 R4；不在原 checkout 切分支。
- 不启动前向纸面运行或真实 Agent 持续监控；不访问账户、key、testnet/live 或发单。
- 不扩到八个资产、共享资本、完整交易所撮合、复杂 UI 或 70 来源全接入。

## 下一步

完成当前分支的聚焦验收与提交后交由用户审查；建议随后只批准一个有固定时长、公开数据范围和停止条件的 HYPE 前向纸面实验，SNDK 保持身份未闭合状态，不能同行启动。
