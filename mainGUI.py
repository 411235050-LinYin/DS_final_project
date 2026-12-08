from dataclasses import dataclass, field
from enum import Enum
import heapq
import tkinter as tk
from tkinter import ttk, messagebox

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


# 設定中文字型避免 Matplotlib 亂碼（依 Windows 常見字型嘗試）
plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


#定義三種排程策略名稱
class Strategy(str, Enum):
    URGENCY = "急迫度綜合評分"
    HIGH_MOISTURE = "高含水率優先"
    FIFO = "先到先烘 (FCFS)"


@dataclass
#代表一筆濕穀批次，封裝了屬性
class GrainBatch:
    batch_id: str
    weight_kg: float
    moisture_in: float       # 初始含水率 (%)
    moisture_target: float   # 目標含水率 (%)
    arrival_time: int        # 入庫時間 (分鐘)
    safe_wait_limit: int     # 最晚安全等待時間 (分鐘)
    status: str = "待烘乾"   # 待烘乾 / 烘乾中 / 已完成

    #估算烘乾所需分鐘數-drying_minutes()
    def drying_minutes(self) -> int:
        """依含水率差與穀重估算烘乾時間（分鐘）"""
        moisture_diff = max(1.0, self.moisture_in - self.moisture_target)
        return max(15, int(moisture_diff * 20.0 + (self.weight_kg / 1000.0) * 10.0))

    def calculate_score(self, current_time: int, strategy: Strategy) -> tuple[float, str]:
        """計算優先權分數與說明文字（分數越高越優先）"""
        waited = max(0, current_time - self.arrival_time)
        remaining_safe = self.safe_wait_limit - waited
        time_urgency = 100.0 if remaining_safe <= 0 else 100.0 / (remaining_safe + 1.0)
        moisture_gap = max(0.0, self.moisture_in - self.moisture_target)

        if strategy == Strategy.HIGH_MOISTURE:
            score = self.moisture_in * 10.0 - self.arrival_time * 0.01
            reason = f"含水率 {self.moisture_in:.1f}%，入庫 {self.arrival_time} 分"
            return score, reason

        if strategy == Strategy.FIFO:
            score = -float(self.arrival_time)
            reason = f"入庫時間 {self.arrival_time} 分（越早越先）"
            return score, reason

        # 預設：URGENCY（急迫度綜合評分）
        score = moisture_gap * 3.0 + time_urgency * 2.0
        reason = (
            f"含水率差 {moisture_gap:.1f}%×3 + 時間急迫 {time_urgency:.1f}×2 "
            f"(已等 {waited} 分 / 安全上限 {self.safe_wait_limit} 分)"
        )
        return score, reason


@dataclass
#代表一台烘乾機，記錄編號、容量上限
class Dryer:
    dryer_id: str
    capacity_kg: float
    busy_until: int = 0
    #目前烘哪一批（current_batch_id
    current_batch_id: str | None = None


'''代表一筆「已派工的歷史紀錄」（哪台烘乾機、哪一批、起訖時間、當時分數、含水率、重量），用來畫甘特圖與算平均等待時間。  '''
@dataclass
class ScheduleRecord:
    dryer_id: str
    batch_id: str
    start_time: int
    end_time: int
    score: float
    moisture_in: float
    weight_kg: float


