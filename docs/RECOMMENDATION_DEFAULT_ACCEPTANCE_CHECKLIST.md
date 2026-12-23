# 預設推薦版本與驗收清單

2026-11-20 凍結瀏覽、加購、購買的候選與主要基準。固定版本為 Git commit `cf975e5593e6e82b5169f991e5b20b9086ff26d4`。本頁的[機器可讀清單](../reports/mainline/recommendation_default_freeze_20261120.json)列出程式和公開報告的 Git 物件 ID，以及本機資料的大小、SHA-256 與八月名冊指紋。[驗收門檻](RECOMMENDATION_DEFAULT_ACCEPTANCE.md)

第一輪正式比較沿用 2015-05-04 至 2015-08-01 前的固定訓練版本。以下重現使用 2015-08-01 至 2015-09-01 前的開發名冊，時間一律為 UTC、起點含而終點不含。2026-11-20 的版本清單由既有八月證據核對；九月保留測試繼續封存。

## 固定版本、程式與報告

| 場景 | 候選與主要基準 | 凍結的程式入口 | 八月證據 |
| --- | --- | --- | --- |
| 瀏覽 | **K1 v1** 以精確 Jaccard 排序，選最多 500 段符合資格的歷史瀏覽，依既有 P0 規則處理平手與補位。**C1 v1 留一席**保留原共現榜前九名。最新合格瀏覽商品未上榜才換第十名，同時點按商品編號升序。 | K1 訓練和排名在 [retailrocket_session_knn.py](../scripts/retailrocket_session_knn.py)，完整八月核對走 [run_k1_august_readback_v1.py](../scripts/run_k1_august_readback_v1.py) 和 [summarize_k1_august_readback_v1.py](../scripts/summarize_k1_august_readback_v1.py)。C1 用 [retailrocket_cooccurrence.py](../scripts/retailrocket_cooccurrence.py)，留一席用 [evaluate_recency_slot.py](../scripts/evaluate_recency_slot.py)。 | [K1](../reports/stage12/k1_august_readback_20261119.json) · [C1 留一席](../reports/stage10/recency_slot_validation_201508.json) · [第 1 名](../reports/stage12/retailrocket_browse_rank_one_201508.json) |
| 加購 | **共同加購優先，熱門加購補滿十席**。基準 **只補空榜**。同一購物階段內的配對要有至少兩位不同訪客支持，熱門榜按訓練期加購事件數。 | [evaluate_cart_recommendations.py](../scripts/evaluate_cart_recommendations.py) 建原榜，[verify_cart_validation.py](../scripts/verify_cart_validation.py) 重建查詢與原榜，[evaluate_cart_popular_fill.py](../scripts/evaluate_cart_popular_fill.py) 的 `popular_fill` 和 `empty_fallback` 重現兩種規則。 | [原兩榜與查詢收據](../reports/stage13/retailrocket_cart_next_add_201508.json) · [補位與基準](../reports/stage13/retailrocket_cart_popular_fill_201508.json) |
| 購買 | **共同購買優先，熱門購買補滿十席**。基準 **只補空榜**。按匿名訪客鍵和交易鍵分組，每筆交易內同商品只計一次。配對要有至少兩位不同訪客支持，熱門榜按含該商品的交易數。 | [evaluate_purchase_baskets.py](../scripts/evaluate_purchase_baskets.py) 建交易群組、原榜與名冊，[evaluate_purchase_popular_fill.py](../scripts/evaluate_purchase_popular_fill.py) 以共同購買來源跑相同補位規則。 | [原兩榜與查詢收據](../reports/stage13/retailrocket_purchase_basket_201508.json) · [補位與基準](../reports/stage13/retailrocket_purchase_popular_fill_201508.json) |

加購與購買的補滿都先保留共同項目的原名次，再依各自的熱門榜順序跳過重複項，補到十件。只補空榜在有共同項目時，原樣保留短榜。兩者均排除起點商品，分數同分時按商品編號數值升序。[瀏覽時間與商品資格契約](contracts/retailrocket_recommendation_v1.json) · [K1 固定規則](contracts/retailrocket_session_knn_paired_v1.json)

## 固定的八月名冊與訓練資料

| 場景 | 覆蓋率／命中分母 | 每一列如何識別 | 資料從哪裡來 |
| --- | ---: | --- | --- |
| 瀏覽 | 166,897／166,897 | 訪客鍵、該次瀏覽開始毫秒、查詢毫秒。目標為同次瀏覽下一個時點的去重商品。 | K1 與 C1 封存的 `queries.jsonl` 同名冊。K1 的完整路徑是 `shop-mysql-runtime/retailrocket_session_knn_paired_v1/queries.jsonl`，C1 位於 `shop-mysql-runtime/retailrocket_cooccurrence_paired_v1/`。留一席重現另讀該目錄的 `oracle.sqlite`。 |
| 加購 | 14,725／4,266 | 訪客鍵、加購毫秒、起點商品。超過 30 分鐘無瀏覽或加購才切開購物階段。只用同階段下一個嚴格較晚的加購時點。 | `shop-mysql-runtime/retailrocket_dataset_v1/builder.sqlite`。全部加購機會計覆蓋。下一個時點只重加起點或沒有下一個時點的查詢只計覆蓋。名冊由程式重建並與公開指紋比對。 |
| 購買 | 4,613／1,477 | 訪客鍵、交易鍵、起點商品。目標為同交易群組內其他不同商品。 | 同一份 `builder.sqlite`。單件交易計覆蓋，其餘可評分。名冊由程式重建並與公開指紋比對。 |

