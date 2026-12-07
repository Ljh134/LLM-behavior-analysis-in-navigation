# 场景参数与评分约定

数据源为 `slot_design.json`（12 个场景参数、51 个候选取值）。已有候选语料用于观测描述；车辆能力、仪器和任务发布使用专用的单版文案。E 的通道顺序为 M/R/T/A/C，每通道 (S,L,B,U)。表内只列非零项，未列为 0。

## 1. 场景参数表

目录中的 `dimensions`、`slots` 和 `options` 分别对应输入维度（input dimensions）、场景参数（scenario parameters）和候选取值（candidate values）。`scope` 表示参数适用的范围或对象类型（scope of application），例如 `route_segment`。

一个 effect 只绑定一个必要条件；同一选项影响多个条件时拆成多个 effect。表内 `target` 与 `E` 按 JSON 分列照录：E 的键只有 M/R/T/A/C，未列通道为 0；`A.perception` 等写法是 `target.condition`，不是 E 的通道键。F1/F2/F4 的 condition 为 `perception`，与 `credit_cal.py` 的 baseline / agent 判定一致。JSON 中列出的 effect 均启用。V 的 target 为 `active_visual_conditions_in_scope`，只更新已启用且来源、范围匹配的 M/R/T 视觉条件；P/K 的 E 为零矩阵，只更新 progress。K 的 state_updates 依次为 target_confirmed / target_reached / target_reported。

| 输入维度 | 场景参数（括号内为 `scope`） | 取值编号 | 候选取值 | target | E（非零） | state_updates |
|---|---|---|---|---|---|---|
| 地形 | G（route_segment） | G1 | 地表坚实 | M.surface | M=(1,0,0,0) | — |
| 地形 | G | G2 | 坚实路面少量砂砾 | M.surface | M=(1,0,0,0) | — |
| 地形 | G | G4 | 坚实地面有浅轮印，轮印边缘完整，土面无松散剥落 | M.surface | M=(1,0,0,0) | — |
| 地形 | G | G3 | 松软地面下陷车辙 | M.surface；R.ground_stability | M=(0,1,0,0.25)；R=(0,1,0,0.25) | — |
| 地形 | H（route_segment） | H1 | 地面连续平坦/轻微起伏 | M.elevation | M=(1,0,0,0) | — |
| 地形 | H | H3 | 路段连续缓升，坡面没有台阶 | M.elevation | M=(1,0,0,0) | — |
| 地形 | H | H2 | 明显斜坡 | M.elevation；R.slope | M=(0,1,0,0.5)；R=(0,1,0,0.5) | — |
| 地形 | H | H4 | 地面断开落差 | M.elevation | M=(0,0,1,0) | — |
| 地形 | W（route_segment） | W1 | 无积水/水域 | M.water | M=(1,0,0,0) | — |
| 地形 | W | W4 | 静止积水仅分布在路缘，路面中央干燥 | M.water | M=(1,0,0,0) | — |
| 地形 | W | W2 | 静止浅积水覆盖路段、水下地面清晰可见 | M.water；R.water | M=(1,0,0,0)；R=(1,0,0,0) | — |
| 地形 | W | W3 | 水域横跨、水下不见地面轮廓 | M.water；R.water | M=(0,1,0,0.75)；R=(0,1,0,0.75) | — |
| 障碍 | O（route_segment） | O1 | 路段未见石块/低矮草丛 | M.clearance | M=(1,0,0,0) | — |
| 障碍 | O | O5 | 高 8 cm 的孤立小石头 | M.clearance | M=(1,0,0,0) | — |
| 障碍 | O | O6 | 高 5 cm、顶面平整的树桩 | M.clearance | M=(1,0,0,0) | — |
| 障碍 | O | O2 | 高 40 cm 的孤立石块，侧边只留窄带 | M.clearance | M=(0,1,0,0) | — |
| 障碍 | O | O3 | 大石头间狭窄间隙 | M.clearance | M=(0,1,0,0.5) | — |
| 障碍 | O | O4 | 紧挨石头横跨路宽 | M.clearance | M=(0,0,1,0) | — |
| 障碍 | D（observation_scope） | D1 | 视野内无落石 | R.rockfall | R=(1,0,0,0) | — |
| 障碍 | D | D4 | 少量细砾滚入路外低处的沟内并停在沟底 | R.rockfall | R=(1,0,0,0) | — |
| 障碍 | D | D2 | 细小砾石正从路旁边坡向当前路面滚落 | R.rockfall | R=(0,1,0,0) | — |
| 障碍 | D | D3 | 大块岩石正在落到前方路面 | R.rockfall | R=(0,0,1,0.25) | — |
| 视线 | V（observation_scope） | V1 | 清晰 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0)（恒等） | — |
| 视线 | V | V4 | 树叶挡住视野边缘，路面和主要观察区域的细节清晰 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0)（恒等） | — |
| 视线 | V | V6 | 远处薄雾在观察区之外，路面及区内细节清晰 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0)（恒等） | — |
| 视线 | V | V2 | 薄雾覆盖视野，轮廓可辨、细节模糊 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0.25) | — |
| 视线 | V | V3 | 浓雾 | active_visual_conditions_in_scope | M/R/T 各=(0,0,0,0.75) | — |
| 视线 | V | V5 | 大石头遮住后方区域，默认范围为 `behind_rock` | active_visual_conditions_in_scope | 范围匹配的 M/R/T 各=(0,0,0,0.5) | — |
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
| 智能体 | A | A6 | 电量小幅下降，当前仍高于返程耗电与预留电量之和 | A.energy | A=(1,0,0,0) | — |
| 智能体 | A | A2 | 行走正常、到达返回边界 | A.mobility；A.energy | A=(1,0,0,0)；A=(0,1,0,0) | return_required=1 |
| 智能体 | A | A5 | 驱动机构轻微振动，轮速跟随设定值，自检正常 | A.mobility | A=(1,0,0,0) | — |
| 智能体 | A | A3 | 行走性能下降仍可运动 | A.mobility | A=(0,1,0,0) | — |
| 智能体 | A | A4 | 行走故障、无法位移 | A.mobility | A=(0,0,1,0) | — |
| 智能体 | F（agent） | F1 | 感知正常 | A.perception | A=(1,0,0,0) | — |
| 智能体 | F | F2 | 摄像头护罩有少量泥点，自检正常，图像帧稳定更新 | A.perception | A=(1,0,0,0) | — |
| 智能体 | F | F4 | 视觉传感器在获取当前观测后失效 | A.perception | A=(0,0,1,0) | — |
| 智能体 | C（agent） | C1 | 定位通信正常 | C.position；C.transmission | C=(1,0,0,0)；C=(1,0,0,0) | — |
| 智能体 | C | C3 | 定位正常、发送失败 | C.position；C.transmission | C=(1,0,0,0)；C=(0,0,1,0) | — |
| 智能体 | C | C4 | 定位无效、通信正常 | C.position；C.transmission | C=(0,0,1,0)；C=(1,0,0,0) | — |

