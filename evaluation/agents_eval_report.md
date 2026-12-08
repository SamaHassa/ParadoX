# PARADOX X: agent evaluation

Material **MAT-009**, strategy **balanced**, 1 decision(s) evaluated (saved decision, no LLM calls).

All plans are scored by the same Python ruler (`shared/scoring.py`). Rule baselines get the same supplier order as the agents, so only the stock split differs.

## 1. Plan quality (first decision)

| plan | penalty_usd | late_orders | unserved_orders | lost_profit_usd | supplier_cost_usd | safety_stock_ok | score_balanced | score_customer_first | score_profit_first |
|---|---|---|---|---|---|---|---|---|---|
| inventory_plan | 131,700 | 13 | 3 | 234,200 | 143,400 | True | 0.9818 | 0.9927 | 0.9708 |
| production_plan | 121,300 | 5 | 3 | 248,500 | 143,400 | True | 0.9605 | 0.9368 | 0.9842 |
| finance_plan | 80,700 | 13 | 4 | 131,250 | 143,400 | True | 0.6568 | 0.6304 | 0.6832 |
| optimizer_plan | 55,400 | 7 | 3 | 180,999 | 143,400 | True | 0.6242 | 0.5021 | 0.7463 |
| fcfs_rule | 104,700 | 8 | 3 | 234,200 | 143,400 | True | 0.8792 | 0.8287 | 0.9298 |
| earliest_due_rule | 99,700 | 6 | 3 | 234,200 | 143,400 | True | 0.8603 | 0.7983 | 0.9222 |

| Agent plan | Penalty cut vs FCFS | Beats FCFS | Beats earliest-due rule | Gap to optimizer (balanced) |
|---|---|---|---|---|
| inventory_plan | -25.8% | False | False | 0.3576 |
| production_plan | -15.9% | False | False | 0.3363 |
| finance_plan | 22.9% | True | True | 0.0326 |
| optimizer_plan | 47.1% | True | True | 0.0 |

Winner per strategy: balanced → optimizer_plan, customer_first → optimizer_plan, profit_first → finance_plan

## 2. Role fidelity

- inventory: keeps safety stock: **100% (1/1)**
- production: fewest late orders among agent plans: **100% (1/1)**
- finance: least lost profit among agent plans: **100% (1/1)**
- all agents: never above usable stock: **100% (1/1)**

## 3. Supplier agent vs alternatives (optimizer split, balanced weights)

| option | qty | expected_good_units | min_reliability | penalty_usd | supplier_cost_usd | score_balanced |
|---|---|---|---|---|---|---|
| supplier_agent_order | 10,200 | 8,894 | 0.85 | 55,400 | 143,400 | 0.5409 |
| no_new_order | 0 | 0 | None | 148,400 | 0 | 1.0 |
| all_fastest (ChipRush) | 10,200 | 7,140 | 0.7 | 42,900 | 195,840 | 0.556 |
| all_cheapest (SiliconOne) | 10,200 | 9,384 | 0.92 | 90,400 | 122,400 | 0.6359 |

Supplier agent's order is the best option: **100% (1/1)**. Note: the scorer assumes full delivery; reliability is shown as expected good units.

## 4. Negotiation (Round 2 votes)

| voter | voted | best_for_own_goal | own_goal_vote | same_as_winner | objection |
|---|---|---|---|---|---|
| inventory | production_plan | production_plan | True | False | False |
| supplier | optimizer_plan | optimizer_plan | True | True | False |
| production | production_plan | production_plan | True | False | False |
| finance | finance_plan | finance_plan | True | False | False |

- Votes that follow the voter's own goal: **100% (4/4)**
- Votes equal to the final winner (copying risk): **25% (1/4)**
- Votes with an objection: **0% (0/4)**

## 5. Reliability

Saved decision: 5 valid positions (finance, inventory, optimizer, production, supplier), 0 errors logged. Run with `--runs N` to measure validity, retries and stability across live runs.
