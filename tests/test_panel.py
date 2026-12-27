"""Exercise the final-round checker through its offline CLI."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/epistemic-execution-audit/scripts/panel_record.py"


def review(peer):
    return dict(peer=peer, challenge="Would the alternative meet the deadline?",
                challenge_ref=f"question to {peer}", response_ref=f"reply by {peer}",
                evidence="Delivery estimate in section 2", response="One day to spare.", resolution="resolved")


def panel(mode="Swarm", size=2):
    members = [
        dict(id=f"P{i}", perspective=f"전문 분야 {i}", opening=f"Assessment {i}", revision="안 2",
             decision="clear" if mode == "Swarm" else "agree", reviews=[review(f"P{(i + 1) % size}")])
        for i in range(size)
    ]
    return dict(mode=mode, revision="안 2", participants=members, board_available=True, channel="board")


class PanelTests(unittest.TestCase):
    def check(self, data, status="BLOCKED"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "final round.json"
            if data is not None:
                path.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())
            run = subprocess.run([sys.executable, "-B", str(SCRIPT), str(path)],
                                 capture_output=True, timeout=10)
        self.assertEqual(run.stderr, b"")
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], status, result)
        self.assertEqual(run.returncode, int(status == "BLOCKED"))
        if status == "BLOCKED":
            self.assertTrue(result["reason"])
        return result

    def test_swarm_reports_findings_and_disagreement(self):
        data = panel()
        first, second = data["participants"]
        first["decision"] = "finding"
        second["decision"] = "uncertain"
        first["reviews"][0]["resolution"] = "open"
        result = self.check(data, "COMPLETE")
        self.assertEqual(result["open"], 1)
        self.assertEqual(result["participants"], 2)

    def test_consensus_requires_unanimity_and_closure_on_the_same_candidate(self):
        data = panel("swarm_dogfighting", 3)
        self.assertEqual(self.check(data, "CONSENSUS")["revision"], "안 2")
        last = data["participants"][-1]
        last["decision"] = "disagree"
        self.check(data)
        last["decision"] = "agree"
        last["revision"] = "안 1"
        self.check(data)
        last["revision"] = "안 2"
        last["reviews"][0]["resolution"] = "open"
        self.check(data)

    def test_participants_are_distinct_and_accountable(self):
        self.check(panel(size=1))
        for update in (dict(id=" p0 "), dict(perspective=" 전문 분야 0 "), dict(opening=" "),
                       dict(decision=True), dict(reviews=[]), dict(reviews={}), dict(revision=1)):
            with self.subTest(update=update):
                data = panel()
                data["participants"][1].update(update)
                self.check(data)

    def test_review_requires_an_actual_exchange(self):
        for update in (dict(peer=" p0 "), dict(peer="absent"), dict(challenge=None),
                       dict(evidence=" "), dict(response=[]), dict(resolution="pending"),
                       dict(challenge_ref=""), dict(response_ref=None),
                       dict(challenge_ref="post-10", response_ref="post-10")):
            with self.subTest(update=update):
                data = panel()
                data["participants"][0]["reviews"][0].update(update)
                self.check(data)

    def test_board_required_when_available_and_messages_required_otherwise(self):
        for mode, success in (("Swarm", "COMPLETE"), ("swarm_dogfighting", "CONSENSUS")):
            with self.subTest(mode=mode):
                data = panel(mode)
                self.assertEqual(self.check(data, success)["channel"], "board")
                data["channel"] = "messages"
                data["fallback_reason"] = "No shared board"
                self.check(data)
                data["board_available"] = False
                self.assertEqual(self.check(data, success)["channel"], "messages")
                del data["fallback_reason"]
                self.check(data)
                data["channel"] = "board"
                self.check(data)
                data["board_available"] = "false"
                self.check(data)
                del data["board_available"]
                self.check(data)

    def test_two_isolated_pairs_need_links_in_both_directions(self):
        data = panel(size=4)
        a, b, c, d = data["participants"]
        b["reviews"] = [review(a["id"])]
        d["reviews"] = [review(c["id"])]
        self.check(data)
        b["reviews"].append(review(c["id"]))
        self.check(data)
        d["reviews"].append(review(a["id"]))
        self.check(data, "COMPLETE")

    def test_invalid_input_fails_closed(self):
        valid = json.dumps(panel()).encode()
        duplicate = valid.replace(b'"response":', b'"response":"no","response":')
        for data in (None, b"\xff", b"{", [], {"mode": []}, panel("unknown"), duplicate,
                     valid.replace(b'"mode":', b'"extra":NaN,"mode":')):
            with self.subTest(data=data):
                self.check(data)


if __name__ == "__main__":
    unittest.main()
