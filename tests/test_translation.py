"""Only a fake loopback model. No installed model or real library is needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local_translation import dispatch
from providers import Problem


class TranslationTest(unittest.TestCase):
    def test_local_model_selection_and_paragraphs(self):
        with tempfile.TemporaryDirectory() as tmp, patch("local_translation.http.client.HTTPConnection") as http:
            base = Path(tmp)
            self.assertEqual(dispatch(base, {"op": "models"}), {"models": {}})
            config = {"port": 8001, "models": {"first": "甲", "second": "乙"}}
            (base/"本地翻译.json").write_text(json.dumps(config), encoding="utf8")
            self.assertEqual(dispatch(base, {"op": "models"})["models"], config["models"])
            data = {"model": "other", "text": "One.\n\nTwo.", "target": "zh"}
            with self.assertRaises(Problem):
                dispatch(base, data)
            http.assert_not_called()
            data["model"] = "second"
            reply = http.return_value.getresponse.return_value
            reply.status = 200
            reply.read.side_effect = [json.dumps({"choices": [{"message": {"content": v}}]})
                                      for v in ("一。", "二。")]
            self.assertEqual(dispatch(base, data)["translation"], "一。\n\n二。")
            self.assertEqual(http.call_count, 2)
            for call in http.call_args_list:
                self.assertEqual(call.args, ("127.0.0.1", 8001))
            for call in http.return_value.request.call_args_list:
                self.assertEqual(call.args[:2], ("POST", "/v1/chat/completions"))
                self.assertEqual(json.loads(call.args[2])["model"], "second")