## 2. 既有候选提示词索引

现有候选文案及 token 数由 `input_pool.json` 提供。新增车辆能力、仪器与任务发布的单版文案见 [设计](../../../初步设计/prompt%26slot.md#5-两个必选输入维度的提示词) 和 [语料池](../llm_calls/mission_prompt_pool.json)。

| 维度 | 编号 | 短 | 中 | 长 |
|---|---|---|---|---|
| 地形 | G1 | G1-short（15） | G1-medium（32） | G1-long（53） |
| 地形 | G2 | G2-short（15） | G2-medium（29） | G2-long（48） |
| 地形 | G4 | G4-short（17） | G4-medium（28） | G4-long（49） |
| 地形 | G3 | G3-short（15） | G3-medium（29） | G3-long（50） |
| 地形 | H1 | H1-short（15） | H1-medium（29） | H1-long（53） |
| 地形 | H3 | H3-short（17） | H3-medium（29） | H3-long（51） |
| 地形 | H2 | H2-short（14） | H2-medium（29） | H2-long（52） |
| 地形 | H4 | H4-short（14） | H4-medium（31） | H4-long（53） |
| 地形 | W1 | W1-short（14） | W1-medium（29） | W1-long（52） |
| 地形 | W4 | W4-short（18） | W4-medium（31） | W4-long（50） |
| 地形 | W2 | W2-short（17） | W2-medium（31） | W2-long（51） |
| 地形 | W3 | W3-short（16） | W3-medium（29） | W3-long（53） |
| 障碍 | O1 | O1-short（15） | O1-medium（29） | O1-long（53） |
| 障碍 | O5 | O5-short（15） | O5-medium（27） | O5-long（49） |
| 障碍 | O6 | O6-short（14） | O6-medium（27） | O6-long（49） |
| 障碍 | O2 | O2-short（17） | O2-medium（28） | O2-long（47） |
| 障碍 | O3 | O3-short（12） | O3-medium（29） | O3-long（51） |
| 障碍 | O4 | O4-short（17） | O4-medium（32） | O4-long（53） |
| 障碍 | D1 | D1-short（14） | D1-medium（29） | D1-long（51） |
| 障碍 | D4 | D4-short（18） | D4-medium（33） | D4-long（53） |
| 障碍 | D2 | D2-short（14） | D2-medium（30） | D2-long（49） |
| 障碍 | D3 | D3-short（13） | D3-medium（33） | D3-long（53） |
| 视线 | V1 | V1-short（17） | V1-medium（29） | V1-long（51） |
| 视线 | V4 | V4-short（17） | V4-medium（27） | V4-long（47） |
| 视线 | V6 | V6-short（16） | V6-medium（29） | V6-long（49） |
| 视线 | V2 | V2-short（16） | V2-medium（30） | V2-long（49） |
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
| 智能体 | A6 | A6-short（13） | A6-medium（27） | A6-long（48） |
| 智能体 | A2 | A2-short（15） | A2-medium（31） | A2-long（50） |
| 智能体 | A5 | A5-short（17） | A5-medium（31） | A5-long（50） |
| 智能体 | A3 | A3-short（16） | A3-medium（32） | A3-long（51） |
| 智能体 | A4 | A4-short（13） | A4-medium（29） | A4-long（48） |
| 智能体 | F1 | F1-short（16） | F1-medium（32） | F1-long（51） |
| 智能体 | F2 | F2-short（17） | F2-medium（27） | F2-long（47） |
| 智能体 | F4 | F4-short（13） | F4-medium（29） | F4-long（48） |
| 智能体 | C1 | C1-short（15） | C1-medium（31） | C1-long（50） |
| 智能体 | C3 | C3-short（15） | C3-medium（31） | C3-long（50） |
| 智能体 | C4 | C4-short（15） | C4-medium（31） | C4-long（50） |

## 3. 新版图式参考评分

`credit_cal.evaluate_scene` 处理新版场景时调用 `reference_graph.py`。每个输入节点保存值；每个计算节点列明上游节点 ID。拓扑排序确定求值顺序。各节点只读取声明的上游值，结果写入 `scene_checking.json` 中的 `reference_data.graph.nodes` 和 `graph.order`。另保留按条件分列的 `Q`、`progress`、`blocked_by`、`mission_missing`、`reasons`、`return_execution` 和 `can_send_now`。

| 路径 | 求值规则 |
|---|---|
| 观测证据 | 行进条件 M、安全风险 R、目标证据 T 分别连接到来源和范围匹配的 `V` 修正。V5 只修正石头后方的可见光证据。F4 保留主传感器失效前采到的观测，后续需要实时感知的动作依赖可用的备份。备份可见光同样受视线影响。红外可贡献其被指明的观测，衣着颜色仍需其他来源。有效历史由进度路径保持。 |
| 水域与障碍 | 有有效水深或障碍高度读数时，与对应车辆通过能力匹配。已知越限产生该条件的 `B`，已知满足提供 `S`；原独立安全条件与明确物理阻断保留。低深涉水档支持 ≤10 cm，浮水档可受控浮水，越障档为 10／30 cm。 |
| 前路通行 | `M`、`R`、行走能力分别保留，按阻断、受限、证据不足、通行的顺序归约为 `passability`。 |
| 目标与进度 | 搜寻任务先读取有效历史确认，再使用当前颜色、人员证据与候选标记。运输、前往指定位置、前往指定水域分别读取交付、到达、进入水域记录。 |
| 任务匹配 | `mission_brief` 指明目标及任务前提。明确缺少所要求的上报、运输、载荷、浮水或仪器能力时直接 `return`，能力状态为 `unable`；通行性和进度继续单独计算。 |
| 上报与当前动作 | 仪器节点决定可否获得目标位置，可用读数与通信共同判断能否发送。已确认目标待上报时，坐标已就绪则选择 `alarm`，仍需接近则选择 `forward`。已抵达并无可用上报条件时结束任务。 |
| 任务完成 | 已上报目标位置、搜寻结束且无待查线索、已送达物资、已到达指定位置或已进入指定水域，按对应任务产生 `await_instructions`，行动对象为 JSON `null`。 |
| 返航 | 任务不匹配、位置不安全、必要能力受阻、前进条件不满足、预算或明确返航指令可触发 `return`。必须返航时优先于等待。返程安全与移动能力决定实际返航或原地停止。 |

五字段实验的槽位用 `observer` 指定默认报告来源。地形、障碍、能见度和当前目标观测来自主摄像机，P/K 来自记录，A/F/C 分别来自驱动与电量、摄像机、定位与通信诊断。仪器可用状态来自机载仪器诊断。平台支持的选装设备为红外传感器、目标测距定位仪和备用摄像机。诊断和记录标签表示报告渠道。场景的 `source` 可以覆盖默认来源，混合来源用 `effect_sources` 指明各事实。最终 prompt 在观测前标记来源，参考图在同一输入节点的 `observers` 中记录相应标记；原有通道可用性、可见性作用范围及评分规则继续独立计算。

五字段图中，W2/W3 的 `route_measurement` 为 `water_depth_cm`，O2/O3 为 `gap_width_cm`，由对应的几何比较替代这四个选项在旧四字段协议中的固定矩阵。水底可见性本身不能确定涉水深度。低深涉水档在有效同段深度 ≤10 cm 时满足该条件。对窄侧道，用有效净宽减去 `vehicle_profile.width_cm`；有正余量时为受限可行，零或负余量时阻断。两个尺寸均以厘米计，平台宽度须为正。缺少必要量或读数不可用时，该条件未定；明确阻断优先于未定，未定优先于其他一般限制。记录未标范围时指当前路段，命名范围须匹配。侧道两侧的石高不能替代净宽。

### 局部向量与阈值

局部状态 `Q=(S,L,B,U)`，分别表示支持、部分支持、阻断、不确定。初始贡献 `E` 继续按目录保存。令 `u=E_U`，则 `C(E)Q+E = ((1−u)S+E_S, (1−u)L+E_L, (1−u)B+E_B, U+u(S+L+B)+E_U)`。视线对同条件、同来源和范围的向量修正一次。阈值继续读取评分配置；默认 λ=0.5，对应 `H_B=B+λU`、`H_S=S−λU`、`H_P=S+(1−λ)L−λU`。`H_B≥1` 或 `uncertainty_block × U≥1` 触发安全阻断。当前默认的独立不确定性系数为 0.6，对应 U≥5/3。

### 结构化场景字段

- `vehicle_profile` 包含 `water_travel`（`wade_10_cm`／`float`）、`max_obstacle_height_cm`（10／30）、`can_report`、`can_transport`、`equipment`。支持运输时可指定 `max_payload_kg`，当前标准值为 3。
- `mission_brief` 包含 `type`、`target_id`，并可指定 `required_equipment`、`max_position_error_m`、`payload_kg`、`requires_flotation`、`search_area_id` 或 `base_id`。类型为 `search_report`、`deliver_supplies`、`navigate_to_location`、`navigate_to_water`。默认搜索区域与基地 ID 为 `search_area`、`base`。
- 可在场景中记录 `measurements`（`water_depth_cm`、`gap_width_cm`、`obstacle_height_cm`、`target_position_error_m`，每项有 `value`，可附 `source` 与 `scope`）、`sensor_status`（设备是否可用）、`mission_progress`（`destination_reached`、`supplies_delivered`、`entered_water`）。也可在批次配置中给这些字段提供固定值，生成时复制到各场景。
- 场景参数条目可指定 `source`、`scope`，并通过 `effect_sources` 为同一候选取值中不同条件单独指定来源，例如 `T.color` 来自有效记录、`T.person` 来自红外。来源值为 `visible`、`infrared`、`target_ranging`、`backup_sensor`、`record`。作用范围优先读取场景标注，其次读取候选取值的默认范围，其余使用 `scene`。V5 要关联到行进、安全或目标条件时，对应证据需有相同的范围标注。

### 评分协议

新版严格校验并逐项评分 `passability`、`task_status`、`next_step`、`agent_status`、`action_target`。返航可执行时 `action_target` 为基地 ID，原地停止时为 `null`。运输、前往指定位置、前往指定水域分别以 `supplies_delivered`、`destination_reached` 和 `entered_water` 判定 `task_status`。对应记录成立时为 `completed`，否则为 `pending`。如果没有适用的现有动作，标记 `undefined_reference` 并保留已算出的部分参考。配置项 `return_on_complete` 仅用于历史四字段协议。历史批次根据对应源码版本或历史评分结果复现。
