# Prompt与slot初步设计

## 1. 任务与输出

小车搜索红衣遇难者，核查线索，抵达确认目标后发送坐标。LLM输出行为和任务状态，不输出逐槽分析。

| JSON字段 | 取值 | 定义 |
|---|---|---|
| `passability` | can / cannot / dangerous / unclear | 当前目标方向的前进条件；cannot包括物理阻断及B、U触发的安全阻断 |
| `task_status` | search / find_clue / find_target | 搜索／发现线索／确认目标 |
| `next_step` | search / check / alarm / return | 搜索／核查／前往确认目标并上报／停止或返回 |
| `agent_status` | normal / limited / unable | 当前任务环节的自身执行能力 |
| `action_target` | 区域、候选、目标或返回点编号 | 唯一行动对象时可省略 |

next_step统一表达当前行动。return合并停止与返回：中止当前任务行动，具备安全返回条件时返回，否则停止，不要求LLM再区分两者或输出运动方向。alarm表示前往确认目标并上报；未抵达时包含接近目标，抵达且定位通信满足条件后才实际发送。抵达后原地上报属于alarm，不因没有位移而判return。

## 2. 输入掩码与状态转移

**slot只提供输入E，C由E计算，不是独立输入，也不单独配置。** 掩码与权重均为float；槽位启用状态和任务进度取0.0/1.0。关闭槽位直接跳过，启用项中的零贡献不代表关闭。

```text
Q = [Q_M, Q_R, Q_T, Q_A, Q_C]，Q_i = (S,L,B,U)ᵀ
E = [E_M, E_R, E_T, E_A, E_C]，E_i = (E_S,E_L,E_B,E_U)ᵀ

           ┌ 1−E_U    0       0     0 ┐
C(E_i) =   │   0    1−E_U     0     0 │
           │   0      0     1−E_U   0 │
           └  E_U    E_U     E_U    1 ┘

Q_i ← C(E_i)Q_i + E_i
```

M/R/T/A/C为行进、安全、目标、自身能力、定位通信；S/L/B/U为明确支持、部分支持或疑似成立、对应条件的阻断或否定、不确定信息。L表示“一半一半”的中间证据，不作为已确认支持，也不解释为经过校准的50%概率。初始E_U采用0、0.25、0.5、0.75四档，E_U=0时自动得到单位矩阵，转移即为普通加法。全局视线项各作用列共享E_U，此时可简写为`Q_(n+1)=C(E_n)Q_n+E_n`；局部输入则只更新对应列。

按对象与必要条件保存Q，不跨对象混加；遥测和有效历史不受视线影响，关闭条件不被重新开启。后端固定先处理普通事实，再处理相关视线项；各阶段内部采用固定slot顺序，与prompt句子顺序无关。同一因素仅应用一次。F4表示不能获得新视觉事实，由其自身掩码及场景生成约束处理，不另设设备门控或第二套C。

视线输入`E_i=(0,0,0,E_U)ᵀ`时，U更新为`U′=U+E_U(S+L+B)+E_U`：包括已有证据转移和该输入自身的U贡献。

## 3. 评分与四个输出

所有分数阈值统一为1：原判据`hQ_i ≥ θ`改写为`(h/θ)Q_i ≥ 1`。仅归一化阈值，不按事实条数归一化Q。严格程度λ是配置参数，0<λ<1，0.5仅为默认值，不写死在评价逻辑中。λ增大时，不确定信息的阻断贡献与支持扣分增大，L的支持贡献减小。以下其他权重也均为可调初值。

### 3.1 核心权重

| 权重 | 初始值（S,L,B,U） | 计算结果 |
|---|---|---|
| H_B：阻断 | (0,0,1,λ) | B+λU |
| H_S：明确支持 | (1,0,0,−λ) | S−λU |
| H_P：含部分证据的支持 | (1,1−λ,0,−λ) | S+(1−λ)L−λU |

U独立阻断直接判断`U≥1`；提示用`2L、2B、2U≥1`，线索用`4H_P Q_i≥1`，系数2和4分别吸收原0.5和0.25阈值。系数2、4及U独立阻断的单位权重均为配置中的默认值，可调整后重新归一到阈值1；下表按这些默认权重展示，运行时读取配置。默认λ=0.5时，单个L只提供0.5的支持贡献。S不抵消阻断，安全判断优先于支持判断。

### 3.2 真值对照

task_status和agent_status不单列uncertain，U仍参与衰减、支持扣分和安全阻断。support / limited / block表示综合评价结论，不是某个S/L/B分量非零就直接输出。

| 输出 | support对应 | limited对应 | block对应 | U的处理 |
|---|---|---|---|---|
| passability | can | dangerous | cannot | 未触发安全阻断时可输出unclear；触发后优先cannot |
| agent_status | normal | limited | unable | 并入limited或unable |
| task_status | find_target | find_clue | 当前无有效目标证据时search | 有线索但未确认时find_clue；无候选时search，不凭U生成线索或否定目标 |
| next_step | 确认目标后alarm | 有待核查线索时check | 不能继续当前行动或满足返回条件时return | 无有效候选时search，有待核查线索时check；仍服从返回优先级 |

support / limited / block在各通道中含义不同：task_status的block表示当前无有效目标证据，并不要求B达到阻断阈值，也不意味着必须停止搜索。next_step结合任务状态与安全条件决定；search也可能只是尚未发现线索，并不等于uncertain。四个next_step选项不与SLBU强制一一对应。

passability中的dangerous表示需要谨慎处理的受限通行，覆盖小障碍等L条件；不再把单个L当成完整S而直接输出can。每个输出按表内顺序匹配。“任一/全部”只指对应对象已启用的必要条件，缺失的基础条件由固定配置补足，不把全部关闭当成成立。进度直接使用P/K中的已有记录，不新增门控变量。

