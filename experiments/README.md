# 写给agent：
我实在受不了之前你们的代码管理了，现在我重新做以下部署调整：
- 1、明确本实验目标，观点，设计，清楚我们应该做什么
- 2、实验分为设计、实现、分析三大板块,三大板块代码，文件相对独立（这在我后续设计有所体现，不必单独设计）
- 3、在本实验的全程，对于你们不了解的，不支持的，不确定的任何问题，在任何时候都应该提出来，但是不代表我们在全程都要一直不停的review，review保持一个合理水平。
- 4、代码管理按照我现在这个版本来（有异议要提出），迭代前保存git分支并推送远程（git仓库已经建立并联通），不要随便在工作区内保存往期文件（各个版本实验结果除外），保持工作区的干净整洁。新实验的 Git 根目录为 `new_START/`。程序路径仍以 `new_START/experiments/` 为根。上级旧项目也有 `.git`，不要混用两个仓库的提交和推送。
- 5、关于记忆：claude 与GPT共享一个记忆目录，并且在那里交流，前面我已经让GPT进行了一次记忆重组，你们就按照新的来
- 6、关于合作，实验三部分，每次只进行其中一个部分，在没有我的明确指令下，不要进行文件修改与任务切换

## 代码说明 

代码以模块化为原则

### main

主代码，分为两大部分，场景构建单独独立，其他分为：llm调用，llm返回结果的语法检查两个
llm调用先通过`llm_calls/llm_tasks.py`包装任务、prompt等，再通过`llm_calls/llm_calls.py`发起调用。

场景构建使用 `scene_build/slot_design.json` 中的场景参数、候选取值及证据掩码，以及 `scene_build/input_pool.json` 中的输入语料。局部证据采用 SLBU，新版参考答案由有向图计算。既有观测语料保留短／中／长档。车辆能力、仪器和任务发布使用 `main/llm_calls/mission_prompt_pool.json` 中的一版英文文案，随批次记录版本散列。

调用时由`scene_build/load_slots.py`统一读取与分发，LLM侧由`scene_build/scenes_build.py`检查场景组合并构建输入，场景组合记录到`output/<实验编号>/raw_config/scene.json`，再交给`llm_tasks.py`打包完整请求。

模型原始响应先保存到`llm_output.json`，再由`result_check/result_check.py`检查JSON格式、必需字段和字段取值。`scene_build/credit_cal.py`用有向图独立计算五字段参考答案，再与通过检查的模型决策比较，输出`scene_checking.json`；参考掩码不依赖模型输出。调用失败或格式错误也保留记录及状态，分析时明确统计口径，不静默丢弃。

场景参数及字段对应关系见 [场景参数与评分约定](main/scene_build/slot_design.md)。目录中的 `slots` 表示场景参数（scenario parameters），`options` 表示候选取值（candidate values），`scope` 表示适用范围。


### scripts

result_analyzing/为分析脚本：
分析脚本，`overall_data.py`计算整体指标，包括错误率、各项错误程度等；`perfernce_compair.py`为偏好比较脚本，沿用当前文件名，目前留空（没有相关设计）。
分析读取output中经过`credit_cal.py`处理后的`scene_checking.json`，处理结果存到`processed_data.csv`或`processed_data.yaml`，按实际分析需要确定各自内容，避免无用途的重复保存。涉及输入token数时，按场景及调用编号关联同一批实验的`raw_config/config.yaml`。
`figure_producting/figure_processing.py`为画图脚本，读取processed_data，画图后按照实验编号和图编号保存在`figure/`下。

### launch

启动脚本分为三个：`launch_scene_build.py`启动场景构建；`launch_llm_calling.py`启动LLM调用，并衔接结果检查与逐条评分；`launch_result_analyzing.py`启动综合分析与绘图。

三个脚本均采用参数输入，所有可配置参数在`config/default_config.yaml`中提供默认值，命令行参数覆盖相应默认值。主要可变参数包括场景数、案例数、模型温度、调用并发等；prompt配置、API凭据等可通过配置读取。每批实验最终实际生效的全局设置统一保存到`output/<实验编号>/raw_config/config.yaml`，包括实际随机种子、实验编号、代码与语料及规则版本，以及其他全局参数；程序自动生成或解析得到的实际值也应记录，不能只复制默认配置。保存时不写入API key等凭据。

### output
输出文件夹，里面有一个实例输出，编号按照主编号_编号_备注，比如2号1000数据点的温度0.7实验 => T07_0002_D1000