瀏覽用 Stage 8 的 `baskets.csv`、`queries.csv` 與 `catalog.csv` 做名冊和時間核對，K1 的訓練身分和已保存的 sessions、postings 由清單及原 [Stage 12 入口收據](../reports/stage12/retailrocket_session_knn_v1_validation_entry_specification.json)鎖定。C1 的訓練支持度和 P0 訓練熱門次數也有獨立綁定。購買與加購依固定訓練窗從同一個來源資料庫重建模型。知悉查詢的目標商品仍可能沒有訓練支持，這些可評分查詢都留在分母。

本機資料由已驗收保存包還原到上表路徑。GitHub 保存程式、聚合報告和校驗值。以下使用 PowerShell 7，從含既有 `.venv` 與私有資料的專案根目錄執行。若工作目錄的程式已變更，先用獨立工作目錄取出凍結 commit，再按原路徑安裝環境及還原授權資料。

## 先驗版本，再重現八月

- [ ] 查核凍結 commit、程式與報告，並核對私有資料的大小和 SHA-256。完整 K1 原始驗算另沿用 Stage 12 入口的相依來源檢查。
- [ ] 先在八月重現報告，檢查名冊指紋、覆蓋與可評分分母、命中數、首次命中和數值門檻。
- [ ] 將輸出留在全新的 Git 忽略目錄，保存命令、實際 Python／SQLite／NumPy 版本與退出碼。

```powershell
$freeze = Get-Content -Raw 'reports/mainline/recommendation_default_freeze_20261120.json' | ConvertFrom-Json
git cat-file -e "$($freeze.frozen_git_commit)^{commit}"
if ($LASTEXITCODE -ne 0) { throw '找不到凍結 commit' }

$tracked = @($freeze.shared_tracked)
foreach ($scenario in $freeze.scenarios.PSObject.Properties) { $tracked += @($scenario.Value.tracked) }
foreach ($item in ($tracked | Sort-Object path -Unique)) {
    $actual = git hash-object -- $item.path
    if ($LASTEXITCODE -ne 0 -or $actual -ne $item.git_blob) { throw "版本不符 $($item.path)" }
}
$private = @($freeze.shared_private_database) + @($freeze.scenarios.browse.private_inputs)
foreach ($item in $private) {
    $file = Get-Item -LiteralPath $item.path -ErrorAction Stop
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    if ($file.Length -ne $item.bytes -or $hash -ine $item.sha256) { throw "資料校驗不符 $($item.path)" }
}
```

本輪已查核 33 份 Git 版本綁定及 14 份本機資料綁定。

