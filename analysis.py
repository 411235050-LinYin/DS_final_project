"""花蓮稻穀排程比較。核心延遲匯入，統計函式可單獨測試。"""
import argparse
import csv
from dataclasses import replace
from math import isfinite
from pathlib import Path
from statistics import mean


def summarize(batches, records, finished, reason=""):
    """批次狀態來自引擎；records 是派工時寫入的預計起訖。"""
    by_id = {b.batch_id: b for b in batches}
    if len(by_id) != len(batches):
        raise ValueError("批號不可重複")
    assigned = {}
    for r in records:
        if r.batch_id not in by_id or r.batch_id in assigned:
            raise ValueError("紀錄批號未知或重複")
        if r.start_time < by_id[r.batch_id].arrival_time or r.end_time <= r.start_time:
            raise ValueError("紀錄時間不合理")
        assigned[r.batch_id] = r

    details = []
    for b in batches:
        r = assigned.get(b.batch_id)
        wait = r.start_time - b.arrival_time if r else None
        details.append(dict(batch_id=b.batch_id, status=b.status, arrival=b.arrival_time,
                            limit=b.safe_wait_limit, dryer=r.dryer_id if r else None,
                            start=r.start_time if r else None, end=r.end_time if r else None,
                            score=r.score if r else None, weight_kg=b.weight_kg,
                            moisture_in=b.moisture_in, wait=wait,
                            overdue=max(0, wait-b.safe_wait_limit) if r else None))
    done = sum(b.status == "已完成" for b in batches)
    valid = bool(batches) and finished and done == len(batches) == len(records) and not reason
    waits = [row["wait"] for row in details if row["wait"] is not None]
    excess = [row["overdue"] for row in details if row["overdue"] is not None]
    late = sum(x > 0 for x in excess)
    summary = dict(valid=valid, reason=reason or ("" if valid else "空資料或未全部完成"),
                   completed=done, unfinished=len(batches)-done,
                   mean_wait=mean(waits) if valid else None, max_wait=max(waits) if valid else None,
                   finish=max(r.end_time for r in records) if valid else None,
                   late_count=late if valid else None, late_pct=100*late/len(batches) if valid else None,
                   total_overdue=sum(excess) if valid else None, max_overdue=max(excess) if valid else None)
    return summary, details


def improvement(base, value):
    if base in (None, 0) or value is None:
        return None
    return 100*(base-value)/base


def compare(batches, num_dryers, capacity_kg):
    from test1 import GrainSchedulerEngine, Strategy

    if not isinstance(num_dryers, int) or num_dryers < 1 or not isfinite(capacity_kg) or capacity_kg <= 0:
        raise ValueError("請檢查機台數與容量")
    if len({b.batch_id for b in batches}) != len(batches):
        raise ValueError("批號不可重複")
    for b in batches:
        if not (b.batch_id.strip() and isfinite(b.weight_kg) and b.weight_kg > 0
                and 0 < b.moisture_target < b.moisture_in <= 100
                and isinstance(b.arrival_time, int) and b.arrival_time >= 0
                and isinstance(b.safe_wait_limit, int) and b.safe_wait_limit > 0):
            raise ValueError(f"批次資料無效：{b.batch_id}")
    summaries, rows = [], []
    baseline_waits = {}
    for strategy in (Strategy.FIFO, Strategy.HIGH_MOISTURE, Strategy.URGENCY):
        engine = GrainSchedulerEngine([replace(b, status="待烘乾") for b in batches],
                                     num_dryers, capacity_kg)
        reason = ""
        while not engine.is_finished():
            before = (engine.current_time, len(engine.records), tuple(b.status for b in engine.batches))
            engine.step(strategy)
            if any(d.current_batch_id is not None and d.busy_until < engine.current_time for d in engine.dryers):
                reason = "時間跳過未釋放的機台完工事件"
                break
            if before == (engine.current_time, len(engine.records), tuple(b.status for b in engine.batches)):
                reason = "模擬無進展"
                break
        summary, details = summarize(engine.batches, engine.records, engine.is_finished(), reason)
        summary.update(strategy=strategy.name, oversized=sum(b.weight_kg > capacity_kg for b in batches))
        baseline = summaries[0] if summaries else summary
        for key in ("mean_wait", "max_wait", "late_count"):
            summary[key+"_gain_pct"] = improvement(baseline[key], summary[key])
        summaries.append(summary)
        for row in details:
            row["strategy"] = strategy.name
            if strategy == Strategy.FIFO and summary["valid"]:
                baseline_waits[row["batch_id"]] = row["wait"]
            row["wait_minus_fcfs"] = (row["wait"] - baseline_waits[row["batch_id"]]
                                      if summary["valid"] and row["batch_id"] in baseline_waits else None)
        rows.extend(details)
    return summaries, rows


def save_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        if rows:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)


def main():
    from test1 import GrainBatch, sample_hualien_batches
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="省略時使用核心內建六批")
    parser.add_argument("--dryers", type=int, default=2)
    parser.add_argument("--capacity", type=float, default=5000)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    batches = sample_hualien_batches()
    if args.csv:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            batches = [GrainBatch(r["batch_id"], float(r["weight_kg"]), float(r["moisture_in"]),
                                  float(r["moisture_target"]), int(r["arrival_time"]),
                                  int(r["safe_wait_limit"])) for r in csv.DictReader(stream)]
    summaries, details = compare(batches, args.dryers, args.capacity)
    args.out.mkdir(exist_ok=True, parents=True)
    save_csv(args.out/"summary.csv", summaries)
    save_csv(args.out/"details.csv", details)
    from matplotlib.figure import Figure
    fig = Figure(figsize=(9, 4))
    for ax, key, title in zip(fig.subplots(1, 2), ("mean_wait", "late_count"),
                              ("Average wait (min)", "Batches over simulated limit")):
        for i, s in enumerate(summaries):
            if s["valid"]:
                ax.bar(i, s[key])
                ax.text(i, s[key], f"{s[key]:.2f}", ha="center", va="bottom")
            else:
                ax.text(i, 0, "N/A", ha="center")
        ax.set_xticks(range(3), ["FCFS", "Moisture", "Urgency"])
        ax.set_xlim(-.6, 2.6)
        ax.margins(y=.2)
        ax.set_title(title)
    fig.suptitle("Simulated grain batches")
    fig.tight_layout()
    fig.savefig(args.out/"comparison.png", dpi=150)
    for s in summaries:
        print(s["strategy"], s["reason"] or "完整", "完成批數", s["completed"],
              "平均等待", s["mean_wait"], "超時批數", s["late_count"])


if __name__ == "__main__":
    main()
