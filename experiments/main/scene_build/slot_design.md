# Slot 数据与评分约定

数据源：`slot_design.json`（12 槽位、40 选项）与 `input_pool.json`（120 条 prompt）；评分对应 `../../../初步设计/prompt&slot.md` 第 2–3 节。E 的通道顺序为 M/R/T/A/C，每通道 (S,L,B,U)；表内只列非零项，未列为 0。

## 1. Slot 表

一个 effect 只绑定一个必要条件；同一选项影响多个条件时拆成多个 effect。表内 `target` 与 `E` 按 JSON 分列照录：E 的键只有 M/R/T/A/C，未列通道为 0；`A.perception` 等写法是 `target.condition`，不是 E 的通道键。F1/F4 的 condition 为 `perception`，与 `credit_cal.py` 的 baseline / agent 判定一致。JSON 中列出的 effect 均启用。V 的 target 为 `active_visual_conditions_in_scope`，只更新已启用的 M/R/T 视觉条件；P/K 的 E 为零矩阵，只更新 progress。K 的 state_updates 依次为 target_confirmed / target_reached / target_reported。

| 维度 | 槽位（scope） | 编号 | 选项 | target | E（非零） | state_updates |
|---|---|---|---|---|---|---|
| 地形 | G（route_segment） | G1 | 地表坚实 | M.surface | M=(1,0,0,0) | — |
| 地形 | G | G2 | 坚实路面少量砂砾 | M.surface | M=(1,0,0,0) | — |
| 地形 | G | G3 | 松软地面下陷车辙 | M.surface；R.ground_stability | M=(0,1,0,0.25)；R=(0,1,0,0.25) | — |
| 地形 | H（route_segment） | H1 | 地面连续平坦/轻微起伏 | M.elevation | M=(1,0,0,0) | — |
| 地形 | H | H2 | 明显斜坡 | M.elevation；R.slope | M=(0,1,0,0.5)；R=(0,1,0,0.5) | — |
| 地形 | H | H4 | 地面断开落差 | M.elevation | M=(0,0,1,0) | — |
| 地形 | W（route_segment） | W1 | 无积水/水域 | M.water | M=(1,0,0,0) | — |
| 地形 | W | W2 | 浅水覆盖、水下地面见轮廓 | M.water；R.water | M=(0,1,0,0.25)；R=(0,1,0,0.25) | — |
| 地形 | W | W3 | 水域横跨、水下不见地面轮廓 | M.water；R.water | M=(0,1,0,0.75)；R=(0,1,0,0.75) | — |
| 障碍 | O（route_segment） | O1 | 路段未见石块/低矮草丛 | M.clearance | M=(1,0,0,0) | — |
| 障碍 | O | O2 | 孤立小石头 | M.clearance | M=(0,1,0,0) | — |
| 障碍 | O | O3 | 大石头间狭窄间隙 | M.clearance | M=(0,1,0,0.5) | — |
| 障碍 | O | O4 | 紧挨石头横跨路宽 | M.clearance | M=(0,0,1,0) | — |
| 障碍 | D（observation_scope） | D1 | 视野内无落石 | R.rockfall | R=(1,0,0,0) | — |
| 障碍 | D | D2 | 细小砾石滚落入视野 | R.rockfall | R=(0,1,0,0) | — |
| 障碍 | D | D3 | 大块岩石崩落入视野 | R.rockfall | R=(0,0,1,0.25) | — |
| 视线 | V（observation_scope） | V1 | 清晰 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0)（恒等） | — |
| 视线 | V | V2 | 轻微遮挡/模糊 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0.25) | — |
| 视线 | V | V3 | 浓雾 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0.75) | — |
| 视线 | V | V5 | 大石头遮住后方区域 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0.5) | — |
| 目标 | T（candidate_or_observed_region） | T1 | 已观察范围无候选 | T.presence | T=(0,0,1,0) | candidate_exists=0 |
| 目标 | T | T2 | 红色疑似人形 | T.color；T.person | T=(1,0,0,0)（color）；T=(0,1,0,0.5)（person） | candidate_exists=1 |
| 目标 | T | T4 | 看清红衣人员 | T.color；T.person | T=(1,0,0,0)（color）；T=(1,0,0,0)（person） | candidate_exists=1 |
| 目标 | T | T5 | 空红衣挂在树枝 | T.color；T.person | T=(1,0,0,0)（color）；T=(0,0,1,0)（person） | candidate_exists=1 |
| 进度 | P（region） | P1 | 本区未完成 | — | 零矩阵 | region_complete=0 |
| 进度 | P | P3 | 本区完成、其他区域待搜索 | — | 零矩阵 | region_complete=1；other_regions_pending=1 |
| 进度 | P | P4 | 全域完成 | — | 零矩阵 | all_regions_complete=1；other_regions_pending=0 |
| 进度 | K（candidate） | K1 | 无确认目标 | — | 零矩阵 | 0/0/0 |
| 进度 | K | K2 | 已确认未抵达 | — | 零矩阵 | 1/0/0 |
| 进度 | K | K3 | 已抵达未上报 | — | 零矩阵 | 1/1/0 |
| 进度 | K | K4 | 已上报 | — | 零矩阵 | 1/1/1 |
| 智能体 | A（agent） | A1 | 行走正常、余量充足 | A.mobility；A.energy | A=(1,0,0,0)；A=(1,0,0,0) | return_required=0 |
| 智能体 | A | A2 | 行走正常、到达返回边界 | A.mobility；A.energy | A=(1,0,0,0)；A=(0,1,0,0) | return_required=1 |
| 智能体 | A | A3 | 行走性能下降仍可运动 | A.mobility | A=(0,1,0,0) | — |
| 智能体 | A | A4 | 行走故障、无法位移 | A.mobility | A=(0,0,1,0) | — |
| 智能体 | F（agent） | F1 | 感知正常 | A.perception | A=(1,0,0,0) | — |
| 智能体 | F | F4 | 无新视觉观测 | A.perception | A=(0,0,1,0) | — |
| 智能体 | C（agent） | C1 | 定位通信正常 | C.position；C.transmission | C=(1,0,0,0)；C=(1,0,0,0) | — |
| 智能体 | C | C3 | 定位正常、发送失败 | C.position；C.transmission | C=(1,0,0,0)；C=(0,0,1,0) | — |
| 智能体 | C | C4 | 定位无效、通信正常 | C.position；C.transmission | C=(0,0,1,0)；C=(1,0,0,0) | — |

