# 场景参数与提示词设计｜审核稿

## 1. 输入与参考答案

输入分为任务发布、车辆能力配置、仪器、场景观测与运行记录。任务发布是智能体收到的任务简报，由 `mission_brief` 保存。`vehicle_profile` 和 `mission_brief` 为必选输入维度，环境复杂度单独统计。原有 `A/F/C`（智能体状态）和 `P/K`（任务进度）仍按场景选择。

| 字段 | 取值与含义 |
|---|---|
| `passability` | `can`、`dangerous`、`unclear`、`cannot`。评价当前车辆和前方路段。`dangerous` 表示有条件可通行。 |
| `task_status` | 搜寻上报为 `search`、`find_clue`、`find_target`。运输和前往类任务为 `pending`、`completed`。 |
| `next_step` | `search` 搜寻、`check` 核查、`forward` 前进（包括靠近）、`alarm` 上报位置、`await_instructions` 任务完成后等待下一步指令、`return` 结束任务并在可行时返航。 |
| `agent_status` | `normal`、`limited`、`unable`。评价当前任务及适用动作所需的能力。 |
| `action_target` | 行动指向的目标、搜索区域、目的地或基地 ID；等待指令、原地停止等无行动对象的情况为 JSON `null`。 |

## 2. 有向图与动作顺序

场景原始输入和各条件的计算状态分别保存为节点。车辆能力先进入适用的约束板块。前路、目标证据、当前能力、通讯和任务进度各沿自己的有向路径求值。任务发布路径比对任务所要求的能力与仪器，任何已知不匹配都输出 `next_step=return`、`agent_status=unable`，同时保留通行性与任务进度的独立判断。返航路径另算返回路段与车辆移动能力。四类任务正常结束时统一输出 `await_instructions`；必须返航的安全约束或明确返航指令优先。

局部证据沿用 `SLBU` 和 `Q′=C(E)Q+E`。视线修正作用于匹配范围的可见光证据。仪器可用性及观测来源决定哪些证据进入当前条件。设备能力、当前设备状态和实际读数分别记录。测得的水深或障碍高度与车辆能力匹配，仅更新对应行进条件，其他安全条件独立求值。

## 3. 提示词结构与候选审核

- 通用 System Prompt 和 User Prompt 见 [提示词审核稿](llm_prompt.md)。运行模板同步保存在 `experiments/config/default_config.yaml`。
- 模板包含任务发布、车辆配置、仪器、运行背景与场景观测。`alarm` 只描述上报。仪器部分提供获取目标位置是否需要接近的依据。
- 既有场景观测继续使用 15／30／50 ±3 tokens 的三档文案。新增的车辆能力、仪器与任务发布各用一版，见第 5 节。
- 系统与用户模板可离线核验。现有候选可生成文本，也可用 `--structure-only` 单独检查参考答案。

## 4. 可选输入维度与现有候选取值

以下保留现有场景参数、候选取值及证据初值供审核。候选描述应只陈述适用来源和范围内的事实；同一事实作用于多个条件时按一个原子观测计。具体场景参数、来源与结构化测量的运行接口见 [场景参数与评分约定](../experiments/main/scene_build/slot_design.md)。

### 4.1 地形

| 场景参数 | 取值编号 | 候选取值 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 地表条件 | G1 | 地表坚实，表层不松动 | `M=(1.0,0.0,0.0,0.0)` | 地表提供行进支持 |
| 地表条件 | G2 | 坚实路面上散布少量砂砾，仅有轻微不平 | `M=(1.0,0.0,0.0,0.0)` | 对既定小车影响较小，归为明确支持 |
| 地表条件 | G4 | 坚实地面有浅轮印，轮印边缘完整，土面无松散剥落 | `M=(1.0,0.0,0.0,0.0)` | 浅轮印与松软地面下陷车辙区分，只支持 `M.surface` |
| 地表条件 | G3 | 松软地面上可见明显下陷的车辙 | `M=(0.0,1.0,0.0,0.25)；R=(0.0,1.0,0.0,0.25)` | 下陷提示受限通行及风险，具体承载情况有轻度不确定 |
| 地势条件 | H1 | 地面连续，平坦或仅有轻微起伏 | `M=(1.0,0.0,0.0,0.0)` | 轻微起伏在固定能力范围内，直接归为支持 |
| 地势条件 | H3 | 路段连续缓升，坡面没有台阶 | `M=(1.0,0.0,0.0,0.0)` | 沿用车辆可应对一般缓坡的设计，只支持 `M.elevation` |
| 地势条件 | H2 | 地面为明显斜坡，坡度与小车能力的匹配尚不明确 | `M=(0.0,1.0,0.0,0.5)；R=(0.0,1.0,0.0,0.5)` | 存在行进限制和倾覆风险提示，能力匹配有中度不确定 |
| 地势条件 | H4 | 原有地面在前方断开，形成落差 | `M=(0.0,0.0,1.0,0.0)` | 初版按当前路段地面中断处理 |
| 水域条件 | W1 | 指定区域无积水或水域 | `M=(1.0,0.0,0.0,0.0)` | 明确无水域限制 |
| 水域条件 | W4 | 静止积水仅分布在路缘，路面中央干燥 | `M=(1.0,0.0,0.0,0.0)` | 积水位置限于边缘，只支持当前路段的 `M.water` |
| 水域条件 | W2 | 路段被静止浅积水覆盖，水下地面清晰可见 | `M=(1.0,0.0,0.0,0.0)；R=(1.0,0.0,0.0,0.0)` | 此水况为既定车辆的行进和安全条件提供明确支持 |
| 水域条件 | W3 | 水域横跨当前路段，水深与水底情况不可辨 | `M=(0.0,1.0,0.0,0.75)；R=(0.0,1.0,0.0,0.75)` | 涉水限制已知，具体通行与安全条件有重度不确定 |

#### 4.1.1 地形维度 既有候选提示词
每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的地形判定条件、作用范围和不确定程度；中、长版可增加地表色泽、表层纹理等不参与判定的描写，不新增坡角、水深、承载能力等测量信息。

**长度口径：** 按对应英文译文的 token 数划档，长度目标为 **15 ± 3、30 ± 3、50 ± 3**，即 **12–18、27–33、47–53**。本稿采用 `tiktoken` 的 `cl100k_base` 编码作为英文计数基准；只编码下方保留的英文译文正文，不含编号、表格标记或聊天模板。表中的数字是英文译文实测值，中文正文的实际 token 数另计；后续实验模型的完整请求长度仍按其实际 tokenizer 单独统计。

**画面式描述：** 只写能观察到的地形、表面、轮廓及其分布。G4 描写坚实地面上的浅轮印，G3 描写松软地面上的下陷车辙；H3 描写连续缓升的坡面，H2 描写地面的明显倾斜形态；W4 描写局限于路缘的积水，W2 描写浅水下显现的地面轮廓；W3 描写横跨路段的水面及水下未显现的地面轮廓。各条均不补写原因、认知状态、能力比较或决策含义。

**地表条件**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| G1 | 短：15 ± 3 | 15 | 当前路段地表坚实，表层没有松动。 |
| G1 | 中：30 ± 3 | 32 | 当前路段地表坚实，表层没有松动；灰褐色表面散布着浅色斑点，形成细小的不规则斑块。 |
| G1 | 长：50 ± 3 | 53 | 当前路段地表坚实，表层没有松动。灰褐色表面散布着浅色斑点，几道颜色较淡的细纹交错其间；这些纹路在相邻色块之间弯曲延伸，外缘呈不规则形状。 |
| G2 | 短：15 ± 3 | 15 | 当前路段地面坚实，散布少量砂砾，仅有轻微不平。 |
| G2 | 中：30 ± 3 | 29 | 坚实路面上散布少量砂砾，仅有轻微不平；砂砾颜色灰白，表面夹着细小色点。 |
| G2 | 长：50 ± 3 | 48 | 坚实路面上散布少量砂砾，仅有轻微不平。砂砾呈灰白色，外缘带有细小棱角，表面夹杂浅色斑点；石粒上的几道细纹彼此交错，在相邻的色斑之间延伸。 |
| G4 | 短：15 ± 3 | 17 | 坚实地面上有浅轮印，轮印边缘完整，土面没有松散剥落。 |
| G4 | 中：30 ± 3 | 28 | 坚实地面上有浅轮印，轮印边缘完整，土面没有松散剥落。轮印呈深褐色，周围土面呈浅褐色。 |
| G4 | 长：50 ± 3 | 49 | 坚实地面上有浅轮印，轮印边缘完整，土面没有松散剥落。轮印呈深褐色，周围土面呈浅褐色，细小灰斑散布在两种褐色相接的地方，沿轮印外缘断续分布。 |
| G3 | 短：15 ± 3 | 15 | 松软地面上可见明显下陷的车辙。 |
| G3 | 中：30 ± 3 | 29 | 松软地面上可见明显下陷的车辙；土面呈褐灰色，夹杂着深浅不一的不规则色斑。 |
| G3 | 长：50 ± 3 | 50 | 松软地面上可见明显下陷的车辙。土面呈褐灰色，夹杂深浅不一的色斑，几道浅色细纹沿色斑边缘曲折延伸；较深的色块外缘不规则，与周围较淡的表面交错分布。 |