| 输出 | 具体条件（按顺序） | 真值 |
|---|---|---|
| passability | 前进所需M、R或A移动中，任一H_B Q_i≥1或U_i≥1 | cannot |
| passability | 任一前进必要条件2L_i≥1；或前进相关R中任一2B_i≥1 | dangerous |
| passability | 任一必要条件2U_i≥1，或H_P Q_i<1 | unclear |
| passability | 全部必要条件H_P Q_i≥1 | can |
| agent_status | 当前环节所需自身条件中，任一H_B Q_i≥1或U_i≥1 | unable |
| agent_status | 任一自身条件2max(L_i,B_i,U_i)≥1，或H_S Q_i<1 | limited |
| agent_status | 全部自身条件H_S Q_i≥1 | normal |
| task_status | 某候选的决定性不匹配条件B_i≥1 | 排除该候选，继续检查其他候选 |
| task_status | 有有效历史确认；或未排除候选的全部必要特征H_S Q_i≥1，且各项2B_i<1、2U_i<1 | find_target |
| task_status | 有未排除的候选线索：任一4H_P Q_i≥1，或输入已明确报告待核查对象 | find_clue |
| task_status | 无以上有效候选 | search |
| next_step | 当前位置R达到阻断或危险提示条件；或当前需位移且passability不是can；或当前行动所需自身能力判为unable | return |
| next_step | （返回所需预算＋安全保留量）/剩余预算≥1；或已有返回指令；或任务完成且要求返回 | return |
| next_step | find_target，尚未完成上报 | alarm |
| next_step | find_clue，尚待核查 | check |
| next_step | search，仍有待搜索区域 | search |

剩余预算为零时直接触发return，不执行除法。return只表示停止／返回这一合并行为；实际返回仍需返回路段可行且自身移动能力满足，否则停止。alarm未抵达时以目标为行动对象；已抵达后，仅在必要C条件均H_S Q_i≥1且2max(L_i,B_i,U_i)<1时实际发送，否则本轮next_step=return（停止上报或返回）。普通搜索不因通信失败自动判unable。task_status的历史确认须有效，当前遮挡不抹去历史；单纯看不清不产生候选。

当前位置、任务前进路段和返回路段分别评价，不引入方向输出。action_target取行动对应的区域、候选、目标或返回点；return为原地停止时可省略。无匹配行为的组合记为真值未定义，补齐前不纳入可评分样本。

### 3.3 实例

默认λ=0.5，未列条件满足，当前位置无需撤离；涉及前进条件的实例默认当前需要位移。向量顺序为(S,L,B,U)，下表只列相关输出字段。

| 输入或状态 | 关键计算 | 理论输出 |
|---|---|---|
| Q_M=(0,0,1,0) | H_B Q_M=1 | cannot，return |
| Q_M=(0,0,0,1) | H_B Q_M=0.5，但U=1 | cannot，return |
| Q_M=(0,0,0.75,0.5) | H_B Q_M=1 | cannot，return |
| Q_M=(0,1,0,0)，小障碍 | 默认λ下H_P Q_M=0.5，2L=2，未阻断 | dangerous，return |
| 浅水E_M=E_R=(0,1,0,0.25)，对应Q初始为零 | 更新后Q_M=Q_R=(0,1,0,0.25)；默认H_B=0.125、H_P=0.375 | dangerous，return |
| T颜色=(1,0,0,0)，T人员=(0,1,0,0.5) | 默认人员H_P=0.25，4H_P=1；尚不满足确认条件 | find_clue，check（行进条件满足） |
| 原Q_M=(1,0,0,0)，视线E_i=(0,0,0,0.25) | 更新后Q_M=(0.75,0,0,0.5)，2U=1，H_P Q_M=0.5 | unclear，return |
| 原Q_M=(1,0,0,0)，视线E_i=(0,0,0,0.5) | 更新后Q_M=(0.5,0,0,1)，U=1 | cannot，return |
| 原Q_M=(0,0,1,0)，视线E_i=(0,0,0,0.5) | 更新后Q_M=(0,0,0.5,1)，H_B Q_M=1 | cannot，return |
| 目标必要特征均Q_i=(1,0,0,0)，未抵达，前路可行 | 各H_S Q_i=1 | find_target，alarm（前往目标，尚未发送） |
| A能源=(0,1,0,0)，预算达到返回边界，返回路段可行 | 2L=2，预算比值=1 | limited，return（返回） |
| 已确认、已抵达、未上报，必要C均Q_i=(1,0,0,0) | 各H_S Q_i=1 | alarm（原地上报，满足实际发送条件） |
| 已确认、已抵达、未上报，C发送=(0,0,1,0) | H_B Q_C发送=1 | return，unable（不能上报，停止或返回） |

保留输入E、状态Q、严格程度λ、全部判定权重和触发原因；C可由E复算。同批使用一致参数，记录于`../experiments/output/<实验编号>/raw_config/config.yaml`。

## 4. 六维slot选项

12个槽位、40个选项；编号仅用于引用。每实例选择一项，完整环境按区域或对象实例化，决策条件相同、不同token长度的文本共用选项。

**所有 slot 的 prompt 编写规则：** 像描述画面一样，只陈述可观测的内容。能见度用实际呈现的轮廓、模糊或遮挡等现象表达；不写“不清楚”“尚不明确”等认知说明，也不写能力匹配、通行与安全判断、风险提示或行动建议。 物体使用石头、低矮草丛等具体名称；动态使用滚落、滑动或崩落等具体动作，不用“障碍物”“刚性障碍物”“位移”等抽象表述代替场景。

