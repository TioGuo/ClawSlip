import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from clawslip.orca import Monitor, snapshot


class OrcaTests(unittest.TestCase):
    @patch("clawslip.orca.submit")
    @patch("clawslip.orca.snapshot")
    def test_stop_during_query(self, snapshot, submit):
        monitor = Monitor()
        monitor.previous = {("one", "id"): ("working", "one")}

        def pending(_folder):
            monitor.stop()
            return {("one", "id"): ("done", "one")}

        snapshot.side_effect = pending
        self.assertEqual(list(monitor.poll()), [])
        submit.assert_not_called()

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
            snapshot.return_value = {("one", "session"): (state, "one")}
            list(monitor.poll())
        self.assertEqual(
            [r.args[0] for r in submit.call_args_list], ["waiting", "done"]
        )

    @patch("clawslip.orca.submit", side_effect=TimeoutError)
    @patch("clawslip.orca.snapshot")
    def test_no_replay(self, snapshot, _submit):
        monitor = Monitor(".")
        snapshot.side_effect = [
            {("one", "id"): (state, "one")} for state in ("working", "done", "done")
        ]
        list(monitor.poll())
        with self.assertRaises(TimeoutError):
            list(monitor.poll())
        self.assertEqual(list(monitor.poll()), [])

    @patch.dict("os.environ", ORCA_CLI_COMMAND="orca.exe")
    @patch("clawslip.orca.submit")
    @patch("clawslip.orca.subprocess.run")
    def test_auto_dynamic_workspaces(self, command, submit):
        monitor = Monitor()
        command.return_value.returncode = 0
        first = {
            "orcaSessionId": "x",
            "worktreeId": "A",
            "repo": "Alpha",
            "workspace": "master",
            "state": "working",
            "hostId": "local",
            "lastAssistantMessage": "sensitive",
        }
        second = dict(first, worktreeId="B", repo="", workspace="Beta")
        remote = dict(first, worktreeId="C", hostId="ssh")

        def poll(*rows):
            command.return_value.stdout = json.dumps({"result": {"agents": rows}})
            list(monitor.poll())

        poll(first, remote)
        poll(first, second, dict(remote, state="done"))
        submit.assert_not_called()
        self.assertEqual(monitor.workspace_count, 2)
        poll(dict(first, state="done"), dict(second, state="waiting"))
        self.assertEqual(
            [call.args[0] for call in submit.call_args_list], ["done", "waiting"]
        )
        self.assertIn("Alpha", submit.call_args_list[0].args[1])
        self.assertIn("Beta", submit.call_args_list[1].args[1])
        self.assertNotIn("sensitive", str(submit.call_args_list))
        self.assertNotIn("--worktree", command.call_args.args[0])

    @patch.dict("os.environ", ORCA_CLI_COMMAND="orca.exe")
    @patch("clawslip.orca.subprocess.run")
    def test_snapshot_keeps_bot_main_chat_and_ignores_child_tasks(self, command):
        agents = [
            {
                "orcaSessionId": "main",
                "worktreeId": "normal",
                "repo": "ClawSlip",
                "workspace": "master",
                "state": "working",
                "hostId": "local",
            },
            {
                "orcaSessionId": "bot-main",
                "worktreeId": "bot-home",
                "repo": "",
                "workspace": "本地",
                "state": "working",
                "hostId": "local",
            },
            {
                "orcaSessionId": "bot-child-pane",
                "worktreeId": "bot-home",
                "repo": "",
                "workspace": "本地",
                "state": "working",
                "hostId": "local",
            },
            {
                "orcaSessionId": "bot-task",
                "worktreeId": "bot-subtask-wt",
                "repo": "ClawSlip",
                "workspace": "fix-1",
                "state": "working",
                "hostId": "local",
            },
            {
                "orcaSessionId": "child",
                "worktreeId": "normal",
                "repo": "ClawSlip",
                "workspace": "master",
                "state": "working",
                "hostId": "local",
            },
            {
                "orcaSessionId": "child-wt-agent",
                "worktreeId": "child-wt",
                "repo": "ClawSlip",
                "workspace": "worker-1",
                "state": "working",
                "hostId": "local",
            },
        ]
        inventory = {
            "worktrees": [
                {
                    "worktreeId": "bot-home",
                    "repo": "Bots",
                    "bot": "本地",
                    "botHome": True,
                    "agents": [
                        {"orcaSessionId": "bot-main", "parentPaneKey": None},
                        {"orcaSessionId": "bot-child-pane", "parentPaneKey": "bot-pane"},
                    ],
                },
                {
                    "worktreeId": "bot-subtask-wt",
                    "repo": "ClawSlip",
                    "bot": "本地",
                    "botHome": False,
                    "agents": [
                        {"orcaSessionId": "bot-task", "parentPaneKey": None},
                    ],
                },
                {
                    "worktreeId": "normal",
                    "repo": "ClawSlip",
                    "agents": [
                        {"orcaSessionId": "main", "parentPaneKey": None},
                        {"orcaSessionId": "child", "parentPaneKey": "main-pane"},
                    ],
                },
                {
                    "worktreeId": "child-wt",
                    "repo": "ClawSlip",
                    "parentWorktreeId": "normal",
                    "agents": [
                        {"orcaSessionId": "child-wt-agent", "parentPaneKey": None},
                    ],
                },
            ]
        }

        def run(args, **_kwargs):
            if args[1:3] == ["agent", "list"]:
                payload = {"result": {"agents": agents}}
            else:
                payload = {"result": inventory}
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload))

        command.side_effect = run
        self.assertEqual(
            snapshot(),
            {
                ("normal", "main"): ("working", "ClawSlip"),
                ("bot-home", "bot-main"): ("working", "本地"),
            },
        )

    @patch.dict("os.environ", ORCA_CLI_COMMAND="orca.exe")
    @patch("clawslip.orca.submit")
    @patch("clawslip.orca.subprocess.run")
    def test_interrupted_turn_does_not_print_done_and_error_prints_error(
        self, command, submit
    ):
        submit.side_effect = lambda kind, *_args, **_kw: {"status": "preview", "kind": kind}
        stages = [
            (
                {"state": "working"},
                {"interrupted": False, "mainAgent": {"state": "working"}},
            ),
            (
                {"state": "done"},
                {
                    "interrupted": True,
                    "mainAgent": {"state": "done", "outcome": "cancellation"},
                    "activity": {"status": "interrupted"},
                },
            ),
            (
                {"state": "working"},
                {"interrupted": False, "mainAgent": {"state": "working"}},
            ),
            (
                {"state": "done"},
                {
                    "interrupted": False,
                    "mainAgent": {"state": "done", "outcome": "error"},
                    "activity": {"status": "done"},
                },
            ),
            (
                {"state": "working"},
                {"interrupted": False, "mainAgent": {"state": "working"}},
            ),
            (
                {"state": "done"},
                {
                    "interrupted": False,
                    "mainAgent": {"state": "done", "outcome": "success"},
                    "activity": {"status": "done"},
                },
            ),
        ]
        index = {"i": 0}

        def run(args, **_kwargs):
            agent_patch, meta_patch = stages[index["i"]]
            if args[1:3] == ["agent", "list"]:
                payload = {
                    "result": {
                        "agents": [
                            {
                                "orcaSessionId": "s1",
                                "worktreeId": "wt1",
                                "repo": "ClawSlip",
                                "workspace": "master",
                                "hostId": "local",
                                **agent_patch,
                            }
                        ]
                    }
                }
            else:
                payload = {
                    "result": {
                        "worktrees": [
                            {
                                "worktreeId": "wt1",
                                "repo": "ClawSlip",
                                "agents": [
                                    {
                                        "orcaSessionId": "s1",
                                        "parentPaneKey": None,
                                        **meta_patch,
                                    }
                                ],
                            }
                        ]
                    }
                }
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload))

        command.side_effect = run
        monitor = Monitor()
        emitted = []
        for idx in range(len(stages)):
            index["i"] = idx
            emitted.extend(list(monitor.poll()))

        self.assertEqual([call.args[0] for call in submit.call_args_list], ["error", "done"])
        self.assertEqual([item["event"] for item in emitted], ["error", "done"])
