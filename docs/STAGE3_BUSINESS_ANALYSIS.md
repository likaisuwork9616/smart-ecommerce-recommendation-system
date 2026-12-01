# Stage 3：Olist商業分析

重新執行專案原有的十條 SELECT，再獨立讀取 Olist 八份來源檔核對訂單、明細與金額。十題先在記憶體 SQLite 重算（支援原查詢使用的月份函數），再連線至原有 MySQL 8.4.11 資料庫，用同一份唯讀快照重播。兩種引擎與來源的十項結果都相符。下方八張圖沿用當時 MySQL Notebook 的輸出。[原始 SQL](../sql/03_business_analysis.sql) · [原始 Notebook](../notebooks/03_olist_business_analysis.ipynb)

<a id="ten-queries"></a>

## 十個問題與實際結果

要在既有本機資料庫核對，先按[專案環境說明](LOCAL_SETUP.md)啟動 MySQL，再執行 `python -m scripts.verify_olist_mysql_results --check`。程式逐筆核對時間戳、逐組核對金額與數量，檢查完成後結束唯讀交易。報告記錄每題回傳列數及彙總指紋。[MySQL 核對收據](../reports/mainline/olist_business_mysql_20261201.json)

| 查詢 | 問題 | 結果與分母 |
| --- | --- | --- |
| 1 | 哪個月的已送達訂單最多？ | 按下單月分組，以 2017 年 11 月的 7,289 單最高，全期共 96,478 單。 |
| 2 | 已送達訂單含運多少錢？ | 110,197 筆品項，商品 R$13,221,498.11、運費 R$2,198,275.64，合計 R$15,419,773.75。 |
| 3 | 商品銷售集中在哪些品類？ | 計入全部訂單狀態並扣除運費後，前十類占 R$13,591,643.70 的 62.36%。第一名健康美容 R$1,258,681.34。 |
| 4 | 哪種付款工具最常出現？ | 103,886 筆付款紀錄中，76,795 筆使用信用卡。99,440 張訂單有付款紀錄，其中 2,961 張有多筆。 |
| 5 | 有多少五星評論？ | 99,224 則評論中有 57,328 則五星，共涉及 98,673 張有評論的訂單。 |
| 6 | 下單後通常多久送到？ | 96,470 張有送達時間的訂單，中位數 10 個整天，第 90 百分位 23 個整天。另有 8 張已送達訂單缺時間。 |
| 7 | 多少單送晚了？ | 同一批 96,470 張訂單中，以承諾時間戳計有 7,826 張（8.11%），以承諾日曆日計有 6,534 張（6.77%）。差額 1,292 張全在承諾當日送達。 |
| 8 | 已送達訂單最多的買家州別？ | São Paulo（SP）有 40,501／96,478 單。 |
| 9 | 哪州的賣家最多？ | São Paulo（SP）有 1,849／3,095 位賣家。 |
| 10 | 每張已送達訂單平均多少錢？ | 先按訂單加總商品與運費，再對 96,478 張訂單取平均，得到 R$159.83。 |

金額以巴西里耳計，來源為歷史訂單快照。實際入帳、退款與延遲提醒送出後的成效需其他資料才能驗證。來源檔在本機時可執行 `python -m scripts.verify_olist_business_sql --check`。核對程式另以整數分幣逐項重建金額，公開報告只含彙總值。[聚合結果與來源指紋](../reports/mainline/olist_business_sql_20261201.json) · [重建程式](../scripts/verify_olist_business_sql.py)

### 1. 每月訂單數趨勢

![Monthly Order Count](../reports/images/olist_monthly_order_count.png)

用每月訂單量觀察成長、季節波動與異常月份，並與營收、平均客單價一起比較需求與交易規模。

---

### 2. 每月營收趨勢

![Monthly Revenue](../reports/images/olist_monthly_revenue.png)

將每月營收與訂單量對照：兩者同步上升表示交易規模擴大；訂單增多但營收未同步增加，則可進一步檢查客單價。

---

### 3. Top 10 商品品類營收

![Top 10 Product Categories by Revenue](../reports/images/olist_top10_categories_revenue.png)

檢查收入是否集中於少數品類，作為後續分析庫存、廣告與推薦曝光的入口；還可對照各品類的訂單數、平均售價、運費與評論。

---

### 4. 付款方式分布

![Payment Type Distribution](../reports/images/olist_payment_type_distribution.png)

觀察付款方式分布，供後續檢查結帳流程、分期使用及付款失敗情況。

---

### 5. 評論分數分布

![Review Score Distribution](../reports/images/olist_review_score_distribution.png)

以評分分布初步觀察顧客滿意度，也作為後續Stage 5評論預測的分析基礎。

---

### 6. 物流配送天數分布

![Delivery Days Distribution](../reports/images/olist_delivery_days_distribution.png)

觀察從下單到送達的耗時及極端案例，後續可再查配送速度與評論、取消情況的關係。

---

### 7. 延遲訂單比例

![Delayed Orders](../reports/images/olist_delayed_orders.png)

計算晚於預估時間送達的比例。Stage 3下列公式比較完整timestamp；Stage 4改為比較日曆日期，預估當日送達算準時，兩者延遲率不能直接混用。

Stage 3 的延遲定義：

```text
order_delivered_customer_date > order_estimated_delivery_date
→ delayed = 1

否則
→ delayed = 0
```

---

### 8. 各州顧客訂單分布

![Customer State Order Count](../reports/images/olist_customer_state_order_count.png)

觀察顧客訂單集中在哪些州，作為後續分析倉儲、區域行銷與跨州配送的入口。

---

## 查詢口徑

月訂單量及地區分布只計最終已送達訂單；月份營收與平均客單價使用商品價加運費，品類營收使用商品價。付款分布計付款紀錄、評論分布計評論紀錄，不能直接當作互斥的訂單分組。詳細JOIN與篩選條件以[商業SQL](../sql/03_business_analysis.sql)及Notebook為準。

這些圖表提供後續分析方向，沒有驗證調整庫存、行銷或配送策略的實際效果。延遲模型的核准時點、標記與回測另見[Stage 4方法](STAGE4_DELAY_PREDICTION.md)。

---
