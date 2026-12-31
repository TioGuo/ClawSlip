import os
import unittest
from unittest.mock import patch

from tools import build


class BuildCommandTests(unittest.TestCase):
    @patch("tools.build.subprocess.run")
    def test_add_data_uses_platform_separator(self, run):
        build.build("test", "script.py", [])
        command = run.call_args.args[0]
        values = [
            command[index + 1]
            for index, value in enumerate(command[:-1])
            if value == "--add-data"
        ]
        self.assertEqual(len(values), len(build.assets))
        self.assertTrue(all(os.pathsep in value for value in values))


if __name__ == "__main__":
    unittest.main()