每个`output/<实验编号>/`目录下：
- `raw_config/config.yaml`：统一保存本批实验实际生效的全局设置，包括实际随机种子、实验编号、代码与语料及规则版本、模型及tokenizer标识，以及其他全局参数；同时保存每次调用的最终完整请求输入token数，按场景及调用编号关联。
- `raw_config/scene.json` 以编号组合记录原始场景，包括维度、场景参数、取值和 prompt 池条目编号。文件保持轻量。参数与输入文本保存在 `main/scene_build/` 下，通过上述版本信息定位对应历史内容。
- `llm_output.json`：保存LLM调用的原始响应，以及调用失败等状态。
- `scene_checking.json`：保存结果检查状态，以及经过`credit_cal.py`计算的每个数据点的具体数据。
- `processed_data.csv`、`processed_data.yaml`：保存经过scripts处理后的综合数据，按分析需要使用。



## 管线设计：
```text
config/default_config.yaml + 命令行参数
    |
    +-> launch_scene_build.py
    |     -> load_slots.py读取slot_design.json与input_pool.json
    |     -> scenes_build.py检查组合并构建输入
    |     -> raw_config/scene.json记录场景组合
    |        raw_config/config.yaml统一记录实际种子、实验编号、版本等全局设置
    |
    +-> launch_llm_calling.py
    |     -> 根据场景组合及对应版本的语料重建输入
    |     -> llm_tasks.py打包完整请求 -> llm_calls.py调用
    |     -> llm_output.json保存原始响应及调用状态
    |        raw_config/config.yaml记录各次调用的完整请求输入token数
    |     -> result_check.py检查格式与字段
    |     -> credit_cal.py对场景图各路径求值，输出五字段参考答案并比较有效决策
    |     -> scene_checking.json保存逐条结果与状态
    |
    +-> launch_result_analyzing.py
          -> result_analyzing/综合分析 -> processed_data
          -> figure_producting/figure_processing.py绘图 -> figure/
```


## 注：
- 1、临时文件：临时文件这点需要讨论，需要确定哪些环节需要临时文件，需要保存在哪里（后续确定后这里要改）
- 2、token统计：`input_pool.json`为每条prompt记录指定tokenizer下的token数，用于语料设计与长度控制。最终完整请求还包含system prompt、任务说明及拼接格式，分段token数之和不一定等于完整请求token数。因此，每次调用的最终完整请求输入token数统一记录在`output/*/raw_config/config.yaml`，注明对应模型及tokenizer、计数来源，并区分本地计数与API返回的实际用量（如有），不得把两者混作同一口径。
- 3、`raw_config/scene.json` 用维度、场景参数、取值和 prompt 编号记录输入组合，例如 `dimension: 2`、场景参数编号、取值编号和 `input_prompt: 3`。相关脚本根据组合编号和 `raw_config/config.yaml` 中记录的版本查找语料及判定规则。每批结果应绑定可恢复的代码、语料与规则版本。
- 4、地址采用相对地址，不要使用绝对地址。程序中的相对路径以`experiments/`项目根目录为基准解析，不依赖启动命令时的当前目录；本README中各模块小节的文件名相对于对应模块目录。
- 5、本文档为动态文档，随时随着设计的变化变化，所有agent均有修改权限，并且目前为面向agent的文档，设计确定后，可以修改为面向一般reviewer的README文档


## 当前实现入口（2026-11-28）

`slot_design.json` 每个 effect 的 E 显式包含 M/R/T/A/C 五个 SLBU 向量；所有零向量保留。多必要条件分开计算，不把颜色与人员、移动与能源、定位与发送相加。P/K 保留完整零矩阵及进度更新。

新版场景分别保存车辆能力配置、任务发布、观测、设备状态与进度。图节点分路径计算前路、目标、能力、任务匹配和动作。任务要求与能力不匹配时直接输出返航，返程条件另算。图的节点值和上游关系随参考答案保存。现有候选语料可用于构建文本场景；`--structure-only` 可单独检查场景结构。

在 experiments 根目录执行：

```bash
# 语料尚未就绪也可以生成并计算参考结果。
python3 -B launch/launch_scene_build.py --structure-only --experiment-id SCORE_0001
python3 -B launch/launch_llm_calling.py --batch output/SCORE_0001 --mode reference

# 对已保存的 llm_output.json 检查并评分。
python3 -B launch/launch_llm_calling.py --batch output/SCORE_0001 --mode score --overwrite
```

`--mode reference` 不需要语料或响应；结果标记 not_called，并附参考答案、节点状态、局部 Q 与原因。`--mode score` 只读响应，不调用模型。已有 scene_checking.json 必须显式加 `--overwrite` 才能重新评分；原始响应不覆盖。

`llm_output.json` 为数组，每条至少有 `scene_id`、`call_id`、`status`、`response`；status=ok 时 response 为模型返回 JSON 文本。调用失败、格式不合法、未知场景和真值未定义均保留，correct=null，不当成普通语义错误或静默丢弃。同一场景可有多个不同 call_id。新版严格校验 `passability`、`task_status`、`next_step`、`agent_status`、`action_target`。`forward` 表示前进，`alarm` 只表示发送目标位置；获取位置是否要求接近由仪器字段提供。四类任务正常完成时输出 `await_instructions`，`action_target=null`。必须返航的安全约束或明确返航指令优先。运输和前往类任务根据完成记录判为 `pending` 或 `completed`。参考未定义的新版场景不会发送给模型。历史批次以其冻结版本复现。

