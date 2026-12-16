import unittest
from unittest.mock import Mock, patch

import test_support
import fineops_query as query
import weekly_load_report as core


class WindowTests(unittest.TestCase):
    def test_relative_window_and_automatic_budget(self):
        now = 1797345900
        for span, expected in (("15s", "15s"), ("1h", "15s"), ("24h", "1m"), ("7d", "5m")):
            w = query.Window.parse(span, "", "", "自动", "30s", now=now)
            self.assertEqual(w.end - w.start, query.seconds(span))
            self.assertEqual(w.step, expected)
            self.assertLessEqual((w.end-w.start) / query.seconds(w.step), query.MAX_POINTS)

    def test_fixed_cross_midnight_and_rejections(self):
        start, end = "2026-12-14 23:59:50", "2026-12-15 00:00:05"
        w = query.Window.parse(None, start, end, "15s", "1m", now=1797345900)
        self.assertEqual(w.end - w.start, 15)
        self.assertEqual(query.clock(w.start), start)
        with self.assertRaises(ValueError):
            query.Window.parse(None, start, end, "自动", "30s", now=w.end-1)
        for span, step, cpu in (("1s","自动","1m"), ("8d","自动","1m"), ("2h","5s","1m"),
                                ("7d","15s","5m"), ("15s","1m","5m"), ("1h","自动","15s"),
                                ("1m","自动","1m]"), ("0m","自动","1m")):
            with self.subTest(span=span, step=step, cpu=cpu), self.assertRaises(ValueError):
                query.Window.parse(span, "", "", step, cpu)

    def test_exact_boundaries_zero_percentile_and_gaps(self):
        w = query.Window(100, 160, "15s", "30s")
        item = query._summarize([[(100, 999), (115, 0), (145, 4), (160, 8), (161, 999)]], w, 15, .95)
        self.assertEqual((item["status"], item["count"], item["avg"]), ("有缺口", 3, 4))
        self.assertAlmostEqual(item["value"], 7.6)
        self.assertEqual(query._summarize([[(100, 9)]], w, 15)["status"], "无数据")
        self.assertEqual(query._summarize([[(160, 0)]], w, 15)["value"], 0)

    def test_instance_gaps_are_not_hidden_by_another_instance(self):
        w = query.Window(100, 160, "15s", "30s")
        a, b = [(115, 0), (130, 10)], [(145, 8), (160, 8)]
        item = query._summarize([a, b], w, 15)
        self.assertEqual((item["status"], item["count"], item["incomplete"]), ("有缺口", 4, 2))
        self.assertEqual((item["value"], item["avg"]), (10, 8))
        self.assertEqual(query._summarize([a + b], w, 15)["status"], "有效")
        for other in ([], [(130, float("nan"))], a + b[:1], (a + b)[1:]):
            with self.subTest(other=other):
                row = query._summarize([a + b, other], w, 15)
                self.assertEqual((row["status"], row["incomplete"]), ("有缺口", 1))

    def test_off_grid_interval_and_cadence(self):
        w = query.Window(101, 161, "15s", "30s")
        points = [(t, 0) for t in (105, 120, 135, 150)]
        self.assertEqual(query._summarize([points], w, 15)["status"], "有效")
        self.assertEqual(query._summarize([points[:-1]], w, 15)["status"], "有缺口")
        self.assertEqual(query._summarize([[(120, 0)]], w, 60)["status"], "有效")

    def test_query_does_not_expand_or_mix_report_data(self):
        client = Mock()
        w = query.Window(1797345840, 1797345900, "15s", "30s")
        host = next(iter(core.SERVER_ENV))
        client.q.return_value = [{"metric":{"instance":host + ":90"},
                                  "values":[[w.start, "90"], [w.end, "0"]]}]
        client.schedule_pressure.return_value.samples = [[w.start * 1000, 100]]
        client.user_count_peak.return_value = {"samples":[[w.end * 1000, 30]]}
        with patch.object(core, "load_pressure_store", side_effect=AssertionError), \
                patch.object(core, "load_usercnt_store", side_effect=AssertionError):
            rows = query.query(core, client, w, core.DEFAULT_CONFIG)
        self.assertEqual(len(rows), 50)
        self.assertTrue(all(c.args[0].endswith("[60s:15s]") and c.kwargs["time"] == w.end
                            for c in client.q.call_args_list))
        self.assertIn("[30s]", client.q.call_args_list[0].args[0])
        self.assertEqual(client.user_count_peak.call_args.kwargs["step"], 1)
        users = [r for r in rows if r["source"] == "SkyWalking"]
        self.assertEqual([r["value"] for r in users], [10, 15])
        self.assertTrue(all(r["status"] == "无数据" for r in rows if r["source"] == "decision-ops"))
        self.assertEqual(rows[0]["value"], 0)

    def test_partial_failure_and_cancellation(self):
        client = Mock()
        client.q.side_effect = OSError("unavailable")
        client.schedule_pressure.return_value.samples = []
        client.user_count_peak.return_value = {"samples":[]}
        w = query.Window(100, 160, "15s", "30s")
        rows = query.query(core, client, w, core.DEFAULT_CONFIG)
        self.assertEqual(sum(r["status"] == "失败" for r in rows), 46)
        client.q.side_effect = core.TaskCancelled()
        with self.assertRaises(core.TaskCancelled):
            query.query(core, client, w, core.DEFAULT_CONFIG)
