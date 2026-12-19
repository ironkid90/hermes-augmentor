import json
from pathlib import Path

from test_board import Board


class Examples(Board):
    def test_documented_plan(self):
        self.assertTrue(Path("settings.example.json").is_file())
        self.policy = json.loads(Path("settings.example.json").read_text("utf8"))["projects"]["shop"]
        self.policy.update(root=str(self.root), stage=str(self.stage))
        self.save()
        request = json.loads(Path("example-plan.json").read_text("utf8"))
        self.assertEqual(request.pop("project"), "shop")
        plan = self.run_flow(**request)
        self.run_flow("approve", token=plan["digest"])
        result = self.run_flow("advance")
        self.assertEqual(len(result["tasks"]), 3)
        self.assertEqual(sum(r["board"] == "ready" for r in result["tasks"]), 1)