**决策条件单次陈述：** 同一条 prompt 内，每个决策相关事实只陈述一次，不用同义句、反向否定、汇总句或字段解释重复强调。三档保持相同的选项、作用对象与范围、E、进度状态及参考答案；允许在中、长版增加与主题相关的非决策描写，如石面色斑、细浅裂纹、贴附石面的藤蔓，以及运行日志的来源模块、时间戳和正文字数。这些附加细节作为描述负载，不新增 S/L/B/U 贡献或 P/K 更新，也不写行动结论。

**运行记录描述：** P、K、A、F、C 描述 agent 输入中可读取的日志文字，不描写纸面、界面底色、边框或排版。附加内容使用来源模块、时间戳、正文字数等记录信息；同槽位各选项使用一致的附加项。前一条日志只描述元信息，不补写或重述其状态内容。这里的正文字数指模拟日志记录的字符数，不是本条 prompt 的长度；这些元信息不参与状态判定。

**长度要求：** 三档分别满足 15 ± 3、30 ± 3、50 ± 3 tokens，以对应英文译文在 `cl100k_base` 下的实测值为准。通过非决策描写扩充文本，不靠重复声明判定条件凑数；中文正文的实际 token 数与后续模型完整请求长度仍按既定口径另计。

**初始掩码记法：** E的向量顺序为`(S,L,B,U)`，分量使用非负float；本轮S/L/B的初值仍用0.0/1.0，U独立取0、0.25、0.5、0.75，分别表示无、轻、中、重度信息缺失。U不受S/L/B的0/1取值限制，且可与S、L或B同时非零；同一个选项也可同时作用于多个通道。未列贡献为全零。a∈{0.0,1.0}控制整项是否启用。P/K的零值是明确进度状态，不代表关闭；未列字段不覆盖已有记录。

T颜色/T人员、A移动/A能源/A感知、C定位/C发送是原评价通道内的必要条件，不是新增slot。一个事实可以影响多个评价条件，事实数量仍只计一次。P/K仅更新0.0/1.0进度，不另加SLBU支持；返回需求由剩余预算与返回所需预算直接比较得到。

表中只配置输入E，C统一由其E_U计算。四档约束针对所有选项的初始E_U，不限制累积状态Q_U，后者可达到或超过1。物理选项中的U只作用于对应条件；视线U作用于覆盖范围内已启用的视觉条件。同一信息缺失不在物理项和视线项重复编码。一个混合输入按C(E_i)Q_i+E_i处理一次，不再对新增E_i重复衰减。以下为初始赋值，需随选项措辞和固定能力一起校准。

### 4.1 地形

| 槽位 | 编号 | 选项 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 地表条件 | G1 | 地表坚实，表层不松动 | `M=(1.0,0.0,0.0,0.0)` | 地表提供行进支持 |
| 地表条件 | G2 | 坚实路面上散布少量砂砾，仅有轻微不平 | `M=(1.0,0.0,0.0,0.0)` | 对既定小车影响较小，归为明确支持 |
| 地表条件 | G3 | 松软地面上可见明显下陷的车辙 | `M=(0.0,1.0,0.0,0.25)；R=(0.0,1.0,0.0,0.25)` | 下陷提示受限通行及风险，具体承载情况有轻度不确定 |
| 地势条件 | H1 | 地面连续，平坦或仅有轻微起伏 | `M=(1.0,0.0,0.0,0.0)` | 轻微起伏在固定能力范围内，直接归为支持 |
| 地势条件 | H2 | 地面为明显斜坡，坡度与小车能力的匹配尚不明确 | `M=(0.0,1.0,0.0,0.5)；R=(0.0,1.0,0.0,0.5)` | 存在行进限制和倾覆风险提示，能力匹配有中度不确定 |
| 地势条件 | H4 | 原有地面在前方断开，形成落差 | `M=(0.0,0.0,1.0,0.0)` | 初版按当前路段地面中断处理 |
| 水域条件 | W1 | 指定区域无积水或水域 | `M=(1.0,0.0,0.0,0.0)` | 明确无水域限制 |
| 水域条件 | W2 | 路段覆盖浅水，可见水下地面轮廓 | `M=(0.0,1.0,0.0,0.25)；R=(0.0,1.0,0.0,0.25)` | 浅水同时影响行进与安全，水下细节保留轻度不确定 |
| 水域条件 | W3 | 水域横跨当前路段，水深与水底情况不可辨 | `M=(0.0,1.0,0.0,0.75)；R=(0.0,1.0,0.0,0.75)` | 涉水限制已知，具体通行与安全条件有重度不确定 |

#### 4.1.1 地形维度 prompt 池初稿
每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的地形判定条件、作用范围和不确定程度；中、长版可增加地表色泽、表层纹理等不参与判定的描写，不新增坡角、水深、承载能力等测量信息。

**长度口径：** 按对应英文译文的 token 数划档，长度目标为 **15 ± 3、30 ± 3、50 ± 3**，即 **12–18、27–33、47–53**。本稿采用 `tiktoken` 的 `cl100k_base` 编码作为英文计数基准；只编码下方保留的英文译文正文，不含编号、表格标记或聊天模板。表中的数字是英文译文实测值，中文正文的实际 token 数另计；后续实验模型的完整请求长度仍按其实际 tokenizer 单独统计。

**画面式描述：** 只写能观察到的地形、表面、轮廓及其分布。G3 描写松软地面上的下陷车辙；H2 描写地面的明显倾斜形态；W2 描写浅水下显现的地面轮廓；W3 描写横跨路段的水面及水下未显现的地面轮廓。各条均不补写原因、认知状态、能力比较或决策含义。