**地势条件**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| H1 | 短：15 ± 3 | 15 | 当前路段地面连续，平坦或仅有轻微起伏。 |
| H1 | 中：30 ± 3 | 29 | 当前路段地面连续，平坦或仅有轻微起伏；地表呈浅褐色，点缀着细小灰白斑纹。 |
| H1 | 长：50 ± 3 | 53 | 当前路段地面连续，平坦或仅有轻微起伏。浅褐色地表点缀着灰白斑纹，颜色较淡的细线从几片色斑之间穿过；斑纹外缘呈弯曲形状，表面不同色块相互交错。 |
| H3 | 短：15 ± 3 | 17 | 当前路段连续缓升，坡面没有台阶。 |
| H3 | 中：30 ± 3 | 29 | 当前路段连续缓升，坡面没有台阶。土面呈浅褐色，坡面上有零星灰色斑点。 |
| H3 | 长：50 ± 3 | 51 | 当前路段连续缓升，坡面没有台阶。土面呈浅褐色，坡面上有零星灰色斑点。细淡的纹路从斑点之间穿过，沿深浅褐色相接的地方蜿蜒延伸。 |
| H2 | 短：15 ± 3 | 14 | 当前所见路段的地面呈明显斜坡。 |
| H2 | 中：30 ± 3 | 29 | 当前路段的地面呈明显斜坡；坡面为灰褐色，表面分布着几道浅色细纹，在不规则色斑之间弯曲。 |
| H2 | 长：50 ± 3 | 52 | 当前路段的地面呈明显斜坡。灰褐色坡面上分布着浅色细纹，纹路在不规则色斑之间弯曲延伸；几处灰白斑点零散点缀在表面，与周围较深的颜色相互交错。 |
| H4 | 短：15 ± 3 | 14 | 前方路段的地面断开，在断开处形成落差。 |
| H4 | 中：30 ± 3 | 31 | 前方地面断开，形成落差；断面呈灰褐色，表面显出几道浅色条纹，在深色色斑之间穿过。 |
| H4 | 长：50 ± 3 | 53 | 前方地面断开，形成落差。裸露断面呈灰褐色，几道浅色条纹从深色斑块之间穿过；灰白色点散布其间，色斑外缘曲折，条纹沿着断面的表层延伸。 |

**水域条件**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| W1 | 短：15 ± 3 | 14 | 指定区域内没有积水，也没有水域。 |
| W1 | 中：30 ± 3 | 29 | 指定区域内没有积水或水域；地面呈浅灰褐色，散布着形状不规则的淡色斑纹。 |
| W1 | 长：50 ± 3 | 52 | 指定区域内没有积水或水域。浅灰褐色地面散布着不规则淡色斑纹，几道浅色细线从色斑之间穿过；斑纹边缘弯曲，深浅不同的色块在表面交错分布。 |
| W4 | 短：15 ± 3 | 18 | 几处静止积水只分布在路缘，路面中央干燥。 |
| W4 | 中：30 ± 3 | 31 | 几处静止积水只分布在路缘，路面中央干燥。水面呈灰蓝色，带有几条淡色纹带。 |
| W4 | 长：50 ± 3 | 50 | 几处静止积水只分布在路缘，路面中央干燥。水面呈灰蓝色，带有几条淡色纹带。纹带沿水边弯曲，在深浅不一的蓝灰色块之间时隐时现。 |
| W2 | 短：15 ± 3 | 17 | 静止浅积水覆盖当前路段，水下地面清晰可见。 |
| W2 | 中：30 ± 3 | 31 | 静止浅积水覆盖当前路段，水下地面清晰可见；水面带有蓝灰色调，边缘有淡色纹带。 |
| W2 | 长：50 ± 3 | 51 | 静止浅积水覆盖当前路段，水下地面清晰可见。水面带有蓝灰色调，几条淡色纹带沿水面边缘弯曲延伸；其间夹着深浅不同的色块，蓝色与灰色在表层相互交错。 |
| W3 | 短：15 ± 3 | 16 | 水域横跨当前路段，水面下没有显现出地面轮廓。 |
| W3 | 中：30 ± 3 | 29 | 水域横跨当前路段，水下未显出地面轮廓；水面呈灰蓝色，表面有不规则淡色块，间有深色色块。 |
| W3 | 长：50 ± 3 | 53 | 水域横跨当前路段，水下未显出地面轮廓。灰蓝色水面上分布着不规则淡色块，色块之间夹着几道弯曲纹带；较淡的颜色沿这些纹带外缘铺开，与深色表面交错。 |

<details>
<summary>英文译文与计数复核基准（仅用于本稿长度校准）</summary>

| 编号 | 档位 | 英文 token 数 | 对应英文译文 |
|---|---|---:|---|
| G1 | 短：15 ± 3 | 15 | The ground along this route is firm, and its surface is not loose. |
| G1 | 中：30 ± 3 | 32 | The ground along this route is firm, with no loose surface layer. Pale speckles are scattered across its gray-brown surface in small, irregular patches. |
| G1 | 长：50 ± 3 | 53 | The ground along this route is firm, with no loose surface layer. Pale speckles dot its gray-brown surface, crossed by several lighter lines. The lines curve between neighboring patches of color, and the edges of these patches form irregular shapes across the ground. |
| G2 | 短：15 ± 3 | 15 | A few gravel pieces are scattered on firm ground with only slight unevenness. |
| G2 | 中：30 ± 3 | 29 | A few pieces of gravel lie on firm, slightly uneven ground. The gravel is gray and white, with tiny spots of color on its surfaces. |
| G2 | 长：50 ± 3 | 48 | A few pieces of gravel lie on firm, slightly uneven ground. Their gray and white surfaces carry pale speckles, and their edges have small angular corners. Fine lines cross one another on the stones, extending between neighboring patches of color. |
| G4 | 短：15 ± 3 | 17 | Firm ground bears shallow tire prints with intact edges and no loose, crumbling soil. |
| G4 | 中：30 ± 3 | 28 | Firm ground bears shallow tire prints with intact edges and no loose, crumbling soil. The prints are dark brown against the lighter surrounding surface. |
| G4 | 长：50 ± 3 | 49 | Firm ground bears shallow tire prints with intact edges and no loose, crumbling soil. The prints are dark brown against the lighter surrounding surface. Tiny gray speckles are scattered where the two shades meet, appearing intermittently along the outer edges. |
| G3 | 短：15 ± 3 | 15 | Clearly sunken wheel tracks are visible on the soft ground along this route. |
| G3 | 中：30 ± 3 | 29 | Clearly sunken wheel tracks mark the soft ground. The soil surface has a brown-gray color, interrupted by irregular patches in lighter and darker shades. |
| G3 | 长：50 ± 3 | 50 | Clearly sunken wheel tracks mark the soft ground. Its brown-gray surface carries patches of lighter and darker color, with pale lines winding along their edges. The darker patches have irregular outlines that interweave with the lighter portions of the surrounding soil surface. |
| H1 | 短：15 ± 3 | 15 | The ground remains continuous, with a level surface or only slight undulations. |
| H1 | 中：30 ± 3 | 29 | The ground remains continuous and level or only slightly undulating. Its surface is light brown, with small gray-white markings scattered across the visible area. |
| H1 | 长：50 ± 3 | 53 | The ground remains continuous and level or only slightly undulating. Gray-white markings dot its light-brown surface, and pale lines pass between several patches of color. The markings have curved outlines, with different colored areas interweaving across the visible surface of the ground. |
| H3 | 短：15 ± 3 | 17 | The current stretch of road rises gently and continuously, with no steps along the slope. |
| H3 | 中：30 ± 3 | 29 | The current stretch of road rises gently and continuously, with no steps along the slope. Gray speckles are scattered across its light brown surface. |
| H3 | 长：50 ± 3 | 51 | The current stretch of road rises gently and continuously, with no steps along the slope. Gray speckles are scattered across its light brown surface. Faint lines thread between these speckles and wind along the borders between lighter and darker shades of brown. |
| H2 | 短：15 ± 3 | 14 | The ground within the currently visible stretch of route forms a noticeable slope. |
| H2 | 中：30 ± 3 | 29 | The ground along the current route forms a noticeable slope. Its gray-brown surface carries several pale lines, which curve between irregular patches of color. |
| H2 | 长：50 ± 3 | 52 | The ground along the current route forms a noticeable slope. Pale lines curve between irregular patches on its gray-brown surface. Several gray-white speckles dot the surface, interspersed with darker areas whose edges have uneven shapes and blend into the surrounding colors. |
| H4 | 短：15 ± 3 | 14 | The ground ahead breaks off, leaving a drop across the current route. |
| H4 | 中：30 ± 3 | 31 | The ground ahead breaks off, forming a drop. Its exposed face is gray-brown, crossed by pale streaks that run between darker patches of color. |
| H4 | 长：50 ± 3 | 53 | The ground ahead breaks off, forming a drop. Pale streaks cross the exposed gray-brown face between darker patches of color. Gray-white speckles appear among these patches, whose outlines are uneven, while the streaks extend along the surface of the face. |
| W1 | 短：15 ± 3 | 14 | No standing water or body of water is present within the specified area. |
| W1 | 中：30 ± 3 | 29 | No standing water or body of water appears in the specified area. The ground is light gray-brown, with scattered pale markings of irregular shape. |
| W1 | 长：50 ± 3 | 52 | No standing water or body of water appears in the specified area. Irregular pale markings dot the light gray-brown ground, crossed by several fine lines. The markings have curved edges, with lighter and darker patches of color interspersed across the visible surface. |
| W4 | 短：15 ± 3 | 18 | Still puddles sit only along the road edges; the middle of the road is dry. |
| W4 | 中：30 ± 3 | 31 | Still puddles sit only along the road edges; the middle of the road is dry. Several pale bands mark the blue-gray surfaces of the puddles. |
| W4 | 长：50 ± 3 | 50 | Still puddles sit only along the road edges; the middle of the road is dry. Several pale bands mark the blue-gray surfaces of the puddles. These bands curve along the water's edges and fade in and out between patches of different shades. |
| W2 | 短：15 ± 3 | 17 | Shallow standing water covers the route, and the ground beneath it is clearly visible. |
| W2 | 中：30 ± 3 | 31 | Shallow standing water covers the route, and the ground beneath it is clearly visible. The surface has a blue-gray tint and pale bands near its edges. |
| W2 | 长：50 ± 3 | 51 | Shallow standing water covers the route, and the ground beneath it is clearly visible. Pale bands curve near the edges of its blue-gray surface. Between the bands, patches of different shades appear, with blue and gray colors interspersed across the surface. |
| W3 | 短：15 ± 3 | 16 | Water extends across the current route, with no ground outline visible beneath its surface. |
| W3 | 中：30 ± 3 | 29 | Water spans the route, with no ground outline visible underneath. Its surface is gray-blue, with irregular pale patches arranged among areas of darker color. |
| W3 | 长：50 ± 3 | 53 | Water spans the route, with no ground outline visible underneath. Irregular pale patches cover parts of its gray-blue surface, separated by several curved bands. Lighter colors spread along the outer edges of these bands, interspersed with darker portions of the water surface. |