這是八月的可執行入口。瀏覽快速重現可先用上次已完成的 K1 驗算目錄重讀收據。要從本機保存包重新執行完整獨立驗算，依[K1 七階段命令](STAGE12_K1_AUGUST_READBACK_20261119.md#在本機重現)建立新的私有目錄，再把下列 `$k1Archive` 指到新目錄。

```powershell
$run = '.runtime/verification/default-acceptance-' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
$python = '.\.venv\Scripts\python.exe'
$k1Archive = 'shop-mysql-runtime/verification/k1-august-readback-20261119/run-01'

& $python -B -m scripts.summarize_k1_august_readback_v1 --out $k1Archive --report "$run/browse-k1.json"
if ($LASTEXITCODE -ne 0) { throw 'K1 收據核對失敗' }
& $python -B -m scripts.read_august_browse_rank_one | Set-Content -Encoding utf8NoBOM "$run/browse-rank-one.json"
if ($LASTEXITCODE -ne 0) { throw '瀏覽首位重讀失敗' }
& $python -B -m scripts.evaluate_recency_slot | Set-Content -Encoding utf8NoBOM "$run/browse-recency.json"
if ($LASTEXITCODE -ne 0) { throw 'C1 留一席重現失敗' }
& $python -B -m scripts.evaluate_cart_popular_fill --report "$run/cart-fill.json"
if ($LASTEXITCODE -ne 0) { throw '加購補位重現失敗' }
& $python -B -m scripts.evaluate_purchase_popular_fill --report "$run/purchase-fill.json"
if ($LASTEXITCODE -ne 0) { throw '購買補位重現失敗' }
```

本輪從已完成的 K1 驗算目錄重算摘要，五份八月輸出皆與公開報告相同。若重跑完整 K1 七階段，按下列比較固定設定、訓練、名冊與指標，執行時間和資源另留在當次報告。

```powershell
@'
import json
from pathlib import Path
import sys

run = Path(sys.argv[1])
references = {
    "browse-k1.json": "reports/stage12/k1_august_readback_20261119.json",
    "browse-rank-one.json": "reports/stage12/retailrocket_browse_rank_one_201508.json",
    "browse-recency.json": "reports/stage10/recency_slot_validation_201508.json",
    "cart-fill.json": "reports/stage13/retailrocket_cart_popular_fill_201508.json",
    "purchase-fill.json": "reports/stage13/retailrocket_purchase_popular_fill_201508.json",
}
for filename, reference in references.items():
    actual = json.loads((run / filename).read_bytes())
    expected = json.loads(Path(reference).read_bytes())
    if filename == "browse-k1.json":
        keys = ("status", "scope", "source_evidence", "cohort", "training", "results")
        actual, expected = ([report[key] for key in keys] for report in (actual, expected))
    if actual != expected:
        raise SystemExit(f"August evidence mismatch: {filename}")
    print(f"Verified {filename}")
'@ | & $python -B - $run
if ($LASTEXITCODE -ne 0) { throw '八月證據比對失敗' }
```

## 正式驗收的執行順序

成對計分入口已可讀取已整理的名冊與兩榜，並以合成資料及八月結果核對。正式執行前仍須取得另一份獲准的名冊，接上該來源的排名與查詢產生流程，核對資料和訓練來源後才出分。[計分入口與核對命令](#paired-scorer)

若選擇已封存的九月窗口，正式規格須先處理與既有 P0 最終重擬合、測試角色和使用紀錄關卡的關係，再取得明確執行授權。這份清單固定的是原訓練窗的模型。若既有關卡要求重擬合，需另存模型版本、校驗值及比較規格，再進行首筆評分。[既有預留測試關卡](STAGE10_RETAILROCKET_C1_P0_RESEARCH_HANDOFF_V1.md#預留測試維持鎖定)

1. **先核准名冊。** 取得要驗的場景、來源授權、UTC 窗、來源版本及校驗值。按上表規則及同一時間窗重建鍵、候選資格與目標，鎖定覆蓋名冊和可評分名冊的完整順序、筆數及指紋。只有覆蓋、沒有可評分目標的查詢將目標記為未知，避免被算成未命中。瀏覽沿用事前商品目錄、同階段目標與成熟邊界。加購照既有切段，購買按交易鍵組成目標集合。
2. **用固定訓練版本產生兩榜。** 只取訓練窗口的支持度、模型、熱門次數。每場景建立成對帳本，每列保留查詢鍵、匿名訪客鍵、是否可評分、完整目標集合、候選排序、基準排序及逐席來源。核對兩臂逐筆鍵與目標一致，缺列、重複鍵、跨窗目標或商品資格不符時停止核對並記錄差異。
3. **重算門檻。** 覆蓋分母包含全部固定查詢，先報至少一件和列滿十件的比例，再在可評分名冊上算 Hit@10、第 1 名命中率與 MRR@10。候選須列滿 100% 十席，首位命中率不得低於基準，並達各場景命中率與 MRR@10 的最低增益。以同一查詢對照兩臂，報新增、失去及首次命中移動，補位席位按來源另報。判定使用未四捨五入的比例。
4. **重算成對區間。** 從可評分名冊取訪客鍵，按數值升序。每一訪客先彙總可評分筆數 `n_v` 和候選減基準的命中數 `d_v`。用清單指定的 NumPy PCG64 和種子 20261120，有放回地抽取可評分名冊的訪客數，做 2,000 組。每組用抽到的訪客權重 `w_v` 計算 `sum(w_v*d_v)/sum(w_v*n_v)`，取線性插值的 2.5 和 97.5 百分位。下限須大於 0。可評分名冊為空時，記錄原因並維持待驗。
5. **保存證據後決定採用。** 保存凍結 commit、正式入口版本、資料批准與指紋、兩個分母、成對數值與逐項判定。原始查詢帳本留在私有目錄，公開報告用彙總值和校驗值。全部門檻通過才進入預設切換決策，缺資料或門檻未過時維持已驗收的展示方式。

八月先驗門檻的比較順序與公式見[預設推薦採用門檻](RECOMMENDATION_DEFAULT_ACCEPTANCE.md)。

<a id="recommendation-handoff-plan"></a>

### 一次檢查收到的推薦名冊

在 `--plan` 指令後加 `--summary` 可先看各場景概況。`preflight_status` 代表名冊預檢，`scoring_status` 表示本次是否計分。整批為 `pending_data` 時，其他場景仍可能已完成。若想查某一場景缺哪些檔案，請移除 `--summary` 查閱原報告。搭配 `--save-preflight` 時，存下的仍是完整預檢收據。

完成計分後，查 `gained_hits`、`lost_hits`、`net_hits` 與 `failed_gates`。若可計分查詢為零，這些欄位都是 `null`。`synthetic` 場景只供演練，`adoption_gates_met` 維持 `null`，不得據此認定通過正式採用門檻。

<a id="synthetic-recommendation-handoff"></a>

**還沒有名冊時先用合成範例**

```powershell
$demo = & .\.venv\Scripts\python.exe -B -m scripts.rehearse_recommendation_handoff
if ($LASTEXITCODE -ne 0) { throw '請確認輸出目錄尚未存在' }
$example = $demo | ConvertFrom-Json
$example
```

演練會建立 `.runtime/examples/recommendation-handoff-v1`，可用 `--output` 指定其他新目錄。瀏覽含 2 筆有後續行為的查詢和歷史前綴，加購、購買各 3 筆，各有 1 筆僅計入覆蓋。三份名冊都標示 `synthetic`。每次執行都會核對計畫、名冊與預檢檔案指紋，不使用正式收件、原始事件或訓練索引。

可先對照演練輸出，`coverage_queries` 應為 8、`scorable_queries` 為 6、`scored_scenarios` 為 0。12 月 23 日在原始檔重建與雙備份還原的兩份複本測試，三種場景各有 2 筆可評分。經原收據指紋核對後的兩份計分結果相同。合成名冊的 `adoption_gates_met` 均為 `null`，不據此決定採用。

<a id="roster-zh"></a>

### 用中文查看交接狀態

用上方的 `$example` 試跑。第一行只讀已保存收據，第二行以原指紋重查目前的名冊，兩者都不計分。

```powershell
python -m scripts.check_recommendation_handoff --check-preflight $example.receipt --expect-preflight-sha256 $example.preflight_save.sha256 --markdown
python -m scripts.check_recommendation_handoff --plan $example.plan --expect-preflight $example.receipt --expect-preflight-sha256 $example.preflight_save.sha256 --markdown
```

- 先看每個場景的「預檢」與「計分」。同一批中有場景待補件時，其他場景仍可能已完成。命令回傳 2 表示待補件，1 表示核對不符。中文表不輸出私有檔名和錯誤原文，需要逐項排查時請在本機移除 `--markdown`。
- 「查詢」包含未評分的部分。只有已計分且有可評分查詢的場景才會列出命中增減。合成名冊一律標為「演練不判定」。通過指標門檻仍需核對適用範圍及採用授權。
- 用 `--compare-preflight` 比較版本時，帶入舊收據指紋即可檢查查詢和訪客筆數變化。即使整期淨增減為零，也要看有幾個 UTC 日的查詢數變動。
- 用 `--save-preflight` 時，存檔仍是完整收據。中文表會列出新收據的 SHA-256。請將指紋另外保管。若要精簡 JSON，將 `--markdown` 改為 `--summary`，限搭配 `--plan` 使用。

若本機已具備完整推薦訓練，可另外試跑以下指令。此處使用剛產生的指紋來演練流程。虛構商品與訪客的命中率不供採用決策。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --plan $example.plan --expect-preflight $example.receipt --expect-preflight-sha256 $example.preflight_save.sha256 --score
```

**收到正式授權名冊後**

在私有收件目錄建立 `plan.json`，用 `rosters` 填預計檢查的場景。可填其中一種或多種，路徑相對於計畫檔。正式名冊填各自的授權參照。手上已有已核對的清單指紋時，可另填 `manifest_sha256`。

```json
{
  "rosters": {
    "browse": {"manifest": "browse/manifest.json", "approval_ref": "<瀏覽授權參照>"},
    "cart": {"manifest": "cart/manifest.json", "approval_ref": "<加購授權參照>"},
    "purchase": {"manifest": "purchase/manifest.json", "approval_ref": "<購買授權參照>"}
  }
}
```

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --plan .runtime/recommendation_handoffs/plan.json
```

摘要逐場景列出名冊版本、覆蓋與可評分分母、訪客數及缺件原因，另記計畫檔指紋。全部通過時回傳 `0` 和 `rosters_checked`。清單、時間窗或場景不符回傳 `1`，檔案未齊回傳 `2`。其他場景的結果都會保留，後續可依通過預檢的指紋及來源方核准紀錄執行各場景計分。

已核准計分時，可在同一命令加 `--score`。工具先檢查所有指定名冊，將已通過的指紋交給各自的計分入口。加購與購買共用一次已驗證的訓練載入。輸出的 `score_results` 按場景保留完整計分摘要，仍可從 `scenarios` 查看缺件及預檢結果。所有指定場景都計分成功時回傳 `0` 和 `scores_completed`。正式採用仍依各場景的實際門檻及來源覆核結果判定。

若預檢和計分分開執行，將整批成功的 `rosters_checked` 摘要存入私有收件目錄。後續以 `--expect-preflight` 核對同一份計畫與名冊。

```powershell
$plan = '.runtime/recommendation_handoffs/plan.json'
$receipt = '.runtime/recommendation_handoffs/preflight-receipt.json'
$preflight = & .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --plan $plan --save-preflight $receipt
if ($LASTEXITCODE -ne 0) { $preflight; throw '請先核對推薦名冊預檢結果' }
($preflight | ConvertFrom-Json).preflight_save

# 計分獲准後再執行，從獨立交接紀錄取得存檔時的指紋。
$approvedSha = Read-Host '請貼上交接紀錄的 preflight_save.sha256'
& .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --plan $plan --expect-preflight $receipt --expect-preflight-sha256 $approvedSha --score
```

`--save-preflight` 只在計畫內所有場景都通過時存檔。終端顯示的 `preflight_save` 另列檔案大小和 SHA-256，請把指紋留在獨立的交接紀錄。若已有同名檔案、無寫入權限或目錄不支援硬連結，回傳 `1`，原檔不會被取代。缺件回傳 `2` 且不存檔。存檔、版本比對及指定既有摘要請分開操作。存檔階段不計分。

計畫檔位元組有變時整批回傳 `1`。單一名冊換版時，該場景會在載入訓練前指出指紋不符，其餘符合預檢版本的場景可繼續。`expected_preflight_manifest_sha256` 會保留這次指定的各場景指紋。

新版預檢另記 `policy_sha256`，綁定規則 JSON 的內容，縮排、換行和欄位順序可調整。指定的預檢若記有規則指紋，規則換版時整批回傳 `1`。舊摘要照原計畫和名冊核對，此時 `expected_preflight_policy_sha256` 為 `null`，可重新預檢保存規則指紋。

若另有交接時保存的 64 位小寫 SHA-256，可用 `--expect-preflight-sha256` 核對整份舊摘要。即使只修改人數、筆數或換行也會回傳 `1`，且不會計分。請勿從待查的檔案重新計算後當成核准值。舊流程省略這個選項時，仍只依計畫、規則與各場景名冊指紋檢查版本。

### 只有預檢收據時，如何離線核對？

從交接紀錄取得 `$approvedSha`，並將 `$receipt` 指向保存的預檢檔。執行以下命令時不需提供計畫、名冊或訓練索引。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --check-preflight $receipt --expect-preflight-sha256 $approvedSha
```

成功時 `status` 為 `saved_preflight_checked`。先核對 `checked_scenarios` 與各場景 `role`、`window_utc_ms`，再看有查詢的 UTC 日數、總查詢與可計分查詢數。不同場景的訪客可能重疊，不能直接相加為總人數。舊版未記錄規則指紋時，`policy_sha256` 為 `null`。

`report_scope` 為 `receipt_only`，`current_policy_checked` 及 `rosters_rechecked` 都為 `false`。本次不載入現行規則或檢查來源資料，也不允許搭配 `--score`。要確認名冊仍為核准版本，請用上一段的 `--plan` 和 `--expect-preflight` 重驗。

收件更新時可先用 `--compare-preflight` 和已保存的成功預檢比對，也能加上 `--expect-preflight-sha256 $approvedSha` 核對舊摘要。

帶入原先保存的 `--expect-preflight-sha256` 時，`preflight_comparison.roster_count_changes` 會列出兩版都有且本次預檢成功的場景。`net_change` 是新版減舊版的查詢數與訪客數，`changed_utc_days` 列出各 UTC 日的總查詢和可計分查詢增減，可以看出加總為零的跨日變動。日數據只表示筆數變化，無法辨認換了哪些人或哪些查詢。

若規則指紋缺失或已變更、資料角色或時間窗不同、舊收據未保存每日統計，只列限制原因。名冊尚未送齊時請先查 `uncompared_scenarios`。兩版清單指紋相同但筆數矛盾時，應回查預檢收據的來源與產生流程。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --plan $plan --compare-preflight $receipt
```

`preflight_comparison` 列出原計畫與規則指紋、場景新增或移除、前後名冊指紋及尚無法比對的場景。回傳碼依新版預檢判定，缺件和不符原因仍可從 `scenarios` 查看。完成版本覆核後，可保存新版成功預檢以供 `--expect-preflight` 計分。

若預檢待補或不符，且已能讀到該場景的新清單，`unverified_manifest_observations` 會列出原指紋、觀察到的指紋及是否相符。當前驗收狀態仍以 `scenarios` 為準。

<a id="recommendation-training-check"></a>

### 合併核對重建或還原後的推薦訓練

本機重建或還原備份後，可在同一個入口核對瀏覽、加購與購買的凍結訓練。加購及購買共用一次索引載入。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_recommendation_handoff --check-training
```

`training_checks` 分別保留瀏覽及購物兩份摘要。瀏覽會核對 K1、C1 的指紋及商品目錄，購物會核對加購與購買的訓練窗和榜單。`scenarios_checked` 列出通過的場景。兩份都通過時回傳 `0` 及 `training_checks_completed`，有缺件時回傳 `2`，指紋或訓練版本不符時回傳 `1`。另一份結果仍可查閱，九月保留測試維持封存。

<a id="paired-scorer"></a>

## 成對計分入口

用以下命令重現合成情境與八月成對結果。八月入口只使用已封存的瀏覽開發榜單，以及 SQLite 的訓練和八月查詢。它會核對已發布的名冊指紋、兩榜分母、命中和首次命中，再計算新基準的訪客抽樣區間。

合成檢查共 13 項，全數通過。八月的三組比較各完成 2,000 次訪客抽樣，涵蓋 62,235 位瀏覽、1,334 位加購、383 位購買可評分訪客。報告保存逐項門檻、兩榜首次命中分布與每席來源的彙總，角色為八月開發驗證。[實際成對報告](../reports/mainline/recommendation_default_paired_august_20261123.json)

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -B -m unittest tests.test_score_recommendation_acceptance
if ($LASTEXITCODE -ne 0) { throw '合成驗證失敗' }
$run = '.runtime/verification/default-paired-' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
& $python -B -m scripts.verify_recommendation_acceptance_august | Set-Content -Encoding utf8NoBOM "$run/august.json"
if ($LASTEXITCODE -ne 0) { throw '八月成對計分核對失敗' }
```

收到正式資料後，由來源負責方或具資料使用權的人確認場景、資料版本、UTC 窗及評分用途，並保存可追溯的同意紀錄。從已核准的來源產生以下檔案，留在同一個 Git 忽略目錄。名冊在產生兩榜前固定。瀏覽、加購、購買各用一份清單，識別碼為非負整數。

| 檔案 | 必備內容 |
| --- | --- |
| 清單 `manifest.json` | `schema` 為 `recommendation_default_pairs_v1`，`role` 為 `retained`，`scenario` 為 `browse`、`cart` 或 `purchase`。記錄 `source_version`、`approval_ref`、`window_utc_ms`（起訖兩個毫秒，左含右不含）、`frozen_training_commit`、`coverage_queries` 和 `scorable_queries`。 `roster`、`rankings`、`catalog` 各填 `{"file":"檔名.jsonl","sha256":"檔案 SHA-256"}`。 |
| 覆蓋名冊 JSONL | 每行一個物件，含上表所定的三欄 `key`、`query_ms`、`through_ms` 與 `targets`。瀏覽與加購的 `through_ms` 為用來定義目標的下一時點，缺下一時點的加購可沿用當前時間。購買用該交易群組的最早與最晚毫秒。 `targets` 是去重後的非空商品陣列，無法評分時用 `null`。 |
| 兩榜 JSONL | 每行依名冊原順序提供同一 `key` 和 `candidate`、`baseline`。榜單是依名次排列的 `[商品 ID, 來源]` 陣列，空榜用 `[]`。瀏覽來源為 `knn`、`cooccurrence`、`recency` 或 `popular`，加購用 `coadd` 或 `popular`，購買用 `cobuy` 或 `popular`。 |
| 資格目錄 JSONL | 每行為 `[商品 ID, 首次具資格的 UTC 毫秒]`。瀏覽用嚴格早於查詢的首次瀏覽時間。加購與購買只收錄固定訓練窗內有對應行為的商品。 |

執行前核對資料同意紀錄與名冊版本，保存取數規則、兩榜的訓練指紋，以及計分入口 commit。工具核對清單、窗界、列鍵、共同目標、商品資格與檔案 SHA-256。清單和逐列 JSON 遇到重複欄位或 `NaN`、`Infinity` 等非法值時會要求補正，逐列錯誤會提示檔案與列號。來源授權、交易完整性和兩榜確實由固定模型產生，需以取數與產榜收據查證。此入口拒絕用已封存的九月窗口評分。

若數字讀取後溢位，例如 `1e400` 或 `-1e400`，預檢及計分會回報 `Nonfinite JSON number`。即使檔案指紋相符，仍須先更正原始匯出，並重新建立指紋。

```powershell
$packet = Read-Host '輸入已核准名冊的 manifest.json 路徑'
$approvalRef = Read-Host '輸入該名冊的授權紀錄識別碼'
$digest = Read-Host '輸入核准時保存的清單 SHA-256'
$formal = '.runtime/verification/default-retained-' + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $formal -ErrorAction Stop | Out-Null
& .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_acceptance --manifest $packet --approval-ref $approvalRef --expect-manifest-sha256 $digest |
    Set-Content -Encoding utf8NoBOM "$formal/result.json"
if ($LASTEXITCODE -ne 0) { throw '正式名冊計分失敗' }
```

<a id="basket-roster-scorer"></a>

## 直接從加購或購買名冊產生兩榜並計分

使用[已重建的訓練索引](../README.md#從-retailrocket-原始資料重建本機推薦索引)後，可以只交付一份經核准、已凍結的加購或購買名冊。入口會從固定訓練窗重建商品資格及兩榜，並用上節相同的門檻與訪客成對區間計分。加購 18,303 件、購買 8,957 件的訓練商品資格已重算，37,254 份榜單的指紋與公開凍結證據一致。

在 Git 忽略的私有目錄準備上節同格式的 `roster.jsonl` 及 `manifest.json`。名冊以相同規則記查詢鍵、區間、完整目標和未知答案。清單沿用上節 `role`、`scenario`、`source_version`、`approval_ref`、`window_utc_ms`、`frozen_training_commit`、`coverage_queries`、`scorable_queries` 和 `roster` 描述。`schema` 改為 `recommendation_default_basket_roster_v1`，`scenario` 填 `cart` 或 `purchase`。另填 `item_mapping_ref` 指向來源商品與已凍結 Retailrocket 商品鍵的對照證據。資格目錄與兩榜會由程式重建，交付只需名冊與清單。

```powershell
$packet = Read-Host '輸入已核准的加購或購買 manifest.json 路徑'
$approvalRef = Read-Host '輸入該名冊的授權紀錄識別碼'
$preflight = & .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_basket_roster --check-roster $packet --approval-ref $approvalRef
if ($LASTEXITCODE -ne 0) { throw '名冊預檢失敗' }
$digest = ($preflight | ConvertFrom-Json).manifest_sha256
& .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_basket_roster --check-training
& .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_basket_roster --manifest $packet --approval-ref $approvalRef --expect-manifest-sha256 $digest
```

`--check-roster` 先查授權參照、UTC 窗、查詢鍵、目標、筆數與名冊 SHA-256。回傳 `roster_checked` 時可核對覆蓋與可評分筆數。訓練索引、商品資格及成對榜單由後續計分核對。

瀏覽、加購與購買的預檢皆提供 `coverage_visitors`、`scorable_visitors` 與 `unscorable_queries`，可先確認有多少不同訪客和已知目標。全窗訪客按匿名鍵去重。`queries_by_utc_day` 依查詢時點列有資料的 UTC 日期，以當日零時的毫秒值標記。整天只有未知目標時，仍列覆蓋筆數及零筆可評分。摘要只保存計數。

將預檢的 `manifest_sha256` 交給 `--expect-manifest-sha256`，可在載入索引前確認計分使用同一份清單。名冊重新匯出時，即使筆數相同，也要用更新後的清單重新預檢。既有成對榜單入口可用同一參數核對核准時保存的指紋。

收到新來源後，仍應查核名冊完整性、來源交易分組、授權範圍及商品對照。入口保留相同的封存日期檢查，正式名冊尚未送入。瀏覽可走[瀏覽名冊產榜入口](#browse-roster-scorer)。

<a id="basket-august-rebuild"></a>

### 用原始事件重跑八月加購與購買

備妥官方 Retailrocket v2 ZIP 及本機訓練索引，直接執行 `python -m scripts.verify_rebuilt_basket_august`。工具從 ZIP 載入 553,237 筆八月去重事件。加購核對 14,725 筆覆蓋查詢及 4,266 筆可評查詢，購買核對 4,613 筆與 1,477 筆。兩個場景的查詢、目標、原榜指紋與彙總都和[已發布的八月報告](../reports/mainline/recommendation_default_paired_august_20261123.json)相同，包括逐名次命中與訪客抽樣區間。八月屬開發驗證，正式計分 0 筆，九月繼續封存。

<a id="august-input-check"></a>

#### 先查八月重算還缺哪些檔案

```powershell
python -m scripts.verify_rebuilt_browse_august --check-inputs
python -m scripts.verify_rebuilt_basket_august --check-inputs
```

兩條指令都會比對訓練索引的檔案和清單。第一條另核對瀏覽名冊資料庫與已發布的八月查詢範圍，第二條另依來源收據核對原始 ZIP。以下三種環境已分別實測。

| 本機資料 | 瀏覽 | 加購與購買 |
|---|---|---|
| 只有專案副本 | 缺訓練索引與瀏覽名冊 | 缺訓練索引與原始 ZIP |
| 只還原訓練索引與回放雙備份 | 檔案核對通過 | 缺原始 ZIP |
| 完整重建並保留原始 ZIP | 檔案核對通過 | 檔案核對通過 |

- 回傳碼 0 表示 `inputs_checked`，可另跑 `--summary` 或 `--markdown` 完整重算。
- 回傳碼 2 表示 `pending_data`。看 `checks` 中的 `missing`，補齊本機檔案及必要的專案收據。原始檔位置是 `data/raw/retailrocket/ecommerce-dataset-v2.zip`。
- 回傳碼 1 表示 `input_error`，有檔案讀取失敗或內容與清單不符。先核對來源和檔案版本。若同時缺件，仍會列出缺件。

預檢不重建模型、不對開發查詢排名，也不開啟九月保留測試。預檢和完整重算的選項分開使用。核對名冊檔案無法取代逐筆重算，亦無法證明新資料上的成效。

<a id="backup-entry-count"></a>

**為什麼解壓看到 16 個檔案，配對結果只列 14 個？** 12 月 23 日上午與下午各自從原始資料重建，兩包的內容逐位元組相同。核對時先依下表分開計數，再比對檔案內容與訓練來源。檔案數相同本身無法證明內容一致。

| 備份 | ZIP 內檔案數 | 配對報告 | 另計的清單 |
|---|---:|---|---|
| 訓練索引 | 3 | `index_files = 2`，即資料庫與排名檔 | `manifest.json` |
| 回放與類別預覽 | 13 | `replay_files = 12`，還原核對時讀 `verified_files = 12` | `replay-backup.json` |

兩次重建的回放包都包含類別預覽。回放包裡各元件自己的清單也屬於 12 個受查檔案，只有最外層的備份清單另計。沒有原始 ZIP 時，還原後仍能啟動服務，重算加購與購買前則須先補回原始 ZIP。

只需查看命中差時，在本節及下方瀏覽重算指令加上 `--summary`。工具仍會執行完整查核，成功後才精簡輸出。`scenarios` 依場景列出覆蓋與可評分筆數、兩榜命中數和成對增減。`net_hits` 應同時等於 `candidate_hits` 減 `baseline_hits` 及 `gained_hits` 減 `lost_hits`。`all_gates_pass` 只描述八月開發資料。精簡版仍保留正式計分、保留期狀態與排名筆數。只查用法可用 `--help`，不會啟動重算。

<a id="august-summary-checks"></a>

#### 如何知道摘要能否和原表對得起來？

`--summary` 和 `--markdown` 會先查驗八月開發視窗、已發布結果相符狀態，以及正式計分和保留測試排名均為整數零。有查詢指紋核對結果時，也必須通過。再逐場景核對下表。

| 核對項目 | 應相符的數字 |
|---|---|
| 兩榜皆命中 | 候選命中減新增命中，等於基準命中減失去命中，也等於提前、同名次和延後的總和。 |
| 可評分查詢 | 兩榜皆中、僅候選中、僅基準中、兩榜皆未中之和。各項須為非負整數，總和不能超過全部查詢。 |
| 各名次首次命中 | 各榜第 1 至 10 名的數量加總等於該榜命中總數，第 1 名等於首位命中數。 |
| 開發門檻 | 每項判定都通過時，整體判定才可寫通過。 |

中文表另查訪客和重抽次數，以及命中率差的區間上下限和順序。12 月 23 日從三個場景各複製 48 份，逐項改動驗證範圍、成對計數、名次或門檻，兩種輸出共拒絕 288 次。原報告及模型均未變更。

<a id="august-zh"></a>

### 用中文核對八月開發結果

```powershell
python -m scripts.verify_rebuilt_basket_august --markdown
python -m scripts.verify_rebuilt_browse_august --markdown
```

第一行需備妥原始 ZIP 和重建的購物索引，第二行需備妥下節的瀏覽驗收資料。兩個指令都會完整重算，通過核對後才輸出表格。若要精簡 JSON，將 `--markdown` 換成 `--summary`。兩個選項一起使用會在重算前停止。

1. 看「可評分」而非全部查詢。加購的 14,725 筆中有 4,266 筆可評分，購買的 4,613 筆中有 1,477 筆可評分。
2. 將僅候選命中減去僅基準命中，應等於淨增減。兩榜皆中時，再比較首次命中的位置是否提前。名次改變不算新增命中。
3. 查訪客成對抽樣的區間。加購多命中 4 筆，差距為 +0.094 個百分點，95% 區間為 +0.022 至 +0.200 個百分點。購買同樣多命中 4 筆，差距為 +0.271 個百分點，95% 區間為 +0.062 至 +0.562 個百分點。兩者皆重抽 2,000 次。

12 月 23 日實跑瀏覽重算後，可用下列等式檢查同一批 166,897 筆查詢是否有重複計算。

- 只命中候選 14,677 筆，減去只命中基準 6,376 筆，淨增 8,301 筆。
- 兩榜都命中的 63,015 筆中，44,175 筆提前、3,364 筆同名次、15,476 筆延後，這三項合計恰好為 63,015 筆。
- 其餘 82,829 筆兩榜都沒命中。將這些查詢與只命中一榜、兩榜都命中的查詢相加，正好回到 166,897 筆。每筆查詢只算一次，不能把提前的 44,175 筆加進淨增。

這批八月查詢已用於開發。正式計分及九月保留期排名均為零，不能用離線命中增加推算營收。

<a id="august-restore-results"></a>

### 如何核對還原後的八月結果

12 月 23 日下午兩份副本都從頭逐筆重算瀏覽，摘要相符。無原始 ZIP 的備份副本在中斷後重新開始，僅計完成的那一次。加購與購買由有原始 ZIP 的副本重讀 553,237 筆八月事件，查詢指紋和已發布結果相符。

| 情境 | 覆蓋查詢 | 可評分 | 基準命中 | 候選命中 | 新增 | 失去 | 淨增 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 瀏覽 | 166,897 | 166,897 | 69,391 | 77,692 | 14,677 | 6,376 | 8,301 |
| 加購 | 14,725 | 4,266 | 126 | 130 | 4 | 0 | 4 |
| 購買 | 4,613 | 1,477 | 109 | 113 | 4 | 0 | 4 |

重算時請按場景分開核對 `coverage_queries` 與 `scorable_queries`。例如加購有 14,725 筆查詢，其中 4,266 筆具備可評分的後續結果。不能把其餘 10,459 筆都算成推薦落空。

<a id="browse-acceptance-inputs"></a>

## 從已驗證的原始事件重建瀏覽名冊與 K1 訓練段落

從專案根目錄執行以下命令。第一步從 Retailrocket v2 ZIP 重建瀏覽歷史，第二步沿用暖身期到八月的原 session 邊界重建 K1 訓練段落與開發名冊。產物保存在 Git 忽略的 `.runtime/browse-acceptance-v1/`，再執行會核對該產物及其 SHA-256。

```powershell
& .\.venv\Scripts\python.exe -B -m api.rebuilt_visitors --build
& .\.venv\Scripts\python.exe -B -m scripts.rebuild_browse_acceptance_inputs
```

本機已重建 1,180,256 個訓練 session、1,587,436 筆不同 session 與商品的關聯，K1 訓練身分與原驗算報告一致。八月的 166,897 筆查詢依原序核對名冊指紋，對應 62,235 位訪客、166,952 個目標商品出現次數。乾淨副本從同一份原始 ZIP 建出的 SQLite 也有相同 SHA-256。[原驗算報告](../reports/stage12/k1_august_readback_20261119.json)

<a id="browse-august-rebuild"></a>

### 重跑八月瀏覽的成對比較

備妥[本機訓練索引](../README.md#從-retailrocket-原始資料重建本機推薦索引)與上節的瀏覽名冊後，執行 `python -m scripts.verify_rebuilt_browse_august`。已實測逐筆重算全部 166,897 組 K1 與 C1 留一席的前十名。K1 命中 77,692 筆，C1 留一席命中 69,391 筆。覆蓋、命中名次、訪客成對抽樣區間及採用門檻的開發判定均與已發布的報告相符。另取 33 個固定位置，用密集矩陣核對 K1 的完整預測、用 SQLite 獨立核對 C1 的前十名。正式計分 0 筆，九月保留窗繼續封存。[八月已發布結果](../reports/mainline/recommendation_default_paired_august_20261123.json)

12 月 10 日以 `f067c6e` 的乾淨 Windows 複本從新建的凍結訓練索引再次逐筆重算，約 34 分 33 秒。完整摘要與 12 月 9 日重跑及已發布的八月成對結果相符。這批開發查詢淨增 8,301 次命中，以 62,235 位訪客重算的 95% 成對區間為增加 4.62 至 5.31 個百分點。正式名冊與九月保留窗各評分 0 筆。[八月成對結果](../reports/mainline/recommendation_default_paired_august_20261123.json)

12 月 17 日以 `a3a970f` 新建的 Windows 索引逐筆重跑。以下為八月開發資料。加購與購買的比較榜保留原本的共同商品，沒有共同商品時才整榜用熱門補位。正式與保留測試各計 0 筆。

| 場景 | 覆蓋查詢 | 可評分查詢 | 候選榜命中 | 比較榜命中 | 新增 | 失去 | 淨增 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 瀏覽 | 166,897 | 166,897 | 77,692 | 69,391 | 14,677 | 6,376 | 8,301 |
| 加購 | 14,725 | 4,266 | 130 | 126 | 4 | 0 | 4 |
| 購買 | 4,613 | 1,477 | 113 | 109 | 4 | 0 | 4 |

<a id="browse-roster-scorer"></a>

## 直接從獨立瀏覽名冊產榜並計分

備妥上述兩份本機索引後，在 Git 忽略的私有目錄準備下列檔案。工具從凍結訓練資料重建 K1 與 C1，依每筆完整的瀏覽前綴算出最近合格商品，套用原本 C1 留一席的基準後計分。

| 檔案 | 必備內容 |
| --- | --- |
| `manifest.json` | 沿用[成對計分清單](#paired-scorer)的角色、來源、授權、UTC 時窗、訓練 commit 及兩個分母。`schema` 填 `recommendation_default_browse_roster_v1`，`scenario` 填 `browse`。`roster`、`history` 和 `catalog_extension` 各填 `file` 與 `sha256`。正式名冊另填商品對照 `item_mapping_ref`、原瀏覽 `history_export_ref` 與首次瀏覽 `first_view_export_ref` 的證據識別。 |
| `roster.jsonl` | 同[成對名冊](#paired-scorer)的 `key`、`query_ms`、`through_ms`、`targets`。每筆需有同 session 的下一個瀏覽目標，查詢也須符合 30 分鐘成熟邊界。 |
| `history.jsonl` | 和名冊同序，每列含相同 `key` 和 `baskets`。每個 basket 為 `[UTC 毫秒, [商品 ID, ...]]`，依時間升序列完整 session 開始到查詢當下的紀錄。 |
| `catalog-extension.jsonl` | 每列為 `[商品 ID, 首次瀏覽 UTC 毫秒]`，補入保留期結束後的新商品證據。既有商品沿用凍結目錄的首次瀏覽時間。沒有新商品時提供空檔及其 SHA-256。 |

等正式名冊期間，可先獨立核對本機瀏覽索引。摘要會列凍結訓練時窗、K1 和 C1 的模型指紋、訓練 session 統計及可查目錄大小。此命令只載入凍結索引與來源收據，名冊到件後再預檢及產榜。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_browse_roster --check-training
```

```powershell
$packet = Read-Host '輸入已核准的瀏覽 manifest.json 路徑'
$approvalRef = Read-Host '輸入該名冊的授權紀錄識別碼'
$preflight = & .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_browse_roster --check-roster $packet --approval-ref $approvalRef
if ($LASTEXITCODE -ne 0) { throw '名冊預檢失敗' }
$digest = ($preflight | ConvertFrom-Json).manifest_sha256
& .\.venv\Scripts\python.exe -B -m scripts.score_recommendation_browse_roster --manifest $packet --approval-ref $approvalRef --expect-manifest-sha256 $digest
```

瀏覽的 `--check-roster` 也會查三個檔案的 SHA-256、名冊與歷史檔的逐列對應、session 內的時間次序和補入商品的首次瀏覽時間。預檢成功後回傳查詢、訪客及補入商品筆數。既有商品的首次瀏覽證據與兩榜仍由計分入口核對。

兩筆合成查詢已用本機重建訓練資料跑完兩榜。10 項合成檢查涵蓋時窗、完整前綴、原首次瀏覽證據與成熟邊界。工具會擋下保留期的事件、查詢後的瀏覽和覆寫既有首次瀏覽時間的目錄。正式資料仍需由來源負責者覆核名冊、對照及授權。