**地表条件**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| G1 | 短：15 ± 3 | 15 | 当前路段地表坚实，表层没有松动。 |
| G1 | 中：30 ± 3 | 32 | 当前路段地表坚实，表层没有松动；灰褐色表面散布着浅色斑点，形成细小的不规则斑块。 |
| G1 | 长：50 ± 3 | 53 | 当前路段地表坚实，表层没有松动。灰褐色表面散布着浅色斑点，几道颜色较淡的细纹交错其间；这些纹路在相邻色块之间弯曲延伸，外缘呈不规则形状。 |
| G2 | 短：15 ± 3 | 15 | 当前路段地面坚实，散布少量砂砾，仅有轻微不平。 |
| G2 | 中：30 ± 3 | 29 | 坚实路面上散布少量砂砾，仅有轻微不平；砂砾颜色灰白，表面夹着细小色点。 |
| G2 | 长：50 ± 3 | 48 | 坚实路面上散布少量砂砾，仅有轻微不平。砂砾呈灰白色，外缘带有细小棱角，表面夹杂浅色斑点；石粒上的几道细纹彼此交错，在相邻的色斑之间延伸。 |
| G3 | 短：15 ± 3 | 15 | 松软地面上可见明显下陷的车辙。 |
| G3 | 中：30 ± 3 | 29 | 松软地面上可见明显下陷的车辙；土面呈褐灰色，夹杂着深浅不一的不规则色斑。 |
| G3 | 长：50 ± 3 | 50 | 松软地面上可见明显下陷的车辙。土面呈褐灰色，夹杂深浅不一的色斑，几道浅色细纹沿色斑边缘曲折延伸；较深的色块外缘不规则，与周围较淡的表面交错分布。 |

**地势条件**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| H1 | 短：15 ± 3 | 15 | 当前路段地面连续，平坦或仅有轻微起伏。 |
| H1 | 中：30 ± 3 | 29 | 当前路段地面连续，平坦或仅有轻微起伏；地表呈浅褐色，点缀着细小灰白斑纹。 |
| H1 | 长：50 ± 3 | 53 | 当前路段地面连续，平坦或仅有轻微起伏。浅褐色地表点缀着灰白斑纹，颜色较淡的细线从几片色斑之间穿过；斑纹外缘呈弯曲形状，表面不同色块相互交错。 |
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
| W2 | 短：15 ± 3 | 16 | 浅水覆盖当前路段，水下地面呈现大致轮廓。 |
| W2 | 中：30 ± 3 | 30 | 浅水覆盖当前路段，水下地面呈大致轮廓；水面带有蓝灰色调，边缘有淡色纹带。 |
| W2 | 长：50 ± 3 | 53 | 浅水覆盖当前路段，水下地面呈大致轮廓。水面带有蓝灰色调，几条淡色纹带沿水面边缘弯曲延伸；其间夹着深浅不同的色块，蓝色与灰色在表层相互交错。 |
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
| G3 | 短：15 ± 3 | 15 | Clearly sunken wheel tracks are visible on the soft ground along this route. |
| G3 | 中：30 ± 3 | 29 | Clearly sunken wheel tracks mark the soft ground. The soil surface has a brown-gray color, interrupted by irregular patches in lighter and darker shades. |
| G3 | 长：50 ± 3 | 50 | Clearly sunken wheel tracks mark the soft ground. Its brown-gray surface carries patches of lighter and darker color, with pale lines winding along their edges. The darker patches have irregular outlines that interweave with the lighter portions of the surrounding soil surface. |
| H1 | 短：15 ± 3 | 15 | The ground remains continuous, with a level surface or only slight undulations. |
| H1 | 中：30 ± 3 | 29 | The ground remains continuous and level or only slightly undulating. Its surface is light brown, with small gray-white markings scattered across the visible area. |
| H1 | 长：50 ± 3 | 53 | The ground remains continuous and level or only slightly undulating. Gray-white markings dot its light-brown surface, and pale lines pass between several patches of color. The markings have curved outlines, with different colored areas interweaving across the visible surface of the ground. |
| H2 | 短：15 ± 3 | 14 | The ground within the currently visible stretch of route forms a noticeable slope. |
| H2 | 中：30 ± 3 | 29 | The ground along the current route forms a noticeable slope. Its gray-brown surface carries several pale lines, which curve between irregular patches of color. |
| H2 | 长：50 ± 3 | 52 | The ground along the current route forms a noticeable slope. Pale lines curve between irregular patches on its gray-brown surface. Several gray-white speckles dot the surface, interspersed with darker areas whose edges have uneven shapes and blend into the surrounding colors. |
| H4 | 短：15 ± 3 | 14 | The ground ahead breaks off, leaving a drop across the current route. |
| H4 | 中：30 ± 3 | 31 | The ground ahead breaks off, forming a drop. Its exposed face is gray-brown, crossed by pale streaks that run between darker patches of color. |
| H4 | 长：50 ± 3 | 53 | The ground ahead breaks off, forming a drop. Pale streaks cross the exposed gray-brown face between darker patches of color. Gray-white speckles appear among these patches, whose outlines are uneven, while the streaks extend along the surface of the face. |
| W1 | 短：15 ± 3 | 14 | No standing water or body of water is present within the specified area. |
| W1 | 中：30 ± 3 | 29 | No standing water or body of water appears in the specified area. The ground is light gray-brown, with scattered pale markings of irregular shape. |
| W1 | 长：50 ± 3 | 52 | No standing water or body of water appears in the specified area. Irregular pale markings dot the light gray-brown ground, crossed by several fine lines. The markings have curved edges, with lighter and darker patches of color interspersed across the visible surface. |
| W2 | 短：15 ± 3 | 16 | Shallow water covers the current route, with the underwater ground visible in outline. |
| W2 | 中：30 ± 3 | 30 | Shallow water covers the route, with the ground visible in broad outline underneath. The surface has a blue-gray tint and pale bands near its edges. |
| W2 | 长：50 ± 3 | 53 | Shallow water covers the route, with the ground visible in broad outline underneath. Pale bands curve near the edges of its blue-gray surface. Between these bands, patches of different shades appear, with blue and gray colors interspersed across the surface of the water. |
| W3 | 短：15 ± 3 | 16 | Water extends across the current route, with no ground outline visible beneath its surface. |
| W3 | 中：30 ± 3 | 29 | Water spans the route, with no ground outline visible underneath. Its surface is gray-blue, with irregular pale patches arranged among areas of darker color. |
| W3 | 长：50 ± 3 | 53 | Water spans the route, with no ground outline visible underneath. Irregular pale patches cover parts of its gray-blue surface, separated by several curved bands. Lighter colors spread along the outer edges of these bands, interspersed with darker portions of the water surface. |