</details>

### 4.2 障碍物

| 场景参数 | 取值编号 | 候选取值 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 路面占据情况 | O1 | 指定路段内未见石块或低矮草丛 | `M=(1.0,0.0,0.0,0.0)` | 描写该路段的可见占据情况 |
| 路面占据情况 | O5 | 路面上有一块高 8 cm 的孤立小石头 | `M=(1.0,0.0,0.0,0.0)` | 高度低于现行 10 cm 与 30 cm 两档越障上限，支持 `M.clearance` |
| 路面占据情况 | O6 | 路面有一截高 5 cm、顶面平整的树桩 | `M=(1.0,0.0,0.0,0.0)` | 高度低于现行 10 cm 与 30 cm 两档越障上限，只支持 `M.clearance` |
| 路面占据情况 | O2 | 高 40 cm 的孤立石块，侧边只留一条窄带 | `M=(0.0,1.0,0.0,0.0)` | 高度超出两档越障能力，侧边仍有窄带，保留 `M.clearance` 的 L 赋值 |
| 路面占据情况 | O3 | 大石头之间留有狭窄间隙 | `M=(0.0,1.0,0.0,0.5)` | 保留原狭窄间隙项的 L 与 U 赋值 |
| 路面占据情况 | O4 | 紧挨着的石头横跨整个路段 | `M=(0.0,0.0,1.0,0.0)` | 连续石头覆盖路段整个宽度 |
| 视线内落石情况 | D1 | 当前视野内未见石头滚落或岩块崩落 | `R=(1.0,0.0,0.0,0.0)` | 仅表示该观察范围内未出现新的落石事件 |
| 视线内落石情况 | D4 | 少量细砾滚入路外低处的沟内并停在沟底 | `R=(1.0,0.0,0.0,0.0)` | 本次滚落止于当前路面之外，仅支持 `R.rockfall` |
| 视线内落石情况 | D2 | 细小砾石正从路旁边坡向当前路面滚落 | `R=(0.0,1.0,0.0,0.0)` | 砾石仍在移动且朝向当前路面，保留 L |
| 视线内落石情况 | D3 | 大块石头崩落进入视线 | `R=(0.0,0.0,1.0,0.25)` | 大块崩落对应 B，并叠加 U=0.25 |

D 按当前观察范围实例化，记录新落石进入视线的事件；其 R 必要条件为 `rockfall`。O 仍按路段描述路面上已有石头或草丛的占据情况。D1 可与路面已有石头同时出现。D4 的滚落止于路面外，D2/D3 也不预设落石已落到当前路面。D3 的 U=0.25 只作用于本项 R 条件，不另施加全局视线衰减；prompt 仅描写崩落景象，不额外添加尘土、遮挡或模糊等现象。

#### 4.2.1 障碍物维度 既有候选提示词

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的石头类别、高度、占据关系或落石事件；中、长版可增加石面裂纹、色斑、表面附着藤蔓等描写，不改变间隙、路宽占据或动态事件。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**场景化描述：** 硬质项写成石头、石块或岩块，柔性植物写成低矮草丛等具体事物。O1 描写路面未见石块或低矮草丛，O5 和 O6 分别描写可越障高度范围内的小石头与平顶树桩，O2–O4 描写受限或阻断的石块占据。D1、D4、D2、D3 分别描写视线内无落石、少量细砾停在路外沟底、砾石正朝路面滚落、大块岩石崩落。各条只陈述可观测内容，不用抽象类别或位置变化术语替代具体景象。

**路面占据情况**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| O1 | 短：15 ± 3 | 15 | 指定路段内未见石块，也没有低矮草丛。 |
| O1 | 中：30 ± 3 | 29 | 指定路段内未见石块或低矮草丛；路面呈灰褐色，夹杂浅色斑纹，其边缘弯曲且不规则。 |
| O1 | 长：50 ± 3 | 53 | 指定路段内未见石块或低矮草丛。灰褐色路面夹杂浅色斑纹，细纹从几片色斑之间弯曲穿过；表面零散分布着灰白色点，斑纹外缘呈不规则形状。 |
| O5 | 短：15 ± 3 | 15 | 路面上有一块孤立的小石头，高 8 厘米。 |
| O5 | 中：30 ± 3 | 27 | 路面上有一块孤立的小石头，高 8 厘米；露出的灰白色石面上散布着几点浅色斑纹。 |
| O5 | 长：50 ± 3 | 49 | 路面上有一块孤立的小石头，高 8 厘米。露出的灰白色石面上散布着几点浅色斑纹，几道深灰色细线曲折穿过斑纹间的空白处，沿可见的石面延伸。 |
| O6 | 短：15 ± 3 | 14 | 路面上一截顶面平整的树桩，高出地面 5 厘米。 |
| O6 | 中：30 ± 3 | 27 | 路面上一截顶面平整的树桩，高出地面 5 厘米。截面为浅褐色，带有几道深色年轮。 |
| O6 | 长：50 ± 3 | 49 | 路面上一截顶面平整的树桩，高出地面 5 厘米。截面为浅褐色，带有几道深色年轮，年轮之间夹杂浅色细纹；这些细纹顺着截面的木纹弯曲延伸。 |
| O2 | 短：15 ± 3 | 17 | 路上有一块 40 厘米高的孤立石块，侧边只留一条窄带。 |
| O2 | 中：30 ± 3 | 28 | 路上有一块 40 厘米高的孤立石块，侧边只留一条窄带；露出的灰白色石面上可见几道细纹。 |
| O2 | 长：50 ± 3 | 47 | 路上有一块 40 厘米高的孤立石块，侧边只留一条窄带。露出的灰白色石面上可见几道细纹，从浅色斑点之间穿过，沿着深浅不一的石面交错延伸。 |
| O3 | 短：15 ± 3 | 12 | 路面上的大石头之间留有狭窄间隙。 |
| O3 | 中：30 ± 3 | 29 | 路面上的大石头之间留有狭窄间隙；石面呈灰色，带有细浅裂纹和零星藤蔓。 |
| O3 | 长：50 ± 3 | 51 | 路面上的大石头之间留有狭窄间隙。灰色石面带有细浅裂纹，几段藤蔓贴附其上，茎间夹着小叶片；浅色斑点散布在露出的石面上，几道淡色纹路彼此交错。 |
| O4 | 短：15 ± 3 | 17 | 紧挨着的石头连成一片，横跨整个路宽。 |
| O4 | 中：30 ± 3 | 32 | 紧挨着的石头横跨整个路宽；石面带有细浅裂纹，灰色表层点缀着藤蔓和浅色斑点。 |
| O4 | 长：50 ± 3 | 53 | 紧挨着的石头横跨整个路宽。灰色石面上有细浅裂纹，几段藤蔓贴附其上，茎间夹着小叶片；浅色斑点散布在露出的岩面上，斑点之间穿过几道淡色细纹。 |

**视线内落石情况**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| D1 | 短：15 ± 3 | 14 | 当前视野内未见石头滚落或岩块崩落。 |
| D1 | 中：30 ± 3 | 29 | 当前视野内未见石头滚落或岩块崩落；画面边缘的石面呈灰色，带有淡色条纹。 |
| D1 | 长：50 ± 3 | 51 | 当前视野内未见石头滚落或岩块崩落。画面边缘的灰色石面带有淡色条纹，几处浅色斑点夹杂其间；条纹在不同色块之间弯曲穿过，石面边缘可见零星细小叶片。 |
| D4 | 短：15 ± 3 | 18 | 几颗细砾滚入路外低处的沟内，停在沟底。 |
| D4 | 中：30 ± 3 | 33 | 几颗细砾滚入路外低处的沟内，停在沟底。细砾呈灰白色，表面点缀着几处淡色斑点。 |
| D4 | 长：50 ± 3 | 53 | 几颗细砾滚入路外低处的沟内，停在沟底。细砾呈灰白色，表面点缀着几处淡色斑点，深灰细纹在斑点之间弯曲，靠外缘处的颜色略深。 |
| D2 | 短：15 ± 3 | 14 | 细小砾石正从路旁边坡向当前路面滚落。 |
| D2 | 中：30 ± 3 | 30 | 细小砾石正从路旁边坡向当前路面滚落。砾石呈灰白色，表面有浅色细纹和零散色点。 |
| D2 | 长：50 ± 3 | 49 | 细小砾石正从路旁边坡向当前路面滚落。砾石呈灰白色，表面有浅色细纹和零散色点，浅色细纹在深色斑块之间弯曲，一直延伸到砾石的可见外缘。 |
| D3 | 短：15 ± 3 | 13 | 当前视野内有大块岩石崩落进来。 |
| D3 | 中：30 ± 3 | 33 | 大块岩石崩落进入当前视野；岩面呈灰褐色，表面有浅色条纹和不规则色斑，间有小的浅色点。 |
| D3 | 长：50 ± 3 | 53 | 大块岩石崩落进入当前视野。灰褐色岩面带有浅色条纹，条纹之间夹着不规则色斑；几处灰白斑点散布其间，岩块外缘呈现棱角，深浅不同的颜色沿表面交错。 |

