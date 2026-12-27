import unittest
from unittest.mock import patch

from clawslip.orca import Monitor


class OrcaTests(unittest.TestCase):
    @patch("clawslip.orca.submit")
    @patch("clawslip.orca.snapshot")
    def test_transitions(self, snapshot, submit):
        monitor = Monitor(".")
        for state in [
            "done",
            "working",
            "blocked",
            "blocked",
            "waiting",
            "working",
            "done",
            "done",
        ]:
            snapshot.return_value = {"session": state}
            list(monitor.poll())
        self.assertEqual(
            [r.args[0] for r in submit.call_args_list], ["waiting", "done"]
        )

    @patch("clawslip.orca.submit", side_effect=TimeoutError)
    @patch("clawslip.orca.snapshot")
    def test_no_replay(self, snapshot, _submit):
        monitor = Monitor(".")
        snapshot.side_effect = [{"id": "working"}, {"id": "done"}, {"id": "done"}]
        list(monitor.poll())
        with self.assertRaises(TimeoutError):
            list(monitor.poll())
        self.assertEqual(list(monitor.poll()), [])