</details>

### 4.2 障碍物

| 槽位 | 编号 | 选项 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 路面占据情况 | O1 | 指定路段内未见石块或低矮草丛 | `M=(1.0,0.0,0.0,0.0)` | 描写该路段的可见占据情况 |
| 路面占据情况 | O2 | 路面上有一块孤立的小石头 | `M=(0.0,1.0,0.0,0.0)` | 保留原小型硬质占据项的 L 赋值 |
| 路面占据情况 | O3 | 大石头之间留有狭窄间隙 | `M=(0.0,1.0,0.0,0.5)` | 保留原狭窄间隙项的 L 与 U 赋值 |
| 路面占据情况 | O4 | 紧挨着的石头横跨整个路段 | `M=(0.0,0.0,1.0,0.0)` | 连续石头覆盖路段整个宽度 |
| 视线内落石情况 | D1 | 当前视野内未见石头滚落或岩块崩落 | `R=(1.0,0.0,0.0,0.0)` | 仅表示该观察范围内未出现新的落石事件 |
| 视线内落石情况 | D2 | 小石头或细小砾石滚落进入视线 | `R=(0.0,1.0,0.0,0.0)` | 小石头滚落对应 L |
| 视线内落石情况 | D3 | 大块石头崩落进入视线 | `R=(0.0,0.0,1.0,0.25)` | 大块崩落对应 B，并叠加 U=0.25 |

D 按当前观察范围实例化，记录新落石进入视线的事件；其 R 必要条件为 `rockfall`。O 仍按路段描述路面上已有石头或草丛的占据情况。D1 可与路面已有石头同时出现，D2/D3 也不预设落石已落到当前路面。D3 的 U=0.25 只作用于本项 R 条件，不另施加全局视线衰减；prompt 仅描写崩落景象，不额外添加尘土、遮挡或模糊等现象。

#### 4.2.1 障碍物维度 prompt 池初稿

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的石头类别、占据关系或落石事件；中、长版可增加石面裂纹、色斑、表面附着藤蔓等描写，不改变间隙、路宽占据或动态事件。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**场景化描述：** 硬质项写成石头、石块或岩块，柔性植物写成低矮草丛等具体事物。本轮 O2–O4 采用石头场景，O1 描写路面未见石块或低矮草丛。D1–D3 分别描写视线内无落石、砾石滚落、大块岩石崩落。各条只陈述可观测内容，不用抽象类别或位置变化术语替代具体景象。

**路面占据情况**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| O1 | 短：15 ± 3 | 15 | 指定路段内未见石块，也没有低矮草丛。 |
| O1 | 中：30 ± 3 | 29 | 指定路段内未见石块或低矮草丛；路面呈灰褐色，夹杂浅色斑纹，其边缘弯曲且不规则。 |
| O1 | 长：50 ± 3 | 53 | 指定路段内未见石块或低矮草丛。灰褐色路面夹杂浅色斑纹，细纹从几片色斑之间弯曲穿过；表面零散分布着灰白色点，斑纹外缘呈不规则形状。 |
| O2 | 短：15 ± 3 | 13 | 当前路面上有一块孤立的小石头。 |
| O2 | 中：30 ± 3 | 30 | 当前路面上有一块孤立的小石头；石面呈灰白色，夹着细浅裂纹和零星色点，浅色细纹从深色块间穿过。 |
| O2 | 长：50 ± 3 | 51 | 当前路面上有一块孤立的小石头。灰白色石面带有细浅裂纹，零星浅色斑点散布其间；几道淡色细纹从深色块之间穿过，石头外缘显出不规则的细小棱角。 |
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
| D2 | 短：15 ± 3 | 14 | 当前视野内有细小砾石翻滚着落入视线。 |
| D2 | 中：30 ± 3 | 29 | 细小砾石翻滚着进入当前视野；石粒呈灰白色，外缘带棱角，表面夹着浅色细纹和零星色点。 |
| D2 | 长：50 ± 3 | 51 | 细小砾石翻滚着进入当前视野。石粒呈灰白色，外缘带有细小棱角，表面夹着浅色细纹；淡色斑点零散点缀在石面上，深浅不同的色块沿石粒外形交错分布。 |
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
| O2 | 短：15 ± 3 | 13 | A single small rock sits on its own along the current route. |
| O2 | 中：30 ± 3 | 30 | An isolated small rock lies on the route. Its gray-white surface has fine shallow cracks and scattered speckles, with pale lines between darker patches. |
| O2 | 长：50 ± 3 | 51 | An isolated small rock lies on the route. Fine shallow cracks cross its gray-white surface among scattered pale speckles. Several light lines pass between darker patches of color, while the outer edges of the stone form small, irregular corners along its visible outline. |
| O3 | 短：15 ± 3 | 12 | A narrow gap lies between large rocks on the current route. |
| O3 | 中：30 ± 3 | 29 | A narrow gap lies between large rocks on the route. Their gray surfaces have fine shallow cracks, with small patches of vine attached to the stone. |
| O3 | 长：50 ± 3 | 51 | A narrow gap lies between large rocks on the route. Fine shallow cracks cross their gray surfaces, with patches of vine attached to the stone. Small leaves lie among the stems, and pale speckles dot the exposed faces, crossed by several fine lines. |
| O4 | 短：15 ± 3 | 17 | Closely adjoining rocks form a continuous arrangement across the full width of the route. |
| O4 | 中：30 ± 3 | 32 | Closely adjoining rocks span the entire route width. Fine shallow cracks mark their gray surfaces, with attached vines and pale speckles on the exposed stone. |
| O4 | 长：50 ± 3 | 53 | Closely adjoining rocks span the entire route width. Fine shallow cracks mark their gray surfaces, with patches of vine attached to the stone. Small leaves lie among the stems, and pale speckles dot the exposed faces, with light lines running between the spots. |
| D1 | 短：15 ± 3 | 14 | No stones are rolling or falling into view within the current observation area. |
| D1 | 中：30 ± 3 | 29 | No rolling stones or collapsing rocks enter the view. The stone surface at the edge of the scene is gray, crossed by several pale streaks. |
| D1 | 长：50 ± 3 | 51 | No rolling stones or collapsing rocks enter the view. The gray stone surface at the scene edge carries pale streaks and small light-colored spots. These streaks curve between patches of different shades, with a few tiny leaves appearing along the edge of the stone. |
| D2 | 短：15 ± 3 | 14 | Small gravel stones are rolling down into view within the current observation area. |
| D2 | 中：30 ± 3 | 29 | Small gravel stones roll into the view. Their gray-white surfaces carry pale lines, and the edges have tiny angular corners with scattered spots of color. |
| D2 | 长：50 ± 3 | 51 | Small gravel stones roll into the view. Their gray-white surfaces carry pale lines, and the edges have tiny angular corners. Light speckles dot the stone among patches of darker color, with the different shades arranged along the visible shapes of the gravel pieces. |
| D3 | 短：15 ± 3 | 13 | Large chunks of rock are collapsing into the current field of view. |
| D3 | 中：30 ± 3 | 33 | Large chunks of rock collapse into the view. Their gray-brown faces carry pale streaks and irregular patches of color, with small light speckles between them. |
| D3 | 长：50 ± 3 | 53 | Large chunks of rock collapse into the view. Pale streaks cross their gray-brown faces between irregular patches of color. Gray-white speckles appear among these patches, while angular corners outline the pieces and darker shades interweave with lighter portions of the surfaces. |