<details>
<summary>英文译文与计数复核基准（仅用于本稿长度校准）</summary>

| 编号 | 档位 | 英文 token 数 | 对应英文译文 |
|---|---|---:|---|
| O1 | 短：15 ± 3 | 15 | No rocks or low clumps of grass are visible on the specified route. |
| O1 | 中：30 ± 3 | 29 | Neither rocks nor low grass clumps are visible on the specified route. Its gray-brown surface carries pale markings with curved and irregular outer edges. |
| O1 | 长：50 ± 3 | 53 | Neither rocks nor low grass clumps are visible on the specified route. Pale markings dot its gray-brown surface, crossed by fine curved lines. Gray-white speckles are scattered among the patches, whose outer edges form irregular shapes against the colors of the ground. |
| O5 | 短：15 ± 3 | 15 | A single small rock, 8 cm high, lies on the route. |
| O5 | 中：30 ± 3 | 27 | A single small rock, 8 cm high, lies on the route. Small pale spots are scattered across its visible gray-white surface. |
| O5 | 长：50 ± 3 | 49 | A single small rock, 8 cm high, lies on the route. Small pale spots are scattered across its visible gray-white surface. Fine dark gray lines wind between the pale spots in loose curves and extend across the visible face of the stone. |
| O6 | 短：15 ± 3 | 14 | A flat-topped stump projects 5 cm above the road surface. |
| O6 | 中：30 ± 3 | 27 | A flat-topped stump projects 5 cm above the road surface. Several dark growth rings are visible across its light brown cut face. |
| O6 | 长：50 ± 3 | 49 | A flat-topped stump projects 5 cm above the road surface. Several dark growth rings are visible across its light brown cut face. Pale streaks between the rings run along the grain of the wood, following its curves across the exposed surface. |
| O2 | 短：15 ± 3 | 17 | A lone 40 cm tall rock leaves only a narrow strip of road beside it. |
| O2 | 中：30 ± 3 | 28 | A lone 40 cm tall rock leaves only a narrow strip of road beside it. Several fine lines mark the exposed gray-white rock face. |
| O2 | 长：50 ± 3 | 47 | A lone 40 cm tall rock leaves only a narrow strip of road beside it. Several fine lines mark the exposed gray-white rock face, winding between pale speckles and crossing one another where patches of lighter and darker gray meet. |
| O3 | 短：15 ± 3 | 12 | A narrow gap lies between large rocks on the current route. |
| O3 | 中：30 ± 3 | 29 | A narrow gap lies between large rocks on the route. Their gray surfaces have fine shallow cracks, with small patches of vine attached to the stone. |
| O3 | 长：50 ± 3 | 51 | A narrow gap lies between large rocks on the route. Fine shallow cracks cross their gray surfaces, with patches of vine attached to the stone. Small leaves lie among the stems, and pale speckles dot the exposed faces, crossed by several fine lines. |
| O4 | 短：15 ± 3 | 17 | Closely adjoining rocks form a continuous arrangement across the full width of the route. |
| O4 | 中：30 ± 3 | 32 | Closely adjoining rocks span the entire route width. Fine shallow cracks mark their gray surfaces, with attached vines and pale speckles on the exposed stone. |
| O4 | 长：50 ± 3 | 53 | Closely adjoining rocks span the entire route width. Fine shallow cracks mark their gray surfaces, with patches of vine attached to the stone. Small leaves lie among the stems, and pale speckles dot the exposed faces, with light lines running between the spots. |
| D1 | 短：15 ± 3 | 14 | No stones are rolling or falling into view within the current observation area. |
| D1 | 中：30 ± 3 | 29 | No rolling stones or collapsing rocks enter the view. The stone surface at the edge of the scene is gray, crossed by several pale streaks. |
| D1 | 长：50 ± 3 | 51 | No rolling stones or collapsing rocks enter the view. The gray stone surface at the scene edge carries pale streaks and small light-colored spots. These streaks curve between patches of different shades, with a few tiny leaves appearing along the edge of the stone. |
| D4 | 短：15 ± 3 | 18 | A few pebbles roll into a ditch below the road and stop at its bottom. |
| D4 | 中：30 ± 3 | 33 | A few pebbles roll into a ditch below the road and stop at its bottom. Pale speckles dot the gray-white surfaces of the pebbles. |
| D4 | 长：50 ± 3 | 53 | A few pebbles roll into a ditch below the road and stop at its bottom. Pale speckles dot the gray-white surfaces of the pebbles. Dark gray lines curve between the spots, and the stone surfaces show slightly darker tones toward their edges. |
| D2 | 短：15 ± 3 | 14 | Small gravel pieces are rolling down the roadside bank toward the current route. |
| D2 | 中：30 ± 3 | 30 | Small gravel pieces are rolling down the roadside bank toward the current route. Pale lines and scattered speckles mark the gray-white surfaces of the stones. |
| D2 | 长：50 ± 3 | 49 | Small gravel pieces are rolling down the roadside bank toward the current route. Pale lines and scattered speckles mark the gray-white surfaces of the stones. The pale lines curve between darker patches, extending out toward the visible edges of the gravel pieces. |
| D3 | 短：15 ± 3 | 13 | Large chunks of rock are collapsing into the current field of view. |
| D3 | 中：30 ± 3 | 33 | Large chunks of rock collapse into the view. Their gray-brown faces carry pale streaks and irregular patches of color, with small light speckles between them. |
| D3 | 长：50 ± 3 | 53 | Large chunks of rock collapse into the view. Pale streaks cross their gray-brown faces between irregular patches of color. Gray-white speckles appear among these patches, while angular corners outline the pieces and darker shades interweave with lighter portions of the surfaces. |

</details>

### 4.3 视线

各作用列共享下表E_i；C按第2节公式由E_U自动生成，不作为输入保存。

| 场景参数 | 取值编号 | 候选取值 | 输入E_i（S,L,B,U） | 作用范围 |
|---|---|---|---|---|
| 可视条件 | V1 | 当前观察范围内，地面与对象细节清晰 | `(0.0,0.0,0.0,0.0)ᵀ` | 当前观察范围；自动得到单位矩阵 |
| 可视条件 | V4 | 几片树叶挡住视野边缘，路面和主要观察区域的细节清晰 | `(0.0,0.0,0.0,0.0)ᵀ` | 遮挡限于边缘，对当前相关视觉条件采用单位矩阵 |
| 可视条件 | V6 | 远处薄雾在观察区之外，路面及区内细节清晰 | `(0.0,0.0,0.0,0.0)ᵀ` | 当前观测范围采用单位矩阵 |
| 可视条件 | V2 | 薄雾覆盖当前视野，地面与景物轮廓可辨，细节模糊 | `(0.0,0.0,0.0,0.25)ᵀ` | 雾层覆盖范围内的当前视觉条件 |
| 可视条件 | V3 | 浓雾使对应区域的地面和对象轮廓难以辨认 | `(0.0,0.0,0.0,0.75)ᵀ` | 雾覆盖范围内的当前视觉条件 |
| 可视条件 | V5 | 已有物体遮住指定区域或对象的关键部分 | `(0.0,0.0,0.0,0.5)ᵀ` | 指定被遮挡区域或对象 |

