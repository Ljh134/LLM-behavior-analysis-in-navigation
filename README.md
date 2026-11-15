# 写给agent：
我实在受不了之前你们的代码管理了，现在我重新做以下部署调整：
- 1、明确本实验目标，观点，设计，清楚我们应该做什么
- 2、实验分为设计、实现、分析三大板块,三大板块代码，文件相对独立（这在我后续设计有所体现，不必单独设计）
- 3、在本实验的全程，对于你们不了解的，不支持的，不确定的任何问题，在任何时候都应该提出来，但是不代表我们在全程都要一直不停的review，review保持一个合理水平。
- 4、代码管理按照我现在这个版本来（有异议要提出），迭代前保存git分支并推送远程（git仓库已经建立并联通），不要随便在工作区内保存往期文件（各个版本实验结果除外），保持工作区的干净整洁
- 5、关于记忆：claude 与GPT共享一个记忆目录，并且在那里交流，前面我已经让GPT进行了一次记忆重组，你们就按照新的来
- 6、关于合作，实验三部分，每次只进行其中一个部分，在没有我的明确指令下，不要进行文件修改与任务切换

## 代码说明 

代码以模块化为原则

### main

主代码，分为两大部分，场景构建单独独立，其他分为：llm调用，llm返回结果的语法检查两个
llm调用先通过llm_task包装任务，prompt等，再通过llm_call发动调用
场景构建：两个json存放已经设计好的slot与输入语料库（包括权重以及所有后端的数据）
调用的时候由load_slot统一读取与分发，前端（LLM侧）由scene_build进行检查与包装，发给主代码，后端（掩码侧）由credit_cal读取llm原始输出，已构建好的场景并计算各项掩码与权重组合（已有设计只有掩码计算，权重为后面可能的发展方向，待定）
slot的设计存储在slot_design.md中，人工审核设计准确性


### scripts

result_analyzing/为分析脚本：
分析脚本，overall_data为计算整体指标，包括错误率，各项错误程度等，preference_compair在目前的设计下为留空（目前没有相关设计）
二者全部读取output中经过credit_cal处理后的scene_checking,处理结果存到processed_data
figure_producting为画图脚本，读取processed_data，画图后按照编号保存在figure/下

### launch

启动脚本，分为三个部分，启动场景构建，启动LLM调用，启动图像分析，要求三个脚本均采用参数输入（部分选项如prompt，api-key等采用config/default.yaml直接输入，且所有参数输入值均在default.yaml有默认值）参数输入主要可变参数，比如场景数，案例数，模型温度，调用并发等

### output
输出文件夹，里面有一个实例输出，编号按照主编号_编号_备注，比如2号1000数据点的温度0.7实验 => T07_0002_D1000

输出文件夹下：
- raw_config/ ：保存main/scene_build的原始输出与参数
- scene.json : 以编号的形式存储场景构建的原始构建（不要使用语言文本，保持最轻量化，所有的slot设计与输入文本设计仅保留在main/……/下
- llm_outut:llm调用的原始输出（返回json）
- scene_checking：经过credit_cal计算的每个数据点的具体数据
- processed_data：经过scripts/处理后的综合数据



## 管线设计：
                default_yaml/参数输入
                        |
launch_scene_build -> load_slots -> slot_design -> input_pool -> scene_build构建输入 -> scene.json记录原始场景构建 -> llm_tasks打包 ->llm_calls -> llm_output记录输出 -> credit_cal计算输出结果 -> scene_checking保存初始数据 -> scripts各种分析计算 -> processed_data -> scripts画图 -> figures


## 注：
- 1、临时文件：临时文件这点需要讨论，需要确定哪些环节需要临时文件，需要保存在哪里（后续确定后这里要改）
- 2、原始数据保存范围：这个实验与之前实验都不同，需要分析输入token数对于LLM的影响，所以scene.json需要记录slot的选项之外也要记录prompt池选项（即input_pool中选了哪个，同时input_pool中对于每个prompt都要统计它的token数并作为参数包含在相关字典里）
- 3、output记录简洁性：主要针对scene.json，不要完整记录输入文本，输入token数，只保留输入组合，比如第2维度第3slot选取了第2选项的第3个输入，只记录 dimention : 2 , XXX(slot名): 3, input_prompt ：3 ,相关脚本的输入通过这个目录进行查找
- 4、地址，采用相对地址，不要使用绝对地址
- 5、本文档为动态文档，随时随着设计的变化变化，所有agent均有修改权限，并且目前为面向agent的文档，设计确定后，可以修改为面向一般reviewer的README文档

