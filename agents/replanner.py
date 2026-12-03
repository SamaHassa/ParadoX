"""b9: autonomous replanning. When an event happens, the system re-runs the meeting by itself
and hands the human a NEW decision, with a before / after comparison.

    python -m agents.replanner EVT-02            one event, agents re-asked (full, costs tokens)
    python -m agents.replanner EVT-02 --fast     one event, old proposals re-scored + new optimizer plan (no Round 1 tokens)
    python -m agents.replanner --timeline --fast every event from the Events sheet, day by day
"""
import json
import sys
from pathlib import Path
from shared.events import all_events, apply_event, needs_replan, save_world
from shared.log import ConversationLog
from shared.schemas import DecisionPackage

from agents.orchestrator import ROOT, SAMPLE_OUT, run_negotiation

REPLAN_OUT = ROOT / "data" / "replan_decision.json"


def replan(event: dict, previous: DecisionPackage, strategy: str = "balanced",
           fast: bool = False, with_votes: bool = True) -> DecisionPackage:
    log = ConversationLog()
    what_changed = apply_event(event)
    log.add("replan", "system", "event",
            f"Day {event['Day']}: {event['Description']} -> {what_changed}",
            event_id=event["Event ID"], event_type=event["Event Type"], target=event["Target ID"],
            value=None if str(event["Value"]) == "nan" else event["Value"])

    if not needs_replan(event):
        log.add("replan", "orchestrator", "decision",
                f"{event['Event ID']} is minor: logged only, current plan ({previous.chosen_plan}) stays.")
        log.save()
        return previous

    log.add("replan", "orchestrator", "event",
            f"{event['Event ID']} changes the plan's assumptions. Re-opening the meeting"
            + (" (fast: old proposals re-scored in the new world)." if fast else " (all agents re-asked)."))

    workbook = save_world()   # the optimizer reads Excel, so give it the changed world
    new = run_negotiation(previous.material_id, strategy, with_votes=with_votes, log=log,
                          workbook=workbook, positions=previous.positions if fast else None)

    # before / after, in plain words for the human
    b, a = previous.headline, new.headline
    log.add("replan", "orchestrator", "decision",
            f"Plan {previous.chosen_plan} -> {new.chosen_plan}. "
            f"Penalty ${b['total_penalty_usd']:,} -> ${a['total_penalty_usd']:,}, "
            f"late {b['late_orders']} -> {a['late_orders']}, unserved {b['unserved_orders']} -> {a['unserved_orders']}. "
            "New plan needs human approval.",
            before=b, after=a, before_plan=previous.chosen_plan, after_plan=new.chosen_plan)
    log.save()

    new.trigger_event = {k: (None if str(v) == "nan" else v) for k, v in event.items()}
    new.replanned_from = previous.run_id
    new.conversation = log.entries
    return new


def load_previous() -> DecisionPackage:
    if not SAMPLE_OUT.exists():
        raise SystemExit("Run `python -m agents.orchestrator` first: replanning needs a current decision.")
    return DecisionPackage(**json.loads(SAMPLE_OUT.read_text(encoding="utf-8")))


if __name__ == "__main__":
    fast = "--fast" in sys.argv
    current = load_previous()
    events = all_events()

    if "--timeline" in sys.argv:
        chosen = events[events["Day"] > 0]          # day 0 is the shortage itself: already decided
    else:
        ids = [a for a in sys.argv[1:] if a.startswith("EVT-")]
        if not ids:
            raise SystemExit("Give an event id, e.g. python -m agents.replanner EVT-02 --fast")
        chosen = events[events["Event ID"].isin(ids)]

    for _, row in chosen.iterrows():
        print(f"\n===== {row['Event ID']} (day {row['Day']}): {row['Description']}")
        current = replan(row.to_dict(), current, fast=fast)

    REPLAN_OUT.write_text(current.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nLatest plan: {current.chosen_plan}   Headline: {current.headline}")
    print(f"Saved for Member C: {REPLAN_OUT}")