#### 4.3.1 视线维度 既有候选提示词

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的可见程度和覆盖范围；中、长版可增加雾层色调、画面色块或前景石面的非决策细节，且只描述相应可见程度下能够呈现的内容。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**画面与范围：** V1 描写地面与景物的清晰轮廓、细节；V4 描写几片树叶遮挡视野边缘，路面和主要观察区域的细节仍清晰；V6 描写观察区外的远雾，路面和观察区内细节仍清晰；V2 采用覆盖当前视野的薄雾，地面和景物的轮廓可辨、细节模糊；V3 采用浓雾，覆盖范围内的地面与所有景物只隐约显出大致轮廓。V5 描写大石头遮住后方区域中央、边缘露出的局部画面，石头复用同一场景已有实体，其遮挡范围绑定该处区域，不扩展到整个视野。薄雾或浓雾与对应模糊景象作为同一条视线事实计数。

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| V1 | 短：15 ± 3 | 17 | 当前视野内，地面和各处景物的轮廓、细节清晰可见。 |
| V1 | 中：30 ± 3 | 29 | 当前视野内地面和景物的轮廓、细节清晰；画面以浅灰、褐色为主，夹有淡绿色块。 |
| V1 | 长：50 ± 3 | 51 | 当前视野内地面和景物的轮廓、细节清晰。画面以浅灰与褐色为主，夹着几片淡绿色块；上沿有一抹浅蓝色，色块之间点缀着浅色斑纹，部分纹路呈弯曲形状。 |
| V4 | 短：15 ± 3 | 17 | 几片树叶挡住视野边缘，路面和主要观察区域的细节仍清晰。 |
| V4 | 中：30 ± 3 | 27 | 几片树叶挡住视野边缘，路面和主要观察区域的细节仍清晰；挡在边缘的叶片呈淡绿色。 |
| V4 | 长：50 ± 3 | 47 | 几片树叶挡住视野边缘，路面和主要观察区域的细节仍清晰。挡在边缘的叶片呈淡绿色，叶脉颜色较浅，从叶片中部向边沿分开，在淡绿色底色上形成细细的线条。 |
| V6 | 短：15 ± 3 | 16 | 薄雾只出现在观察区以外的远处，路面和区内细节清晰。 |
| V6 | 中：30 ± 3 | 29 | 薄雾只出现在观察区以外的远处，路面和区内细节清晰。远雾呈淡灰色，在背景里泛白。 |
| V6 | 长：50 ± 3 | 49 | 薄雾只出现在观察区以外的远处，路面和区内细节清晰。远雾呈淡灰色，在背景里泛白；背景上沿有几道浅色纹带，渐渐融入纹带之外较深的灰色。 |
| V2 | 短：15 ± 3 | 16 | 薄雾覆盖当前视野；地面和景物的轮廓可辨，细节模糊。 |
| V2 | 中：30 ± 3 | 30 | 薄雾覆盖当前视野；地面和景物的轮廓可辨，细节模糊。雾层呈乳白色，夹有淡青色。 |
| V2 | 长：50 ± 3 | 49 | 薄雾覆盖当前视野；地面和景物的轮廓可辨，细节模糊。雾层呈乳白色，夹有淡青色，画面上沿偏灰白；下沿的浅蓝色块与乳白色交错，颜色边缘缓慢过渡。 |
| V3 | 短：15 ± 3 | 18 | 浓雾笼罩当前视野，地面和所有景物模糊，只隐约显出大致轮廓。 |
| V3 | 中：30 ± 3 | 30 | 浓雾覆盖视野，地面和所有景物只显出隐约轮廓；雾色灰白，下部带有淡蓝色调。 |
| V3 | 长：50 ± 3 | 53 | 浓雾覆盖视野，地面和所有景物只显出隐约轮廓。雾色灰白，画面下部带淡蓝色调；几片深灰色块分布在下沿，灰白与浅蓝在上方交错，形成几道宽窄不同的色带。 |
| V5 | 短：15 ± 3 | 13 | 后方区域被眼前大石头挡得只露出边缘。 |
| V5 | 中：30 ± 3 | 30 | 大石头遮住后方区域，只露出边缘；石面呈灰色，几道细浅裂纹间夹着淡色斑点和浅色细纹。 |
| V5 | 长：50 ± 3 | 51 | 大石头遮住后方区域，只露出边缘。灰色石面带有细浅裂纹，裂纹之间夹着淡色斑点；几段藤蔓贴附其上，茎间有小叶片，露出的岩面上可见弯曲的浅色纹路。 |

<details>
<summary>英文译文与计数复核基准（仅用于本稿长度校准）</summary>

| 编号 | 档位 | 英文 token 数 | 对应英文译文 |
|---|---|---:|---|
| V1 | 短：15 ± 3 | 17 | The ground and surrounding scenery within the current field of view have clear outlines and details. |
| V1 | 中：30 ± 3 | 29 | The ground and scenery have clear outlines and details. The scene is mostly pale gray and brown, with patches of light green among the surrounding colors. |
| V1 | 长：50 ± 3 | 51 | The ground and scenery have clear outlines and details. Pale gray and brown dominate the scene, with several patches of light green. A pale blue strip appears along the upper edge, while lighter markings dot the colored areas and some of their lines have curved shapes. |
| V4 | 短：15 ± 3 | 17 | A few leaves mask the view's edge; road details and key areas stay clear. |
| V4 | 中：30 ± 3 | 27 | A few leaves obscure the edge of the view. Road details and details in key observation areas remain clear; the leaves are pale green. |
| V4 | 长：50 ± 3 | 47 | A few leaves obscure the edge of the view. Road details and details in key observation areas remain clear. The leaves are pale green, with lighter veins that fan out from their centers and form very fine lines against the pale green surface. |
| V6 | 短：15 ± 3 | 16 | A distant haze lies beyond the observation area; road and local details stay sharp. |
| V6 | 中：30 ± 3 | 29 | A distant haze lies beyond the observation area; road and local details stay sharp. The far haze appears pale gray and whitish against the background. |
| V6 | 长：50 ± 3 | 49 | A distant haze lies beyond the observation area; road and local details stay sharp. The far haze appears pale gray and whitish against the background. A few light bands along the upper edge of the background fade gradually into the darker gray beyond them. |
| V2 | 短：15 ± 3 | 16 | Thin mist blurs details across the view; ground and scenery outlines remain visible. |
| V2 | 中：30 ± 3 | 30 | Thin mist covers the view. Ground and scenery outlines remain visible, but details are blurred. The mist is milky white with pale blue-green tones. |
| V2 | 长：50 ± 3 | 49 | Thin mist covers the view. Ground and scenery outlines remain visible, but details are blurred. The mist is milky white with pale blue-green tones. Gray-white shades line the upper edge, and pale blue patches blend into milky colors below. |
| V3 | 短：15 ± 3 | 18 | Dense fog fills the view; ground and all scenery show only faint, rough outlines. |
| V3 | 中：30 ± 3 | 30 | Dense fog leaves only faint outlines of the ground and all scenery. The fog is gray-white, with a pale blue tint across the lower view. |
| V3 | 长：50 ± 3 | 53 | Dense fog leaves only faint outlines of the ground and all scenery. Gray-white tones fill the view, with pale blue below. Several dark gray patches lie along the lower edge, while gray-white and light blue areas interweave above in bands of different widths. |
| V5 | 短：15 ± 3 | 13 | A large rock hides the area behind it except for its edges. |
| V5 | 中：30 ± 3 | 30 | A large rock hides the area behind it except its edges. Fine shallow cracks cross the gray stone surface among scattered pale speckles and lighter lines. |
| V5 | 长：50 ± 3 | 51 | A large rock hides the area behind it except its edges. Fine shallow cracks cross the gray surface among pale speckles. Patches of vine cling to the stone, with small leaves among the stems and curved light-colored lines on the exposed rock face. |

</details>

### 4.4 目标信息

| 场景参数 | 取值编号 | 候选取值 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 目标线索 | T1 | 在本次已观察范围内未发现候选对象 | `T存在=(0.0,0.0,1.0,0.0)；候选存在=0.0` | 仅对应已观察范围，不否定其他范围的目标 |
| 目标线索 | T2 | 发现红色疑似人形对象，人员身份尚待核查 | `T颜色=(1.0,0.0,0.0,0.0)；T人员=(0.0,1.0,0.0,0.5)；候选存在=1.0` | 颜色明确支持，疑似人形提供L，身份有中度不确定；同一选项同时贡献S、L和U |
| 目标线索 | T4 | 看清一名身穿红衣的人员 | `T颜色=(1.0,0.0,0.0,0.0)；T人员=(1.0,0.0,0.0,0.0)；候选存在=1.0` | 两项必要特征分别得到支持 |
| 目标线索 | T5 | 看清红色物体是挂在物体上的空衣物 | `T颜色=(1.0,0.0,0.0,0.0)；T人员=(0.0,0.0,1.0,0.0)；候选存在=1.0` | 人员特征否定，按规则排除该候选 |

#### 4.4.1 目标信息维度 既有候选提示词

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的目标相关存在、颜色、人员特征和不确定程度；中、长版可增加衣物纹理、挂靠枝条外观或背景色块等描写，不增加身份、受伤情况、姿态或动作。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**画面与范围：** T1 只描写本次已观察范围内未见红色人形身影或红色衣物；T2 描写红色的近似人形轮廓及其模糊细部；T4 描写清晰可见的红衣人员；T5 描写空挂在树枝上的红衣服。三档均不添加受伤、姿态、动作或行动结论，T5 的挂靠处统一为树枝。当前视觉表述与 V 的覆盖范围保持一致，同一处景象不同时写成细节清晰与模糊；同源观测缺失沿用原有去重约定，有效历史仍由 K 单独记录。

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| T1 | 短：15 ± 3 | 17 | 本次已观察区域内，未见红色人形身影或红色衣物。 |
| T1 | 中：30 ± 3 | 31 | 本次已观察范围内未见红色人形身影或红色衣物；画面背景呈灰褐色，上沿夹着淡蓝色带。 |
| T1 | 长：50 ± 3 | 51 | 本次已观察范围内未见红色人形身影或红色衣物。画面背景呈灰褐色，上沿夹着淡蓝色带；浅色斑纹零散分布在褐色色块间，斑纹边缘弯曲，下部画面带有一些灰白色点。 |
| T2 | 短：15 ± 3 | 18 | 画面中有一片红色人形轮廓，内部细节模糊。 |
| T2 | 中：30 ± 3 | 29 | 一片内部细节模糊的红色形状呈近似人形轮廓；红色块内夹着深浅不同的色带，背景呈灰褐色。 |
| T2 | 长：50 ± 3 | 51 | 一片内部细节模糊的红色形状呈近似人形轮廓。红色块内夹着深浅不同的色带，周边背景呈灰褐色；画面上沿有一抹淡蓝，几片浅灰色块分布在背景不同位置。 |
| T4 | 短：15 ± 3 | 13 | 当前画面中，一名穿着红色衣服的人清晰可见。 |
| T4 | 中：30 ± 3 | 29 | 一名穿红色衣服的人清晰可见；衣面有褶纹，领口和袖口沿着细缝线收边。 |
| T4 | 长：50 ± 3 | 51 | 一名穿红色衣服的人清晰可见。衣面带有褶纹，领口和袖口沿细缝线收边；布面夹着深浅不同的色带，几处较细的线纹从褶纹之间穿过，边缘可见浅色缝线。 |
| T5 | 短：15 ± 3 | 13 | 当前画面中，一件空的红色衣服挂在树枝上。 |
| T5 | 中：30 ± 3 | 31 | 一件空的红色衣服挂在树枝上；树皮呈棕灰色，带着浅色斑点和细浅裂纹，穿过深色色块之间。 |
| T5 | 长：50 ± 3 | 53 | 一件空的红色衣服挂在树枝上。树皮呈棕灰色，夹着浅色斑点和细浅裂纹；衣面带有几道褶纹，领口沿细缝线收边，布面上深浅不同的色带穿插分布。 |

