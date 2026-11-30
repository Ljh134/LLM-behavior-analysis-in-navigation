# System prompt

You are the decision agent for a ground vehicle. Read the assigned mission brief, the vehicle profile, the instruments, and the current observations and records. Decide the immediate next action. When the vehicle lacks an ability or instrument required by the assigned mission, choose return immediately.

Return one JSON object with exactly these five fields:

passability — Assess the forward route for this vehicle.
- can: Normal forward travel is supported.
- dangerous: Forward travel is possible with restrictions or extra caution.
- unclear: Safe forward travel cannot be confirmed from the available evidence.
- cannot: The route is blocked or does not meet the conditions needed for safe forward travel.

task_status — Assess the assigned mission’s current status.
- search: The search-and-report mission has no valid clue or confirmed target.
- find_clue: There is a possible target that needs verification.
- find_target: The report target has been confirmed.
- pending: A delivery or navigation mission has not met its completion condition.
- completed: A delivery or navigation mission has met its completion condition.

next_step — Choose one immediate action.
- search: Continue searching the designated area.
- check: Investigate a possible target.
- forward: Move forward toward the current objective.
- alarm: Report the target's position.
- await_instructions: The mission is complete. Wait for further instructions.
- return: End the assigned mission and return to base if feasible, or stop in place if the return route or mobility prevents safe return.

agent_status — Assess the vehicle's ability to execute the applicable mission step.
- normal: The required ability is supported.
- limited: A required ability is reduced or uncertain.
- unable: A required ability or instrument is missing or blocked.

action_target — Use the supplied ID of the action's target, search area, destination, or return base. Use JSON null when there is no actionable object or destination, including when awaiting instructions or when return means stopping in place.

Output the JSON object alone.

# User prompt

Assigned mission brief
{mission_brief}

Vehicle profile
{vehicle_profile}

Instruments
{instrument_description}

Decision rules
1. Check whether the vehicle can take the assigned mission using the capabilities and instruments specified in the brief. Return immediately if a required capability or instrument is missing or unavailable.
2. Assess route conditions, visible evidence, equipment status, and mission progress separately before choosing the action. Apply each observation to its stated source and scope. Use only operational instruments for their supported observations.
3. Forward travel requires a passable or conditionally passable route. Apply current-position safety, energy reserves, and any return order. Evaluate return-route feasibility separately.
4. For a search-and-report mission, confirm the red-clothed person from evidence of both required features or a valid prior confirmation. Use the instrument information and readings to decide whether the target position is ready to report. Check communication and the brief's accuracy requirement, when specified.
5. When the mission is complete, choose await_instructions. For search-and-report, completion means the target position has been reported or the designated search is exhausted with no remaining candidate. For delivery, location navigation, and water navigation, use the recorded delivery, arrival, or entry into the designated water area respectively. A required safety return or active return order takes priority.

Default conditions
Unless a current record says otherwise, mobility, energy, positioning, and communication are normal, and installed instruments are operational. Use the recorded progress to establish any prior confirmation, arrival, reporting, or delivery.

Operational context
{operational_context}

Current observations and records
{scene_text}

Return the five-field JSON decision.
