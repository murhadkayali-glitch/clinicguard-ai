import unittest, json
import guard as g
import sentry_sdk as s
from sentry_sdk.transport import Transport

events = []


class Memory(Transport):
    def capture_envelope(self, envelope):
        for item in envelope.items:
            if item.type == "span":
                for x in item.payload.json["items"]:
                    data = {k: v["value"] for k, v in x["attributes"].items()}
                    events[-1]["spans"].append(dict(x, op=data["sentry.op"], data=data))
            if item.type == "transaction":
                events.append(item.payload.json)


def fake(prompt, options):
    return options[-1], 11, 4


class Tests(unittest.TestCase):
    def setUp(self):
        events.clear()
        s.init(
            dsn="https://test@example.invalid/1",
            transport=Memory(),
            default_integrations=False,
            traces_sample_rate=1.0,
            server_name="clinicguard",
        )

    def test_pairs(self):
        for row, expected in zip(
            g.CASES, [["backlog", "ownership", "receipt"], [], ["backlog"]]
        ):
            for m in ["full", "compact"]:
                r = g.audit(row, m, fake)
                self.assertEqual(r["failed"], expected)
                self.assertIn(r["priority"], expected or ["clear"])
                self.assertEqual((r["input"], r["output"]), (22, 8))
                self.assertEqual(r["events"][1]["name"], "backlog")

    def test_spans(self):
        r = g.audit(g.CASES[0], "full", fake)
        spans = events[0]["spans"]
        (root,) = [x for x in spans if x["op"] == "gen_ai.invoke_agent"]
        children = [x for x in spans if x["parent_span_id"] == root["span_id"]]
        self.assertEqual(len(children), 5)
        self.assertEqual(root["trace_id"], r["trace"])
        self.assertEqual(
            sum(x["data"].get("gen_ai.usage.input_tokens", 0) for x in children), 22
        )
        self.assertEqual(
            len([x for x in children if x["op"] == "gen_ai.execute_tool"]), 3
        )
        self.assertNotIn("Stationery", json.dumps(events))

    def test_projection(self):
        for row in g.CASES:
            full = json.loads(g.payload(row, "full"))
            full.pop("archive")
            self.assertEqual(full, json.loads(g.payload(row, "compact")))

    def test_invalid_choice(self):
        from unittest.mock import patch

        with patch("urllib.request.build_opener") as op:
            op.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"message": {"content": '{"choice":"invented"}'}}
            )
            with self.assertRaises(ValueError):
                g.chat("test", ["ownership"])


if __name__ == "__main__":
    unittest.main()
