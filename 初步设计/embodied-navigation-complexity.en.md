# Effects of Physical Information Complexity on Decision-Making in Embodied Navigation

## 1. Introduction

### 1.1 Physical judgments based on multiple sources of information

Embodied navigation requires decisions based on complex information about the physical environment. Target visibility depends on obstacles, the target's shape, and the agent's sensing capabilities. The traversability of the forward route depends on factors such as route width, obstacles, and the agent's size and shape. A large language model (LLM) must account for both the individual observations and their relationships.

### 1.2 Input dependencies and evidential roles

Decisions in real-world scenes often draw on several input dimensions. To assess traversability, for example, an LLM must consider the ground surface, obstacles, and visibility. Visibility affects the reliability of terrain and obstacle observations within the affected area. The implications of the terrain also depend on the agent's current mobility.

Individual observations can support or undermine the same traversability judgment. Limited visibility can reduce confidence in the relevant observations and increase uncertainty about the judgment. Input complexity in embodied navigation thus depends on the relationships among input dimensions and on the role of each observation in the decision.

## 2. Core hypothesis

### 2.1 Input complexity and LLM decision-making

Hardware and processing-time constraints limit the compute available for LLM decision-making in embodied navigation. We hypothesize that more complex inputs increase the probability of an incorrect or unsafe decision.

### 2.2 Input complexity

We distinguish two aspects of input complexity.

- Text load is measured by the number of input tokens.
- Dimensional complexity is measured by the number of input dimensions represented when the number of observation descriptions is held constant. We also distinguish whether each observation supports the judgment under consideration.

## 3. Research objective and questions

We investigate how the complexity of information about environmental constraints affects LLM failures in embodied navigation. We aim to construct a controlled benchmark that identifies conditions under which models make errors and examines whether those errors involve information selection, application of constraints, or integration of relationships among observations.

The study asks whether input complexity affects decision accuracy, how the composition and dependencies of the input dimensions affect the error rate, and whether these effects persist after accounting for text load.

## 4. Methods and experimental design

### 4.1 Compositional scenarios and reference decisions

We construct navigation scenarios by combining values of scenario parameters. Each value has a predefined set of evidence masks. The simulator applies predefined rules to the masks to compute a reference decision. Each value also has several natural-language descriptions of different token lengths that convey the same decision-relevant observation. The simulator combines the selected descriptions, submits them to the LLM, and compares its output with the reference decision to estimate error rates under different input conditions.

### 4.2 Scenario design

We group scenario inputs into six dimensions based on the information needed to assess traversability, confirm the target, and select an action in an outdoor search-and-rescue mission. Each dimension contains scenario parameters, each with predefined candidate values. To generate a concrete scenario, the simulator chooses one value for each included parameter and combines those values. For example, terrain is an input dimension, ground-surface condition is a scenario parameter, and firm ground is a candidate value. This approach follows the use of parameter-value combinations to generate concrete scenarios in simulation research. [Menzel et al., 2019](https://arxiv.org/abs/1905.03989)

#### 4.2.1 Agent and mission

The agent is an omnidirectional off-road ground vehicle capable of traversing gentle slopes, grass, gravel, shallow water, and small obstacles up to 50 cm high, such as rocks and stumps. Its mission is to search outdoors for a missing person wearing red clothing, reach the confirmed target, and transmit the person's coordinates.

#### 4.2.2 Input dimensions

- **Terrain** describes the ground ahead, such as riverbanks, gravel, grass, and cliffs.
- **Obstacles** include rocks, stumps, puddles, dense shrubs, and pools. Observations describe their presence and condition.
- **Visibility** describes visual observation conditions, such as good lighting or dense fog in which only outlines are visible.
- **Target cues** include a bright red spot, discarded red clothing, or observations of an area where no candidate target is visible.
- **Task status and requirements** include whether an area has already been searched and whether another agent is assisting ahead.
- **Agent state** describes the vehicle's condition, such as a low battery or damage to a tire that reduces speed.

## 5. Evaluation design

### 5.1 Experimental variables

To study text load, we hold the observed facts fixed and vary the token length of their descriptions. We then evaluate how accurately the LLM interprets and integrates those observations.

To study dimensional complexity, we hold the number of description blocks constant and keep text load comparable while varying the number and composition of the dimensions they cover. We then compare decision error rates.

### 5.2 Structured outputs

The current evaluation uses four fields. These are forward-route traversability (`passability`), target search and confirmation status (`task_status`), next action (`next_step`), and the agent's ability to carry out the current stage of the mission (`agent_status`). The earlier design also included an optional action-target field (`action_target`).

Forward-route traversability describes whether the vehicle can safely traverse the route segment given its current state, the route conditions, and the reliability of the observations. The evaluation uses `can` for normal passage, `dangerous` for restricted or hazardous passage, `unclear` for insufficient evidence, and `cannot` when safe passage is unavailable. Treating traversability as a property that depends on both the route and the vehicle is consistent with usage in ground-robot navigation research. [Yoo et al., 2024](https://doi.org/10.1109/LRA.2024.3387042)

### 5.3 Metrics and reliability

The primary metric is the decision error rate across input conditions. Paired scenarios provide a supplementary measure of whether the model responds correctly when a change to the input should alter the answer and preserves the correct answer when it should remain the same. A large sample helps reduce sampling variability, and the analysis focuses on trends across conditions. Alternative phrasings, repeated calls, and multiple variants of the same scene remain linked to their source scenario in the analysis. We report the number of scenarios and uncertainty in the estimates. Varying scenario structures and phrasings can help determine whether the results depend on a small set of templates.

## 6. Potential contribution

The study examines the effects of text load and dimensional complexity on LLM judgments. An interpretable scenario construction and evaluation method can help identify when dimensional effects arise and assess their relationship to the model's ability to distinguish the roles of individual observations.
