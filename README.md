# 写给agent：
我实在受不了之前你们的代码管理了，现在我重新做以下部署调整：
- 1、明确本实验目标，观点，设计，清楚我们应该做什么
- 2、实验分为设计、实现、分析三大板块,三大板块代码，文件相对独立（这在我后续设计有所体现，不必单独设计）
- 3、在本实验的全程，对于你们不了解的，不支持的，不确定的任何问题，在任何时候都应该提出来，但是不代表我们在全程都要一直不停的review，review保持一个合理水平。
- 4、代码管理按照我现在这个版本来（有异议要提出），迭代前保存git分支并推送远程（git仓库已经建立并联通），不要随便在工作区内保存往期文件（各个版本实验结果除外），保持工作区的干净整洁。新实验的Git操作统一在`new_START/experiments/`独立仓库中执行；上级旧项目也有`.git`，且当前指向同一远程地址，不要混用两个仓库的提交和推送。
- 5、关于记忆：claude 与GPT共享一个记忆目录，并且在那里交流，前面我已经让GPT进行了一次记忆重组，你们就按照新的来
- 6、关于合作，实验三部分，每次只进行其中一个部分，在没有我的明确指令下，不要进行文件修改与任务切换

## 代码说明 

代码以模块化为原则

### main

主代码，分为两大部分，场景构建单独独立，其他分为：llm调用，llm返回结果的语法检查两个
llm调用先通过`llm_calls/llm_tasks.py`包装任务、prompt等，再通过`llm_calls/llm_calls.py`发起调用。

场景构建：`scene_build/slREADME.mdot_design.json`与`scene_build/input_pool.json`分别存放已经设计好的slot与输入语料库，以及掩码等后端数据。当前只设计掩码计算，权重组合为后续可能的发展方向，尚未确定。

调用时由`scene_build/load_slots.py`统一读取与分发，LLM侧由`scene_build/scenes_build.py`检查场景组合并构建输入，场景组合记录到`output/<实验编号>/raw_config/scene.json`，再交给`llm_tasks.py`打包完整请求。

模型原始响应先保存到`llm_outpREADME.mdut.json`，再由`result_check/result_check.py`检查JSON格式、必需字段和字段取值。`scene_build/credit_cal.py`根据场景及判定规则独立计算参考掩码，再与通过检查的模型决策比较，输出`scene_checking.json`；参考掩码不依赖模型输出。调用失败或格式错误也保留记录及状态，分析时明确统计口径，不静默丢弃。

slot的设计说明存储在`scene_build/slot_design.md`中，人工审核设计准确性。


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
- `raw_config/scene.json`：以编号组合记录原始场景，包括维度、slot、选项及prompt池条目编号。保持轻量，不重复保存输入文本或输入token数；slot与输入文本仅保留在`main/scene_build/`下，并通过上述版本信息定位对应历史内容。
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
    |     -> credit_cal.py根据场景规则计算参考掩码并比较有效决策
    |     -> scene_checking.json保存逐条结果与状态
    |
    +-> launch_result_analyzing.py
          -> result_analyzing/综合分析 -> processed_data
          -> figure_producting/figure_processing.py绘图 -> figure/
```


## 注：
- 1、临时文件：临时文件这点需要讨论，需要确定哪些环节需要临时文件，需要保存在哪里（后续确定后这里要改）
- 2、token统计：`input_pool.json`为每条prompt记录指定tokenizer下的token数，用于语料设计与长度控制。最终完整请求还包含system prompt、任务说明及拼接格式，分段token数之和不一定等于完整请求token数。因此，每次调用的最终完整请求输入token数统一记录在`output/*/raw_config/config.yaml`，注明对应模型及tokenizer、计数来源，并区分本地计数与API返回的实际用量（如有），不得把两者混作同一口径。
- 3、output记录简洁性：主要针对`raw_config/scene.json`，不完整记录输入文本或输入token数，只保留输入组合，例如`dimension: 2`、slot编号、选项编号和`input_prompt: 3`。相关脚本根据组合编号和`raw_config/config.yaml`记录的版本查找语料及判定规则，不直接套用后来修改的当前版本。每批结果应绑定可恢复的代码、语料与规则版本，不能仅保存会随编辑变化的编号。
- 4、地址采用相对地址，不要使用绝对地址。程序中的相对路径以`experiments/`项目根目录为基准解析，不依赖启动命令时的当前目录；本README中各模块小节的文件名相对于对应模块目录。
- 5、本文档为动态文档，随时随着设计的变化变化，所有agent均有修改权限，并且目前为面向agent的文档，设计确定后，可以修改为面向一般reviewer的README文档