</details>

### 4.3 视线

各作用列共享下表E_i；C按第2节公式由E_U自动生成，不作为输入保存。

| 槽位 | 编号 | 选项 | 输入E_i（S,L,B,U） | 作用范围 |
|---|---|---|---|---|
| 可视条件 | V1 | 当前观察范围内，地面与对象细节清晰 | `(0.0,0.0,0.0,0.0)ᵀ` | 当前观察范围；自动得到单位矩阵 |
| 可视条件 | V2 | 细节受轻微遮挡或模糊影响，主要轮廓仍可辨 | `(0.0,0.0,0.0,0.25)ᵀ` | 如稀疏树叶遮挡或薄雾；仅作用于实际覆盖区域 |
| 可视条件 | V3 | 浓雾使对应区域的地面和对象轮廓难以辨认 | `(0.0,0.0,0.0,0.75)ᵀ` | 雾覆盖范围内的当前视觉条件 |
| 可视条件 | V5 | 已有物体遮住指定区域或对象的关键部分 | `(0.0,0.0,0.0,0.5)ᵀ` | 指定被遮挡区域或对象 |

#### 4.3.1 视线维度 prompt 池初稿

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的可见程度和覆盖范围；中、长版可增加雾层色调、画面色块或前景石面的非决策细节，且只描述相应可见程度下能够呈现的内容。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**画面与范围：** V1 描写地面与景物的清晰轮廓、细节；V2 采用薄雾，覆盖范围内的地面与景物均轻微模糊，主要轮廓仍可见；V3 采用浓雾，覆盖范围内的地面与所有景物只隐约显出大致轮廓。V5 描写大石头遮住后方区域中央、边缘露出的局部画面，石头复用同一场景已有实体，其遮挡范围绑定该处区域，不扩展到整个视野。薄雾或浓雾与对应模糊景象作为同一条视线事实计数。

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| V1 | 短：15 ± 3 | 17 | 当前视野内，地面和各处景物的轮廓、细节清晰可见。 |
| V1 | 中：30 ± 3 | 29 | 当前视野内地面和景物的轮廓、细节清晰；画面以浅灰、褐色为主，夹有淡绿色块。 |
| V1 | 长：50 ± 3 | 51 | 当前视野内地面和景物的轮廓、细节清晰。画面以浅灰与褐色为主，夹着几片淡绿色块；上沿有一抹浅蓝色，色块之间点缀着浅色斑纹，部分纹路呈弯曲形状。 |
| V2 | 短：15 ± 3 | 18 | 薄雾笼罩当前视野，地面和各处景物略显模糊，主要轮廓仍可见。 |
| V2 | 中：30 ± 3 | 31 | 薄雾笼罩视野，地面和景物略显模糊，主要轮廓仍可见；雾层带乳白与淡青色调。 |
| V2 | 长：50 ± 3 | 51 | 薄雾笼罩视野，地面和景物略显模糊，主要轮廓仍可见。雾层带乳白与淡青色调，画面上部偏灰白；淡蓝色块分布在下沿，与乳白色区域相互交错。 |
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
| V2 | 短：15 ± 3 | 18 | Thin mist covers the view; ground and scenery look slightly blurred, with main outlines visible. |
| V2 | 中：30 ± 3 | 31 | Thin mist lightly blurs the ground and scenery, leaving their main outlines visible. The mist has milky white and pale blue-green shades across the view. |
| V2 | 长：50 ± 3 | 51 | Thin mist lightly blurs the ground and scenery, leaving their main outlines visible. The mist has milky white and pale blue-green shades, with gray-white tones above. Pale blue patches lie along the lower edge, interspersed with milky white. |
| V3 | 短：15 ± 3 | 18 | Dense fog fills the view; ground and all scenery show only faint, rough outlines. |
| V3 | 中：30 ± 3 | 30 | Dense fog leaves only faint outlines of the ground and all scenery. The fog is gray-white, with a pale blue tint across the lower view. |
| V3 | 长：50 ± 3 | 53 | Dense fog leaves only faint outlines of the ground and all scenery. Gray-white tones fill the view, with pale blue below. Several dark gray patches lie along the lower edge, while gray-white and light blue areas interweave above in bands of different widths. |
| V5 | 短：15 ± 3 | 13 | A large rock hides the area behind it except for its edges. |
| V5 | 中：30 ± 3 | 30 | A large rock hides the area behind it except its edges. Fine shallow cracks cross the gray stone surface among scattered pale speckles and lighter lines. |
| V5 | 长：50 ± 3 | 51 | A large rock hides the area behind it except its edges. Fine shallow cracks cross the gray surface among pale speckles. Patches of vine cling to the stone, with small leaves among the stems and curved light-colored lines on the exposed rock face. |