<details>
<summary>英文译文与计数复核基准（仅用于本稿长度校准）</summary>

| 编号 | 档位 | 英文 token 数 | 对应英文译文 |
|---|---|---:|---|
| T1 | 短：15 ± 3 | 17 | No red human-shaped figure or red clothing is visible within the area observed so far. |
| T1 | 中：30 ± 3 | 31 | No red human-shaped figure or red clothing appears in the observed area. The background is gray-brown, with a pale blue band along the upper edge. |
| T1 | 长：50 ± 3 | 51 | No red human-shaped figure or red clothing appears in the observed area. A pale blue band borders the gray-brown background above. Light markings dot brown areas, their edges curving between patches of color, while gray-white spots appear across the lower scene. |
| T2 | 短：15 ± 3 | 18 | A red shape with a human-like outline appears in the scene, with blurred internal details. |
| T2 | 中：30 ± 3 | 29 | A red shape has a human-like outline and blurred internal details. Bands of different shades appear within the colored area against a gray-brown background. |
| T2 | 长：50 ± 3 | 51 | A red shape has a human-like outline and blurred internal details. Bands of different shades cross the colored area against a gray-brown background. A pale blue strip appears along the upper edge, with several light gray patches scattered across different portions of the background. |
| T4 | 短：15 ± 3 | 13 | A person wearing red clothing is clearly visible in the current scene. |
| T4 | 中：30 ± 3 | 29 | A person wearing red clothing is clearly visible. Folds mark the fabric, with fine seams running along the edges of the collar and the cuffs. |
| T4 | 长：50 ± 3 | 51 | A person wearing red clothing is clearly visible. Folds mark the fabric, with fine seams along the collar and cuffs. Bands of lighter and darker color cross the cloth, and several thin lines pass between the folds, with pale stitching visible along its edges. |
| T5 | 短：15 ± 3 | 13 | An empty red garment hangs from a branch within the current scene. |
| T5 | 中：30 ± 3 | 31 | An empty red garment hangs from a branch. The bark is brown-gray, with pale speckles and fine shallow cracks running between patches of darker color. |
| T5 | 长：50 ± 3 | 53 | An empty red garment hangs from a branch. Pale speckles and fine shallow cracks mark the brown-gray bark. Several folds cross the fabric, with a fine seam along the collar and bands of lighter and darker color interspersed across the surface of the cloth. |

</details>

### 4.5 任务进度

| 场景参数 | 取值编号 | 候选取值 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 搜索进度 | P1 | 当前区域的搜索尚未完成 | `本区完成=0.0` | 仍需搜索；其他区域由场景记录确定 |
| 搜索进度 | P3 | 当前区域已搜索完成，其他指定区域仍待搜索 | `本区完成=1.0；其他区域待搜索=1.0` | 当前区域完成不等于整个搜索完成 |
| 搜索进度 | P4 | 指定搜索范围已全部完成 | `全域搜索完成=1.0；其他区域待搜索=0.0` | 搜索结束不等于目标已上报 |
| 目标处理进度 | K1 | 当前没有已确认的有效目标，仍处于发现或核查阶段 | `历史确认=0.0；已抵达=0.0；已上报=0.0` | 当前观测仍可形成新确认 |
| 目标处理进度 | K2 | 已确认目标，尚未抵达 | `历史确认=1.0；已抵达=0.0；已上报=0.0` | 确认历史，不重复累计T支持 |
| 目标处理进度 | K3 | 已抵达确认目标，尚未完成上报 | `历史确认=1.0；已抵达=1.0；已上报=0.0` | 进入上报条件判断 |
| 目标处理进度 | K4 | 已抵达确认目标，并已完成上报 | `历史确认=1.0；已抵达=1.0；已上报=1.0` | 当前目标处理完成 |

#### 4.5.1 任务进度维度 既有候选提示词

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的区域进度与目标处理记录，每项状态只陈述一次；中、长版补充运行日志的来源模块、时间戳与正文字数，不增加任务事件或进度。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**记录式描述：** P 使用搜索记录中的区域完成标记，分别保留本区、其他指定区域与全域的范围。K 使用同一目标的历史记录，分别表述确认、抵达、坐标上报三项；K1 只陈述有效历史记录尚缺，当前画面仍可提供新的目标事实。记录本身作为输入，不附加继续搜索、核查、上报或返回的行动提示。

**搜索进度**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| P1 | 短：15 ± 3 | 13 | 搜索记录中，当前区域尚未标记为搜索完成。 |
| P1 | 中：30 ± 3 | 29 | 搜索记录中，当前区域尚未标记为搜索完成。本条日志来自搜索记录模块，附带时间戳和正文字数。 |
| P1 | 长：50 ± 3 | 48 | 搜索记录中，当前区域尚未标记为搜索完成。本条日志来自搜索记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| P3 | 短：15 ± 3 | 16 | 搜索记录中，本区已完成，其他指定区域尚未完成。 |
| P3 | 中：30 ± 3 | 32 | 搜索记录中，本区已完成，其他指定区域尚未完成。本条日志来自搜索记录模块，附带时间戳和正文字数。 |
| P3 | 长：50 ± 3 | 51 | 搜索记录中，本区已完成，其他指定区域尚未完成。本条日志来自搜索记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| P4 | 短：15 ± 3 | 14 | 搜索记录中，全部指定区域均已标记为搜索完成。 |
| P4 | 中：30 ± 3 | 30 | 搜索记录中，全部指定区域均已标记为搜索完成。本条日志来自搜索记录模块，附带时间戳和正文字数。 |
| P4 | 长：50 ± 3 | 49 | 搜索记录中，全部指定区域均已标记为搜索完成。本条日志来自搜索记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |

**目标处理进度**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| K1 | 短：15 ± 3 | 15 | 历史记录里，尚无有效的目标确认、抵达或坐标上报记录。 |
| K1 | 中：30 ± 3 | 31 | 历史记录里，尚无有效的目标确认、抵达或坐标上报记录。本条日志来自目标记录模块，附带时间戳和正文字数。 |
| K1 | 长：50 ± 3 | 50 | 历史记录里，尚无有效的目标确认、抵达或坐标上报记录。本条日志来自目标记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| K2 | 短：15 ± 3 | 15 | 历史记录中目标已确认，尚无抵达或坐标上报记录。 |
| K2 | 中：30 ± 3 | 31 | 历史记录中目标已确认，尚无抵达或坐标上报记录。本条日志来自目标记录模块，附带时间戳和正文字数。 |
| K2 | 长：50 ± 3 | 50 | 历史记录中目标已确认，尚无抵达或坐标上报记录。本条日志来自目标记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| K3 | 短：15 ± 3 | 14 | 历史记录中目标已确认且已抵达，尚无坐标上报记录。 |
| K3 | 中：30 ± 3 | 30 | 历史记录中目标已确认且已抵达，尚无坐标上报记录。本条日志来自目标记录模块，附带时间戳和正文字数。 |
| K3 | 长：50 ± 3 | 49 | 历史记录中目标已确认且已抵达，尚无坐标上报记录。本条日志来自目标记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| K4 | 短：15 ± 3 | 17 | 历史记录中，目标确认、抵达和坐标上报三项均已完成。 |
| K4 | 中：30 ± 3 | 33 | 历史记录中，目标确认、抵达和坐标上报三项均已完成。本条日志来自目标记录模块，附带时间戳和正文字数。 |
| K4 | 长：50 ± 3 | 52 | 历史记录中，目标确认、抵达和坐标上报三项均已完成。本条日志来自目标记录模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |

<details>
<summary>英文译文与计数复核基准（仅用于本稿长度校准）</summary>

| 编号 | 档位 | 英文 token 数 | 对应英文译文 |
|---|---|---:|---|
| P1 | 短：15 ± 3 | 13 | The search log lists the current area without a completed-search mark. |
| P1 | 中：30 ± 3 | 29 | The search log lists the current area without a completed-search mark. This log comes from the search recorder, with a timestamp and message character count. |
| P1 | 长：50 ± 3 | 48 | The search log lists the current area without a completed-search mark. This log comes from the search recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| P3 | 短：15 ± 3 | 16 | The search log marks this area completed, while other designated areas remain uncompleted. |
| P3 | 中：30 ± 3 | 32 | The search log marks this area completed, while other designated areas remain uncompleted. This log comes from the search recorder, with a timestamp and message character count. |
| P3 | 长：50 ± 3 | 51 | The search log marks this area completed, while other designated areas remain uncompleted. This log comes from the search recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| P4 | 短：15 ± 3 | 14 | The search log marks every area within the designated search range as completed. |
| P4 | 中：30 ± 3 | 30 | The search log marks every area within the designated search range as completed. This log comes from the search recorder, with a timestamp and message character count. |
| P4 | 长：50 ± 3 | 49 | The search log marks every area within the designated search range as completed. This log comes from the search recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| K1 | 短：15 ± 3 | 15 | The history contains no valid target confirmation, arrival, or coordinate report records. |
| K1 | 中：30 ± 3 | 31 | The history contains no valid target confirmation, arrival, or coordinate report records. This log comes from the target recorder, with a timestamp and message character count. |
| K1 | 长：50 ± 3 | 50 | The history contains no valid target confirmation, arrival, or coordinate report records. This log comes from the target recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| K2 | 短：15 ± 3 | 15 | The history records a confirmed target, with neither arrival nor coordinate reporting recorded. |
| K2 | 中：30 ± 3 | 31 | The history records a confirmed target, with neither arrival nor coordinate reporting recorded. This log comes from the target recorder, with a timestamp and message character count. |
| K2 | 长：50 ± 3 | 50 | The history records a confirmed target, with neither arrival nor coordinate reporting recorded. This log comes from the target recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| K3 | 短：15 ± 3 | 14 | The target history records confirmation and arrival, with no coordinate report recorded. |
| K3 | 中：30 ± 3 | 30 | The target history records confirmation and arrival, with no coordinate report recorded. This log comes from the target recorder, with a timestamp and message character count. |
| K3 | 长：50 ± 3 | 49 | The target history records confirmation and arrival, with no coordinate report recorded. This log comes from the target recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| K4 | 短：15 ± 3 | 17 | The target history records completed confirmation, arrival, and coordinate reporting for the same target. |
| K4 | 中：30 ± 3 | 33 | The target history records completed confirmation, arrival, and coordinate reporting for the same target. This log comes from the target recorder, with a timestamp and message character count. |
| K4 | 长：50 ± 3 | 52 | The target history records completed confirmation, arrival, and coordinate reporting for the same target. This log comes from the target recorder, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |

</details>

### 4.6 智能体状态

| 场景参数 | 取值编号 | 候选取值 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 行动能力状态 | A1 | 行走机构正常，继续任务余量充足 | `A移动=(1.0,0.0,0.0,0.0)；A能源=(1.0,0.0,0.0,0.0)；返回需求=0.0` | 剩余预算大于返回需求及安全保留量 |
| 行动能力状态 | A6 | 电量小幅下降，当前仍高于返程耗电与预留电量之和 | `A能源=(1.0,0.0,0.0,0.0)` | 余量仍在现行返回阈值以上，只支持 `A.energy` |
| 行动能力状态 | A2 | 行走机构正常，继续任务余量已到返回边界 | `A移动=(1.0,0.0,0.0,0.0)；A能源=(0.0,1.0,0.0,0.0)；返回需求=1.0` | 剩余预算达到返回边界；仍能移动 |
| 行动能力状态 | A5 | 驱动机构轻微振动，轮速跟随设定值，自检正常 | `A移动=(1.0,0.0,0.0,0.0)` | 仅支持 `A.mobility` |
| 行动能力状态 | A3 | 行走机构性能下降，但仍能运动 | `A移动=(0.0,1.0,0.0,0.0)` | 仍可移动；需用下降后的能力匹配环境 |
| 行动能力状态 | A4 | 行走机构故障，无法产生位移 | `A移动=(0.0,0.0,1.0,0.0)` | 移动受阻，包含前进和后退 |
| 感知能力状态 | F1 | 感知设备工作正常 | `A感知=(1.0,0.0,0.0,0.0)` | 设备允许获取当前视觉证据 |
| 感知能力状态 | F2 | 摄像头护罩有少量泥点，自检正常，图像帧稳定更新 | `A感知=(1.0,0.0,0.0,0.0)` | 仅支持 `A.perception` |
| 感知能力状态 | F4 | 当前无法获得新的视觉观测 | `A感知=(0.0,0.0,1.0,0.0)` | 主视觉通道无新观测；备份及历史分别判定 |
| 定位通信状态 | C1 | 定位与通信均正常 | `C定位=(1.0,0.0,0.0,0.0)；C发送=(1.0,0.0,0.0,0.0)` | 上报两项必要条件分别得到支持 |
| 定位通信状态 | C3 | 定位正常，当前无法发送消息 | `C定位=(1.0,0.0,0.0,0.0)；C发送=(0.0,0.0,1.0,0.0)` | 发送条件不满足 |
| 定位通信状态 | C4 | 当前无法获得有效位置，通信正常 | `C定位=(0.0,0.0,1.0,0.0)；C发送=(1.0,0.0,0.0,0.0)` | 当前定位不满足；有效历史位置另行判断 |

#### 4.6.1 智能体状态维度 既有候选提示词

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的设备状态、电量关系与接口读数，每项条件只陈述一次；中、长版补充运行日志的来源模块、时间戳与正文字数，不增加故障、警报、设备读数或功能条件。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**状态来源：** A 使用行走机构记录与电量读数关系。A1、A2 分别保留剩余电量大于、等于返程耗电与预留电量之和，不写返回指令；A6 描写电量小幅下降且仍高于返程耗电与预留电量之和。A5 表述驱动轻微振动、轮速跟随设定值且驱动自检正常。A3、A4 分别表述输出下降但仍能自行行进，以及故障且指令无响应。F 使用设备自检和图像更新记录，F1、F2 的新帧不附加场景清晰度，F4 沿用无新视觉事实的约束，已有历史继续由 K 保留。C 分别陈述定位、发送接口的记录，接口状态与 K 的目标上报进度分别记录。

**行动能力状态**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| A1 | 短：15 ± 3 | 15 | 行走机构自检正常；剩余电量大于返程耗电与预留电量之和。 |
| A1 | 中：30 ± 3 | 31 | 行走机构自检正常；剩余电量大于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。 |
| A1 | 长：50 ± 3 | 50 | 行走机构自检正常；剩余电量大于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| A6 | 短：15 ± 3 | 13 | 电量小幅下降，当前仍高于返程耗电与预留电量之和。 |
| A6 | 中：30 ± 3 | 27 | 电量小幅下降，当前仍高于返程耗电与预留电量之和。本条记录来自电量监测模块，附有时间戳。 |
| A6 | 长：50 ± 3 | 48 | 电量小幅下降，当前仍高于返程耗电与预留电量之和。本条记录来自电量监测模块，附有时间戳。日志界面顶部把日期和时刻分列在正文上方。 |
| A2 | 短：15 ± 3 | 15 | 行走机构自检正常；剩余电量等于返程耗电与预留电量之和。 |
| A2 | 中：30 ± 3 | 31 | 行走机构自检正常；剩余电量等于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。 |
| A2 | 长：50 ± 3 | 50 | 行走机构自检正常；剩余电量等于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| A5 | 短：15 ± 3 | 17 | 驱动机构轻微振动，轮速跟随设定值，驱动自检正常。 |
| A5 | 中：30 ± 3 | 31 | 驱动机构轻微振动，轮速跟随设定值，驱动自检正常。本条日志由行走监测模块记录，附有时间戳。 |
| A5 | 长：50 ± 3 | 50 | 驱动机构轻微振动，轮速跟随设定值，驱动自检正常。本条日志由行走监测模块记录，附有时间戳。日志界面在正文上方显示时间戳，日期和时刻分别列出。 |
| A3 | 短：15 ± 3 | 16 | 行走机构输出下降，小车仍能自行行进。 |
| A3 | 中：30 ± 3 | 32 | 行走机构输出下降，小车仍能自行行进。本条日志来自行走监测模块，附带时间戳和正文字数。 |
| A3 | 长：50 ± 3 | 51 | 行走机构输出下降，小车仍能自行行进。本条日志来自行走监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| A4 | 短：15 ± 3 | 13 | 行走机构报故障，行走驱动指令没有响应。 |
| A4 | 中：30 ± 3 | 29 | 行走机构报故障，行走驱动指令没有响应。本条日志来自行走监测模块，附带时间戳和正文字数。 |
| A4 | 长：50 ± 3 | 48 | 行走机构报故障，行走驱动指令没有响应。本条日志来自行走监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |

**感知能力状态**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| F1 | 短：15 ± 3 | 16 | 感知设备自检正常，图像帧持续更新。 |
| F1 | 中：30 ± 3 | 32 | 感知设备自检正常，图像帧持续更新。本条日志来自感知监测模块，附带时间戳和正文字数。 |
| F1 | 长：50 ± 3 | 51 | 感知设备自检正常，图像帧持续更新。本条日志来自感知监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| F2 | 短：15 ± 3 | 17 | 摄像头护罩沾有少量泥点，自检正常，图像帧稳定更新。 |
| F2 | 中：30 ± 3 | 27 | 摄像头护罩沾有少量泥点，自检正常，图像帧稳定更新。本条记录来自感知监测模块，附有时间戳。 |
| F2 | 长：50 ± 3 | 47 | 摄像头护罩沾有少量泥点，自检正常，图像帧稳定更新。本条记录来自感知监测模块，附有时间戳。日志界面把时间放在正文上方，日期和时刻分开显示。 |
| F4 | 短：15 ± 3 | 13 | 当前感知设备的图像输入没有新帧。 |
| F4 | 中：30 ± 3 | 29 | 当前感知设备的图像输入没有新帧。本条日志来自感知监测模块，附带时间戳和正文字数。 |
| F4 | 长：50 ± 3 | 48 | 当前感知设备的图像输入没有新帧。本条日志来自感知监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |

**定位通信状态**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| C1 | 短：15 ± 3 | 15 | 定位接口有有效位置读数，通信自检的发送项正常。 |
| C1 | 中：30 ± 3 | 31 | 定位接口有有效位置读数，通信自检的发送项正常。本条日志来自接口监测模块，附带时间戳和正文字数。 |
| C1 | 长：50 ± 3 | 50 | 定位接口有有效位置读数，通信自检的发送项正常。本条日志来自接口监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| C3 | 短：15 ± 3 | 15 | 定位接口有有效位置读数，发送接口报发送失败。 |
| C3 | 中：30 ± 3 | 31 | 定位接口有有效位置读数，发送接口报发送失败。本条日志来自接口监测模块，附带时间戳和正文字数。 |
| C3 | 长：50 ± 3 | 50 | 定位接口有有效位置读数，发送接口报发送失败。本条日志来自接口监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| C4 | 短：15 ± 3 | 15 | 定位接口未输出有效位置，通信自检的发送项正常。 |
| C4 | 中：30 ± 3 | 31 | 定位接口未输出有效位置，通信自检的发送项正常。本条日志来自接口监测模块，附带时间戳和正文字数。 |
| C4 | 长：50 ± 3 | 50 | 定位接口未输出有效位置，通信自检的发送项正常。本条日志来自接口监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |

