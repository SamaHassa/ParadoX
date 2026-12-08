# PARADOX X: Agentic AI for Supply-Chain Recovery

> When one part runs short, a team of AI agents plans the recovery, and a human makes the final call.

PARADOX X is a multi-agent decision system for manufacturers. Take a semiconductor chip that every product needs. When it runs short, PARADOX X does six things:

- It **detects** the shortage.
- It **maps** every product and customer order the shortage hits.
- It lets **four AI agents with conflicting goals** negotiate a recovery plan, with a mathematical optimizer as a fifth voice.
- It **scores every plan with the same deterministic rules**.
- It sends the best plan to a **human manager** to approve, modify or reject.
- When something changes later, it **re-plans by itself**.

Built for **AI Hackathon 2026: AI for Sustainable Innovation**, Track 2 (Agentic AI & Autonomous Intelligent Systems).

**Core rule: the LLM decides, Python calculates.** The agents reason, argue and explain. Code computes and checks every number they use.

---

## What it does

| Step | What happens | Where in the code |
|---|---|---|
| 1. Detect | The shortage monitor flags each material as CRITICAL, WARNING or NORMAL from stock, safety stock, open demand and incoming shipments. | `engine/shortage_monitor.py` |
| 2. Map impact | A NetworkX dependency graph (30 nodes, 168 edges) links materials to the products that use them. | `engine/build_dependency_graph.py`, `engine/impact_analysis.py` |
| 3. Propose (round 1) | Four CrewAI agents each propose a plan using their own Python tools, and OR-Tools CP-SAT adds a fifth plan. | `agents/*.py`, `engine/optimizer.py` |
| 4. Score | Every plan goes through the same scorer: penalties, late and unserved orders, lost profit, supplier cost and safety stock. Plans are ranked by strategy weights. | `shared/scoring.py`, `agents/orchestrator.py` |
| 5. Negotiate (round 2) | Each agent sees the raw scores, then votes and objects from its own goal. Votes break near-ties, and objections become warnings. | `agents/orchestrator.py` |
| 6. Human review | The Decision Package shows the chosen plan, the alternatives, the full agent conversation and the warnings. The manager approves, modifies or rejects it, and an audit log records each action. | `backend/app/api/v1/endpoints/decisions.py` |
| 7. Re-plan | An event (supplier delay, rush order, quality reject, outage) re-opens the meeting automatically and shows the plan before and after. | `agents/replanner.py`, `shared/events.py` |

### The four agents

| Agent | Main goal | Limit it guards | Model (Groq) |
|---|---|---|---|
| Inventory | Serve due dates from usable stock | Never touch safety stock | `openai/gpt-oss-120b` |
| Supplier | Close the gap fast | Never bet everything on one unreliable supplier | `qwen/qwen3.8-27b` |
| Production | Least-slack-first scheduling | Penalty of waiting for each incoming shipment | `openai/gpt-oss-120b` |
| Finance | Profit per chip | Real cost per good chip | `qwen/qwen3.8-27b` |
| Formatter and voters | Turn answers into validated JSON, and cast votes | Pydantic schema, 2 automatic retries | `openai/gpt-oss-20b` |

### Alerts → agents

The Overview page shows a shortage alert banner. **Start recovery** opens the Decisions page and starts the agents' meeting for that material straight away. The alert is the first message of the meeting (`alert_monitor`), and it is saved in the decision as `trigger_alert`, so the manager can see why the agents started.

---

## Demo scenario (synthetic data)

A Xiaomi-style factory runs short of semiconductor chips (`MAT-009`). All 18 products use this chip.

| | Chips |
|---|---|
| Stock on hand | 22,000 (4,200 of it is safety stock, so 17,800 are usable) |
| Open demand (20 orders) | 52,200 |
| Incoming shipments | 20,000 |
| **Still missing with safety stock protected** | **14,400** (CRITICAL alert) |

Result with the balanced strategy:
- The optimizer-based plan is chosen, with a penalty of $55,400, 7 late orders and $143,400 in supplier cost.
- The Supplier agent orders from NanoFab (7,000) and SiliconOne (3,200), and avoids the unreliable ChipRush.
- When SiliconOne is delayed 4 days (event `EVT-02`), the system re-plans and the expected penalty rises to $111,400.