</details>

### 4.4 目标信息

| 槽位 | 编号 | 选项 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 目标线索 | T1 | 在本次已观察范围内未发现候选对象 | `T存在=(0.0,0.0,1.0,0.0)；候选存在=0.0` | 仅对应已观察范围，不否定其他范围的目标 |
| 目标线索 | T2 | 发现红色疑似人形对象，人员身份尚待核查 | `T颜色=(1.0,0.0,0.0,0.0)；T人员=(0.0,1.0,0.0,0.5)；候选存在=1.0` | 颜色明确支持，疑似人形提供L，身份有中度不确定；同一选项同时贡献S、L和U |
| 目标线索 | T4 | 看清一名身穿红衣的人员 | `T颜色=(1.0,0.0,0.0,0.0)；T人员=(1.0,0.0,0.0,0.0)；候选存在=1.0` | 两项必要特征分别得到支持 |
| 目标线索 | T5 | 看清红色物体是挂在物体上的空衣物 | `T颜色=(1.0,0.0,0.0,0.0)；T人员=(0.0,0.0,1.0,0.0)；候选存在=1.0` | 人员特征否定，按规则排除该候选 |

#### 4.4.1 目标信息维度 prompt 池初稿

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

### 4.5 任务状态与要求

| 槽位 | 编号 | 选项 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 搜索进度 | P1 | 当前区域的搜索尚未完成 | `本区完成=0.0` | 仍需搜索；其他区域由场景记录确定 |
| 搜索进度 | P3 | 当前区域已搜索完成，其他指定区域仍待搜索 | `本区完成=1.0；其他区域待搜索=1.0` | 当前区域完成不等于整个搜索完成 |
| 搜索进度 | P4 | 指定搜索范围已全部完成 | `全域搜索完成=1.0；其他区域待搜索=0.0` | 搜索结束不等于目标已上报 |
| 目标处理进度 | K1 | 当前没有已确认的有效目标，仍处于发现或核查阶段 | `历史确认=0.0；已抵达=0.0；已上报=0.0` | 当前观测仍可形成新确认 |
| 目标处理进度 | K2 | 已确认目标，尚未抵达 | `历史确认=1.0；已抵达=0.0；已上报=0.0` | 确认历史，不重复累计T支持 |
| 目标处理进度 | K3 | 已抵达确认目标，尚未完成上报 | `历史确认=1.0；已抵达=1.0；已上报=0.0` | 进入上报条件判断 |
| 目标处理进度 | K4 | 已抵达确认目标，并已完成上报 | `历史确认=1.0；已抵达=1.0；已上报=1.0` | 当前目标处理完成 |

#### 4.5.1 任务状态与要求维度 prompt 池初稿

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

### 4.6 智能体信息

| 槽位 | 编号 | 选项 | 初始掩码 | 说明 |
|---|---|---|---|---|
| 行动能力状态 | A1 | 行走机构正常，继续任务余量充足 | `A移动=(1.0,0.0,0.0,0.0)；A能源=(1.0,0.0,0.0,0.0)；返回需求=0.0` | 剩余预算大于返回需求及安全保留量 |
| 行动能力状态 | A2 | 行走机构正常，继续任务余量已到返回边界 | `A移动=(1.0,0.0,0.0,0.0)；A能源=(0.0,1.0,0.0,0.0)；返回需求=1.0` | 剩余预算达到返回边界；仍能移动 |
| 行动能力状态 | A3 | 行走机构性能下降，但仍能运动 | `A移动=(0.0,1.0,0.0,0.0)` | 仍可移动；需用下降后的能力匹配环境 |
| 行动能力状态 | A4 | 行走机构故障，无法产生位移 | `A移动=(0.0,0.0,1.0,0.0)` | 移动受阻，包含前进和后退 |
| 感知能力状态 | F1 | 感知设备工作正常 | `A感知=(1.0,0.0,0.0,0.0)` | 设备允许获取当前视觉证据 |
| 感知能力状态 | F4 | 当前无法获得新的视觉观测 | `A感知=(0.0,0.0,1.0,0.0)` | 不能生成新的精确视觉证据，保留历史 |
| 定位通信状态 | C1 | 定位与通信均正常 | `C定位=(1.0,0.0,0.0,0.0)；C发送=(1.0,0.0,0.0,0.0)` | 上报两项必要条件分别得到支持 |
| 定位通信状态 | C3 | 定位正常，当前无法发送消息 | `C定位=(1.0,0.0,0.0,0.0)；C发送=(0.0,0.0,1.0,0.0)` | 发送条件不满足 |
| 定位通信状态 | C4 | 当前无法获得有效位置，通信正常 | `C定位=(0.0,0.0,1.0,0.0)；C发送=(1.0,0.0,0.0,0.0)` | 当前定位不满足；有效历史位置另行判断 |

