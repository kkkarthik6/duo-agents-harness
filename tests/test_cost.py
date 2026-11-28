"""Approximate cost per task: exact when the CLI reports it, token rates otherwise, nothing when unknown."""
import os
import tempfile
from pathlib import Path
import unittest

from engine import broker, cli_adapters, codex_worker, cost, token_ledger


class UsageCostTests(unittest.TestCase):
    def test_a_cost_reported_by_the_cli_is_used_as_is(self):
        result = cost.usage_cost("claude-opus-5-5", {"input_tokens": 10, "output_tokens": 5, "total_cost_usd": 0.42})
        self.assertEqual(result, {"usd": 0.42, "source": "cli"})

    def test_tokens_are_priced_from_the_rate_table_with_cached_input_discounted(self):
        rates = {"m": {"input": 10.0, "cached_input": 1.0, "output": 50.0}}
        usage = {"input_tokens": 1_000_000, "cached_input_tokens": 400_000, "output_tokens": 100_000}
        result = cost.usage_cost("m", usage, rates)
        self.assertEqual(result["source"], "rates")
        self.assertAlmostEqual(result["usd"], 600_000 * 10 / 1e6 + 400_000 * 1 / 1e6 + 100_000 * 50 / 1e6)

    def test_an_unknown_model_without_a_reported_cost_has_no_price(self):
        self.assertIsNone(cost.usage_cost("mystery", {"input_tokens": 5, "output_tokens": 5}, {}))

    def test_the_shipped_rate_table_is_valid(self):
        for model, rate in cost.rates().items():
            self.assertTrue({"input", "output"} <= set(rate), model)
            self.assertTrue(all(isinstance(v, (int, float)) and v >= 0 for k, v in rate.items() if k != "note"), model)


class CardEstimateTests(unittest.TestCase):
    def test_saved_turns_fill_only_cards_without_recorded_usage(self):
        rows = [{"n": n, "prompt_chars": 4000, "model": model} for n, model in
                enumerate(["gpt-6-astra", "unknown", "gpt-6-astra"], 1)]
        nodes = [{"id": "A"}, {"id": "B", "cost": {"usd": 0.5}}]
        state = {"tokens": rows, "entries": [{"n": 1, "task_id": "A"}, {"n": 2, "task_id": "A"},
                                              {"n": 3, "task_id": "B"}]}
        token_ledger.add_card_estimates(state, nodes)
        self.assertEqual(nodes[0]["cost"], {"usd": 0.01, "calls": 2, "unpriced": 1, "source": "text_estimate"})
        self.assertEqual(nodes[1]["cost"], {"usd": 0.5})


class AdapterUsageTests(unittest.TestCase):
    def test_claude_usage_carries_the_reported_cost(self):
        adapter = cli_adapters.get("claude")
        event = {"type": "result", "result": "ok", "usage": {"input_tokens": 3}, "total_cost_usd": 0.07}
        usage = dict(adapter.events(event))["usage"]
        self.assertEqual(usage["total_cost_usd"], 0.07)
        self.assertEqual(usage["input_tokens"], 3)


class BrokerCostTests(unittest.TestCase):
    def test_task_cost_adds_up_every_call_and_counts_unpriced_calls(self):
        with tempfile.TemporaryDirectory() as run:
            broker.ensure(run, "T", "Task", "Do it.")
            broker.event(run, "usage", "T", model="a", usd=0.10, source="cli", input_tokens=10, output_tokens=2)
            broker.event(run, "usage", "T", model="b", usd=0.25, source="rates", input_tokens=20, output_tokens=4)
            broker.event(run, "usage", "T", model="c", usd=None, source=None, input_tokens=5, output_tokens=1)
            node = broker.view(run)["nodes"][0]
            self.assertAlmostEqual(node["cost"]["usd"], 0.35)
            self.assertEqual(node["cost"]["calls"], 3)
            self.assertEqual(node["cost"]["unpriced"], 1)
            self.assertEqual(node["cost"]["input_tokens"], 35)

    def test_a_task_without_usage_has_no_cost(self):
        with tempfile.TemporaryDirectory() as run:
            broker.ensure(run, "T", "Task", "Do it.")
            self.assertIsNone(broker.view(run)["nodes"][0].get("cost"))


class WorkerUsageTests(unittest.TestCase):
    def test_a_finished_call_is_recorded_on_its_task_with_a_price(self):
        with tempfile.TemporaryDirectory() as run:
            broker.ensure(run, "T", "Task", "Do it.")
            worker = codex_worker.Worker(["codex"], "codex")
            worker.broker_task = {"run_dir": run, "task_id": "T"}
            worker.seen_model = "gpt-6-astra"
            worker.usage = {"input_tokens": 1_000_000, "cached_input_tokens": 0, "output_tokens": 0}
            worker.record_usage()
            self.assertAlmostEqual(broker.view(run)["nodes"][0]["cost"]["usd"], 10.0)

    def test_a_call_with_no_usage_records_nothing(self):
        with tempfile.TemporaryDirectory() as run:
            broker.ensure(run, "T", "Task", "Do it.")
            worker = codex_worker.Worker(["codex"], "codex")
            worker.broker_task = {"run_dir": run, "task_id": "T"}
            worker.record_usage()
            self.assertIsNone(broker.view(run)["nodes"][0].get("cost"))

    def test_usage_from_several_turns_in_one_call_is_summed(self):
        worker = codex_worker.Worker(["codex"], "codex")
        for usage in ({"input_tokens": 10, "output_tokens": 1}, {"input_tokens": 5, "output_tokens": 2, "cached_input_tokens": 3}):
            worker.usage = codex_worker.add_usage(worker.usage, usage)
        self.assertEqual(worker.usage, {"input_tokens": 15, "output_tokens": 3, "cached_input_tokens": 3})

    def test_short_assignment_links_to_a_task_in_a_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="duo project ") as root:
            run = Path(root) / ".duo/r1"
            broker.ensure(run, "T", "Task", "Do it.")
            record = broker.save_record(run, "T")
            worker = codex_worker.Worker(["claude"], "claude")
            worker.configure_broker(f"Do it.\nTask record: {record}.\n")
            self.assertEqual(worker.broker_task, {"run_dir": str(run), "task_id": "T"})

    def test_the_worker_finds_its_task_from_the_real_assignment_text(self):
        with tempfile.TemporaryDirectory() as root:
            run = Path(root) / ".duo/r1"
            broker.ensure(run, "T", "Task", "Do it.")
            record = broker.save_record(run, "T")
            line = "If you must ask: `python broker.py ask ...`. Task record: " + os.path.relpath(record, root) + ".\n"
            assignment = Path(root) / "assignment.md"
            assignment.write_text("# Work\n\n" + line)
            worker = codex_worker.Worker(["codex"], "codex")
            cwd = os.getcwd()
            os.chdir(root)
            try:
                worker.configure_broker("DUO assignment: read %s and complete the assigned task." % assignment)
                self.assertEqual(Path(worker.broker_task["run_dir"]).resolve(), run.resolve())
                self.assertEqual(worker.broker_task["task_id"], "T")
                worker.seen_model = "gpt-6.1-sol"
                worker.usage = {"input_tokens": 1_000_000, "cached_input_tokens": 0, "output_tokens": 0}
                worker.record_usage()
            finally:
                os.chdir(cwd)
            self.assertAlmostEqual(broker.view(run)["nodes"][0]["cost"]["usd"], 2.0)


if __name__ == "__main__":
    unittest.main()