class GrainSchedulerEngine:
    """排程核心：使用 Priority Queue (heapq) 進行批次挑選與時間推進"""

    def __init__(self, initial_batches: list[GrainBatch], num_dryers: int = 2, capacity_kg: float = 5000.0):
        self.initial_batches = [GrainBatch(**vars(b)) for b in initial_batches]
        self.num_dryers = num_dryers
        self.capacity_kg = capacity_kg
        self.reset(num_dryers, capacity_kg)

    def reset(self, num_dryers: int | None = None, capacity_kg: float | None = None):
        if num_dryers is not None:
            self.num_dryers = num_dryers
        if capacity_kg is not None:
            self.capacity_kg = capacity_kg

        self.current_time: int = 0
        self.step_count: int = 0
        self.batches: list[GrainBatch] = [GrainBatch(**vars(b)) for b in self.initial_batches]
        self.dryers: list[Dryer] = [
            Dryer(f"烘乾機-{i + 1}", self.capacity_kg) for i in range(self.num_dryers)
        ]
        self.records: list[ScheduleRecord] = []
        self.last_logs: list[str] = ["系統已重設，點擊「單步推進」開始排程模擬。"]

    def add_batch(self, batch: GrainBatch):
        self.initial_batches.append(GrainBatch(**vars(batch)))
        self.batches.append(GrainBatch(**vars(batch)))
        self.last_logs.append(f"新增批次 {batch.batch_id}（{batch.weight_kg}kg，含水率 {batch.moisture_in}%，入庫 {batch.arrival_time} 分）。")

    def is_finished(self) -> bool:
        all_done = all(b.status == "已完成" for b in self.batches)
        all_free = all(d.current_batch_id is None for d in self.dryers)
        return all_done and all_free

    def get_candidate_ranking(self, strategy: Strategy) -> list[tuple[int, float, GrainBatch, str]]:
        """回傳目前可排程候選清單（已依 Heap 順序彈出排序）：(名次, 分數, 批次, 說明)"""
        heap: list[tuple[float, int, str, GrainBatch, str]] = []
        for b in self.batches:
            if b.status == "待烘乾" and b.arrival_time <= self.current_time:
                score, reason = b.calculate_score(self.current_time, strategy)
                # heapq 為 min-heap：以 -score 讓高分先出，同分則以 arrival_time 小者 (FIFO) 優先
                heapq.heappush(heap, (-score, b.arrival_time, b.batch_id, b, reason))

        ranked: list[tuple[int, float, GrainBatch, str]] = []
        rank = 1
        while heap:
            neg_score, _, _, batch, reason = heapq.heappop(heap)
            ranked.append((rank, -neg_score, batch, reason))
            rank += 1
        return ranked

    def step(self, strategy: Strategy) -> bool:
        """推進到下一個關鍵事件時間點，並為空閒烘乾機指派批次。回傳是否仍有動作。"""
        if self.is_finished():
            self.last_logs = ["所有稻穀批次皆已完成烘乾！"]
            return False

        self.step_count += 1
        logs: list[str] = []

        # 1. 若目前沒有空閒烘乾機，將時間推進到最早完工的烘乾機時間
        free_dryers = [d for d in self.dryers if d.current_batch_id is None]
        if not free_dryers:
            busy_dryers = [d for d in self.dryers if d.current_batch_id is not None]
            next_t = min(d.busy_until for d in busy_dryers)
            self.current_time = max(self.current_time, next_t)
            logs.append(f"時間推進至第 {self.current_time} 分鐘（等待烘乾機完工）。")

        # 2. 釋放所有在 current_time 已完工的烘乾機
        for d in self.dryers:
            if d.current_batch_id is not None and d.busy_until <= self.current_time:
                finished_id = d.current_batch_id
                for b in self.batches:
                    if b.batch_id == finished_id:
                        b.status = "已完成"
                logs.append(f"{d.dryer_id} 於第 {self.current_time} 分鐘完成批次 {finished_id}。")
                d.current_batch_id = None

        # 3. 檢查是否有尚未抵達的待烘乾批次；若排隊區暫無批次但還有未來批次，推進時間
        waiting_now = [b for b in self.batches if b.status == "待烘乾" and b.arrival_time <= self.current_time]
        remaining_future = [b for b in self.batches if b.status == "待烘乾" and b.arrival_time > self.current_time]
        free_dryers = [d for d in self.dryers if d.current_batch_id is None]

        if not waiting_now and remaining_future and free_dryers:
            next_arrival = min(b.arrival_time for b in remaining_future)
            self.current_time = max(self.current_time, next_arrival)
            logs.append(f"目前無待烘乾濕穀，時間推進至下一批入庫時間：第 {self.current_time} 分鐘。")

        # 4. 為空閒烘乾機從 Priority Queue 挑選可裝載且優先權最高的批次
        free_dryers = [d for d in self.dryers if d.current_batch_id is None]
        for dryer in free_dryers:
            ranked = self.get_candidate_ranking(strategy)
            if not ranked:
                break

            chosen_batch = None
            chosen_score = 0.0
            chosen_reason = ""

            for _, score, batch, reason in ranked:
                if batch.weight_kg <= dryer.capacity_kg:
                    chosen_batch = batch
                    chosen_score = score
                    chosen_reason = reason
                    break
                else:
                    logs.append(
                        f"  · 批次 {batch.batch_id}（{batch.weight_kg:.0f}kg）超過 {dryer.dryer_id} 容量（{dryer.capacity_kg:.0f}kg），暫時跳過。"
                    )

            if chosen_batch is not None:
                duration = chosen_batch.drying_minutes()
                start_t = self.current_time
                end_t = start_t + duration
                chosen_batch.status = "烘乾中"
                dryer.current_batch_id = chosen_batch.batch_id
                dryer.busy_until = end_t

                self.records.append(
                    ScheduleRecord(
                        dryer_id=dryer.dryer_id,
                        batch_id=chosen_batch.batch_id,
                        start_time=start_t,
                        end_time=end_t,
                        score=chosen_score,
                        moisture_in=chosen_batch.moisture_in,
                        weight_kg=chosen_batch.weight_kg,
                    )
                )
                logs.append(
                    f"▶ 第 {start_t} 分鐘：{dryer.dryer_id} 派工給【{chosen_batch.batch_id}】"
                    f"（預估 {duration} 分鐘，至 {end_t} 分完工；分數 {chosen_score:.2f}：{chosen_reason}）"
                )

        if not logs:
            logs.append(f"第 {self.current_time} 分鐘：無可新指派的批次。")

        self.last_logs = logs
        return True

    def avg_waiting_time(self) -> float:
        """計算已開始烘乾批次的平均等待時間（分鐘）"""
        if not self.records:
            return 0.0
        arrival_map = {b.batch_id: b.arrival_time for b in self.batches}
        waits = [max(0, r.start_time - arrival_map[r.batch_id]) for r in self.records]
        return sum(waits) / len(waits)


