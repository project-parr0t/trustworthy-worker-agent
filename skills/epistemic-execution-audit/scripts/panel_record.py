"""Check one final round offline. This verifies the submitted structure only.

The coordinator must verify roster completeness, independent participation,
the actual exchanges and their evidence. Neither success status certifies
correctness, approval or permission to act.
"""

import json
import sys
from pathlib import Path


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def field(record, name):
    value = record.get(name) if isinstance(record, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Expected nonempty text for {name}")
    return value


def reachable(graph, start):
    seen, pending = set(), [start]
    while pending:
        current = pending.pop()
        if current not in seen:
            seen.add(current)
            pending.extend(graph[current] - seen)
    return seen


def check(panel):
    mode = field(panel, "mode")
    if mode not in ("Swarm", "swarm_dogfighting"):
        raise ValueError("Unknown mode")
    debate = mode == "swarm_dogfighting"
    revision = field(panel, "revision")
    board = panel.get("board_available")
    if not isinstance(board, bool):
        raise ValueError("Expected a boolean board_available")
    channel = field(panel, "channel")
    if channel != ("board" if board else "messages"):
        raise ValueError("Use the board when available, agent messages otherwise")
    if not board:
        field(panel, "fallback_reason")
    members = panel.get("participants")
    if not isinstance(members, list) or len(members) < 2:
        raise ValueError("Expected at least two participants")

    roster, perspectives = {}, set()
    for member in members:
        name = field(member, "id").strip().casefold()
        perspective = field(member, "perspective").strip().casefold()
        if name in roster or perspective in perspectives:
            raise ValueError("Each participant needs a distinct ID and perspective")
        roster[name] = member
        perspectives.add(perspective)
        field(member, "opening")
        if field(member, "revision") != revision:
            raise ValueError(f"Revision mismatch for {name}")
        decision = field(member, "decision")
        if debate and decision != "agree":
            raise ValueError(f"No explicit agreement from {name}")
        if not debate and decision not in ("clear", "finding", "uncertain"):
            raise ValueError(f"Invalid Swarm decision for {name}")

    outgoing = {name: set() for name in roster}
    incoming = {name: set() for name in roster}
    open_count = 0
    for name, member in roster.items():
        reviews = member.get("reviews")
        if not isinstance(reviews, list) or not reviews:
            raise ValueError(f"Missing peer review from {name}")
        for review in reviews:
            peer = field(review, "peer").strip().casefold()
            if peer == name or peer not in roster:
                raise ValueError(f"Invalid peer for {name}")
            for key in ("challenge", "evidence", "response"):
                field(review, key)
            if field(review, "challenge_ref").strip() == field(review, "response_ref").strip():
                raise ValueError("A peer response requires a separate post or message")
            resolution = field(review, "resolution")
            if resolution not in ("resolved", "open"):
                raise ValueError(f"Invalid resolution for {name}")
            if resolution == "open":
                open_count += 1
            outgoing[name].add(peer)
            incoming[peer].add(name)

    # Everyone must both reach and be reachable from the same participant.
    start = next(iter(roster))
    for graph in (outgoing, incoming):
        if len(reachable(graph, start)) != len(roster):
            raise ValueError("Peer reviews must connect the whole panel in both directions")
    if debate and open_count:
        raise ValueError(f"{open_count} unresolved challenges")
    return {"status": "CONSENSUS" if debate else "COMPLETE", "revision": revision, "channel": channel,
            "participants": len(roster), "open": open_count}


def main():
    try:
        if len(sys.argv) != 2:
            raise ValueError("Usage: panel_record.py PATH")
        with Path(sys.argv[1]).open(encoding="utf-8") as source:
            panel = json.load(source, object_pairs_hook=unique_object, parse_constant=reject_constant)
        print(json.dumps(check(panel)))
        return 0
    except (ValueError, OSError, RecursionError) as error:
        print(json.dumps({"status": "BLOCKED", "reason": str(error)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