**AI plan compared with first-come-first-served** (30-day production simulation, `python -m evaluation.plan_vs_fcfs`):

| Metric | FCFS baseline | PARADOX X plan |
|---|---|---|
| Late-delivery penalties | $1,320,000 | $344,600 |
| Total economic cost (incl. supplier cost) | $1,887,980 | $621,670 (−67%) |
| Units fulfilled | 61.1% | 89.4% |
| Unfinished orders | 15 / 20 | 5 / 20 |

**Agent evaluation** (`python -m evaluation.agents_eval`, report in `evaluation/agents_eval_report.md`). It scores every agent's plan against two rule baselines (first-come-first-served and earliest-due-date) and the optimizer. It also checks role fidelity, tests the Supplier agent against simple alternatives, and checks whether the votes follow each agent's own goal. Results on the saved run:
- **Role fidelity is 4/4:**
  - Inventory keeps safety stock.
  - Production has the fewest late orders.
  - Finance loses the least profit.
  - No agent allocates more than the usable stock.
- **The Supplier agent's order beats the alternatives** (balanced score 0.54):
  - ordering nothing: 1.00
  - all from the fastest supplier: 0.56
  - all from the cheapest supplier: 0.64
- **Votes:** 4 of 4 follow the voter's own goal, and only 1 of 4 matches the final winner, so the voters do not just copy it.
- **No single agent wins alone.** The Inventory and Production plans are worse than the simple rules on penalties, because each one optimizes only its own goal. The plan that wins (optimizer + Supplier agent) cuts penalties by 47% compared with first-come-first-served. That is why the system combines the agents' plans, scores them and lets them negotiate.
- `--runs N` runs N live negotiations and adds:
  - how often agents produce valid plans
  - how often the Formatter succeeds on the first try
  - whether the same plan is chosen in every run

---

## Architecture

```
data/PARADOX_X_Factory_Data.xlsx
        │
        ├── engine/ ── dependency graph · crisis detection · OR-Tools optimizer
        │
        ├── shared/ ── data loader · agent tools · scoring ruler · schemas · conversation log · events
        │
        ├── agents/ ── Inventory · Supplier · Production · Finance → orchestrator (2 rounds) → replanner
        │
        └── backend/ (FastAPI) ── /api/v1/*  +  serves frontend/ at /ui/
                                      │
                               frontend/ (HTML/CSS/JS dashboard)
                               Overview · Dependency graph · Inventory · Decisions · Audit log
```

## Tech stack

Python · CrewAI · Groq API (gpt-oss-120b, qwen3.8-27b, gpt-oss-20b) · Pydantic · Google OR-Tools (CP-SAT) · NetworkX · pandas / openpyxl · FastAPI · HTML/CSS/JavaScript

---

## Run it locally