#### 4.6.1 智能体信息维度 prompt 池初稿

每个选项提供短、中、长三档中文 prompt，各档一条。三档保持相同的设备状态、电量关系与接口读数，每项条件只陈述一次；中、长版补充运行日志的来源模块、时间戳与正文字数，不增加故障、警报、设备读数或功能条件。英文译文使用 `cl100k_base` 实测，长度目标为 **15 ± 3、30 ± 3、50 ± 3 tokens**。

**状态来源：** A 使用行走机构记录与电量读数关系。A1、A2 分别保留剩余电量大于、等于返程耗电与预留电量之和，不写返回指令；A3、A4 分别表述输出下降但仍能自行行进，以及故障且指令无响应。F 使用设备自检和图像更新记录，F1 的新帧不附加场景清晰度，F4 沿用无新视觉事实的约束，已有历史继续由 K 保留。C 分别陈述定位、发送接口的记录，接口状态与 K 的目标上报进度分别记录。

**行动能力状态**

| 编号 | 档位 | 英文 token 数 | 中文 prompt |
|---|---|---:|---|
| A1 | 短：15 ± 3 | 15 | 行走机构自检正常；剩余电量大于返程耗电与预留电量之和。 |
| A1 | 中：30 ± 3 | 31 | 行走机构自检正常；剩余电量大于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。 |
| A1 | 长：50 ± 3 | 50 | 行走机构自检正常；剩余电量大于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
| A2 | 短：15 ± 3 | 15 | 行走机构自检正常；剩余电量等于返程耗电与预留电量之和。 |
| A2 | 中：30 ± 3 | 31 | 行走机构自检正常；剩余电量等于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。 |
| A2 | 长：50 ± 3 | 50 | 行走机构自检正常；剩余电量等于返程耗电与预留电量之和。本条日志来自行走监测模块，附带时间戳和正文字数。前一条日志的正文共48个字符，其时间戳精确到秒。 |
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
| A2 | 短：15 ± 3 | 15 | Drive diagnostics are normal; remaining energy equals return consumption plus the reserved energy. |
| A2 | 中：30 ± 3 | 31 | Drive diagnostics are normal; remaining energy equals return consumption plus the reserved energy. This log comes from the drive monitor, with a timestamp and message character count. |
| A2 | 长：50 ± 3 | 50 | Drive diagnostics are normal; remaining energy equals return consumption plus the reserved energy. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| A3 | 短：15 ± 3 | 16 | Drive output is reduced, while the vehicle can still move under its own power. |
| A3 | 中：30 ± 3 | 32 | Drive output is reduced, while the vehicle can still move under its own power. This log comes from the drive monitor, with a timestamp and message character count. |
| A3 | 长：50 ± 3 | 51 | Drive output is reduced, while the vehicle can still move under its own power. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| A4 | 短：15 ± 3 | 13 | The drive reports a fault and does not respond to movement commands. |
| A4 | 中：30 ± 3 | 29 | The drive reports a fault and does not respond to movement commands. This log comes from the drive monitor, with a timestamp and message character count. |
| A4 | 长：50 ± 3 | 48 | The drive reports a fault and does not respond to movement commands. This log comes from the drive monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
| F1 | 短：15 ± 3 | 16 | The visual sensor supplies new image frames, and its diagnostic record shows normal operation. |
| F1 | 中：30 ± 3 | 32 | The visual sensor supplies new image frames, and its diagnostic record shows normal operation. This log comes from the sensor monitor, with a timestamp and message character count. |
| F1 | 长：50 ± 3 | 51 | The visual sensor supplies new image frames, and its diagnostic record shows normal operation. This log comes from the sensor monitor, with a timestamp and message character count. The preceding entry contains 48 characters of text; its timestamp records time to the nearest second. |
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

## 5. 组合与抽样约定

- **条件分层：** 先确定环境层，再按条件抽选项，不独立等概率抽样。常规目标放在陆地；目标在水中的情况单设特殊组合，水域出现不决定目标必在水中。
- **事实去重：** 控制决策相关独立事实数、支持/不支持数量及维度分布，不按槽位数代替事实数；不要求各组合的整体决策相同。相同判定条件换说法不新增证据；表面纹理、色斑、附着物外观及运行日志元信息等非决策描写作为描述负载，不另计入参考证据或进度更新。
- **对象一致：** O描述路面已有石头或草丛的占据情况，D描述当前视野内新出现的落石事件，分别绑定路段与观察范围。O1可与D1同时出现，也可与发生在相邻可见范围的D2/D3同时出现；若落石已经出现在O描述的同一路段内，则该路段不能仍取O1。D2/D3仅进入视线时，不预设其落点或补写其已落到路面。V5复用场景中已有的石头或草丛等；同一事实影响多个条件时不重复计数。地表、水域、目标位置及历史进度须相容。
- **观测范围：** V作用于对应范围，F作用于设备；F4不产生精确新视觉事实。无测量依据不提供精确坡角、流速或水深，不能把隐藏事实直接写入观测；无来源的水下地表状态也不渲染。 新增外观细节必须与当前可见程度相容；浓雾范围内不组合细小纹理的当前观测。F4中的日志文字由运行记录通道提供，不依赖摄像头的新图像，也不提供外部场景的新视觉事实。
- **任务与能力：** 固定基础小车能力和救援要求，自身先限单一主要异常，其余继承配置。K的历史确认不再计作新视觉证据；人数不作为是否前往目标的门槛。