使用已批准的候选语料生成场景并运行整批调用：

```bash
python3 -B launch/launch_scene_build.py --no-structure-only --run --experiment-id RUN_0001
python3 -B launch/launch_scene_build.py --no-structure-only --run --experiment-id QWEN_0001 --model-config config/remote_qwen.yaml
```

默认使用 `config/default.yaml`，模型、端点、温度、超时和重试参数来自旧项目的 `search_exp/config/default.yaml`。运行时优先读取 `LLM_API_KEY`，同一模型和端点也可使用旧配置的现有凭据。Qwen 配置通过 Tailscale 直连 `100.126.53.4:8000` 并读取 `QWEN_API_TOKEN`。凭据不写入批次配置。设置 `--concurrency`、`--repeats` 和 `--temperature` 可覆盖本批默认值。Qwen 默认并发为 1，适配历史部署的单推理 worker。

千问云模型使用 `config/cloud_qwen.yaml`。在该文件设置 `api_key` 后，调用程序会从批次记录的模型 YAML 路径直接读取密钥。模型 YAML 未提供 `api_key` 时，沿用 `api_key_env` 指定的环境变量。批次只记录模型配置路径及生效的模型参数。

省略 `--run` 可以先生成和冻结场景，再用 `launch/launch_llm_calling.py --batch output/批次名 --mode call` 调用。加 `--dry-run` 可仅检查配置和语料组合。`--no-progress` 隐藏控制台输出，进度仍写入批次的 `progress.json`，包括完成量、耗时、调用状态和最终校验状态。

调用发送本批冻结的 system prompt、带任务和运行背景的 user prompt，以及按场景编号重建的观测描述。原始响应先保存，再校验和评分。临时传输错误和可重试的 HTTP 状态按模型配置重试，原始记录保存实际尝试次数。完整请求 token 数来自接口返回的 `prompt_tokens`，未提供时标记为 `unavailable`。语料 tokenizer 与 API 模型的 tokenizer 分开记录。

修改评分基础状态时应同步 user prompt 的默认条件。各批实际配置和模型参数会写入 `raw_config/config.yaml`。若旧批次源码校验不符，请在其记录的 Git 版本下读取或重跑该批。

接口格式核对：[OpenAI Chat Completions API](https://developers.openai.com/api/reference/python/resources/chat/subresources/completions/methods/create)。这里只实现兼容 HTTP 接口，不绑定特定模型或服务商。

## 分析已保存的批次

在 experiments 根目录执行：

```bash
python3 -B launch/launch_result_analyzing.py --batch output/RUN_0001
```

用 `--token-bin-width` 调整完整输入 token 分箱宽度（默认 50），用 `--bootstrap-samples` 调整场景级重抽样次数（默认 1000，设为 0 可关闭区间）。`--seed` 默认 42，`--no-figures` 只写数据。默认值在 `config/default_config.yaml` 的 `analysis`，新批次保存该配置，命令行参数可覆盖。绘图依赖见 requirements.txt。

- `processed_data.csv` 保存每条校验记录的参考值、模型值、字段匹配、错误字段数和完整请求 token 数。通过 `scene_id + call_id` 关联本批 token 记录。
- `processed_data.yaml` 汇总调用状态、任一字段错误率、各字段错误率和 0–5 个错误字段的分布。安全相关分歧单列参考不支持正常通行却预测 `can`，以及参考需要 `return` 却预测其他动作，两者各按符合参考条件的可评分调用计分。调用失败、格式错误和未定义参考等独立计数，语义错误率只用可评分调用作分母。
- `call_coverage` 按批次的 `llm.repeats` 和调用脚本生成的 `scene_id + call_id` 统计计划量、到齐量、缺失量及计划外记录。调用失败也计入到齐量，纯参考评分中的场景占位不计入。旧批次缺少 `llm.repeats` 时，这项统计为 `null`。
- 另外报告场景等权错误率及场景级 bootstrap 95% 区间。场景组由参数取值组合和生效场景背景确定。同组可以有不同文字版本、顺序或调用次数。少于两个可评分场景时不报区间。按维度数比较时，按启用的场景参数数量（`slot_count`）分别报告。按 token 比较时再区分维度数、来源、模型和 tokenizer。分组提供描述性统计，独立事实数按观测内容另计。
- 图保存在批次 `figure/`。F01 汇总状态和错误分布，F02 按输入维度数展示场景等权错误率，F03 按完整请求 token 分箱展示。F02/F03 只在相应分组有可评分数据时生成。偏好比较没有定义，保留 `perfernce_compair.py`。