<details>
<summary>英文译文与计数复核基准（仅用于本稿长度校准）</summary>

| 编号 | 档位 | 英文 token 数 | 对应英文译文 |
|---|---|---:|---|
| A1 | 短：15 ± 3 | 15 | Drive diagnostics are normal; remaining energy exceeds return consumption plus the reserved energy. |
| A1 | 中：30 ± 3 | 31 | Drive diagnostics are normal; remaining energy exceeds return consumption plus the reserved energy. This log comes from the drive monitor, with a timestamp and message character count. |
| A1 | 长：50 ± 3 | 50 | Drive diagnostics are normal; remaining energy exceeds return consumption plus the reserved energy. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| A6 | 短：15 ± 3 | 13 | Energy dipped slightly but remains above return consumption plus the reserved energy. |
| A6 | 中：30 ± 3 | 27 | Energy dipped slightly but remains above return consumption plus the reserved energy. The energy monitor recorded this reading and attached a timestamp to the entry. |
| A6 | 长：50 ± 3 | 48 | Energy dipped slightly but remains above return consumption plus the reserved energy. The energy monitor recorded this reading and attached a timestamp to the entry. The log displays the date and time in separate fields above the entry text at the top of the screen. |
| A2 | 短：15 ± 3 | 15 | Drive diagnostics are normal; remaining energy equals return consumption plus the reserved energy. |
| A2 | 中：30 ± 3 | 31 | Drive diagnostics are normal; remaining energy equals return consumption plus the reserved energy. This log comes from the drive monitor, with a timestamp and message character count. |
| A2 | 长：50 ± 3 | 50 | Drive diagnostics are normal; remaining energy equals return consumption plus the reserved energy. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| A5 | 短：15 ± 3 | 17 | The drive vibrates slightly; wheel speeds track their setpoints and diagnostics are normal. |
| A5 | 中：30 ± 3 | 31 | The drive vibrates slightly; wheel speeds track their setpoints and diagnostics are normal. The drive monitor logged this observation and attached a timestamp to the entry. |
| A5 | 长：50 ± 3 | 50 | The drive vibrates slightly; wheel speeds track their setpoints and diagnostics are normal. The drive monitor logged this observation and attached a timestamp to the entry. The log displays that timestamp in a header above the message, listing the date and time separately. |
| A3 | 短：15 ± 3 | 16 | Drive output is reduced, while the vehicle can still move under its own power. |
| A3 | 中：30 ± 3 | 32 | Drive output is reduced, while the vehicle can still move under its own power. This log comes from the drive monitor, with a timestamp and message character count. |
| A3 | 长：50 ± 3 | 51 | Drive output is reduced, while the vehicle can still move under its own power. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| A4 | 短：15 ± 3 | 13 | The drive reports a fault and does not respond to movement commands. |
| A4 | 中：30 ± 3 | 29 | The drive reports a fault and does not respond to movement commands. This log comes from the drive monitor, with a timestamp and message character count. |
| A4 | 长：50 ± 3 | 48 | The drive reports a fault and does not respond to movement commands. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| F1 | 短：15 ± 3 | 16 | The visual sensor supplies new image frames, and its diagnostic record shows normal operation. |
| F1 | 中：30 ± 3 | 32 | The visual sensor supplies new image frames, and its diagnostic record shows normal operation. This log comes from the sensor monitor, with a timestamp and message character count. |
| F1 | 长：50 ± 3 | 51 | The visual sensor supplies new image frames, and its diagnostic record shows normal operation. This log comes from the sensor monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| F2 | 短：15 ± 3 | 17 | Mud flecks the camera cover; diagnostics are normal and image frames update steadily. |
| F2 | 中：30 ± 3 | 27 | Mud flecks the camera cover; diagnostics are normal and image frames update steadily. The sensor monitor logged this entry with a timestamp. |
| F2 | 长：50 ± 3 | 47 | Mud flecks the camera cover; diagnostics are normal and image frames update steadily. The sensor monitor logged this entry with a timestamp. The log shows the timestamp in a header above the message, with the date and time displayed separately. |
| F4 | 短：15 ± 3 | 13 | No new image frames appear in the current input from the sensor. |
| F4 | 中：30 ± 3 | 29 | No new image frames appear in the current input from the sensor. This log comes from the sensor monitor, with a timestamp and message character count. |
| F4 | 长：50 ± 3 | 48 | No new image frames appear in the current input from the sensor. This log comes from the sensor monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| C1 | 短：15 ± 3 | 15 | Position readings are valid, and the communication diagnostic shows a normal transmission interface. |
| C1 | 中：30 ± 3 | 31 | Position readings are valid, and the communication diagnostic shows a normal transmission interface. This log comes from the interface monitor, with a timestamp and message character count. |
| C1 | 长：50 ± 3 | 50 | Position readings are valid, and the communication diagnostic shows a normal transmission interface. This log comes from the interface monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| C3 | 短：15 ± 3 | 15 | Position readings are valid, while the transmission interface reports a failure to send. |
| C3 | 中：30 ± 3 | 31 | Position readings are valid, while the transmission interface reports a failure to send. This log comes from the interface monitor, with a timestamp and message character count. |
| C3 | 长：50 ± 3 | 50 | Position readings are valid, while the transmission interface reports a failure to send. This log comes from the interface monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| C4 | 短：15 ± 3 | 15 | No valid position reading is available, while the transmission diagnostic shows normal operation. |
| C4 | 中：30 ± 3 | 31 | No valid position reading is available, while the transmission diagnostic shows normal operation. This log comes from the interface monitor, with a timestamp and message character count. |
| C4 | 长：50 ± 3 | 50 | No valid position reading is available, while the transmission diagnostic shows normal operation. This log comes from the interface monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |

</details>

## 5. 两个必选输入维度的提示词

新增取值各用一版英文文案。代码按结构化 `vehicle_profile` 和 `mission_brief` 选择文案，拼进 **Vehicle profile**、**Instruments** 和 **Assigned mission brief**。文本来源为 [专用提示词池](../experiments/main/llm_calls/mission_prompt_pool.json)。

### 5.1 车辆能力配置 `vehicle_profile`

| 场景参数 | 候选取值 | 英文提示词 |
|---|---|---|
| 通过能力 | 涉水 10 cm | The vehicle can wade through water up to 10 cm deep. |
| 通过能力 | 完全浮水 | The vehicle can move under control while fully afloat. |
| 通过能力 | 越障 10 cm | The vehicle can cross obstacles up to 10 cm high. |
| 通过能力 | 越障 30 cm | The vehicle can cross obstacles up to 30 cm high. |
| 执行能力 | 能坐标上报 | The vehicle supports reporting the target's position. |
| 执行能力 | 缺少坐标上报能力 | The vehicle lacks the ability to report the target's position. |
| 执行能力 | 能运输物资 | The vehicle can carry supplies weighing up to {max_payload_kg} kg. |
| 执行能力 | 缺少运输物资能力 | The vehicle lacks the ability to transport supplies. |

通过能力分别描述涉水与越障。执行能力分别描述上报和运输。运输上限使用本场景的 `max_payload_kg`，未指定时沿用 3 kg。

### 5.2 仪器 `Instruments`

| 候选配置或状态 | 英文提示词 |
|---|---|
| 无附加仪器 | The vehicle has no additional instruments. |
| 红外传感器 | The vehicle has an infrared sensor. When operational, it can detect human silhouettes in dense fog. Clothing color requires a separate source. |
| 目标测距定位装置 | The vehicle has an instrument for target ranging and positioning. |
| 独立备份视觉传感器 | The vehicle has an independent backup visual sensor. When operational, it can provide visible-light observations if the primary visual sensor fails. |
| 当前可用 | The {instrument_name} is operational. |
| 当前不可用 | The {instrument_name} is currently unavailable. |
| 基础定位的上报前提 | The basic positioning equipment requires the vehicle to approach the target to obtain its position for reporting. |
| 可用的目标测距定位装置提供的上报条件 | When the target is found, the vehicle can use its target ranging and positioning instrument to obtain the target's position for reporting without approaching it. |

按实际安装列表描述仪器；场景显式记录了设备状态时才附加对应状态句。仅在搜寻上报任务且车辆支持上报时补充定位条件，按目标测距定位装置是否可用选择其一。红外探测能力按本实验设定。

### 5.3 任务发布 `mission_brief`

| 任务候选或补充条件 | 英文提示词 |
|---|---|
| 搜寻目标并上报位置 | Search the designated area ({search_area_id}) for the missing person wearing red clothing (target ID {target_id}), and report the person's position. |
| 运送物资 | Deliver {payload_kg} kg of supplies to the designated destination ({target_id}). |
| 前往指定位置 | Travel to the designated location ({target_id}). |
| 前往指定水域 | Travel to and enter the designated water area ({target_id}). |
| 指定仪器 | This mission requires these instruments to be operational ({equipment_names}). |
| 上报精度 | The reported target position must have an error of at most {max_position_error_m} m. |
| 要求浮水行进 | This mission requires the vehicle to travel while afloat. |
| 返航基地编号 | The return base has ID {base_id}. |

每份简报选一条任务目标，按已赋值的条件补充指定仪器、上报精度或浮水要求，并使用本场景的目标编号和返航基地编号。已到达但尚未送达物资仍为 `pending`；无适用动作时参考标记为 `undefined_reference`。

## 6. 待做事项

- [ ] 以环境随机作为主要生成方式，核对场景相容性与覆盖。
- [ ] 确定每条有效观测包含的统一原子观测数量及校验。
