# 全量日資料交接清單

這份清單供資料提供方與驗收者使用，承接[全量日資料契約](../../STAGE4_OFFLINE_DAILY_ACCEPTANCE.md#full-day-data-contract)。目前沒有新來源，所有項目預設`pending_data`。它是空白交接格式，不是已取得資料、已執行驗收或模型適用的證據。

填寫時先複製[驗收紀錄範本](acceptance_record.template.md)，將已填紀錄、原始匯出、匿名映射及逐ID對帳證據保留在Git忽略的`.runtime/data_handoffs/<handoff_id>/`。公開版本只保存本清單與空白範本；填表、計數或產生檔案hash都不會自動使驗收通過。

<a id="synthetic-rehearsal"></a>

## 先用三天合成資料試跑

啟用已安裝相依套件的專案環境，在專案根目錄執行以下指令。第一行從這裡的六份空白範本建立範例並驗收。第二行用預先記錄的指紋及起訖日重驗。第三行看等待時間的影響。

```sh
python -m scripts.rehearse_daily_handoff
python -m scripts.verify_daily_delivery_calendar --calendar .runtime/examples/daily-handoff-v1/calendar.json --verify-payloads --expect-date-range 2024-02-28 2024-03-01 --compare-with-receipt .runtime/examples/daily-handoff-v1/receipt.json --expect-evidence-sha256 ad406350cfe12a201c732de6ce31ec0cd34b17270c664b62a9d8b99560228776 --problems-only
python -m scripts.check_daily_notifications --calendar .runtime/examples/daily-handoff-v1/calendar.json --delay-minutes 0 10 12
```

輸出在 `.runtime/examples/daily-handoff-v1/`，含 `calendar.json`、完整驗收紀錄 `receipt.json` 和按日期分開的資料夾。資料夾已存在時，第一行會停止以保留原檔。可直接重跑後兩行，或用 `--output .runtime/examples/second` 建立新副本並替換後兩行的日曆路徑。

<a id="synthetic-wait"></a>

### 一次看等待時間和每月缺口

```sh
python -m scripts.rehearse_daily_handoff --output .runtime/examples/daily-wait --delay-minutes 0 11 12 17
```

`--output` 指向未建立的資料夾。等待時間從名冊及分數均可查詢時起算，接受非負整數分鐘，重複值只算一次。程式會保存包含試算的收據，讀回核對後才列出 `monthly_rehearsal`。省略 `--delay-minutes` 可保留原有輸出。

| 合成月份 | 已知晚到 | 三成所需 | 交運前成功回條 | 原名單等 0／11／12／17 分鐘仍趕得上的張數 | 同樣等待下，每日名額的理論上限 |
|---|---:|---:|---:|---|---|
| 2 月兩天 | 8 | 3 | 1 | 2／2／0／0 | 3／3／3／0 |
| 3 月一天 | 4 | 2 | 0 | 1／1／0／0 | 3／3／3／0 |

原名單選中的晚到單在資料齊備後第 12 分鐘交運，因此即使剛好第 12 分鐘送達，也無法計入交運前成功。理論上限允許挑選其他晚到單。兩個月各差 2 張才有三成的成功回條，`target_shortfall_breakdown` 各列出 1 張因未入選、1 張未在交運前成功。調整試算分鐘不會改寫原來的模擬回條，也不會發出通知。

若要把演練收據帶到另一台機器覆核，請分開保存演練輸出的兩種指紋。以下 PowerShell 範例會建立一份新的演練，再用產生時的指紋核對完整收據與 18 份交接清單。第二行只需要收據檔與兩個已保存的值。

```powershell
$demo = python -m scripts.rehearse_daily_handoff --output .runtime/examples/daily-receipt-demo | ConvertFrom-Json
python -m scripts.verify_daily_delivery_calendar --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --summary
```

`receipt_save.sha256` 對應整份 JSON 檔案。`evidence_sha256` 對應這三天的交接清單，無法代替完整檔案的指紋。請勿用待驗檔自行算出的值當作核准紀錄。

| 驗收項目 | 預期結果 |
| --- | --- |
| 交付日期 | 台北時間 2024 年 2 月 28 日至 3 月 1 日，包含閏日。`expected_date_range` 相符。`calendar_coverage` 另外列出這兩個月未涵蓋的 57 天。 |
| 檔案與名額 | 3 天共 54 處檔案引用。每日 20、19、30 張訂單，每組可選 2、1、3 張，20 組分開計算。 |
| 交運與通知 | 每天第一張都晚到，資料齊備後 12 分鐘交運。第一天提前 10 分鐘送出，第二天剛好在交運時送出，第三天無成功收據。等待滿 12 分鐘才送出時，這 3 張都已趕不上。 |

範例使用虛構識別碼、模型指紋和分數。`notifications_sent` 固定為 0，模擬收據只寫入本機。正式來源仍要另外驗收。

<a id="daily-results-review"></a>

## 收到日曆後，先查哪些數字？

先用[整批簽收指令](#handoff-calendar)加上 `--verify-payloads --problems-only` 查缺件。正式留存時用 `--save-receipt` 保存完整摘要，將結果填進[營運覆核紀錄](acceptance_record.template.md#operational-outcomes-receipt)。下表的欄位從完整摘要的 `checks` 開始讀取。

想快速看通知結果時，可將 `--problems-only` 換成 `--summary`。兩者執行相同的完整檢查。`--summary` 保留追件資訊、指紋、跨日限制和 `notification_summary.months`，不會列出每張訂單。兩種畫面都可搭配 `--save-receipt` 另存完整收據。

拿到原始檔和收據後，可用[中文候選比較表](#compare-lists)先查每月限制，再把逐日重查的結果填進[名單重疊與三成缺口紀錄](acceptance_record.template.md#candidate-review)。只有收據時，仍能核對已記錄的入選張數及成功回條，無法確認有哪些訂單重複入選。

<a id="save-review"></a>

### 保存一份中文覆核表

沿用前面演練的 `$demo`，使用新的輸出檔名。也可加入 `--compare-lists $demo.calendar`，同時重查原始檔並列出候選比較。

```powershell
$review = python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --show-selections --show-waits --save-review .runtime/examples/review/monthly.md | ConvertFrom-Json
$review.sha256
```

檔案以 UTF-8、LF 換行保存。工具先讀回暫存檔，確認文字相同後才建立目標檔。目標已存在時保留原檔，收據未通過時不會建立報表。儲存位置需要支援硬連結。

`$review.sha256` 用於核對這份中文檔。請另外保管收據指紋、證據指紋和當時的指令選項。保存摘要不代表來源已獲核准，未帶 `--compare-lists` 時也沒有重查原始資料。

<a id="check-review"></a>

### 核對保存的中文覆核表

```powershell
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --show-selections --show-waits --check-review .runtime/examples/review/monthly.md --expect-review-sha256 $review.sha256
```

保留存檔時使用的選項。如曾指定 `--compare-lists`，請再次提供相符的日曆。程式先從收據重算中文內容，再逐位元組核對報表，不改寫檔案。即使只改換行也會被退回。

成功時 `status` 為 `review_verified`。只有提供獨立保存的報表指紋並通過核對，`file_pin_checked` 才是 `true`。只有重驗交接檔案時，`payloads_rechecked` 才是 `true`。報表內只列彙總數字，若兩份收據的顯示內容完全相同，仍須靠原收據指紋辨別來源。

<a id="chinese-receipt"></a>

### 直接讀中文覆核表

以下 PowerShell 範例只需本機專案與已安裝的套件。第一行會建立新的演練資料夾，第二行只讀取完整收據，將 Markdown 表格印到終端機。

```powershell
$demo = python -m scripts.rehearse_daily_handoff --output .runtime/examples/monthly-review | ConvertFrom-Json
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256
```

實際覆核請將範例參數換成收到的檔案及交接時另外保存的核准指紋。必須提供收據指紋，若同時有證據指紋，可一併核對。指紋不符時不會印出部分報表。工具不會重讀原始訂單或發送通知。

- 核對天數旁列出當月曆日，避免將部分日期誤讀成整月結果。
- 三成所需、已知缺口以已知晚到單為分母。範圍另考慮未知結果及缺交運時間，兩端相同時只列一個數字。
- 模型換版或交接範圍不一致時，報表保留警示。無法合併的月份、缺少完整拆分的舊收據都不列推算值。需要逐日細節時，請回到原本的驗收紀錄。

已用 3、14、32、61、65 天合成收據核對。61 天的兩個月份各有 777、806 席，已知晚到單中分別有 68、70 張在交運前通知成功。15 次缺少或填錯指紋的檢查都未輸出表格。

若有完整名單月報，離線 `--summary` 和中文覆核都會依版本、種子配對日報，從每日 10% 名額、結果分類和入選晚到單的交運時間重算。任一組別對不上就不輸出摘要，包含當天未採用的組別。月內換版的組別只核對換版狀態和模型數。舊收據缺少整套時點資料時仍標註未記錄，不能由成功回條倒推。

有缺口拆分的月份還會核對原通知名單。每天的「資料齊備時還未交運」屬於入選晚到單的一部分，各類通知結果不能超過整份入選晚到單的對應張數。分數齊備時間已知時，交運前成功及觀察在交運前結束的張數還須逐項相符。若缺齊備時間，仍保留入選單的回條，能確認齊備的子集為零，並用名冊凍結時間檢查可能範圍。

離線查核會由每日時序重算名額上限、入選和通知缺口。例如，若某天沒有任何成功回條，卻在已齊備的入選晚到單中列報一張交運前成功，就會退回整份摘要。此時需比對當天的名冊、分數、交運紀錄及通知回條。只重算收據檔指紋無法解決紀錄不一致。

例如某天有 2 席，日結時有 4 張已知晚到單尚未交運。等關帳時先交運 1 張，仍有 3 張可填 2 席，名額上限損失為 0。等核准證據時又交運 2 張，剩 1 張，此段損失才是 1 席。離線摘要會逐日重算 `daily_slot_ceiling_changes`，整批可合併時再核對各欄合計。發現不符時，應回查當天核准名額、交運時點和資料齊備紀錄。

<a id="review-stages"></a>

### 分辨交運張數和實際少掉的名額

```powershell
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --show-stages --show-dispatch
```

1. 先看「已知晚到單在哪個階段交運」。入選及未入選每一欄相加都應等於全部。交運時間等於關帳時點時，列入等關帳。缺交運時間的訂單另列，不能直接算成來不及。
2. 再看「各段等待讓理想命中上限少了幾席」。日結上限只計有交運時間且日結後才交運的已知晚到單，逐日取與當日名額的較小值。四段等待損失加上齊備時仍可用、齊備時間未明，應等於日結上限。
3. 最後看下方的六種通知結果。齊備時還有機會的訂單不一定入選，入選也不保證通知成功。遇到缺齊備時間的日期，先補名單凍結與分數可查時間。

只彙整已通過逐日檢查且有完整缺口拆分的月份。加入這個選項不會修改收據，仍可搭配 `--show-selections`、`--show-waits` 與 `--compare-lists`。若要核對保存的報表，應沿用產生報表時的全部選項。

<a id="review-stage-days"></a>

### 哪一天要回查哪種證據？

```powershell
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --show-stage-days --show-dispatch
```

`--show-stage-days` 會同時列出月報。先看各月哪一欄減少，再找相同欄位大於零的業務日。逐日表包含已核對的零名額日。無法合併的月份不列明細，不能把沒有列出的日子填成零。存檔與重驗都要保留此選項。

| 逐日表中有變化的欄位 | 優先回查的私有證據 |
|---|---|
| 等關帳減少 | 當天日界、來源關帳、預期分區與零筆證明 |
| 等核准證據減少 | 同版關帳及各分區在本機可查的時刻 |
| 等名單凍結減少 | 核准證據齊備後的名冊凍結時刻與修訂 |
| 等分數減少 | 同版名冊和分數可查的時刻 |
| 齊備時間未明 | 缺少的分數時間。未補齊前保留未知，不併入已損失席次 |

以[14 天演練](#synthetic-stages)的 `$stages` 代入上述指令，3 月 6 至 9 日依序在四個階段各少 1 席。3 月 11 日另有 2 席時間未明。3 月 5 日日結時只剩 1 席可用，當日雖有 2 個名額，差的 1 席不能歸因於日結後的等待。從 8 組合成演練各日的名冊、交運及來源可查時間另算，共 100 列、800 個數字與逐日表相符。

<a id="review-dispatch"></a>

### 原通知名單的六種結果

沿用上方的 `$demo`。需要一起比較其他候選或等待時間時，可加上 `--show-selections` 或 `--show-waits`。保存和核對報表時應使用相同選項。

```powershell
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --show-dispatch
```

先用「未入選＋入選」核對已知晚到總數，再把入選右側六欄加總，應等於入選張數。這裡只看實際採用的版本與種子，不把其他名單的模擬機會算進通知。

| 交運時間 | 有成功回條 | 未見成功回條 |
|---|---|---|
| 已知，尚未交運 | 交運前成功，計入確認命中 | 觀察提早結束，待補後續回條 |
| 已知，已到或超過交運時刻 | 交運時或之後成功，未趕上 | 追蹤至交運仍未見成功 |
| 缺交運時間 | 成功，但無法確認是否趕上 | 未見成功且缺交運時間 |

三天合成演練中，2 月入選兩張晚到單，一張在交運前成功，另一張在交運當下成功。3 月入選一張，觀察至交運仍未見成功。另測試把觀察截止調整到交運前一秒，這一張就歸入「觀察提早結束」。未記錄缺口拆分或無法跨日合併的月份不列入此表。

<a id="review-dispatch-days"></a>

### 從月報找到要補查的回條

```powershell
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --show-dispatch-days
```

`--show-dispatch-days` 包含前面的六欄月表。加上 `--show-stage-days` 可把同一天的等待損失和通知結果分開看。儲存或重新查驗時請保留原本的選項，改用月表會得到不同的報表指紋。

| 業務日 | 名額 | 全部成功 | 未入選晚到 | 入選晚到 | 逐日追查 |
|---|---:|---:|---:|---:|---|
| 2024-02-28 | 2 | 1 | 3 | 1 | 1 張交運前成功 |
| 2024-02-29 | 1 | 1 | 3 | 1 | 1 張剛好交運時成功，回查發送時間 |
| 2024-03-01 | 3 | 0 | 3 | 1 | 到交運時仍未見成功，回查發送及回條來源 |

名額和全部成功含準時、晚到與結果未知的訂單。後面只看已知晚到。每一天的六種結果合計等於當日入選晚到張數，所有日期逐欄加總必須等於月報。零名額日照列，不能合併或舊收據缺少拆分的月份不列。用原始合成檔案另算 8 組演練，共 100 列、1,000 個數字均相符。

[六天演練](#synthetic-dispatch)裡的 3 月 2 日是在交運之前就結束觀察，仍須補查後續回條。3 月 3 日雖有成功回條，卻缺交運時間，須先查交運證據。兩者都不能算成交運前成功。

<a id="repeat-daily-review"></a>

### 同一份收據，離線和重查原始檔能否對起來？

以下沿用 `$demo`，請使用尚未出現的檔名。第一份只核對收據，第二份多讀原始檔，另列候選重疊結果。兩份各自保管指紋，核對時維持原本的選項。

```powershell
$reviewArgs = @('--check-receipt', $demo.receipt, '--expect-receipt-sha256', $demo.receipt_save.sha256, '--expect-evidence-sha256', $demo.evidence_sha256, '--show-stage-days', '--show-dispatch-days', '--show-waits', '--show-selections')
$offline = python -m scripts.review_daily_receipt @reviewArgs --save-review .runtime/daily-review-offline.md | ConvertFrom-Json
python -m scripts.review_daily_receipt @reviewArgs --check-review .runtime/daily-review-offline.md --expect-review-sha256 $offline.sha256
$full = python -m scripts.review_daily_receipt @reviewArgs --compare-lists $demo.calendar --save-review .runtime/daily-review-full.md | ConvertFrom-Json
python -m scripts.review_daily_receipt @reviewArgs --compare-lists $demo.calendar --check-review .runtime/daily-review-full.md --expect-review-sha256 $full.sha256
```

兩份檔案整體內容不同，兩張逐日表的日期及數字應該一致。第一份核對結果的 `payloads_rechecked` 為 `false`，第二份為 `true`。如果只拿到收據，請保留第一份的範圍說明。

12 月 23 日用乾淨副本重跑，將 `--vary-stages`、`--vary-dispatch`、`--vary-selections` 及 `--delay-minutes 0 11 12 17` 四個設定分別開啟或關閉。3、6、11、14 天各跑四組，共 136 天。兩張逐日表共 272 列都能對起來。每組移除逐日通知欄改核對月表，保存檔均被判定不相符。含等待階段的八份收據與補強查核前逐位元組相符。

在原 16 組之外，每組再開啟一次 `--vary-visibility`，並在上例的 `$reviewArgs` 加上 `--show-visibility`。每個組合都使用自己的輸出目錄、收據和指紋，勿重用前一組檔案。核對五種設定共 32 組時，可按下表清點。

<a id="compare-live-counts"></a>

#### 核對原始交接與已存數字

`--compare-lists` 會使用原收據的等待分鐘設定，從原始檔重算。先確認同一份交接證據，再比對交運可查時間、已有的月度名單與通知摘要，以及要求列出的交運階段、逐日通知和可用席次。任一不符就停止，既有覆核表維持原樣。即使未開啟 `--show-visibility`，也會檢查可查時間是否與來源相符。

- **保有原始檔案**時，使用上方含 `--compare-lists` 的版本。若結果不符，先核對清單與評估截止，再查同日不同修訂的交運及成功回條。
- **只剩收據**時，使用簽收時另存的原始指紋。離線模式可以檢查加總是否成立，但若有人把 15 張已知、4 張未知改為 14 張已知、5 張未知，僅憑總數 19 張不能判斷哪一版正確。不可拿改過的收據重新計算指紋來代替核准值。

用上述分組變動測試，即使測試用的檔案指紋也一併改動，重查仍拒絕產生報表。另重查已保存的 32 組演練，離線與原始檔兩種版本共 64 份報表，原指紋均通過核對。

| 設定 | 合成業務日 | 每日報表列數 | 離線與重查應相符的逐日列數 |
|---|---:|---:|---:|
| 原有 16 組 | 136 | 2 | 272 |
| 另附首次可查時間的 16 組 | 136 | 5 | 680 |

12 月 23 日在 `286ef76` 的 LF 副本和 `48a194e` 的 CRLF 副本分別實跑，Python 雜湊種子為 916 和 120。兩邊的 4,960 份交接檔案與 64 份中文覆核表逐檔相同。原有 16 組的收據、離線表及重查表與 `22d426e` 的結果相符。加上首次可查時間後，同批入選結果與通知合計未變。只要重查時移除原來的逐日通知選項或可查時間表，就會拒絕把內容不同的覆核表當成同一份。

<a id="synthetic-dispatch"></a>

### 六天演練，逐一核對六種通知結果

```powershell
$six = python -m scripts.rehearse_daily_handoff --output .runtime/examples/six-dispatch --vary-dispatch --vary-selections --delay-minutes 0 11 12 17 | ConvertFrom-Json
python -m scripts.review_daily_receipt --check-receipt $six.receipt --expect-receipt-sha256 $six.receipt_save.sha256 --expect-evidence-sha256 $six.evidence_sha256 --show-dispatch --show-waits --show-selections --compare-lists $six.calendar
```

演練保留最初三天，另外三天依序模擬觀察在交運前一分鐘結束、有成功回條但缺交運時間，以及未見成功且缺交運時間。無須外部資料，未發送任何通知。若只想看通知結果，第一行只需保留 `--output` 和 `--vary-dispatch`，第二行可省略等待、選單及重查日曆的選項。

| 範圍 | 合成訂單 | 每組名額 | 已知晚到 | 入選晚到 | 交運前成功 | 三成所需 | 缺口範圍 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2 月 28 至 29 日 | 39 | 3 | 8 | 2 | 1 | 3 | 2 |
| 3 月 1 至 4 日 | 99 | 9 | 16 | 4 | 0 | 5 | 4 至 6 |

`$six.dispatch_example` 從重讀後的收據逐月取出六類張數。3 月有一張成功但交運時間未知，若確實趕上，缺口可從 5 降至 4。另有四張結果未知，若都晚到而且沒有增加交運前成功，三成所需會從 5 增至 6。

<a id="synthetic-stages"></a>

### 八種交運時間情境

```powershell
$stages = python -m scripts.rehearse_daily_handoff --output .runtime/examples/fourteen-stages --vary-stages --vary-dispatch --vary-selections --delay-minutes 0 11 12 17 | ConvertFrom-Json
python -m scripts.review_daily_receipt --check-receipt $stages.receipt --expect-receipt-sha256 $stages.receipt_save.sha256 --expect-evidence-sha256 $stages.evidence_sha256 --show-stages --show-dispatch --show-selections --show-waits --compare-lists $stages.calendar
```

只加 `--vary-stages` 時共 11 天，229 張合成訂單、22 席。上例保留原六天並增加八天，合計 14 天、298 張訂單、28 席。產生的 `$stages.stage_example` 取自重新核對後的收據。

新增的每一天有 20 張單、2 席，已知晚到 4 張，其中 1 張入選。讓 3 張晚到單同時交運，另外 1 張固定在日結後第 30 分鐘交運。八天依序示範下列情況。

| 日結後的交運時間 | 如何判讀 |
|---|---|
| 第 0 分鐘 | 正好日結，這 3 張已不在日結後可填的名額內 |
| 第 2、5、10、13 分鐘，各一天 | 依序等到上游關帳、核准證據可查、名單凍結、分數齊備。交運時間剛好等於界線，列入先前的等待階段 |
| 第 25 分鐘，分數時間完整 | 交運前資料已齊備，仍須另外核對通知回條 |
| 第 25 分鐘，缺分數可查時間 | 可確定凍結後才交運，無法確認齊備時間 |
| 缺交運時間 | 這 3 張不計入有時間證據的上限 |

上例 3 月的日結上限是 23 席。四段等待各少 1 席，剩下 17 席可確認齊備時仍有機會，2 席缺齊備時間。這些都是合成情境，實際通知數為零。

<a id="dispatch-checkouts"></a>

### 在新複本核對八種演練組合

固定六天演練範例的兩個指令，將以下三個選項各自開啟或關閉，得到八種組合。每次使用新的輸出資料夾。每組都用 `--show-dispatch --show-waits --show-selections --compare-lists` 產生及核對中文覆核表。

| 開關 | 未指定 | 指定 |
|---|---|---|
| `--vary-dispatch` | 3 天，6 席 | 6 天，12 席 |
| `--vary-selections` | 使用同一排序 | 輪換其餘 19 組名單 |
| `--delay-minutes 0 11 12 17` | 不列出等待時點 | 重查四個等待時點 |

在 `e36668d` 的 LF、CRLF 複本各使用相同的專案相對路徑，Python 雜湊種子分別為 173 和 247。每邊產生 36 個演練日，共 648 份逐日檔案、8 份日曆、8 份收據、8 份中文表和 8 份驗證結果。逐位元組核對這 680 對檔案均相符。這只證明演練結果可以重現，正式交接仍需獨立核准的來源。

12 月 23 日在 `72d53b4` 重跑原本 8 組，再為每組加上 `--vary-stages` 和 `--show-stages`。LF、CRLF 的 Python 雜湊種子分別為 711、253。每邊新增 100 個演練日、1,800 份逐日檔案以及各 8 份日曆、收據、中文表和驗證結果。16 組共 2,512 對檔案的 SHA-256 逐一相同，未開啟交運階段選項的 680 份也與 `bca889b` 相同。兩份複本都沒有原始 ZIP。

<a id="review-selections"></a>

### 比較名單的交運前機會

用前面演練回傳的 `$demo` 產生表格。若要一起看通知用的原名單能等幾分鐘，再加 `--show-waits`。

```powershell
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --show-selections
```

每組分數獨立使用當天的 10% 名額。交運前機會的下限只計時間明確的入選晚到單，上限再加入缺時間的入選晚到單。三成缺口只使用已知晚到單計算。日期未涵蓋整月時，核對天數會小於曆日。

原始三天演練的 2 月需要 3 張，20 組各有 2 張來得及，缺口都是 1 張。實際成功回條另計。月內換版的組別只列名稱，無法合併通知回條的月份仍可看通過核對的名單。

<a id="synthetic-selections"></a>

### 演練各組挑到不同訂單

```powershell
$varied = python -m scripts.rehearse_daily_handoff --output .runtime/examples/daily-varied --vary-selections --delay-minutes 0 11 12 17 | ConvertFrom-Json
python -m scripts.review_daily_receipt --check-receipt $varied.receipt --expect-receipt-sha256 $varied.receipt_save.sha256 --show-selections --show-waits
```

保留 `base08/11` 配發通知的名單和同分情境。其他 19 組按預先固定的組別順序平移名冊起點，繞到末端就從頭接續，再填入合成分數。每日各組仍只選 2、1、3 張。這三天分別產生 20、19、20 份不同名單，2 月有 14 組沒抓到任何晚到單，另有 2 組各抓到 3 張，剛好達到三成門檻。

使用三個不同的 Python 雜湊種子重跑兩種模式，每種模式的 56 個檔案都能逐位元組重現。兩種模式的交接指紋不同，請用各自回傳的值核對。

<a id="selection-overlap"></a>

### 確認同一天的 20 組有沒有選到不同訂單

```powershell
python -m scripts.verify_daily_delivery_calendar --calendar $varied.calendar --expect-evidence-sha256 $varied.evidence_sha256 --expect-date-range 2024-02-28 2024-03-01 --selection-overlap
```

實際覆核請改用另外保管的核准證據指紋，也可搭配 `--compare-with-receipt` 和 `--expect-receipt-sha256`。這個檢查要用到原始名單，會自動核對檔案內容。日期、檔案或指紋不符時不輸出任何一天的重疊結果。僅有收據無法知道不同組別是否挑到同一張訂單。

- `distinct_lists` 按入選訂單去重，不計排名先後。`candidate_orders` 是至少入選一次的張數，`orders_on_every_list` 是每組都選到的張數。
- `known_late_by_readiness` 將各時點的已知晚到單分為每組都選到、部分組別選到、全部漏掉。缺時間的訂單只在 `if_missing_clocks_favorable` 列入可能機會。
- `confirmed` 依序列出事後選單一組、合併所有候選再挑選、從全部合格訂單中挑選的上限。每天各自受 10% 名額限制。這些數字只用來找出限制，不能當成預測命中或實際通知。

三天輪換範例中，第三天共有 22 張不同候選，涵蓋 4 張已知晚到單。當天 30 張合格訂單只有 3 席，即使預先知道結果，合併候選最多也只能挑中 3 張。

`months` 只合併核准範圍和晚到規則一致、日期時段不重疊的日報。只提供部分日期時，請對照 `checked_days` 和 `calendar_days`。`days_with_identical_lists` 是當天全部組別選到同一批訂單的天數。

月報的 `opportunities` 和 `shortfall` 分別回答交運前最多能涵蓋幾張、離三成還差幾張。`fixed_run` 從整月未換版的組別挑一組，沒有可比組別時為 `null`。`daily_best` 允許每天事後挑一組，`pooled_candidates` 允許每天從所有入選訂單中重挑，`any_eligible` 則連沒入選的都可選。每種做法都先套用當日名額，再累加張數。`additional_opportunities` 列出每一步相對前一步多出的機會，不能把它當成實際提升。

在 32 天缺時間演練的 2 月，合併候選只有 8 張來得及。把所有缺時間的情況往有利方向算也只有 25 張，仍未達三成所需的 30 張。

<a id="compare-lists"></a>

### 在中文表格判斷是否要擴大候選範圍

```powershell
python -m scripts.review_daily_receipt --check-receipt $varied.receipt --expect-receipt-sha256 $varied.receipt_save.sha256 --compare-lists $varied.calendar --show-selections --show-waits
```

加上 `--compare-lists` 會用已核對的收據鎖定證據指紋，並重查日曆引用的檔案。若手邊只有收據，請省略此參數，仍可離線查看名單張數和等待時間。

由左至右找第一個足以涵蓋三成的範圍。若只有「全部合格單」足夠，表示現有候選即使挑得再好也不夠。若「缺時間均有利」仍顯示「仍不足」，請先檢查每日名額、資料齊備和交運時點。原始三天演練的 2 月要擴至全部合格單才有機會，輪換範例則有固定組別能達到 3 張。

<a id="review-waits"></a>

### 在中文表格看等待損失

先在新資料夾產生有等待試算的合成收據，再加 `--show-waits` 讀取。已收到收據時，用交接時另存的核准指紋取代範例中的值。

```powershell
$demo = python -m scripts.rehearse_daily_handoff --output .runtime/examples/wait-review --delay-minutes 0 11 12 17 | ConvertFrom-Json
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --show-waits
```

每月每個已保存的分鐘數列一行。名額上限先按核准日各取 10% 再合計，原名單欄只看已入選的晚到單。斜線左邊是有時間證據的張數，右邊是把缺件算到最有利情況的張數。等待損失只計原本可趕上、因等待而錯過的已知晚到單。收據若沒做試算，就不補算新時間。

12 月 22 日核對 3、14、32、61、65 天共五份演練收據，106 組月別與分鐘數都和逐日加總相同，預設月報也與改版前相同。

表格上方各列一次名額上限和原名單的三成門檻。讀取收據原本保存的試算點，分開列出有時間證據能達標的最晚一點、第一次取決於缺件、第一次最樂觀也不足。0 代表不等，「—」代表沒有該類試算點。若只試算 0、11、17 分鐘，不能推算第 12 分鐘發生了什麼。五份合成收據的 20 列門檻都已對回逐日試算，沒有紀錄的舊月份不補算。

若 `revision_binding` 出現 `conflicting_selection_fields`，請按日期對照凍結分數與結果報表的 20 組版本、種子、模型及每日名額。另以通知指定的版本和種子，對照結果報表的入選件數與已知結果，再把通知報表中從日結至分數可查前已交運的各階段件數相加核對。這裡比的是計畫名單，實際有成功回條的筆數可以較少。衝突須查明來源並重驗，不能用調整回條數來消除。

- `eligible_order_days` 按日累計核准訂單，同一訂單若跨日出現，會按出現日數計入。`daily_slots_total` 加總逐日名額。
- `selected_shortfall` 以入選的已知晚到單計算距三成還缺幾張，`receipt_shortfall` 則只計入已確認在交運前成功送出的晚到單。這兩個差額用相同門檻，不能相加。`successful_receipts` 含準時、結果未知或已錯過交運時間的收據。
- 整批核對未過或通知範圍無法合併，`notification_summary` 為 `null`。月內模型換版等限制會顯示在該月 `status`。若尚無已知晚到單，兩個差額都留空。

`unselected_known_late` 計算未入選的已知晚到單。已入選的部分拆成 `selected_late_delivery` 六類，合計一定等於 `selected_known_late`，不需先補齊分數入庫時間。每日結果及能合併的整批通知結果也提供這六類。

| 是否有成功收據 | 交運與觀察時點 | 欄位 |
| --- | --- | --- |
| 有 | 早於交運 | `sent_before_handoff` |
| 有 | 交運當下或更晚 | `sent_at_or_after_handoff` |
| 有 | 缺交運時間 | `sent_missing_handoff` |
| 無 | 觀察已涵蓋交運時刻 | `no_success_observed_through_handoff` |
| 無 | 觀察早於交運結束 | `no_success_observation_ends_before_handoff` |
| 無 | 缺交運時間 | `no_success_missing_handoff` |

| 順序 | 要回答的問題 | 查核方式 |
| --- | --- | --- |
| 1 | 哪一天缺資料或版本不一致？ | 先看摘要最外層的 `revision_binding`。回傳碼 2 要補件，1 要查差異。精簡摘要若有 `aggregation_limits`，即使回傳 0 也要另查不能合併的範圍。 |
| 2 | 每天能選幾張？ | 查看 `handoff.days` 中每天的 `checks.frozen_score_delivery.daily_capacity_per_run`。逐日取核准數的十分之一無條件捨去，各組分開核對，名額不跨日挪用。 |
| 3 | 哪個月距離三成召回最遠？ | 確認 `outcomes.totals_status` 為 `complete`，再看 `outcomes.totals.monthly_recall`。先比涵蓋天數與已知晚到分母，再比各組的召回及差額。[逐月計算](#evaluate-frozen-outcomes) |
| 4 | 同分或未知結果會改變判讀嗎？ | 在 `outcomes.totals.runs` 逐組看 `known_late_hits_by_tie_break` 和 `outcome_bounds`。前者只改同分順序，後者只改未知結果假設。`models_changed` 的組別改看逐日明細。 |
| 5 | 入選後有沒有趕上交運？ | 先看 `notifications.totals_status`，再看 `notifications.totals.notification_outcomes.status`。只有 `summarized` 才用合併成效。簽收時可以一併做[等待時間試算](#notification-receipts)，先查 `dispatch_delay_coverage` 再讀件數。 |
| 6 | 重開後還有名額嗎？ | 用[重開前後比對](#notification-revision-comparison)核對舊成功收據、兩版觀察時段及剩餘名額。確認通知政策前不依試算補送。 |

**遇到缺值時保留原狀。** 未知結果不能填成準時，缺少時鐘不能填成零分鐘。資料對帳成功後，仍須由使用方另行確認模型適用範圍與通知規則。

## 交接順序與填寫方式

1. 資料提供方填交接封面、來源範圍、欄位映射、檔案清單及證據位置；未提供或未確認的值填`null`／待填。
2. 來源負責人說明核准、版本、日結與時鐘語義，並提供同一範圍、版本與保留期間的原始證據。保留期間須涵蓋要驗的核准日及原特徵回溯窗口。
3. 驗收者按A–C逐項填實際值、證據路徑、覆核人與判定；以D記錄固定研究設定、分數交付及模型適用的獨立狀態。
4. 缺資料就保留待資料；已取得但核對不符則拒收該項。沒有新資料時不執行未來檢查、不補分數、不重新預測或訓練。

| 狀態 | 使用條件 |
| --- | --- |
| `pending_data` | 尚未交付、時間／版本／業務語義未確認，或必要證據不足；本範本預設值 |
| `not_run` | 必要資料與語義已備齊，但該檢查尚未實際執行 |
| `pass` | 真實來源、實際檢查結果及覆核證據均符合該項契約 |
| `fail` | 已核對且發現與契約不符，需記差異及補正方式；不能刪除失敗列後改填通過 |

`null`表示未知／未提供，不等於0。填0必須有同範圍證據，包括零筆分區；缺真實事件或修訂清冊時，捕獲率仍填`null`，不能填0%。責任方與覆核者也不得先填已確認或已簽核。

此處的null是範本實測欄預設值；來源版本資料若以null表示開放區間端點，必須另附字典與端點狀態證據，不能把尚未提供的端點自行當成無限延伸。

## 必交資產與欄位說明

檔案格式可由來源提供，但需附欄位與語義對照；以下名稱是驗收所需語義，不強制改寫供應方原欄名。

| 資產 | 最低欄位／證據 | 交接方式 |
| --- | --- | --- |
| 交接封面與資料字典 | `handoff_id`、交接修訂號、來源系統／範圍與版本、負責人、授權範圍證據、schema版本、保留起迄與缺漏說明 | 在驗收紀錄填檔案路徑、bytes、SHA、列數、時間範圍、字典及來源追溯；這是檔案交接證據，不是原營運入庫時間 |
| 同ID核准事件清冊 | `order_id`或可稽核匿名映射、`approval_event_id`、修訂／取代關係、核准發生時間、來源分區／游標或snapshot、核准資格規則版本 | 交付涵蓋核准日與回溯窗口的原事件；重核准／撤銷規則待來源確認，不用最終送達／取消或答案篩名冊 |
| 身分與輸入依賴對照 | 映射方式／版本、訂單到item／seller／customer／product等join keys、特徵白名單與依賴版本 | 原鍵相同也要說明同一身分空間；主檔以其entity key連接，不能要求每筆seller／product歷史都硬填order_id；一對多關係需列明 |
| 雙時間事件與版本 | 事件`occurred_at`；版本`entity_type`、`entity_key`、`record_id/version_id`、值或`value_ref`、`effective_from/to`、`available_from/to`、更正／撤銷／取代關係與來源追溯 | 按實際模型輸入保留承諾及必要主檔／交易歷程。版本區間端點語義須確認，不能以目前最終值或事後檔案hash替代歷史版本 |
| 原時鐘證據 | 來源commit／送達／收到時間、原持久入庫及可查詢時間的分欄證據、時區／offset、精度、DST與同時刻規則 | 區分原營運`available_at`與本次交接的received／persisted／queryable時間；本次重匯不會補成當年可得 |
| 上游核准日結與分區清單 | `day_id`、業務時區與半開日界、來源scope、`batch_id/revision`、日結狀態／時間、全分區清單、snapshot／連續cursor／終止offset或有保證語義的watermark | 權責來源提供完整性證據，包含明確為零筆的分區；下游CSV自算計數／hash、最大事件時間或job成功都不足以證明上游日結 |
| 本地入庫與上下游對帳 | 同版上下游事件數、唯一核准ID數、重複／修訂、缺失／多餘ID及隔離列，收到／落盤／可查詢時間與所對應游標／檔案集合 | 逐ID集合與游標在私有檔對帳，記數量單位和差異；事件列數不能當唯一訂單數，隔離列不從分母默默刪除 |
| 晚到、更正與重開 | 原／新批次修訂、原因、取代關係、來源與本地證據、是否已交付、去重／撤回／補送與已送累計名額規則 | 不覆寫舊批次；晚到容忍、SLA及重開政策尚待確認，未確認前不自動補送 |

## 交接逐項清單

以下是交接所需項目，不是本輪已完成的驗收。每個check_id都需在[紀錄範本](acceptance_record.template.md)填證據與判定。

| check_id | 應交付或確認 | 責任方 | 初始狀態 |
| --- | --- | --- | --- |
| A1 | 來源／授權範圍、scope與schema版本、保留期間及資料字典 | 資料提供方／來源負責人 | `pending_data` |
| A2 | 同ID或匿名映射版本、join keys及基數，孤兒／衝突身分處置 | 資料提供方／驗收者 | `pending_data` |
| A3 | 全核准事件清冊、事件修訂、核准資格與重核准／撤銷規則 | 來源負責人／驗收者 | `pending_data` |
| A4 | 核准日分母、事件數與唯一ID數分列；缺失／逆序／重複／隔離及範圍缺口 | 驗收者 | `pending_data` |
| B1 | 時區、日切、精度、DST與同時刻邊界的來源語義 | 來源負責人／使用方 | `pending_data` |
| B2 | 原commit／received／持久入庫／queryable時間的證據及相互關係 | 來源負責人／入庫負責人 | `pending_data` |
| B3 | 必要輸入的雙時間版本、取代／撤銷與t時點有效且已可得的重建 | 資料提供方／驗收者 | `pending_data` |
| B4 | join與歷史窗口涵蓋、版本衝突／重疊及已知真實事件分母；未知捕獲率留null | 驗收者 | `pending_data` |
| C1 | 上游核准日結、全分區清單、零筆分區證明及游標／snapshot保證 | 來源負責人／驗收者 | `pending_data` |
| C2 | 同scope同版本上下游計數、ID集合、游標、重複／修訂／隔離與差異對帳 | 入庫負責人／驗收者 | `pending_data` |
| C3 | 本地資料及日結訊號的收到、持久落盤、可查詢完成證據與交付時點T | 入庫負責人／驗收者 | `pending_data` |
| C4 | 晚到／重開修訂、通知去重及同日已送名額政策，未定選項明列 | 來源負責人／使用方 | `pending_data` |
| D1 | 每日10%、四設定、全部五種子與查詢時點契約維持，未啟動新訓練或效能比較 | 驗收者 | `pending_data` |
| D2 | 全N凍結分數的版本／身分／排序／名額／輸出交付，獨立於資料交接驗收 | 驗收者 | `pending_data` |
| D3 | 分開記資料交接、凍結分數交付及模型適用／正式通知的判定與限制 | 驗收者／使用方 | `pending_data` |

<a id="handoff-check"></a>

## 一次核對整套每日交接

將 `manifest.json`、`feature-versions.json`、`event-usage.json` 與 `score-delivery.json` 放在同一交接目錄。後三份清單都引用同一版核准名冊及其 SHA-256。一次執行會列出名冊日結、特徵版本、歷史事件與凍結分數的逐項狀態。

```powershell
$handoff = '.runtime/data_handoffs/<handoff_id>'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --directory $handoff --date 2026-03-08
```

將範例日期換成預定查核的業務日。使用 `--date` 時，資料夾內的名冊必須宣告同一天。對帳完成後可用摘要中的 `day` 和 `approval_manifest_sha256` 查回當次使用的業務日、時區、UTC 起訖與清單版本。

| 回傳碼 | 整體狀態 |
| --- | --- |
| `0` | `checks_completed`，四組檢查都完成。來源證據、模型適用性及正式通知仍需各自覆核。 |
| `1` | `mismatch`，至少一項發現差異，例如指向不同名冊修訂或檔案指紋不符。其他項目的檢查結果仍會列出。 |
| `2` | `pending_data`，有缺件或必填值待補。核准名冊也缺時，依賴名冊的三組標示 `not_run`。 |

15 項整合測試涵蓋資產盤點、日期不符、名冊修訂不同、零筆與有訂單的完整交接，以及多日名額與缺件。19 筆合成訂單共核對 19 次特徵版本、1 次歷史事件和 20 組各 19 筆的分數，同分時每組取排序第一名。整套流程各讀一次上游和本地流水，三組證據都指向同一份已核對的名冊清單。用 `python -m unittest tests.test_check_daily_handoff -q` 重跑。

舊版每日分數交付與資料契約的測試也可由乾淨複本直接執行。執行 `python -m unittest tests.test_accept_frozen_daily_delivery tests.test_audit_daily_data_contract -q` 時，測試會自行建立 `.runtime` 內的暫存目錄。

<a id="handoff-inventory"></a>

### 收件時一次查缺件

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --directory $handoff --inventory
```

`manifests` 會列出四份清單，以及各自已填寫並找到的檔案。`manifest_sha256` 是盤點當下讀到的清單指紋。盤點會重算特徵、事件與分數清單各自指向的核准檔指紋，並與申報值比對。收到主核准清單時，也會確認三份證據引用同一版。其他證據檔的內容指紋、日結與排名由上面的 `--date` 指令完整查驗。

若分數清單有填 `input_manifest_sha256`，`input_manifest_binding` 也會比對盤點收到的特徵及事件清單指紋。兩份一致時顯示 `matched`，缺件時列出 `missing_manifests`，已收到的清單若版本不符會直接回報 `mismatch`。正式對帳仍會逐筆驗證這兩份清單的內容。

到了收成熟結果及通知紀錄的階段，可加 `--with-evidence` 將盤點擴為六份清單。單一交接目錄與 `--calendar` 都支援此選項。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --directory $handoff --inventory --with-evidence
```

盤點會檢查兩份收據各自引用的分數清單，以及通知清單已選填的結果清單，包含申報指紋、副本內容和同目錄主清單版本。結果及通知明細會檢查檔案是否齊備。逐筆內容、成效和成功送出時間請接著執行[成熟結果回算](#evaluate-frozen-outcomes)與[通知對帳](#notification-receipts)。

需要在收件時一併核對已收到的檔案內容，可加 `--verify-payloads`。它會串流計算各個參照檔案的 SHA-256，與清單申報值比較，成功的欄位標示 `sha256_verified`。`file_references_verified_sha256` 是核對成功的參照欄位數，同一檔案可被不同清單各自引用。日結語義、明細列與排名仍依完整對帳驗收。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --calendar $calendar --inventory --with-evidence --verify-payloads
```

同一份清單若把同一個檔案填到多個證據欄位，`file_roles.conflicting_roles` 會列出重複指定的欄位。檔案系統能辨識實體檔案時，不同檔名的硬連結也會列為衝突。內容相同的獨立檔案可正常核對。其他清單仍會繼續盤點，摘要只顯示欄位名稱。

`pending_data` 表示缺少檔案或必要描述，`mismatch` 表示清單格式、日期、指紋或路徑不符。同一批裡兩種情況都會逐項列出。回傳 `0` 和 `inventory_complete` 表示盤點齊備，回傳 `1` 或 `2` 時可依各項 `reason` 請提供方補正。

<a id="handoff-calendar"></a>

### 一次核對多個業務日

使用 `--calendar` 時，名冊查核、結果驗算、通知對帳與整批簽收都會回傳 `calendar_coverage`。範圍從最早列入月份的首日到最後列入月份的月底。`listed_days` 計入日曆列出的日期，包括已列入但缺檔的日期。`unlisted_days` 只計沒有出現在日曆的日期，`unlisted_ranges` 按連續日期列出起日、迄日和天數，含首尾兩日，能涵蓋中間整月空白的情況。

例如 3 月 9 日至 22 日全部核對成功，摘要仍會列出 3 月 1 至 8 日、23 至 31 日共 17 天未列入。請對照原始交付計畫及營業日曆，確認是否應補件。工具無法從已列日期推知前後還有沒有整月漏交。這項提示也保留在 `--problems-only`，不改動回傳碼、每日名額或整批證據指紋。

若來源方約定每天交付，執行 `python -m scripts.verify_daily_delivery_calendar --calendar calendar.json --expect-date-range 2026-04-01 2026-05-31 --problems-only`。起訖日均含在內。`expected_date_range` 的 `listed_days` 只計範圍內列出的日期，`unlisted_ranges` 列出應交卻未列入的區間，`unexpected_ranges` 列出範圍外多交的區間。少一天或多一天均回傳 `1`，即使指定的證據指紋相符也會攔下。這項檢查可搭配 `--verify-payloads` 及既有的指紋或收據比對。若約定排除休業日，請省略日期範圍並依約核對。

若約定日期不連續，可將約定營業日獨立存成 `schedule.json`，例如 `{"dates":["2024-02-28","2024-03-01"]}`。執行 `python -m scripts.verify_daily_delivery_calendar --calendar calendar.json --expect-business-dates schedule.json --summary`。計畫至少要有一天，每個日期須符合 `YYYY-MM-DD` 且不可重複。請用事先約定的日期表，避免從收到的檔案反推應交日。

`expected_business_dates` 列出日期表的 `schedule_sha256`、應交及已列入的日數、缺漏和多列的連續區間。`listed_days` 只計入約定日期與實交日曆的交集。少交或多交都回傳 `1`，即使兩者總天數相同也會攔下。日期表不改變原本的整批證據指紋。`--expect-business-dates` 與 `--expect-date-range` 擇一使用，都可搭配收據及指紋比對。

用 `expected_business_dates.months` 看每月應交、已對上、漏列及額外列入的天數。只在約定或實交一方出現的月份也會列出。即使其他月份符合，任何一天不符都會退回整批，且不顯示成效摘要。通過後若有保存收據，用 `--check-receipt` 搭配檔案指紋及 `--summary` 可讀回簽收當時的約定營業日核對結果或連續日期範圍。舊收據沒有的欄位不會另行推算。

在交接目錄內儲存 `calendar.json`，填入每個要核對的業務日及其交接資料夾。`directory` 若使用相對路徑，以 `calendar.json` 所在目錄為準。同一日期只填要核對的那一版名冊。

```json
{
  "days": [
    {"date": "2026-03-08", "directory": "day-1"},
    {"date": "2026-03-09", "directory": "day-2"}
  ]
}
```

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --calendar .runtime/data_handoffs/calendar.json
```

摘要中的 `days` 按日期列出各日狀態與對帳結果。各天完成核對、來源範圍一致且時間區間互不重疊時，`totals` 會提供逐日訂單數之和，並將每天各自算出的 10% 名額相加。其他情況下，`totals_status` 會標示原因，`totals` 保留空值。來源查核、模型適用性和正式通知仍依原交接流程處理。

可加總時，`order_overlap` 也會列出整份日曆的唯一訂單數，以及曾在兩個以上業務日符合資格的訂單數。重複計數只供核對重核准與通知去重規則。每日分母與名額依各自名冊計算，摘要只輸出計數。若來源範圍不同或日資料未齊，`order_overlap` 保留空值。

收件時可在同一個日曆指令加上 `--inventory`。它會列出每個業務日的四份清單、缺少的佐證及當天是否收到正確日期的核准清單。`days_with_all_files` 計入日期相符且檔案齊全的日數。任一天有缺件時回傳 2，格式或申報日期錯誤時回傳 1。盤點單一目錄也可同時指定 `--inventory --date YYYY-MM-DD`。收齊後執行 `--calendar` 可驗正式名冊、時序與檔案指紋。

追件時可再加 `--problems-only`。`checked_days` 是已盤點的總日數，`days` 只列待補或不符的日期，並保留各份異常清單、具體欄位及原因。盤點單一目錄時會直接列該日的異常清單。此選項可搭配 `--with-evidence` 及 `--verify-payloads`。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --calendar $calendar --inventory --with-evidence --verify-payloads --problems-only
```

成熟結果與通知紀錄都到齊後，可用同一份日曆產出合併驗收摘要。先在通知清單填入所引用的結果清單與指紋。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.verify_daily_delivery_calendar --calendar .runtime/data_handoffs/calendar.json
```

`checks` 保留四項檢查的完整摘要。`revision_binding` 逐日核對六份清單的指紋，並確認通知引用相同的結果版本。四項檢查及版本核對均過關時回傳 `0` 與 `revisions_verified`。若驗收期間文件換版，回傳 `1` 並列出衝突項目。缺件或缺通知引用的結果清單時回傳 `2`。跨日加總是否可用，依各項檢查的 `totals_status` 判定。

摘要的 `calendar_sha256` 記錄日曆檔的原始位元組。整批通過時，`evidence_sha256` 固定業務日與六份清單的版本，資料搬移或日曆重新排版時仍可比對。可將摘要存入私有目錄，簽收時保存該指紋。重驗可指定已簽收的值，任一版清單有變就回傳 `1`。

可執行 `python -m scripts.verify_daily_delivery_calendar --calendar calendar.json --summary --save-receipt .runtime/review/receipt.json`。程式自動啟用 `--verify-payloads`，在同一目錄暫存並確認完整收據可重讀，再用硬連結建立指定檔案。檔案系統須支援硬連結，已有同名檔案時不會覆寫。

畫面顯示的 `receipt_save.status` 為 `saved` 時才完成保存。`receipt_save.sha256` 核對整份檔案，`evidence_sha256` 則是重驗業務日期及清單版本用的指紋。若檔案無法保存，`status` 仍可為 `revisions_verified`，但 `receipt_save.status` 為 `failed` 並回傳 `1`。整批缺件或版本不符時不建立收據，沿用原本的回傳碼。

<a id="offline-receipt"></a>

### 核對已保存的收據

在另一處保留簽收時的 `receipt_save.sha256`。日後不需取用原始訂單即可執行 `python -m scripts.verify_daily_delivery_calendar --check-receipt receipt.json --expect-receipt-sha256 <收據檔案指紋>`。若另存了業務日期與清單指紋，還可加 `--expect-evidence-sha256 <整批證據指紋>`。整份收據連同空白和換行都要保持原樣。通過時顯示 `saved_receipt_checked`，`inventory_manifests` 是記載於收據中的清單數。`payloads_rechecked` 固定為 `false`，此步無法確認當前原始檔內容或資料來源。

`--summary` 另列 `selection_summary.months`，可直接對照同批 `evaluate_daily_handoff_outcomes --calendar calendar.json --summary` 的 `monthly_recall`。通知政策改版可能使通知無法合計，凍結名單仍按自己的版本與範圍判斷。整批驗證失敗時兩份摘要都是 `null`。結果不能合計時入選摘要標為 `aggregation_limited`，舊收據沒有保存這項統計則標為 `not_recorded`。離線檢查會核對既有月份、日數和 20 組名單是否齊備，不會讀回原始訂單。

如需讀取簽收當時的每月名額、已知晚到和交運結果，加上 `--summary`。通過後 `report_scope` 會標示 `receipt_summary`，`notification_summary.months` 沿用收據內容。若當時有試算等待時間，會一併顯示原先的 `delay_minutes`。離線模式不能更換假設或補算舊版沒有的欄位。整批無法合併時請看 `aggregation_limits`。舊收據若缺少必要的日期或摘要，指令會退回，可去掉 `--summary` 單獨核對檔案。

對尚未保存日曆涵蓋範圍與通知月報的早期格式，只有每日名額、成功紀錄及未見成功紀錄三項齊備且逐日加總與整期相符，才會輸出 `archived_notification_totals`。`monthly_status` 為 `not_recorded`，`notification_summary` 為 `null`。有月報的版本若遺失部分月份，仍會退回。

若收據已有日曆涵蓋範圍但缺少通知月報，`--summary` 會退回。只需要整期名額與成功紀錄時，可另用下列指令核對。

```powershell
python -m scripts.verify_daily_delivery_calendar --check-receipt receipt.json --expect-receipt-sha256 $approvedSha --notification-totals-only
```

`$approvedSha` 使用交接時另存的完整收據指紋。程式會確認各日版本已對上、結果與通知的訂單數相同、名額等於當天訂單數的一成無條件捨去，並核對每日與整期的成功及未見成功件數。若通知政策等範圍不一致，整期不能彙整。輸出的 `report_scope` 為 `receipt_notification_totals`，`notification_totals` 列出三項合計。此時 `monthly_results_checked` 及 `payloads_rechecked` 都是 `false`，不代表月報與原始檔案已核對。

要驗現有資料，請改用 `--calendar calendar.json --verify-payloads --compare-with-receipt receipt.json --expect-receipt-sha256 <收據檔案指紋>`。這會先檢查保存的收據，再核對現在的檔案。以下示範手動保存完整輸出。

```powershell
$calendar = '.runtime/data_handoffs/calendar.json'
$receipt = '.runtime/data_handoffs/acceptance-receipt.json'
$report = & .\.venv\Scripts\python.exe -B -m scripts.verify_daily_delivery_calendar --calendar $calendar --verify-payloads
if ($LASTEXITCODE -ne 0) {
    $report
    throw '請先核對日曆驗收摘要'
}
$report | Out-File -LiteralPath $receipt -Encoding utf8NoBOM -NoClobber -ErrorAction Stop

$approvedDigest = (Get-Content -Raw -Encoding utf8 -LiteralPath $receipt | ConvertFrom-Json).evidence_sha256
& .\.venv\Scripts\python.exe -B -m scripts.verify_daily_delivery_calendar --calendar $calendar --expect-evidence-sha256 $approvedDigest
```

上例使用 PowerShell 7。若收據路徑已有檔案，寫入會停止並保留原件。驗收新版本時另選檔名，保留每次覆核依據。

也可直接帶入已簽收的完整摘要。工具先核對舊摘要中的清單指紋，再用 `receipt_comparison` 列出新增、移除的日期，以及同一日期哪些清單換版。新版整批核對通過後，新舊資料一致時三項為空，日期或版本有變時回傳 `1` 並保留新版的查核明細。

若核准時另存了 `evidence_sha256`，可同時傳入 `--compare-with-receipt` 和 `--expect-evidence-sha256`。請由獨立保存的核准紀錄取得指紋，重新從待驗收據讀取無法發現整份收據遭換版。工具先核對收據內部，再和核准指紋比對，不符時直接回傳 `1`。若收據正確、當次檔案變動，請同時看 `revision_binding` 和 `receipt_comparison.changed_manifests`。例如只在通知清單尾端加一個空白，當日引用仍相符，但和舊收據的清單比對會指出日期及檔名。

新版交接尚未通過時也可先對照。`scope: inventory_only` 代表用盤點當時已讀到的清單指紋比對，`uncompared_manifests` 列出共同日期中哪些清單尚無法比對。回傳碼仍依缺件或核對錯誤判定，整批指紋會保留空值。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.verify_daily_delivery_calendar --calendar $calendar --compare-with-receipt $receipt
```

部分交接資料已到時，可在上述指令加 `--verify-payloads`。`checks.inventory` 會核對可讀的參照檔案指紋，即使缺少上游清單，仍可同時列出缺件和已收檔案的指紋問題。補齊原件可用同一指令重驗 `evidence_sha256`。

追件時可加 `--problems-only`。指令執行同樣的查核，保留查核日數、通過日數、指紋、回傳碼和舊收據比對。`revision_binding` 只列待補或不符的日期，以及該日的問題階段和原因。簽收時保存省略此選項的完整摘要。

精簡摘要遇到跨日限制時會附 `aggregation_limits`。`handoff`、`outcomes`、`notifications` 保留各項加總狀態及相關日期分組。`changed_runs` 列出換過模型的設定、種子與模型數，`notification_outcomes` 說明通知成效無法合併的原因。即使 `revision_binding` 為空、單日版本全數相符，仍可能有跨日限制。這些提示不會改變整批證據指紋或回傳碼。

要逐項追查時，可單獨執行下列命令。各命令的 JSON 摘要可保存到私有交接目錄，供覆核簽收時引用。

```powershell
$calendar = '.runtime/data_handoffs/calendar.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --calendar $calendar --inventory --with-evidence
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_handoff --calendar $calendar
& .\.venv\Scripts\python.exe -B -m scripts.evaluate_daily_handoff_outcomes --calendar $calendar
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_notifications --calendar $calendar
```

依序查看 `inventory_complete`、`checks_completed`、`outcomes_evaluated`、`notification_receipts_checked`。前兩份摘要用來確認缺件、名冊、分數版本及每日名額。後兩份用來對照原名單成效、成功通知及交運時點。跨日加總是否可用，另依各摘要的 `totals_status` 判定。

`approval_timing` 只統計已對帳的核准名冊，列實際納入日數、日界到凍結的最短、中位數和最長秒數，以及日結訊號或最後分區何者較晚可查。分數未到時，已對帳的名冊仍可納入這份等待摘要。來源範圍不同時，`approval_scope_date_groups` 列出同範圍的業務日，各日時鐘可在 `days` 查閱。

`score_timing` 彙整已核對分數及入庫時鐘的日數。`missing_score_clock_dates` 列出已核對分數但未提供入庫時鐘的日期。時鐘已核對的日期會在 `last_prerequisite_dates` 依最後齊備的項目分組，包含名冊較晚凍結、分數較晚可查及兩者同時齊備。核准範圍一致時，另列距日界、名冊凍結的最短、中位數和最長秒數。

`model_consistency` 比較同一核准範圍內、已完成整套對帳的業務日。它用每組的模型版本與模型檔指紋核對是否沿用同一份模型。有變動時列出設定、種子及不同模型數，`model_date_groups` 按同一模型列出業務日，供跨日效果評比前覆核。每日名額仍可依各日名冊加總。

<a id="approval-reconciliation"></a>

## 先核對核准名冊與日結

收到交接後，將上游核准流水及日結收據、本地核准流水及入庫收據分別整理，保留對原始來源的追溯。複製[核准清冊檔案清單](approval_manifest.template.json)到 `.runtime/data_handoffs/<handoff_id>/manifest.json`。原欄名沿用交接字典，以下是供工具讀取的正規化欄位。每個日結修訂各保存一套私有檔案及原始證據。

清單與逐列明細使用標準 JSON。重複欄位及 `NaN`、`Infinity`、`-Infinity` 會回報不符。逐列明細的原因會附列號。

指數形式的數字也必須能讀為有限值。工具會拒收含 `1e400` 或 `-1e400` 的欄位，包括陣列與巢狀物件。請來源方更正數值並重建清單及指紋。

| 檔案 | 正規化欄位 |
| --- | --- |
| `manifest.json` | 填來源系統、範圍、schema、snapshot 或游標版本、資格規則與匿名映射版本。`day.date` 用起始當地日期，`day.timezone` 用 IANA 名稱，`day.start`／`day.end` 填來源確認的兩個實際日界，`batch`／`revision` 都用字串。四份檔案各附同目錄檔名與原始位元組的 SHA-256 小寫十六進位。 |
| `upstream-close.json` | `source`、`day` 與清單相同。填 `status` 和 `closed_at`，`partitions` 列出所有應有的分區。每個分區填 `partition`、`checkpoint`、整數 `event_revisions` 和 `eligible_orders`。checkpoint 是由來源定義的 snapshot、游標或 watermark 識別。零筆分區仍填兩個 0 及 checkpoint。 |
| `local-ingestion.json` | 同一套 `source`、`day` 及 `partitions`，由本地入庫證據填寫。每個分區另填 `received_at`、`persisted_at`、`queryable_at`。整批另填日結訊號的 `close_received_at`、`close_persisted_at`、`close_queryable_at`，以及本地名冊 `frozen_at`。 |
| 兩份流水 JSONL | 以 UTF-8 每行一筆，含 `partition`、`order_id`、`approval_event_id`、`approval_revision`、`occurred_at`、`disposition`。ID 與修訂號用字串。時間是該版本歸屬核准日的核准事件時間，保留實際偏移。每個事件修訂各一列，`disposition` 用 `eligible`、`ineligible`、`superseded`、`quarantined` 記來源決定的處置。所有列都計入事件修訂數，只有 `eligible` 計入唯一訂單數。 |

時間使用有明確 UTC 偏移的 RFC 3339，精度至微秒。工具以同一瞬間比對時間，核准日以半開區間 `[start,end)` 比對。提供方確認當地日切、DST、原時鐘精度、來源資格、逐修訂處置與 checkpoint 保證，並把證據寫入[驗收紀錄](acceptance_record.template.md)。

```powershell
$manifest = '.runtime/data_handoffs/<handoff_id>/manifest.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_approval_handoff --manifest $manifest
```

| 回傳碼 | 狀態與處置 |
| --- | --- |
| `0` | `reconciled`。摘要列出分區、各處置筆數、同一份唯一訂單名冊及其 `floor(N/10)` 上限。驗收者仍需查獨立來源、映射、資格規則、原時鐘和日結語義。 |
| `1` | `mismatch`。修訂、分區、時間、筆數、ID 或檔案指紋有差異，或仍有隔離列。先處理原因，摘要不給名額。 |
| `2` | `pending_data`。檔案或必填值尚缺，或上游仍未結清這個修訂。 |

`roster_timing` 列出業務日實際秒數、上游日結、日結訊號可查、最後分區可查及本地凍結時間。核准證據齊備時間取日結訊號和最後分區可查時間中較晚的一筆，包含明確申報的零筆分區。摘要也列出各段等待秒數。這些欄位描述核准名冊的入庫進度，實際通知時間由通知紀錄另行確認。

每筆本地流水的核准時點須早於或等於所屬分區對應檢查點的 `queryable_at`。如果分區宣告可查時仍有一筆核准事件尚未發生，工具會指出 `local_approvals` 的列號並要求補正收據。

摘要只列統計與對帳狀態。名冊與日結對上後，再驗每張訂單在核准時點取得的特徵版本、凍結分數與模型適用性。合成測試可用 `python -m unittest tests.test_check_daily_approval_handoff -q` 重跑，包含同筆數異 ID、未申報的零筆分區、跨日界、夏令時間與未入庫完成等情境。

<a id="compare-approval-revisions"></a>

### 比較重開前後的兩版核准名冊

兩個版本都已日結時，依舊版、新版的順序傳入各自的清單。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_approval_handoff --compare-revisions old/manifest.json updated/manifest.json
```

工具先個別核對兩版，再確認同一日界、來源資格與匿名映射。`revisions_compared` 摘要列兩版的 SHA-256、符合資格的新增與移除數、核准時點修正數及各版整日名額。相同批次修訂號若有不同的收據，會回傳 `mismatch`。任何一版仍未結清時回傳 `pending_data`。是否撤回、補送或去重，交由通知紀錄與來源規則判定。

<a id="feature-version-reconciliation"></a>

## 核對核准當時可用的特徵版本

將[特徵版本檔案清單](feature_versions_manifest.template.json)複製為同一私有交接目錄的 `feature-versions.json`。它會重驗每日名冊，並把需連到的實體、特徵處理實際使用的版本及原歷史逐筆核對。四個 `*_ref` 欄填字典、區間語義、核准名冊到實體的對照及特徵取數紀錄的證據識別。原始值或值來源也隨交接留存，程式逐筆比對使用的版本鍵。

| 資產 | 正規化欄位 |
| --- | --- |
| `dependencies` | 依版本化的特徵字典列出依賴。每個依賴填 `entity_type`、`min_entities`、`max_entities`。無固定上限用 `"many"`，允許零筆時才填下限 0。 |
| `version-history.jsonl` | 每列含 `entity_type`、`entity_key`、`record_id`、`version_id`，及 `effective_from`／`effective_to` 和 `available_from`／`available_to`。`state` 用 `active` 或 `withdrawn`。來源證實是開放區間端點時填 `"open"`，未知端點保留空值。修訂後才得知的生效資訊，放在該修訂可用的區間。 |
| `required-joins.jsonl` | 每個核准 `order_id` 一列。`joins` 將依賴名稱對到該單的實體鍵陣列，由已核對的 join 對照產出。源端允許且確認為零筆時用 `[]`。 |
| `used-versions.jsonl` | 每個核准 `order_id` 一列，含原 `prediction_time`。`joins` 按依賴和實體鍵記 `[record_id, version_id]`，如 `{"seller_location":{"seller-key":["location-row","r2"]}}`。實際對到零筆用空物件。 |

`t` 為每單的原核准時點。工具以 `effective_from ≤ t < effective_to` 找到有效版本，再要求 `available_from < t ≤ available_to`。這表示只採用嚴格早於 `t` 已知的修訂。若新修訂剛好在 `t` 可用，前一修訂仍須按其生效區間核對。提前公告的修訂則須等實際生效後才可用。兩個版本同時有效且可查時停止驗收。

```powershell
$manifest = '.runtime/data_handoffs/<handoff_id>/feature-versions.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_feature_versions --manifest $manifest
```

回傳碼沿用日結入口。`versions_verified` 涵蓋交付的依賴、每單核准時點與版本鍵，仍需覆核依賴白名單和時鐘真實性。歷史事件回溯完整性、凍結分數交付與模型適用性仍各自待驗。15 項合成檢查可用 `python -m unittest tests.test_check_daily_feature_versions -q` 重跑。

`reported_join_coverage` 按特徵依賴列出對接一個以上實體、以及明確填空清單的訂單件數。一張訂單對接多個實體時，在該依賴的訂單件數只計一次。

<a id="historical-event-reconciliation"></a>

## 核對實際使用的歷史事件與原始時鐘

將[歷史事件清單](historical_event_manifest.template.json)複製為同一私有交接目錄的 `event-usage.json`。四個證據欄分別填原事件匯出、原營運時鐘、修訂語義及實際取用紀錄。命令重驗同一份核准名冊，逐單比對實際取用的事件與原始修訂收據。

| 資產 | 正規化欄位 |
| --- | --- |
| `event-revisions.jsonl` | 每個 `event_id`、`revision` 一列。另填 `state`（`active` 或 `withdrawn`）、`occurred_at`、`source_committed_at`、原 `received_at`、`persisted_at`、`queryable_at` 與 `available_to`。來源能證明修訂仍可用時，`available_to` 填 `"open"`。未知端點留空。 |
| `used-events.jsonl` | 每個核准 `order_id` 一列，填原 `prediction_time` 與 `events`。同一事件在同張訂單只列一次，每筆記 `[event_id, revision]`。該單確認沒有使用歷史事件時填 `[]`。 |

```powershell
$manifest = '.runtime/data_handoffs/<handoff_id>/event-usage.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_historical_events --manifest $manifest
```

事件須在核准時點前發生且當時已可查，接收、持久化與可查時間依序核對。若替代修訂剛好在核准時點才可查，仍驗原先可見的修訂。`event_uses_verified` 涵蓋交付的取用紀錄。真實捕獲率保留 `null`，等權責來源提供完整回溯清冊後再核對。9 項合成檢查涵蓋晚到、同一時點、撤銷、重複與缺收據。

`reported_event_usage` 以已對帳訂單為分母，分別列出有使用事件及明確填空清單的訂單件數。逐單取用紀錄缺列時回報待補。

<a id="score-delivery-reconciliation"></a>

## 核對同一名冊的凍結分數與每日名額

取得全量名冊的既有分數後，將[分數交付清單](score_delivery_manifest.template.json)複製為同一私有目錄的 `score-delivery.json`。`score_source_ref` 指向原始分數及產出範圍的收據，`model_receipts_ref` 指向每組凍結模型來源和設定。程式重驗該日名冊與分數檔案的 SHA-256、所有訂單的核准時點、模型身分及分數排序。

| 資產 | 正規化欄位 |
| --- | --- |
| `runs` | 四設定及五個種子各一列，共 20 列。每列須有 `version`、整數 `seed`、`candidate`、數值 `colsample_bytree`、`model_version`、`model_sha256`。`candidate` 與 `colsample_bytree` 沿用[凍結定義](../../../scripts/delay_daily_delivery_acceptance.py)。 |
| `frozen-scores.jsonl` | 全名冊每張訂單在每組各一列。每列含 `version`、`seed`、`model_version`、`model_sha256`、`order_id`、原 `prediction_time`、有限 `[0,1]` 的 `score` 及布林 `alert`。來源有保存名次時，設定 `check_saved_ranks` 為 `true` 並附正整數 `rank`。只有旗標時填 `false`。 |

來源若有保存產生分數時所用的輸入清單，可在 `score-delivery.json` 加上 `input_manifest_sha256`，填 `feature_versions` 與 `historical_event_usage` 兩個欄位，其值為對應 JSON 的 SHA-256。執行整套交接時會與已核對的兩份清單比對。結果可為 `verified` 或尚待佐證的 `pending_checks`，指紋相異則回報 `mismatch`。個別分數指令會回報 `declared`，原有清單則依實際內容顯示 `not_declared`。

若有同一批分數檔的本地入庫收據，可加填 `score_ingestion`，提供 `receipt_ref` 和含已知 UTC offset 的 `received_at`、`persisted_at`、`queryable_at`。`score_timing` 會取分數可查和名冊凍結中較晚的一刻，並列出距日界和距名冊凍結的秒數。欄位缺漏回報待補，時序顛倒回報不符。原格式會顯示 `not_declared`。實際通知時間另依營運通知紀錄確認。

有齊備時點時，各組的 `selected_approval_to_ready_seconds` 會從入選訂單原核准時間算到名冊與分數均齊備，列最短、中位數與最長秒數。當日名額為零時，入選數為零，三個時間統計均留空。摘要只列時間統計和計數。

```powershell
$manifest = '.runtime/data_handoffs/<handoff_id>/score-delivery.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_frozen_scores --manifest $manifest
```

回傳碼沿用日結入口。`delivery_verified` 摘要列出每組的分數列數、核對的名次與旗標數、預算邊界是否同分。每組都用原名冊，分數降冪、同分依 `order_id` 升冪，取 `floor(N/10)`。答案及路線不影響名額。驗收者仍需覆核來源及模型收據。此流程只讀既有分數及回傳彙總。15 項合成檢查含 0、9、10、19、20 張的預算邊界，並與既有離線交付驗收對照排序結果。

最後一席與下一名同分時，`tie_at_budget_boundary` 為 `true`，並在 `boundary_tie` 列出該分數的 `selected` 與 `unselected` 件數。若同分者全數入選、全數落榜或當日零席，摘要會將 `tie_at_budget_boundary` 標為 `false`。

兩版都有凍結分數時，可以比較每種設定與種子的入選變動。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_frozen_scores --compare-revisions old/score-delivery.json updated/score-delivery.json
```

兩份分數及其核准名冊各自通過核對後，`score_revisions_compared` 會列二十組各自保留、新增和移除的入選數，並標示兩版模型身分是否相同。摘要一併記下兩份分數清單指紋，訂單身分留在私有名冊。補送、撤回與去重仍由實際通知紀錄對帳。

<a id="evaluate-frozen-outcomes"></a>

## 以成熟結果回算每日 10% 提醒成效

完成當日交接後，由來源方按同一版核准名冊提供成熟結果。把[結果清單](outcome_manifest.template.json)複製為交接目錄的 `outcome-manifest.json`，填上來源收據 `outcome_source_ref`、晚到定義 `label_rule_ref`、評估截止 `evaluation_cutoff` 與兩份檔案的 SHA-256。結果檔由來源方依確認的晚到定義產出。

`outcomes.jsonl` 為名冊上每張訂單各一列，含 `order_id`、原 `prediction_time`、`delayed` 及 `known_at`。`delayed` 填整數 `1`（晚到）、`0`（準時）或 `null`（結果未知）。已知結果的 `known_at` 需等於或晚於核准時點，並嚴格早於 `evaluation_cutoff`。未知結果的 `known_at` 留空。缺一張訂單列回報待補，重複或多列回報不符。

```powershell
$manifest = '.runtime/data_handoffs/<handoff_id>/outcome-manifest.json'
& .\.venv\Scripts\python.exe -B -m scripts.evaluate_daily_handoff_outcomes --manifest $manifest
```

`outcomes_evaluated` 會先重驗原核准名冊與凍結分數，再對固定入選名單計算正確提醒、誤報及漏報。未知結果仍留在 `floor(N/10)` 的原分母，選中的未知結果另列。召回分母為已知晚到訂單數，精確率分母為入選且結果已知的訂單數，分母為零時輸出 `null`。摘要只提供指紋、日界與統計。實際通知與模型適用性仍需各自驗收。

`outcome_bounds` 用入選與未入選的未知件數，計算各筆結果若為準時或晚到時，精確率、召回與誤報件數的可能上下限。精確率以全部入選為分母，召回以各情況下的晚到總數為分母。沒有入選時精確率區間為 `null`，所有結果都已知且沒有晚到時召回區間也為 `null`。單日與可加總的跨日摘要都會提供區間，跨日用件數相加後重算。

`known_late_hits_by_tie_break` 固定每日 10% 名額，只在最後一席同分的訂單中改變入選順序。`minimum` 先選準時或結果未知的訂單，`maximum` 先選已知晚到的訂單，兩者都加回分數更高的已知晚到命中數。沒有跨越名額的同分時，兩端都等於 `true_positives`。跨日只加總同一模型逐日算出的上下限，不挪用別天的名額。這是事後敏感度分析，不能把結果標籤用來決定發送順序。

`selected_late_at_readiness` 逐組核對已選中的已知晚到單。以名冊凍結與分數可查兩者較晚者為準，嚴格早於交運才列入 `before_handoff`，同時或較晚列入 `already_handed_off`。無交運時間列入 `missing_handoff`。若分數可查時間缺漏，凍結時已交運的仍算已交運，其餘有交運時間的歸 `missing_ready_after_freeze`。

加 `--calendar calendar.json --summary` 可只看月報。`checked_days` 是已核對的日數，`calendar_days` 是當月日數。`before_handoff_target_on_known` 依四類件數分組，列出相同結果的所有版本與種子，`models_changed` 另列月內換版者。`minimum_shortfall` 假設缺時間證據的入選晚到單都趕得上，`maximum_shortfall` 只計確定趕得上的訂單。

`meets_on_known` 表示已涵蓋至少三成已知晚到單，`depends_on_timing` 要等時間證據，`below_even_if_timing_favorable` 表示即使補齊時間也不足。沒有已知晚到單時顯示 `no_known_late` 且兩項缺口為 `null`。若日曆有缺件、日期重疊或判定規則不同，請先查 `unchecked_days` 與 `totals_status`，此時不列月報。

`minimum_recall_on_known` 只計確定來得及的訂單，`maximum_recall_on_known` 加計兩類缺時間的可能件數。分母都是全部已知晚到單，為零時兩值皆為 `null`。月報和整期各自核對版本，按件數重算比率。這項回算不會改動名額、同分順序或實際通知紀錄。

`recall_bounds_with_ties_and_unknowns` 同時變動最後一席同分順序與未知結果，分別在每天、跨日同一模型及逐月的 `runs` 顯示。最低召回先把同分名額給準時、未知、晚到，再假設只有名單外的未知訂單晚到。最高召回依晚到、未知、準時順序，再假設只有名單內的未知訂單晚到。`selected_unknown_for_minimum` 和 `selected_unknown_for_maximum` 列出該情境占用名額的未知訂單數，避免把互相衝突的假設拼在一起。

逐日固定名額，合計各情境的命中數與晚到數後重算召回。只考慮至少有一張晚到單的情境。若所有訂單都已知準時，上下限均為 `null`。原本凍結名單的 `outcome_bounds` 仍保留。

有兩次結果匯出時，可用同一份核准名冊、凍結分數及晚到定義做逐筆對帳。新版評估截止須等於或晚於前版。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.evaluate_daily_handoff_outcomes --compare-revisions previous/outcome-manifest.json updated/outcome-manifest.json
```

`outcome_revisions_compared` 的 `outcome_transitions` 列舊結果到新結果的件數。未知轉為晚到或準時可視為新成熟，晚到與準時互換或變回未知的件數可交來源方覆核。摘要也會列兩份結果指紋與評估截止，逐筆訂單身分留在私有檔案。

`selected_order_transitions` 以 20 組凍結名單各自列入選件數及同樣的結果變動，即使入選的晚到件數相同，也能看出個別標註更正。各組可選到同一張訂單，應逐組閱讀件數。

`carrier_clock_changes` 會比對兩版交運時間的新增、移除、更正及未變動件數，並標出兩版來源參照是否相符。同一時點用不同 UTC 偏移表示仍視為相同。任一版缺承運商來源時，報表保留兩邊的件數狀態，並列為待補來源。

`outcome_clock_changes` 比對兩版結果的 `known_at`。摘要列出新增、撤回、提早、延後與維持原時點的件數，以及兩版結果來源參照是否相符。使用不同 UTC 偏移表示的同一時點會算在未變動件數中。

`paired_comparisons` 分別比較 `base08` 和 `age08`、`base10` 和 `age10`，各保留五個同種子的對照。每組列保留名額、換入和換出的晚到、準時及未知件數，以及各結果的淨變動。即使淨命中為零，也能看出是否救回一張晚到單又擠掉另一張。

每日、逐月和整期的 `before_handoff_change` 都以候選組減基準組。`added`、`removed` 各列確定來得及的已知晚到單 `confirmed` 與缺時間的 `timing_unknown`。兩組共同入選的訂單直接抵銷。`late_hits.minimum` 假設只有換出端缺時間的全來得及，`maximum` 則假設只有換入端的全來得及。`recall_difference_on_known` 再用同期所有已知晚到單換算，沒有這類訂單時為 `null`。若其中一組換版，該期間只顯示 `models_changed` 與換版的組別。

`outcome_difference_bounds` 會以候選減基準計算淨命中與召回差的可能範圍。換入、換出及其他未知結果一起使用同一個晚到分母，換入未知只有成為晚到時才增加淨命中，換出未知則會減少淨命中。沒有任何可能的晚到訂單時，召回差區間為 `null`。

可沿用[多日交接日曆](#handoff-calendar)，讓每個資料夾提供該日的 `outcome-manifest.json`。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.evaluate_daily_handoff_outcomes --calendar .runtime/data_handoffs/calendar.json
```

所有日期核對完成、業務日不重疊，且核准範圍與結果定義一致時才會有跨日加總。`eligible_order_days` 是逐日符合資格的筆數之和，跨日重核准的訂單在各自日期計入。`capacity_per_run` 加總每日向下取整的名額。精確率與召回用計數重算，保留各日評估截止。若某設定與種子跨日換了模型，該組列 `models_changed`，仍可查看逐日成效及其他組的加總。缺件回傳 2，對帳不符回傳 1，已核對的日期明細都會保留。

`totals.monthly_recall` 依業務日期的年月分組。`checked_days` 是交付且核對完成的天數，`calendar_days` 是該月日曆天數，兩者不同時只解讀已交付日期。`hits_needed_for_30_percent_on_known` 取當月已知晚到件數的 30% 無條件進位。`daily_slot_ceiling_on_known` 逐日取名額與已知晚到件數的較小值，再跨日加總。若上限仍低於所需件數，光靠重排無法補足。

各設定與種子分開列 `known_late_hits`、`recall_on_known`、距離研究目標尚差的件數 `shortfall_for_30_percent_on_known`，以及含未知結果的 `recall_bounds`。無已知晚到時所需件數及差額為 `null`。月內更換模型則該組僅標示 `models_changed` 與模型數。各月不得互借名額或相抵差額，這項比較不代表通過[模型適用性審查](../../STAGE4_MODEL_APPLICABILITY.md)。

`target_30_percent_sensitivity` 固定已入選的訂單，只讓未知結果變為準時或晚到。`selected_unknown` 與 `unselected_unknown` 是兩邊未知的件數。`new_hits_needed_if_unselected_unknowns_on_time` 假設未入選者的未知結果全為準時，`new_hits_needed_if_unselected_unknowns_late` 則假設全為晚到。各欄是達到 30% 召回還需要幾筆入選訂單確認晚到，需求量可以大於現有的入選未知件數。

若目前命中 H 筆、已知晚到 L 筆，另有 Y 筆未入選的訂單確認晚到，最少需新增的命中數 X 滿足 `10 × (H + X) ≥ 3 × (L + Y + X)`。狀態 `below_even_best_case` 表示最有利時仍不足，`meets_even_worst_case` 表示最不利時仍可達到，`depends_on_unknowns` 則須等待結果。`no_known_late` 表示沒有已知晚到，暫不計算需求量。這項試算只涵蓋已核對的日期，不補計未列日或推定模型適用。

兩個完整月的合成演練以 4 月 30 天、5 月 31 天分組。4 月已知晚到 1,351 筆，三成至少需 406 筆，20 組各命中 138 筆。5 月已知晚到 1,401 筆，至少需 421 筆，月內沿用同一模型的 19 組各命中 144 筆。另 1 組在 5 月 15 日換模型，該月停止加總。逐筆重算原始名次與結果，得到相同件數。

用 `evaluate_daily_handoff_outcomes --calendar` 另測兩個情況。漏交 4 月 12 日得到 `pending_data` 與回傳碼 2。4 月 25 日單獨換用另一套晚到定義時，逐日核對成功，回傳碼為 0，`totals_status` 為 `different_label_rules`，日期分為 1 天和 60 天兩組。兩種情況的 `totals` 都為 `null`，取用跨日結果前要先檢查 `totals_status`。

已核對的日期若使用多個晚到定義，`scope_conflicts.label_rule_date_groups` 會把使用相同結果定義的業務日列在同組，供來源方確認版本。

`totals.paired_comparisons` 加總十組同種子比較的保留、換入、換出及各結果的淨變動，再從跨日件數重算成對範圍。換入和換出以逐日名額計，同一訂單可在多個業務日計入。若比較任一方跨日換了模型，該組會列 `models_changed` 與 `changed_versions`，仍可查看各日的換入及換出。

<a id="notification-receipts"></a>

## 核對實際成功送出的通知

取得已送出的紀錄後，將[通知清單](notification_manifest.template.json)複製為 `notification-manifest.json`。填入原始通知紀錄 `notification_source_ref`、當日採用的通知與去重規則 `dispatch_policy_ref`，以及資料涵蓋到的最後時點 `observed_through`。`run` 填通知當時使用的設定與種子，`score_delivery` 指向當時的凍結分數清單及其 SHA-256。

`successful-notifications.jsonl` 每筆含 `order_id`、`notification_id`、原 `prediction_time` 及 `sent_at`。來源方應提供截至 `observed_through` 的全部成功紀錄，包括重複成功的紀錄，以供對帳。工具會標出不在原入選名單、重複訂單、重複通知憑證及時點不符的列。核對範圍為同一業務日、同一名冊修訂與一次選定的設定。涉及跨修訂的補送或撤回時，依來源確認的規則另行核對。

```powershell
$manifest = '.runtime/data_handoffs/<handoff_id>/notification-manifest.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_notifications --manifest $manifest
```

`notification_receipts_checked` 列出每日名額、成功紀錄數，以及截至交付時點仍缺成功紀錄的入選數。`approval_to_sent_seconds` 是核准到送出的實際等待。有分數入庫時鐘時，也輸出 `ready_to_sent_seconds`，從名冊與分數皆齊備算到送出。摘要只列彙總，使用方是否已處置由交接紀錄另行覆核。

`observation` 另顯示從名冊凍結或資料齊備到觀察截止的秒數，包含當日尚無成功通知的情況。缺分數可查時鐘時，從資料齊備起算的秒數留空。可加總的日曆摘要會列各日長度的最短、中位數、最長和有齊備時鐘的日數，供查看「截至匯出仍缺成功紀錄」的觀察範圍。

成熟結果齊備時，可在 `files` 加上 `outcome_manifest`，填同目錄的 `outcome-manifest.json` 檔名和 SHA-256。工具會對照同一版凍結分數，並核對結果的評估截止涵蓋通知觀察範圍。`notification_outcomes` 分別列原入選與實際成功通知的召回、誤報、漏報和未知結果件數。兩者使用同一批已知晚到與準時分母。

若有承運商的實際交運證據，在結果清單填 `carrier_handoff_source_ref`，並為可查的訂單列加上 `carrier_handoff_at`。它須等於或晚於核准時點，並嚴格早於結果評估截止。`carrier_handoff` 會分別統計全部成功通知及其中已知晚到訂單，列出嚴格早於交運、同時或晚於交運、缺交運時鐘的件數。提早秒數只用確實早於交運的成功通知計算。使用方的反應與介入結果另由營運覆核。

<a id="carrier-visibility"></a>

#### 當時能查到哪些交運紀錄？

這是選填的來源查核。原有交接沒有首次可查證據時，沿用原格式，不要拿交運時間代填。若有第一筆可查的來源紀錄，在同一份結果清單中保留 `carrier_handoff_source_ref`，另填 `carrier_visibility_source_ref` 指向可稽核的入庫紀錄。

- 每筆有 `carrier_handoff_at` 的結果列都要同時提供 `carrier_handoff_queryable_at`，以帶有時區的原始時間記錄。無法確認就明列 `null`，不能略過欄位。
- 可查時間不能早於交運，也必須早於這版結果評估截止。沒有交運紀錄者不能單獨填可查時間。沒有交運紀錄也無法證明尚未交運。
- 例如核准日結後 16:08 交運，16:10 才能查到。名單若恰於 16:10 凍結，凍結前可查不計這筆。分數若於 16:13 就緒，就緒前可查會計入這筆。
- 另存新修訂，更新結果檔及其引用清單的指紋。保留原收據，避免覆寫已簽收的版本。

```powershell
python -m scripts.evaluate_daily_handoff_outcomes --manifest .runtime/data_handoffs/2024-02-28/outcome-manifest.json
```

請將日期路徑換成實際的私有交接資料夾。查看 `carrier_visibility`。有交運但缺可查時間者列入 `missing_query_times`。等待秒數只統計時間已知者。名單凍結和分數就緒兩個時點分別查看 `at_roster_freeze` 和 `at_score_readiness`。

| 欄位 | 如何判讀 |
|---|---|
| `handoff_at_or_after` | 交運時間等於或晚於檢查時點 |
| `visible_before` | 交運且已可查，兩個時間都嚴格早於檢查時點 |
| `queryable_at_or_after` | 已交運，可查時間等於或晚於檢查時點 |
| `unknown_query_time` | 已交運，無法確認當時是否能查到 |

在可查核的時點，四欄相加等於已記錄交運的總數。缺少分數就緒時間或檢查時點超出評估範圍時，該時點只列狀態。這項查核不會重排名單或發出通知。來源方仍需釐清紀錄涵蓋哪些包裹、是否曾更正及缺少多少交運事件。

<a id="rehearse-visibility"></a>

##### 用合成資料核對時間邊界

```powershell
$seen = ".runtime/examples/visibility-14d"
python -m scripts.rehearse_daily_handoff --output $seen --vary-visibility --vary-selections --vary-dispatch --vary-stages --delay-minutes 5 15
```

請使用尚未建立的目錄。單用 `--vary-visibility` 保留原本三天的單量，加入立即可查、延後可查及明列未知的時間。上方完整組合共 14 天、298 張訂單。有 19 張缺交運紀錄，另有 57 張已交運卻無法確認首次可查時間，剩下 222 張才可計算等待秒數。

查看 `visibility_example` 的逐日結果。3 月 5 日在凍結時才可查的一筆，到分數就緒前才會列入 `visible_before`。3 月 6 日有一筆恰在分數就緒時可查，兩個時點都列為 `queryable_at_or_after`。3 月 11 日缺少就緒時間，仍可單獨查核凍結時點。關閉 `--vary-visibility` 並改用新目錄重跑，應得到相同的 20 組入選名單及通知統計。

<a id="visibility-revisions"></a>

##### 比對修訂前後的可查時間

```powershell
$old = ".runtime/data_handoffs/old/2024-02-28/outcome-manifest.json"
$new = ".runtime/data_handoffs/revised/2024-02-28/outcome-manifest.json"
python -m scripts.evaluate_daily_handoff_outcomes --compare-revisions $old $new
```

請代入兩份各自驗過的清單，順序為舊版、新版。必須沿用同一份名冊、凍結分數與晚到定義，新版評估截止不得提早。兩版都未附首次可查來源時仍輸出原格式。只有一版提供時，`carrier_visibility_changes` 列出兩邊的筆數，未提供的一側為 `null`，不推算增減。

| 要查什麼 | 看哪一欄 |
|---|---|
| 整筆交運是否增刪或改時 | `carrier_clock_changes`。其中連同交運一起新增或消失的已知可查時間，另列在 `added_with_handoff`、`removed_with_handoff`。 |
| 同筆交運的時間是否補齊 | `on_shared_handoffs` 分為補齊、變為未知、持續未知、兩版皆知。 |
| 時間移動是否改變等待 | 只比兩版皆知者。`query_time` 比較首次可查時刻，`wait` 比較各版從交運到可查的時長。兩個時刻若一起延後一分鐘，等待仍相同。 |

兩種來源的 `source_ref_matches` 各自判讀，任一改變先核對資料涵蓋範圍。同一筆交運的紀錄變動不能直接當成營運改善。

<a id="visibility-archive"></a>

##### 只有收據時能查到哪裡

使用原有 `--check-receipt`、`--expect-receipt-sha256` 與 `--summary` 讀回存檔。有首次可查資料的日期，會自動對照名冊、結果和通知張數，再檢查交運筆數、未知時間、兩個時點的分類和等待範圍。即使當月通知無法合併，這些日期也要分別通過。

- 分數就緒前已可查的筆數不得少於凍結前。已交運但可查時間不明的筆數也不能在同一版中減少。
- 若凍結前就已交運、直到分數就緒仍查不到，該筆等待必須長於凍結到分數就緒的間隔。恰於凍結時交運者不套用這個下限。
- 這些檢查可找出矛盾，無法從彙總數還原每筆時間。仍要另存核准時的檔案指紋，並向來源方追查整筆漏登。只核對通知總數的模式未包含本項檢查。

<a id="visibility-review"></a>

##### 從中文覆核表找出待補的日期

下例重讀[十四天演練](#rehearse-visibility)的收據。`$pin` 請填產生收據時另存的 `receipt_save.sha256`，不要用目前檔案重算後代替原值。

```powershell
$pin = Read-Host "請貼上原收據的 SHA-256"
$source = @("--check-receipt", "$seen/receipt.json", "--expect-receipt-sha256", $pin, "--show-visibility")
python -m scripts.review_daily_receipt @source
python -m scripts.review_daily_receipt @source --save-review "$seen/visibility.md"
python -m scripts.review_daily_receipt @source --check-review "$seen/visibility.md"
```

1. 先看每月的收據天數、附可查來源的天數及兩個時點都能核對的天數。這是資料覆蓋範圍，不把不同來源的等待中位數合併。
2. 名冊表把缺交運紀錄、缺可查時間分開。若整天未附來源，顯示「未附來源」，不填零。
3. 檢查時點表每列只統計有交運紀錄的訂單。3 月 5 日共 19 筆，凍結前有 1 筆已可查，分數就緒前有 2 筆。兩列不能相加。3 月 11 日缺就緒時間，當天的名單凍結仍有資料。

可以搭配 `--show-stage-days`、`--show-dispatch-days`。重查已保存的覆核表時要使用同一組選項。即使日後通知不適合按月合併，已核對的來源覆蓋和每日交運時點仍可逐日查看。

各業務日都有 `notification-manifest.json` 時，也可沿用同一份交接日曆一次核對。

```powershell
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_notifications --calendar .runtime/data_handoffs/calendar.json
```

所有日期核對完成、核准範圍與通知規則參照相同且日界不重疊時，摘要才加總名額、成功通知及缺成功紀錄的入選數。另列通知過的唯一訂單數、兩個以上業務日都曾收到成功通知的訂單數，以及按成功通知逐筆重算的等待統計。資料齊備到通知的統計會列涵蓋日數及筆數。遇到不同通知規則或尚待補件時，各日紀錄仍可單獨核對。

通知規則或晚到定義有分歧時，`scope_conflicts` 分別列 `dispatch_policy_date_groups` 與 `label_rule_date_groups`。每組只顯示同版的業務日，來源參照可在私有清單查閱。

`receipt_ids_reported_on_multiple_days` 列出出現在兩個以上業務日的通知編號數，和跨日重核准的訂單數各自計算。成功紀錄件數仍依各日收到的紀錄加總，來源方可用私有收據查重複匯出、實際重送或編號重用。

`repeated_notifications_by_day` 只列涉及跨日重複的日期，並分別提供 `repeated_orders` 和 `repeated_receipt_ids` 的件數。跨日出現的同一張訂單或通知編號在各參與日期各計一次，因此逐日相加會包含同一筆跨日重複的多次出現。摘要只公開日期和件數。

在上述條件成立且每日均有可對帳的成熟結果、沿用相同晚到定義及同一設定、種子與模型時，`totals.notification_outcomes` 會以跨日總件數重算原入選與成功通知的召回、精確率、誤報及漏報。分母採逐日資格加總，跨日重核准照各日計入。摘要會列出有成熟結果與已核對通知的日數。缺成熟結果或設定、模型、晚到定義有變動時，仍可查看每日成效與跨日送出筆數。

`planned` 與 `successful_receipts` 各自提供 `outcome_bounds`，分別用原入選與已有成功收據的訂單計算未知結果可能帶來的成效差異。

其中的 `carrier_handoff` 另列有申報承運商來源的日數，分別按所有成功通知和已知晚到的成功通知，加總早於交運、同時或較晚與缺時鐘的件數。沒有交運時鐘的成功通知也算入缺時鐘件數，包含整日未提供承運商來源的情況。提早秒數用跨日所有早於交運的通知逐筆重算，可從各日期的 `carrier_handoff` 查看證據狀態。

單日及可加總的跨日報表都會提供 `known_late_before_handoff_recall`。分母是所有已知晚到訂單，包含落榜或未留成功通知的訂單。`confirmed_recall` 只計確認早於交運的成功通知。另一欄以成功通知中缺交運時鐘的晚到訂單全部在交運前送出為假設，列出在現有紀錄下的上限。沒有已知晚到訂單時，兩項比例皆為 `null`。

`readiness_vs_handoff` 比較資料齊備與交運時鐘，分別統計全部已知晚到及原入選的已知晚到訂單。資料齊備取名冊凍結與分數可查中較晚的一刻。摘要列出齊備早於交運、齊備與交運同時或更晚、缺齊備時鐘、缺交運時鐘，及兩種時鐘皆缺的件數。單日與可跨日加總的報表都保留這些分類，實際成功送出的比例可查看交運前通知召回。

`before_handoff_capacity_ceiling` 用每天的固定名額與交運前已齊備的晚到件數取較小值，估算理想選中時最多可涵蓋幾張。樂觀上限另計缺交運時間的晚到單，以及缺分數時間但已知在名單凍結後才交運的晚到單。即使缺分數時間，凍結當下或更早交運的訂單也已錯過。兩者先逐日取上限，再以合計已知晚到件數重算比例。實際成功送出的召回仍可從 `known_late_before_handoff_recall` 查閱。

`readiness_lead_time` 只納入資料齊備早於交運的已知晚到訂單。全部晚到與原入選晚到分別列出納入件數、可用秒數的最短值、中位數和最長值。可跨日加總時，逐筆合併可用秒數後再算中位數。

`handoff_by_stage` 把全部已知晚到單和其中原本入選的訂單分開列出。從當日結束、上游關帳、核准證據可查、名單凍結到名單與分數都齊備，交運剛好在交界時算在剛結束的階段。另列齊備後交運、凍結後交運但缺齊備時間，以及缺交運時間的件數。

`daily_slot_ceiling_changes` 先算當日結束時已知尚未交運的晚到單與當日名額兩者的較小值，逐段重算並列出各段減少量。若仍有其他符合條件的晚到單可填滿名額，該段減少量就是零。缺齊備時間時，凍結時剩下的上限列入 `missing_ready_clock`。跨日只加總各日的結果，名額不能跨日挪用。

使用 `python -m scripts.check_daily_notifications --calendar calendar.json`，在 `totals.monthly_before_handoff` 逐月對照 `checked_days` 和 `calendar_days`。只統計有列入的日期，分母為已知晚到件數，未知結果另列。跨月換模型時整批仍拒絕混算，各月分開核對。月內模型、設定、標籤規則不同或缺結果證據時，列出原因並保留單日結果。

`target_30_percent_on_known` 依序核對每日名額的樂觀上限、名單中已知晚到件數、其中仍可能在交運前提醒的件數，以及觀察期間內成功送出的收據。前三項哪一項最早低於三成所需件數，就先列出該限制。收據已足夠時列 `met_on_observed_receipts`，缺交運時點可能改變判定時列 `depends_on_missing_handoff_clocks`，其餘列 `insufficient_observed_receipts`。後者只描述目前的收據，仍應核對觀察截止時間。沒有已知晚到單時列 `no_known_late`。

<a id="target-shortfall"></a>

**如何核對差額？** 每月 `target_shortfall_breakdown` 從三成所需件數開始，依下表順序逐項套用限制。每次只記下本步少掉的件數。七項加總應等於摘要的 `receipt_shortfall`。若沒有已知晚到單，差額為 `null`。這個固定順序便於對帳，無法單靠各項大小推論改變流程後能多救回幾張。

| 欄位 | 本步保留的上限 |
|---|---|
| `daily_slots` | 每日名額與當日已知晚到數取較小值，再逐日相加 |
| `readiness` | 假設缺件有利，名冊與分數齊備時還可能趕上交運的名額 |
| `selection` | 原名單入選的已知晚到數 |
| `selected_timing` | 原名單中仍可能趕得上的已知晚到數 |
| `observed_dispatch_misses` | 排除成功太晚、或已觀察到交運仍未見成功紀錄者 |
| `incomplete_observation` | 只留已有成功紀錄且未證實太晚者。這一步排除尚未觀察到交運或缺交運時間且未見成功紀錄者 |
| `sent_missing_handoff` | 只留有證據確認早於交運的成功通知 |

例如目標 406 張，名額與資料時效都足夠，138 張晚到單入選時都趕得上，最後交運前成功 68 張。若觀察已完整，入選差 268 張，後續再少 70 張，合計差 338 張。

離線摘要會先確認每日名額、入選、通知與交接版本相符，再用收據內的逐日數字核對已彙整月份。即使差額總數相同，只要拆分與每日紀錄不符，摘要就會退回。月內換版等無法彙整的月份保留原有警示，舊收據沒有的差額不會自動補入。

`observed_receipt_recall_bounds` 固定觀察期內的成功收據，試算結果未知和缺交運時間一起變動時，交運前召回的最低及最高值。沒有收據就不增加命中，後續補登或補送須另行對帳。這和固定名單的 `outcome_bounds` 不同，尚未送出的入選單無法算入本項命中。

對含每月缺口拆分的收據，離線摘要會先核對可合併月份中每天的成功張數、結果分類與交運時間。每個時間區間的全部成功數都必須容得下已知晚到及結果未知兩群的成功數。未提供交運時間欄位時，不能聲稱已有交運前成功證據。另會重算逐日召回上下限再核對每月結果。12 月 21 日用已知晚到、結果未知、已知準時各一張，依序組合未見成功、提前成功、恰好交運、缺交運時間四種情境，再加上整天未宣告交運時間，共 65 天、390 份清單，現場與離線結果相同。

<a id="daily-rate-check"></a>

**收到的成效數字能從張數算回來嗎？** 完整離線摘要會重算可彙整的 20 組逐日名單。對有缺口拆分且通知可合併的月份，也重算通知原訂名單、成功回條和交運前召回。只核對通知總數的 `--notification-totals-only` 不涵蓋這些比率。

例如入選 2 張，1 張確認晚到、1 張結果未知，全日已知晚到 4 張，其餘訂單結果已知。已知結果的精確率是 1／1，召回率是 1／4。若把未知的那張也算進來，精確率範圍為 1／2 至 2／2，召回率為 1／4 至 2／5。沒有相應分母時保留缺值。

若顯示成效和逐日數量不符，先核對保存版本、指紋和來源產出的每日張數。不能只改月報，也不要把未知改成零。若 `carrier_handoff.status` 為 `not_declared`，當天所有已知晚到單都應列為缺交運時間，包含未入選及沒有成功回條者。這些檢查只比對收據內部數字，原始來源仍須另行查驗。

<a id="receipt-window"></a>

**觀察時間從什麼時候起算？** 對有缺口拆分且通知可合併的月份，離線摘要先核對核准、通知及結果所列的業務日，使用收據記錄的 UTC 時間重算。一天的長度由該日開始和結束時間決定。

1. 上游關帳必須不早於日結。關帳資料和最後一個分區都可查，才算核准證據齊全。名單不能在證據齊全前凍結。
2. 分數可查與名單凍結取較晚者作為就緒時間。觀察結束不能早於就緒時間。若未宣告分數時間，只能從名單凍結開始核對，分數就緒後的秒數維持缺值。
3. 通知所引用的結果截止必須和原結果相同，且不早於觀察結束。時間剛好相等可接受。所有日期都可合併時，另從逐日秒數核對整期的筆數、最小值、中位數及最大值。

例如名單在 16:10 凍結、分數在 16:13 可查、17:00 截止觀察，兩段分別是 3,000 和 2,820 秒。若沒有分數時間，只能確認第一段。查核不會從現行日曆改寫歷史時點。

<a id="receipt-waits"></a>

**成功回條的等待時間合理嗎？** 完整摘要會把「核准到通知」及「就緒到通知」的秒數對回業務日起訖和觀察期間。就緒後 2,820 秒結束觀察，最長等待就不能填 2,821 秒。有就緒時間但沒有成功回條時，最短、中位、最長都沒有數值。缺少就緒時間時，整組就緒等待留空。

整期另核對有就緒時間的天數、這些日期的成功張數與兩種等待的最小值、最大值。每天各有 1 至 3 筆成功回條時，可以用每日摘要重建有資料的全部觀測值，再算整期中位數。只要某天超過 3 筆，便只檢查整期範圍與中位數是否落在範圍內，確切中位數須回查逐筆來源。

例如兩天的秒數分別為 1、6、10 和 2、4。整期中位數是 4，直接拿每日中位數 6 和 3 計算會得到 4.5。已窮舉三天共 42,875 組小樣本，逐組更改整期中位數都能攔下。另核對 10,000 組每天至少 4 筆的合成資料，正確結果均通過。

- 最低值假設缺交運時間的收據都不及，未知結果中只有已確認交運前送出的訂單準時，其餘全晚到。
- 最高值假設缺交運時間的收據都趕得上，未知結果中只有已確認或可能在交運前送出的訂單晚到。每增加一張命中，晚到分母也增加一張。
- 僅計算至少有一張晚到單的情境。全數已知準時時上下限均為 `null`。沒有已知晚到單時，`target_30_percent` 保留 `no_known_late`。跨日用件數重算，各月依模型和標籤範圍分開判定。

<a id="receipt-shortfall-bounds"></a>

### 未知結果會讓三成目標差幾張？

用 `verify_daily_delivery_calendar --summary` 查看含七項缺口的月報。`receipt_shortfall` 固定以已知晚到件數計算，`receipt_shortfall_bounds` 再將未知結果及缺交運時間一起納入。這兩項都是從月報衍生的摘要，離線核對只需原收據和核准指紋。沒有已知晚到單時顯示 `no_known_late`，缺少拆分資料的舊版不補算。

| 合成月份 | 結果未知 | 只看已知時差幾張 | 最有利時差幾張 | 最不利時差幾張 |
|---|---:|---:|---:|---:|
| 3 月 9 至 22 日 | 543 | 161 | 142 | 320 |
| 4 月 | 1,142 | 338 | 296 | 671 |
| 5 月 | 1,182 | 351 | 307 | 696 |

以 4 月為例，已知晚到 1,351 張，有 68 張確認交運前成功。最有利時，未知結果中只有可能交運前成功的 60 張晚到，且全部趕上。三成所需從 406 增至 424 張，扣除 128 張後仍差 296 張。最不利時，未知結果中除確定提前通知的 30 張以外，其餘 1,112 張都晚到，缺交運時間的回條都未趕上。三成所需增至 739 張，扣除 68 張後差 671 張。

`favorable` 與 `unfavorable` 各列一個能達到該端點的情境。每多一張晚到且有命中的單，三成目標最多增加一張，缺口只會持平或變小。反之，新增晚到但沒命中的單不會縮小缺口。固定現有成功回條，這個範圍不預測未知訂單的結果，也不保證事後可以補送。

簽收時加上 `--delay-minutes` 可在同一批資料上比較不同的等待時間。例如以下指令會核對檔案內容、顯示逐月摘要並另存完整收據。

```powershell
python -m scripts.verify_daily_delivery_calendar --calendar .runtime/data_handoffs/calendar.json --delay-minutes 0 5 10 15 30 --summary --save-receipt .runtime/data_handoffs/receipt-with-delays.json
```

看 `notification_summary.months` 中每個可彙整月份的 `dispatch_delay_coverage` 和 `dispatch_delay_scenarios`。例如 `selected_before_handoff` 從 0 分鐘的 12 張降至 10 分鐘的 8 張，表示這段等待會錯過 4 張原本來得及的入選晚到單。這是試算，實際交運前成功通知仍看 `receipts_before_handoff`。各天名額分開計算後才加總，未用名額不能跨日調度。等待分鐘列在 `delay_minutes`，改變試算會改變收據檔案指紋，原始交接證據的指紋不變。

也可在 `check_daily_notifications` 的 `--manifest` 或 `--calendar` 後加 `--delay-minutes 0 5 10 15 30`。提供非負整數分鐘，重複值會合併並由小到大排列。已對回成熟結果時，`notification_outcomes.dispatch_delay_scenarios` 會用資料齊備時間加上指定分鐘，試算當時尚未交運的已知晚到件數。時點剛好相同算已經來不及。缺齊備或交運時間的件數可從 `readiness_vs_handoff` 查閱，試算僅計入時鐘齊全的訂單。

`dispatch_delay_coverage` 分開列出全部已知晚到與其中已入選的訂單。`comparable_orders` 包括齊備時已交運的訂單，`orders_missing_clocks` 按訂單計數，同時缺兩個時間也只算一次。`complete` 代表該群全部可比較，`partial` 代表只有部分可比較。`no_comparable_clocks` 表示缺時間資料而無法比較，`no_known_late_orders` 則表示該群沒有已知晚到。看到機會件數為零時，先用這些狀態判斷資料是否足夠。

`daily_slot_ceiling` 按每日原名額計算理想選單上限。`selected_before_handoff` 僅計原名單中仍來得及的件數，`selected_lost_since_ready` 是從齊備到假設送出時間之間失去機會的件數。跨日可彙整時逐日相加。實際送出仍以成功通知收據核對。

其中 `dispatch_for_selected_ready_before_handoff` 逐筆核對已入選、已知晚到且資料在交運前齊備的訂單。成功通知分為早於交運、與交運同時或更晚。缺成功收據時，另分觀察已涵蓋交運與觀察在交運前就結束。四項件數合計為同一批資料在交運前齊備的已知晚到入選單。

`before_handoff_gap` 拆解有齊備和交運時鐘可核對的上限與該批交運前成功收據的差距。`selection_shortfall` 是逐日上限減去有交運前機會的已知晚到入選數。`selected_observed_misses` 加總已入選且送得太晚，或觀察已涵蓋交運仍無成功收據的件數。`selected_observation_incomplete` 另列觀察提早結束而尚待補證的件數。可跨日加總時沿用逐日差距。

<a id="delay-capacity-example"></a>

### 要排查等待時間，還是先檢查入選名單？

先固定每日 10% 名額，假設事先知道哪些訂單會晚到，算出即使選得最準也只能提醒幾張。再用相同時間點查看原名單的 `selected_before_handoff`。若連上限都達不到目標，就要檢查資料何時齊備、還要等多久才能送出。

用下列指令取得完整逐日報告。這裡以 0 到 15 分鐘為例，交運時間剛好等於試算時點也算來不及。

```powershell
python -m scripts.verify_daily_delivery_calendar --calendar calendar.json --verify-payloads --delay-minutes 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15
```

先確認 `status` 為 `revisions_verified`。從 `checks.notifications.days` 按業務日讀取 `notification_outcomes.dispatch_delay_scenarios`。加上 `--summary` 可直接看 `notification_summary.months` 下各月的 `dispatch_delay_scenarios`。

- 時間齊全的訂單直接用 `dispatch_delay_scenarios` 裡的 `daily_slot_ceiling`。
- `optimistic_daily_slot_ceiling` 假設缺交運時間的已知晚到單全都趕得上，仍受當日名額限制。若缺分數時間，假設最快可在名冊凍結時就緒。已知交運時間早於或等於凍結時間加等待分鐘的訂單，連樂觀上限也不能計入。
- `optimistic_selected_before_handoff` 只計入原名單中可能趕得上的晚到單，可與 `selected_before_handoff` 對照。兩者之差是尚缺時間紀錄才能確定的件數。舊收據沒有保存樂觀上限時，離線檢查不補算。

兩欄各自按月加總。目標為已知晚到件數乘以 30% 後無條件進位，結果尚未確定的訂單不計。下表每格依序列「時間齊全上限／樂觀上限」，單位為件。3 月僅有 9 至 22 日的合成資料，4 月與 5 月涵蓋整月。

| 合成月份 | 已知晚到 | 缺交運時間 | 三成目標 | 等 10 分鐘 | 等 11 分鐘 | 等 12 分鐘 |
|---|---:|---:|---:|---:|---:|---:|
| 3 月 | 643 | 61 | 193 | 203／264 | 133／194 | 65／126 |
| 4 月 | 1,351 | 128 | 406 | 425／553 | 278／406 | 136／264 |
| 5 月 | 1,401 | 133 | 421 | 441／574 | 289／422 | 141／274 |

以 4 月為例，等 11 分鐘時，缺交運時間的 128 張得全部趕上，且名單得選中全部 406 張，才能剛好達標。原名單此時只剩 16 張來得及。等 12 分鐘時，連樂觀上限也差 142 張。這批合成資料只用來演練如何查原因，實際排程要用營運時間紀錄重新計算。

每月的 `dispatch_delay_target_on_known` 把名額上限 `daily_slot_ceiling` 和原名單 `selected_before_handoff` 分開判讀。三個欄位的單位都是資料齊備後的等待分鐘。

| 欄位 | 判讀方式 |
|---|---|
| `last_tested_meeting_with_confirmed_clocks` | 僅計入時間齊全的訂單，仍足以達標的最後一個試算點 |
| `first_tested_depending_on_clocks` | 需要補齊時間才能判定的第一個試算點 |
| `first_tested_below_even_if_favorable` | 即使缺件全部有利，依然不足的第一個試算點 |

若只提供 0、5、25、60 分鐘，報告只會從這四個時間取值。沒有符合條件的試算點會顯示 `null`，0 代表不等待。沒有已知晚到單時只標示 `no_known_late`。僅在月報可彙整且有指定等待分鐘時列出判讀。實際成功送出仍須核對通知收據。

離線用 `--check-receipt`、`--expect-receipt-sha256` 及 `--summary` 讀回時，會逐日核對原先的試算分鐘與名額。等待愈久，可趕上交運的件數不得增加。逐日加總也必須與收據保存的月報和門檻判讀相符。舊檔未保存的樂觀上限或門檻不會補入。這項檢查只能驗證收據內部一致性，仍須從交接紀錄取得核准指紋。

即使日報和月報一起填錯，時間紀錄仍能限制合理範圍。若時間完整，樂觀上限須與有時間證據的上限相同。若缺交運時間，樂觀估計會把這些單都計入。若缺分數可查時間，額外機會最多只能來自名冊凍結後才交運的單。最後再套用每日名額。原名單和未入選的訂單分開核對，兩群能趕上的張數都不能隨等待增加。12 月 21 日以 32 天合成資料涵蓋分數時間及四張晚到單交運時間的全部有無組合，每天試算 0 至 21 分鐘，與逐單計算一致。

<a id="notification-revision-comparison"></a>

### 對照重開前已送通知與新版名單

同一業務日重開後，把舊版通知清單與新版凍結分數分開保存。使用舊版通知的設定與種子，比對兩版核准日界、來源範圍與匿名映射，再核對已送訂單在新版名單的位置。

```powershell
$previous = '.runtime/data_handoffs/<previous>/notification-manifest.json'
$updated = '.runtime/data_handoffs/<updated>/score-delivery.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_notifications --compare-updated-scores $previous $updated
```

`notified_orders_compared` 會列出舊版有成功收據的訂單中，仍入選、仍符合資格但落榜，以及不再符合資格的件數。另列新版入選但在舊版觀察截止前未見成功收據的件數，以及兩版是否沿用同一模型。摘要附兩版分數和舊通知清單的指紋。補送、撤回及累計名額由來源方依確認的通知規則覆核。

`updated_selected_without_previous_success_breakdown` 將新版入選且未見舊成功收據的訂單分成兩類。`retained_from_previous_selection` 是舊版就入選的件數，`newly_selected` 是這次新入選的件數。兩者合計等於 `updated_selected_without_previous_success`。

`same_day_budget_if_prior_successes_count` 假設沿用新版每日名額，每張舊版已成功通知的訂單都占一席，即使它已不符合新版資格。`remaining_after_previous_successes` 是扣掉舊版後剩餘的名額，最低為零。若舊版已超出新版上限，差額另列在 `previous_successes_above_capacity`。`--compare-updated-scores` 以新版入選名單試算，`--compare-revisions` 只看新版成功收據。`additional_orders` 只算舊收據未出現的訂單，同張訂單換收據仍只占一席。`additional_orders_above_remaining` 是這批新增訂單超出剩餘名額的件數。實際累計及補送規則仍須由來源方確認。

兩版都已收到成功通知紀錄時，可對照兩份通知清單。

```powershell
$updatedNotifications = '.runtime/data_handoffs/<updated>/notification-manifest.json'
& .\.venv\Scripts\python.exe -B -m scripts.check_daily_notifications --compare-revisions $previous $updatedNotifications
```

`notification_revisions_compared` 保留兩版的觀察範圍、成功件數、設定及指紋，再列合計涉及的唯一訂單數。同一通知編號、訂單、核准時間及送出時間完全相同時，列為一筆重複匯出的收據；同一通知編號但內容不同時，列為衝突。另列兩版使用不同通知編號的同單件數及通知規則參照是否相同，供來源方複查編號範圍與實送情況。

`receipt_ids_by_revision` 按通知編號計算僅舊版與僅新版的件數。僅新版的件數中，另列送出時刻在舊版觀察截止當下或之前的收據，供來源方查對匯出補登與實送時點。

`receipt_window_comparison` 將只出現在一版的通知編號依送出時刻分為早於另一版起點、落在兩版共同觀察時間內、晚於另一版截止。兩端相等都算在區間內。各版從名冊與分數齊備時開始核對，缺分數入庫時鐘時沿用名冊凍結時間。兩版共用編號且明細不一致的件數另見 `shared_receipt_ids_with_conflicting_details`。

## 必須保留的界線

**t為每單原核准查詢時點，T為日結後凍結名冊及交付時點。** 歷史事件沿原契約要求`occurred_at<t`且原`available_at<t`；承諾版本需原`available_at<t`、`effective_at≤t`且依t時已知修訂仍有效。提前公告、日後生效的版本不能一概當成逆序；尚未生效時也不能提前套用。當筆核准及基礎欄位的可得邊界另需證據，不能要求核准事件發生在自身t之前。在T才補到資料不會使t時變成已知，不能改prediction_time來填平缺口。

資料交接(A–C)、凍結分數交付(D2)、模型適用／正式通知是不同判定。A–C資料契約可單獨驗收，但通過不會自動使D2或正式通知通過；研究名冊交付已通過也不能代替全量名冊證據。日結完整性限核准資料流，其他模型輸入各自另驗t時點可得性。

固定研究政策為base08／age08／base10／age10與種子11／29／42／73／101。全部20組使用同一凍結名冊，每組須覆蓋全N分數，按分數降冪、order_id升冪，`K=floor(N/10)`，N<10為0。N與K在空白範本均未知，不沿填前輪的242、245或24。答案未知仍競爭名額，不刪列縮N、不補零分、不分路線另取10%、不借其他日期名額。

20個研究情境不是20批實際通知，重跑也不再多給一份K；已送後才重開或更正分母時，需按另行確認的去重、累計名額與補送／撤回規則處理，不能直接對新版再送K。沒有新來源時，事件訊號維持待資料，不訓練、不重新預測、不新增效能結論或重評保留測試。