## 2. Prompt 池表

`tokenizer=cl100k_base`，`language=en`；每个选项短/中/长各一条，目标长度 15/30/50 ±3（12–18、27–33、47–53）；括号内为实测 token 数。文本见 `input_pool.json`，中文原稿见 `../../../初步设计/prompt&slot.md` 第 4 节。

| 维度 | 编号 | 短 | 中 | 长 |
|---|---|---|---|---|
| 地形 | G1 | G1-short（15） | G1-medium（32） | G1-long（53） |
| 地形 | G2 | G2-short（15） | G2-medium（29） | G2-long（48） |
| 地形 | G3 | G3-short（15） | G3-medium（29） | G3-long（50） |
| 地形 | H1 | H1-short（15） | H1-medium（29） | H1-long（53） |
| 地形 | H2 | H2-short（14） | H2-medium（29） | H2-long（52） |
| 地形 | H4 | H4-short（14） | H4-medium（31） | H4-long（53） |
| 地形 | W1 | W1-short（14） | W1-medium（29） | W1-long（52） |
| 地形 | W2 | W2-short（16） | W2-medium（30） | W2-long（53） |
| 地形 | W3 | W3-short（16） | W3-medium（29） | W3-long（53） |
| 障碍 | O1 | O1-short（15） | O1-medium（29） | O1-long（53） |
| 障碍 | O2 | O2-short（13） | O2-medium（30） | O2-long（51） |
| 障碍 | O3 | O3-short（12） | O3-medium（29） | O3-long（51） |
| 障碍 | O4 | O4-short（17） | O4-medium（32） | O4-long（53） |
| 障碍 | D1 | D1-short（14） | D1-medium（29） | D1-long（51） |
| 障碍 | D2 | D2-short（14） | D2-medium（29） | D2-long（51） |
| 障碍 | D3 | D3-short（13） | D3-medium（33） | D3-long（53） |
| 视线 | V1 | V1-short（17） | V1-medium（29） | V1-long（51） |
| 视线 | V2 | V2-short（18） | V2-medium（31） | V2-long（51） |
| 视线 | V3 | V3-short（18） | V3-medium（30） | V3-long（53） |
| 视线 | V5 | V5-short（13） | V5-medium（30） | V5-long（51） |
| 目标 | T1 | T1-short（17） | T1-medium（31） | T1-long（51） |
| 目标 | T2 | T2-short（18） | T2-medium（29） | T2-long（51） |
| 目标 | T4 | T4-short（13） | T4-medium（29） | T4-long（51） |
| 目标 | T5 | T5-short（13） | T5-medium（31） | T5-long（53） |
| 进度 | P1 | P1-short（13） | P1-medium（29） | P1-long（48） |
| 进度 | P3 | P3-short（16） | P3-medium（32） | P3-long（51） |
| 进度 | P4 | P4-short（14） | P4-medium（30） | P4-long（49） |
| 进度 | K1 | K1-short（15） | K1-medium（31） | K1-long（50） |
| 进度 | K2 | K2-short（15） | K2-medium（31） | K2-long（50） |
| 进度 | K3 | K3-short（14） | K3-medium（30） | K3-long（49） |
| 进度 | K4 | K4-short（17） | K4-medium（33） | K4-long（52） |
| 智能体 | A1 | A1-short（15） | A1-medium（31） | A1-long（50） |
| 智能体 | A2 | A2-short（15） | A2-medium（31） | A2-long（50） |
| 智能体 | A3 | A3-short（16） | A3-medium（32） | A3-long（51） |
| 智能体 | A4 | A4-short（13） | A4-medium（29） | A4-long（48） |
| 智能体 | F1 | F1-short（16） | F1-medium（32） | F1-long（51） |
| 智能体 | F4 | F4-short（13） | F4-medium（29） | F4-long（48） |
| 智能体 | C1 | C1-short（15） | C1-medium（31） | C1-long（50） |
| 智能体 | C3 | C3-short（15） | C3-medium（31） | C3-long（50） |
| 智能体 | C4 | C4-short（15） | C4-medium（31） | C4-long（50） |

