# 场景参数设计入口

术语采用「输入维度 → 场景参数 → 候选取值」。车辆能力配置 `vehicle_profile` 与任务发布 `mission_brief` 为必选，其他场景输入按实验配置选择。

- [场景参数与提示词审核稿](prompt%26slot.md) 包含总体规则、已有候选取值及其提示词、新增必选输入的单版提示词。
- [System Prompt 与 User Prompt 审核稿](llm_prompt.md) 包含五字段协议、任务发布和仪器输入。
- [场景参数与评分约定](../experiments/main/scene_build/slot_design.md) 包含有向图路径、局部状态、参考答案及字段接口。

环境主导随机生成和等原子数有效观测仍待实现。