def sample_hualien_batches() -> list[GrainBatch]:
    """花蓮稻作收割期模擬批次（含高含水率、一般批次與超重批次測試）"""
    return [
        GrainBatch("H01", 4200, 29.0, 14.5, arrival_time=0,  safe_wait_limit=180),
        GrainBatch("H02", 3600, 32.0, 14.5, arrival_time=10, safe_wait_limit=120),
        GrainBatch("H03", 5600, 28.5, 14.5, arrival_time=15, safe_wait_limit=150),  # 預設單機 5000kg 時會示範跳過
        GrainBatch("H04", 4500, 26.5, 14.5, arrival_time=20, safe_wait_limit=240),
        GrainBatch("H05", 3800, 30.5, 14.5, arrival_time=35, safe_wait_limit=140),
        GrainBatch("H06", 4100, 27.0, 14.5, arrival_time=45, safe_wait_limit=200),
    ]

#SchedulerApp（tk.Tk 視窗介面): 
"""負責按鈕、下拉選單、輸入框、表格（Treeview）、文字紀錄與 
matplotlib 甘特圖繪製；本身不寫排程演算法，只呼叫 self.engine 的方法並刷新畫面。
"""
class SchedulerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("花蓮稻穀烘乾批次排程系統（Priority Queue + 甘特圖展示）")
        self.geometry("1280x820")

        self.engine = GrainSchedulerEngine(sample_hualien_batches(), num_dryers=2, capacity_kg=5000.0)
        self._build_ui()
        self._refresh_all()

    def _build_ui(self):
        # 上方控制列
        ctrl = ttk.LabelFrame(self, text="排程控制與參數設定", padding=8)
        ctrl.pack(fill=tk.X, padx=10, pady=(8, 4))

        ttk.Label(ctrl, text="排程策略：").grid(row=0, column=0, padx=(2, 4))
        self.strategy_var = tk.StringVar(value=Strategy.URGENCY.value)
        self.strategy_combo = ttk.Combobox(
            ctrl,
            textvariable=self.strategy_var,
            values=[s.value for s in Strategy],
            state="readonly",
            width=18,
        )
        self.strategy_combo.grid(row=0, column=1, padx=(0, 10))
        self.strategy_combo.bind("<<ComboboxSelected>>", lambda _e: self._refresh_queue_and_stats())

        ttk.Label(ctrl, text="烘乾機數量：").grid(row=0, column=2, padx=(4, 2))
        self.dryer_num_var = tk.IntVar(value=2)
        ttk.Spinbox(ctrl, from_=1, to=6, textvariable=self.dryer_num_var, width=5).grid(row=0, column=3, padx=(0, 10))

        ttk.Label(ctrl, text="單機容量(kg)：").grid(row=0, column=4, padx=(4, 2))
        self.capacity_var = tk.DoubleVar(value=5000.0)
        ttk.Entry(ctrl, textvariable=self.capacity_var, width=8).grid(row=0, column=5, padx=(0, 12))

        ttk.Button(ctrl, text="套用並重設", command=self._reset_simulation).grid(row=0, column=6, padx=3)
        ttk.Button(ctrl, text="單步推進 (Next Step)", command=self._on_step).grid(row=0, column=7, padx=3)
        ttk.Button(ctrl, text="一鍵完成模擬", command=self._on_run_all).grid(row=0, column=8, padx=3)
        ttk.Button(ctrl, text="載入花蓮範例", command=self._load_sample).grid(row=0, column=9, padx=3)

        # 新增批次表單列
        add_frame = ttk.LabelFrame(self, text="新增濕穀批次", padding=6)
        add_frame.pack(fill=tk.X, padx=10, pady=4)

        self.in_id = tk.StringVar(value="H07")
        self.in_weight = tk.StringVar(value="4000")
        self.in_moist = tk.StringVar(value="31.5")
        self.in_arrival = tk.StringVar(value="25")
        self.in_safe = tk.StringVar(value="130")

        for idx, (label, var, w) in enumerate([
            ("批次編號", self.in_id, 8),
            ("重量(kg)", self.in_weight, 8),
            ("含水率(%)", self.in_moist, 8),
            ("入庫時間(分)", self.in_arrival, 8),
            ("安全等待(分)", self.in_safe, 8),
        ]):
            ttk.Label(add_frame, text=f"{label}：").grid(row=0, column=idx * 2, padx=(4, 2))
            ttk.Entry(add_frame, textvariable=var, width=w).grid(row=0, column=idx * 2 + 1, padx=(0, 8))

        ttk.Button(add_frame, text="加入批次", command=self._on_add_batch).grid(row=0, column=10, padx=6)

        # 中間主區域：左側佇列與決策說明，右側甘特圖
        main_pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 8))

        left_panel = ttk.Frame(main_pane)
        right_panel = ttk.Frame(main_pane)
        main_pane.add(left_panel, weight=1)
        main_pane.add(right_panel, weight=2)

        # 左上：目前候選 Priority Queue 排序
        pq_box = ttk.LabelFrame(left_panel, text="目前待烘乾 Priority Queue 排序（高分優先 / 同分 FIFO）", padding=6)
        pq_box.pack(fill=tk.BOTH, expand=True, pady=(0, 6))

        cols = ("rank", "id", "weight", "moist", "arrival", "score", "status")
        self.tree = ttk.Treeview(pq_box, columns=cols, show="headings", height=9)
        headings = {
            "rank": "順位",
            "id": "批次",
            "weight": "重量(kg)",
            "moist": "含水率(%)",
            "arrival": "入庫(分)",
            "score": "分數",
            "status": "狀態",
        }
        widths = {"rank": 48, "id": 60, "weight": 80, "moist": 80, "arrival": 72, "score": 78, "status": 68}
        for c in cols:
            self.tree.heading(c, text=headings[c])
            self.tree.column(c, width=widths[c], anchor=tk.CENTER)
        self.tree.pack(fill=tk.BOTH, expand=True)

        # 左下：決策紀錄與統計資訊
        log_box = ttk.LabelFrame(left_panel, text="排程決策說明與統計摘要", padding=6)
        log_box.pack(fill=tk.BOTH, expand=True)

        self.stats_label = ttk.Label(log_box, text="", font=("Microsoft JhengHei", 10, "bold"))
        self.stats_label.pack(anchor=tk.W, pady=(0, 4))

        self.log_text = tk.Text(log_box, height=11, wrap=tk.WORD, font=("Microsoft JhengHei", 9))
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # 右側：甘特圖
        gantt_box = ttk.LabelFrame(right_panel, text="烘乾機批次排程甘特圖（Gantt Chart）", padding=6)
        gantt_box.pack(fill=tk.BOTH, expand=True)

        self.fig, self.ax = plt.subplots(figsize=(7.5, 5.5))
        self.canvas = FigureCanvasTkAgg(self.fig, master=gantt_box)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _current_strategy(self) -> Strategy:
        for s in Strategy:
            if s.value == self.strategy_var.get():
                return s
        return Strategy.URGENCY

    def _reset_simulation(self):
        try:
            n_dryers = int(self.dryer_num_var.get())
            cap = float(self.capacity_var.get())
            if n_dryers < 1 or cap <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("輸入錯誤", "烘乾機數量需 >= 1，單機容量需大於 0。")
            return
        self.engine.reset(n_dryers, cap)
        self._refresh_all()

    def _load_sample(self):
        self.engine = GrainSchedulerEngine(
            sample_hualien_batches(),
            num_dryers=int(self.dryer_num_var.get()),
            capacity_kg=float(self.capacity_var.get()),
        )
        self._refresh_all()

    def _on_add_batch(self):
        try:
            bid = self.in_id.get().strip()
            w = float(self.in_weight.get())
            m = float(self.in_moist.get())
            arr = int(self.in_arrival.get())
            safe = int(self.in_safe.get())
            if not bid or w <= 0 or m <= 14.5 or safe <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("資料格式錯誤", "請確認批次編號、重量、含水率（>14.5%）、入庫時間與安全等待時間格式正確。")
            return

        new_b = GrainBatch(bid, w, m, 14.5, arr, safe)
        self.engine.add_batch(new_b)
        # 自動產生下一個預設編號
        self.in_id.set(f"H{len(self.engine.initial_batches) + 1:02d}")
        self._refresh_all()

    def _on_step(self):
        self.engine.step(self._current_strategy())
        self._refresh_all()

    def _on_run_all(self):
        guard = 0
        while not self.engine.is_finished() and guard < 500:
            self.engine.step(self._current_strategy())
            guard += 1
        self._refresh_all()

    def _refresh_queue_and_stats(self):
        strategy = self._current_strategy()
        for item in self.tree.get_children():
            self.tree.delete(item)

        ranked = self.engine.get_candidate_ranking(strategy)
        ranked_ids = {b.batch_id for _, _, b, _ in ranked}

        for rank, score, b, _ in ranked:
            self.tree.insert("", tk.END, values=(
                f"#{rank}",
                b.batch_id,
                f"{b.weight_kg:.0f}",
                f"{b.moisture_in:.1f}",
                b.arrival_time,
                f"{score:.2f}",
                b.status,
            ))

        # 列出尚未抵達或正在烘乾／已完成的批次
        for b in self.engine.batches:
            if b.batch_id not in ranked_ids:
                self.tree.insert("", tk.END, values=(
                    "-",
                    b.batch_id,
                    f"{b.weight_kg:.0f}",
                    f"{b.moisture_in:.1f}",
                    b.arrival_time,
                    "-",
                    b.status,
                ))

        done_count = sum(1 for b in self.engine.batches if b.status == "已完成")
        total_count = len(self.engine.batches)
        self.stats_label.config(
            text=(
                f"目前模擬時間：{self.engine.current_time} 分鐘  |  "
                f"已完成：{done_count}/{total_count} 批  |  "
                f"平均等待時間：{self.engine.avg_waiting_time():.1f} 分鐘"
            )
        )

        self.log_text.delete("1.0", tk.END)
        for line in self.engine.last_logs:
            self.log_text.insert(tk.END, line + "\n")

    def _refresh_gantt(self):
        self.ax.clear()
        dryers = [d.dryer_id for d in self.engine.dryers]
        y_pos = {name: idx for idx, name in enumerate(dryers)}

        # 不同批次用不同顏色區分
        palette = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6", "#9D755D"]
        batch_ids = [b.batch_id for b in self.engine.batches]
        color_map = {bid: palette[i % len(palette)] for i, bid in enumerate(batch_ids)}

        max_end = max(10, self.engine.current_time)
        for r in self.engine.records:
            if r.dryer_id not in y_pos:
                continue
            y = y_pos[r.dryer_id]
            duration = max(1, r.end_time - r.start_time)
            max_end = max(max_end, r.end_time)

            self.ax.barh(
                y=y,
                width=duration,
                left=r.start_time,
                height=0.48,
                color=color_map.get(r.batch_id, "#4C78A8"),
                edgecolor="black",
                alpha=0.88,
            )
            self.ax.text(
                r.start_time + duration / 2,
                y,
                f"{r.batch_id}\n({r.moisture_in}%)",
                ha="center",
                va="center",
                color="white",
                fontsize=8.5,
                fontweight="bold",
            )

        # 標示目前模擬時間線
        self.ax.axvline(self.engine.current_time, color="crimson", linestyle="--", linewidth=1.3, label=f"目前時間 ({self.engine.current_time}分)")

        self.ax.set_yticks(list(y_pos.values()))
        self.ax.set_yticklabels(dryers)
        self.ax.set_xlabel("模擬時間（分鐘）")
        self.ax.set_ylabel("烘乾機")
        self.ax.set_xlim(0, max_end * 1.08)
        self.ax.set_ylim(-0.6, len(dryers) - 0.4)
        self.ax.grid(axis="x", linestyle=":", alpha=0.6)
        self.ax.legend(loc="upper right", fontsize=8)
        self.fig.tight_layout()
        self.canvas.draw()

    def _refresh_all(self):
        self._refresh_queue_and_stats()
        self._refresh_gantt()


if __name__ == "__main__":
    app = SchedulerApp()
    app.mainloop()