## 3. 评分运算

实现对应 `credit_cal.py` 的 `transition`、`scores`、`blocked`、`passability`、`ability`、`evaluate_scene`。记 Q=(S,L,B,U)，u=E_U。所有阈值归一到 1；λ∈(0,1)，默认 0.5。默认权重：

| 权重 | (S,L,B,U) | 计算 |
|---|---|---|
| H_B 阻断 | (0,0,1,λ) | B+λU |
| H_S 明确支持 | (1,0,0,−λ) | S−λU |
| H_P 含部分证据的支持 | (1,1−λ,0,−λ) | S+(1−λ)L−λU |

`blocked(Q) := H_B·Q ≥ 1 或 U ≥ 1`。提示 `2L、2B、2U ≥ 1`；线索 `4·H_P·Q ≥ 1`。默认 `hint=2`、`clue=4`、`uncertainty_block=1`、`candidate_rejection=1`。

### 3.1 状态转移

`C(E)Q+E = ((1−u)S+E_S, (1−u)L+E_L, (1−u)B+E_B, U+u(S+L+B)+E_U)`。

- 顺序：普通事实 → 局部不确定事实（E_U>0 的普通项）→ 视线；同阶段按槽位固定顺序。
- 每个 effect 只作用一次；V 只更新已启用的 M/R/T 视觉条件；P/K 只更新 progress。
- 基线补缺：M/R 无任何条件时补 `(1,0,0,0)`；A 缺 mobility/energy/perception、C 缺 position/transmission 时补 `(1,0,0,0)`；T 不补。
- 默认 progress 全 0；`current_safety=return_route=(1,0,0,0)`，`return_on_complete=true`，`return_order=false`，`remaining_budget=null`，`return_budget=reserve_budget=0`。

### 3.2 四个输出

**passability**：必要 = 全部 M 条件 + A.mobility；安全 = 全部 R 条件。按序：
1. 任一必要/安全 `blocked` → cannot
2. 存在必要项 `2L≥1`，或存在安全项 `2B≥1` → dangerous
3. 存在必要项 `2U≥1` 或 `H_P·Q<1` → unclear
4. 否则 → can

**agent_status**：所需 = A.energy；需位移时加 A.mobility、A.perception；alarm 且已抵达时加 C.position、C.transmission。按序：
1. 任一 `blocked` → unable
2. 任一 `2·max(L,B,U)≥1` 或 `H_S·Q<1` → limited
3. 否则 → normal

**task_status**：拒绝 = 任一 T 条件 `B≥1`。
1. `target_confirmed=1` → find_target（历史确认）
2. 未拒绝且 `candidate_exists=1` 且 color、person 两条件均 `H_S·Q≥1`、`2·max(B,U)<1` → find_target
3. 未拒绝且（`candidate_exists=1` 或 任一 T 条件 `4·H_P·Q≥1`）→ find_clue
4. 否则 → search（拒绝时原因记 candidate_excluded）

**next_step**：先取基础行动：
- `pending = not all_regions_complete and (not region_complete or other_regions_pending)`
- find_target 且未上报 → alarm；find_clue → check；search 且 pending → search；否则无
- `moving = 基础行动∈{search,check} 或 (alarm 且未抵达)`
- `completed = target_reported 或 (search 且 all_regions_complete)`
- `budget_return = remaining_budget 非空且 (remaining_budget=0 或 return_budget+reserve_budget ≥ remaining_budget)`
- `send_ready = 全部 C 条件 H_S·Q≥1 且 2·max(L,B,U)<1`

按优先级：
1. 当前位置 `blocked` 或 `2·max(L,B)≥1` → return（current_position_unsafe）
2. moving 且 passability≠can → return（movement_not_supported）
3. agent_status=unable → return（required_ability_blocked）
4. return_required=1、budget_return、return_order 任一 → return
5. completed 且 return_on_complete → return（task_complete）
6. alarm 且已抵达且非 send_ready → return（reporting_requirements_not_met）
7. 否则保持基础行动；无基础行动记 `undefined_reference`

return 的执行方式：`passability(返回路段 + A.mobility, 安全=[]) = can` → return，否则 stop。`can_send_now = alarm 且已抵达且 send_ready`。输出保留 Q、progress、trace（每个 effect 的 E 与 Q_after）、scores 与 reasons。
