"""python -m unittest -v test_scheduler。全為模擬案例；偵測到已知缺陷也要驗證。"""
import unittest
from types import SimpleNamespace as Row
from analysis import compare, improvement, summarize


class StatisticsTests(unittest.TestCase):
    def test_manual_records(self):
        batches = [Row(batch_id=id_, arrival_time=2, weight_kg=1000, moisture_in=17, safe_wait_limit=5, status="已完成")
                   for id_ in ("A", "B")]
        records = [Row(batch_id=id_, start_time=start, end_time=start+3, dryer_id="D",
                       score=0, moisture_in=17, weight_kg=1000)
                   for id_, start in (("A", 7), ("B", 12))]
        s, rows = summarize(batches, records, True)
        self.assertEqual([r["overdue"] for r in rows], [0, 5])
        self.assertEqual((s["mean_wait"], s["max_wait"], s["finish"]), (7.5, 10, 15))
        self.assertEqual((s["late_count"], s["late_pct"], s["total_overdue"], s["max_overdue"]),
                         (1, 50, 5, 5))

    def test_baseline_zero(self):
        self.assertIsNone(improvement(0, 0))
        self.assertEqual(improvement(50, 60), -20)


class CoreTests(unittest.TestCase):
    def batch(self, name, moisture=17, time=0, limit=100, weight=1000):
        from test1 import GrainBatch
        return GrainBatch(name, weight, moisture, 15, time, limit)

    def test_three_strategies(self):
        batches = [self.batch("A"), self.batch("B", 19, limit=200), self.batch("C", 16, limit=1)]
        summaries, rows = compare(batches, 1, 5000)
        self.assertEqual([r["wait"] for r in rows], [0,50,140,90,0,140,120,30,0])
        self.assertEqual([s["total_overdue"] for s in summaries], [139,139,20])
        self.assertTrue(all(s["finish"] == 170 for s in summaries))
        self.assertTrue(all(b.status == "待烘乾" for b in batches))

    def test_arrival_and_finish(self):
        s, rows = compare([self.batch("A"), self.batch("B", time=50)], 1, 5000)
        self.assertTrue(all(x["valid"] for x in s))
        self.assertTrue(all(r["wait"] == 0 for r in rows))

    def test_tie_by_id(self):
        _, rows = compare([self.batch("Z"), self.batch("A")], 1, 5000)
        self.assertEqual([r["wait"] for r in rows], [50,0]*3)

    def test_machine_counts(self):
        for n in (1,2,3):
            s, _ = compare([self.batch(str(i)) for i in range(6)], n, 5000)
            self.assertTrue(all(x["finish"] == 300//n for x in s))

    def test_oversized(self):
        s, _ = compare([self.batch("Big", weight=5001)], 1, 5000)
        self.assertTrue(all(x["oversized"] == 1 and not x["valid"] for x in s))

    def test_idle_machine_stall(self):
        s, _ = compare([self.batch("A")], 2, 5000)
        self.assertTrue(all(x["reason"] == "模擬無進展" and x["completed"] == 0 for x in s))

    def test_skipped_completion(self):
        s, _ = compare([self.batch("A"), self.batch("B", time=100)], 2, 5000)
        self.assertTrue(all("跳過" in x["reason"] for x in s))

    def test_invalid_inputs(self):
        b = self.batch("A")
        for batches in ([b,b], [self.batch("B", time=-1)]):
            with self.assertRaises(ValueError):
                compare(batches, 1, 5000)
        s, _ = compare([], 1, 5000)
        self.assertTrue(all(not x["valid"] for x in s))

    def test_many_batches(self):
        from test1 import GrainSchedulerEngine, Strategy
        from time import perf_counter
        engine = GrainSchedulerEngine([self.batch(f"B{i:03}") for i in range(501)], 1, 5000)
        start = perf_counter()
        for _ in range(500):
            engine.step(Strategy.FIFO)
        self.assertFalse(engine.is_finished())
        while not engine.is_finished():
            engine.step(Strategy.FIFO)
        self.assertEqual(engine.step_count, 502)
        print(f"501 simultaneous batches, FIFO: {perf_counter()-start:.3f} s")


if __name__ == "__main__":
    unittest.main()