**1. Install** (Python 3.11 or newer)
```bash
git clone https://github.com/SamaHassa/ParadoX.git
cd ParadoX
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

**2. Add your Groq key.** Copy `.env.example` to `.env` and set `GROQ_API_KEY`. Never commit `.env`.

**3. Start the app**
```bash
cd backend
uvicorn app.main:app --reload --port 8000
```
- Dashboard: http://localhost:8000/ui/index.html
- API docs: http://localhost:8000/docs

**4. Or run the agents from the terminal** (from the repo root)
```bash
python -m agents.orchestrator                 # full live negotiation for MAT-009
python -m agents.orchestrator --from-alert    # let the shortage monitor pick the material
python -m agents.orchestrator --reuse         # reuse cached round-1 proposals (saves LLM quota)
python -m agents.replanner --timeline --fast  # replay the 8 events, re-scoring old proposals
```

**5. Evaluate the agents**
```bash
python -m evaluation.agents_eval            # agents: offline, on the saved decision (no LLM calls)
python -m evaluation.agents_eval --runs 3   # agents: 3 live negotiations (validity, retries, stability)
python -m evaluation.plan_vs_fcfs           # chosen plan vs first-come-first-served (30-day simulation)
python -m evaluation.optimizer_strategies   # the 3 OR-Tools strategies side by side
```

**6. Tests**
```bash
cd backend
python -m pytest -q
```

> A full live run calls the LLM about a dozen times and takes a few minutes. On the free Groq tier, use `--reuse` (or "Load saved decision" in the dashboard) during demos.

## Main API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Health check |
| GET | `/api/v1/alerts/` | Shortage alerts for every material, worst first |
| POST | `/api/v1/alerts/{material_id}/start-recovery` | Alert → agents: run the negotiation with the alert attached |
| GET | `/api/v1/graph/`, `/api/v1/graph/{material_id}/impact` | Dependency graph and affected products |
| GET | `/api/v1/dashboard/summary`, `/inventory`, `/events` | Dashboard data |
| POST | `/api/v1/decisions/{material_id}/generate` | Run the agents' negotiation and return a Decision Package |
| POST | `/api/v1/decisions/{material_id}/review` | Approve, modify or reject |
| GET | `/api/v1/decisions/{material_id}/audit-log` | Audit log of reviews |
| POST | `/api/v1/decisions/{material_id}/recovery-plan` | Plain-language explanation of a decision |
| POST | `/api/v1/dashboard/replan/{event_id}` | Re-plan after an event |

The full contract is in `docs/API_CONTRACT.md`.

## Repository layout

```
ParadoX/
├── agents/              AI layer (Member B)
│   ├── inventory.py, supplier.py, production.py, finance.py   the 4 role agents + their tasks
│   ├── orchestrator.py  2-round negotiation, plan ranking, Decision Package (+ --from-alert)
│   └── replanner.py     event-driven replanning
├── shared/              code used by agents, engine and backend
│   ├── data.py          reads the workbook once (cached)
│   ├── tools.py         CrewAI tools the agents call
│   ├── scoring.py       the one scoring ruler for every plan
│   ├── schemas.py       Pydantic models (Position, Vote, DecisionPackage)
│   ├── formatter.py     Formatter agent + self-correcting JSON parsing
│   ├── llm.py           Groq model per agent size
│   ├── log.py           conversation log of every meeting
│   └── events.py        applies disruption events to the data
├── engine/              data and optimization layer (Member A)
│   ├── build_dependency_graph.py, impact_analysis.py   NetworkX graph + impact
│   ├── shortage_monitor.py   alerts (CRITICAL / WARNING / NORMAL)
│   ├── crisis_detection.py   shipment risks and demand spikes
│   ├── optimizer.py          OR-Tools CP-SAT allocation
│   ├── scenario_simulation.py  shipment-delay what-if
│   ├── baseline/fcfs_strategy.py  first-come-first-served baseline
│   └── artifacts/            generated graph files
├── backend/             FastAPI (Member C)
│   ├── app/main.py, app/api/v1/endpoints/*, app/services/*, app/integrations/engine.py
│   └── tests/           pytest suite
├── frontend/            dashboard pages served at /ui/ (Overview, Graph, Inventory, Decisions, Audit)
├── evaluation/          agents_eval.py, plan_vs_fcfs.py, optimizer_strategies.py + their reports
├── data/                synthetic factory workbook + saved decisions
└── docs/                API_CONTRACT.md
```

## Team

| Member | Area |
|---|---|
| Member A: Mahraiel Thabet | Data engine, dependency graph, crisis detection and alerts, OR-Tools optimizer, evaluation |
| Member B: Sama Hassan | Multi-agent system (CrewAI), negotiation protocol, scoring, alert → agents, autonomous replanning |
| Member C: Shahd | FastAPI backend, dashboard, human approval and audit log, recovery-plan explanations |

## Responsible AI

- **Synthetic data only.** No real company or personal data is used.
- **Every LLM output is checked.** Pydantic validates it, and Python rejects invented orders and any allocation above the usable stock.
- **Safety stock is a hard red line.**
- **A human approves every plan.** Every agent message and every review is logged.
- **Ready-made models and tools:**
  - Groq-hosted open models: `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`.
  - Libraries: CrewAI, Pydantic, OR-Tools, NetworkX, pandas, FastAPI.
  - AI assistants used during development: Claude (Anthropic).
