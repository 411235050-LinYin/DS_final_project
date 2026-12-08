# 花蓮稻穀排程比較實驗
本包使用上傳的 Python 版本，test1.py 為原樣備份。資料全部是課堂模擬。Windows 安裝含 Tcl/Tk 的 Python 3.10 以上，在 VS Code 開啟解壓縮的資料夾，用終端機執行：

    py -m pip install matplotlib
    py -m unittest -v test_scheduler.StatisticsTests
    py -m unittest -v test_scheduler
    py analysis.py --csv test_data.csv --dryers 1 --capacity 5000 --out demo
    py analysis.py --out default_case
    py test1.py

前兩個測試指令分別執行手工紀錄的統計驗證、完整的引擎測試。最後一行開啟組員的 GUI。CSV 由分析工具讀取，原 GUI 尚無 CSV 匯入。CLI 沿用核心內建樣本時省略 --csv。每次實驗可指定不同 --out 目錄保留結果。CSV 使用 UTF-8 BOM，可用 Excel 開啟。比較模組直接使用原引擎，不需要開啟 GUI，匯入原檔仍需要 Tkinter 與 Matplotlib。

## 介面與讀表
- summarize(batches, records, finished, reason) 純統計，回傳摘要 dict 與逐批列 list。records 代表已派工，完成批數由 status 判斷。未完成保留診斷明細，正式統計留空。
- compare(batches,num_dryers,capacity_kg) 每個策略重新複製輸入、清回待烘乾並新建引擎，回傳三列摘要與全部逐批資料。GUI 之後可傳 engine.initial_batches, engine.num_dryers, engine.capacity_kg。比較期間策略固定。
- main 讀 CSV 或 sample_hualien_batches，輸出 summary.csv、details.csv、comparison.png。summary 中 FIFO 即 FCFS。valid 是可比較旗標；oversized 包含於未完成數。詳細資料中的 end 表示派工紀錄的預計終點；看 status 判斷是否完成。
- wait = start − arrival，overdue = max(0, wait − limit)。late_pct 分母是該次完整輸入批數。finish 是模擬第 0 分鐘起算的最後完工時刻。gain_pct = 100 ×（基準 − 策略）/ 基準；分母為零或任一模擬無效時留空。wait_minus_fcfs 正值代表該批多等。
- 引擎每次派機會掃全部 n 批，把符合條件的 k 批逐一推入 heapq，再全部彈出。單次排名 O(n + k log(k+1))、額外 O(k)；一次派多台可多次排名。此版 FCFS 共用該方法。Heap 不是跨事件持續保留，急迫度於每次取排名時重算。
- test_data.csv 使用 GUI 的目標 14.5%。三批各 1000kg，模擬工時為 50、90、30 分。獨立單元測試另用 15% 目標搭配相同含水率差。
- 工時 max(15, int(max(1,初始−目標)×20 + 公噸數×10))。FCFS 分數為負到貨分鐘，高含水率分數為初始含水率×10−到貨分鐘×0.01；後者到貨項可能改變含水率不同的批次排名。急迫分數為 3×非負含水率差 + 2×時間急迫值。剩餘門檻分鐘 r=上限−已等；r≤0 時時間值為 100，否則為 100/(r+1)。重量只進工時與容量。係數均為本版程式設定。
## 核心問題重現與協調
1. 預設六批、兩台、各5000kg。H03=5600kg，預期明示無法派工，其餘皆能完成。實際三策略各完成4批，詳 default_case/details.csv。建議核心標記永久不可裝載，另修閒置機台事件選取，分開呈現不可處理與尚未完成。
2. A=1000kg、17%→15%、到貨0，兩台。第一步派A，預計50完成；下一步仍停在0，另一台閒置。建議無可派工時跳至最近的未來到貨或完工。
3. 同上，另加 B 於100到貨。第二步直接跳到100，A仍占用機台。預期先處理50完工。分析器偵測到跳過完工即中止。
4. 同時同分以批號字串破同分。反序登錄 Z、A，三策略皆先選 A。確認需求是否改用登錄序。相同 ID、時間、分數時 heap tuple 可能比較到不可排序的 GrainBatch；GUI 沒有唯一性檢查，分析入口已拒絕重複。
5. GUI中途切策略只更新排名；派工紀錄沿用，會混合多策略。新增資料也保留進度。套用機台參數才 reset；未到貨批次的 status 仍為待烘乾。建議與組員確認策略鎖定或重設、狀態與輸入檢核。
6. 單機501批集中到貨，用當前引擎需502步，GUI一鍵上限500。請顯示未完成原因；新增比較按鈕前先確認介面、公式及破同分規則。新版先替換測試目錄的 test1.py 再跑。已知缺陷重現測試在修正後應更新為正常行為斷言。
