# 從最初的十二階段，到今天能操作的作品

第一個 Git 版本只有規劃書和 `.gitignore`，十二個階段都標成尚未開始。下表沿用當時的階段編號；後來的實驗文件另有自己的編號。現在可以開公開展示看實際榜單、用 SQL 核對商業指標，以及在本機呼叫推薦 API。[第一版規劃](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/blob/5efc15ce85efa2929808c2d71b9d1a57be510ba0/README.md) · [開啟公開展示](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)

| 最初規劃 | 現況與可查證的成果 |
| --- | --- |
| 1　資料與專案環境 | Olist 九張資料表可在 MySQL 重建。Notebook、SQL 和本機安裝入口都已納入版本管理。[資料表關係](olist_core_erd.png) · [環境與匯入](LOCAL_SETUP.md) |
| 2　Olist SQL 與商業分析 | 十條原 SQL 已在 MySQL 8.4.11 唯讀快照執行，也用來源 CSV 獨立重算。96,478 筆已送達訂單含運平均 R$159.83，前十大品類占全狀態不含運商品金額 62.36%。[十題結果與八張原圖](STAGE3_BUSINESS_ANALYSIS.md#ten-queries) |
| 3　訂單預測與顧客分群 | [每日 10% 提醒](OLIST_WEEKDAY_REVIEW.md#quick-check)的三個開發月有 1,642 張已知晚到單。上午 9 點、工作日 40 席，挑等核准最久的訂單再按各批名額分席，交運前可覆核 157 張，距三成目標仍差 336 張。四欄低星模型已在三個開發月重建，排除三星後，平均 ROC-AUC 從 0.5055 變為 0.5063。UCI 首年買 1 次和至少 7 次的顧客，隔年完整活躍率為 38.40% 和 91.61%。[延遲提醒](STAGE4_OFFLINE_DAILY_ACCEPTANCE.md) · [排除三星的逐月比較](STAGE5_MODEL_APPLICABILITY.md#star-separation-results) · [五組顧客圖](images/uci-rfm-frequency-next-year-activity.png) |
| 4　營運 Dashboard | 暫緩。先核對每日完整訂單名冊、首次可查時間與日結。已有收據時，可用[逐日交運表](templates/daily_data_handoff/README.md#review-stage-days)找出延誤日期，並分開查[原通知的六種結果](templates/daily_data_handoff/README.md#review-dispatch)。[資料缺口](PROJECT_PROGRESS.md#daily10-source-check) |
| 5　Retailrocket 行為分析 | 已用同一訪客、同一商品和明確觀察窗重建購物漏斗。七月 534,999 組可追滿 24 小時的瀏覽中，10,552 組後續加購，3,845 組在加購後購買。[互動漏斗](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/) · [重建 SQL](../sql/retailrocket_item_funnel.sql) |
| 6　首頁熱門商品 | 瀏覽、加購與購買熱門前十名已公開。30 個入口對應 22 件商品，逐一點入並切換三種推薦，共核對 90 張榜。新訪客首看榜與回訪者榜有成對開發回測，首頁預設仍用原榜。[熱門商品](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) · [新訪客雙榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/home-first-view/) |
| 7　其他人也看了 | 共同瀏覽商品頁、近鄰模型與匿名回放均可查看。保留直接共同瀏覽席、其餘優先補同類，冷暖兩組在六月至八月都增加下一件瀏覽命中。[三個月成效圖](images/product-category-fill-june-august.png) · [新增與失去案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/) |
| 8　其他人也加入購物車 | 同一對商品至少由兩位不同訪客共同加購才建立直接配對。保留直接席、以同類代替全站熱門補位，七月淨增 269 次、八月淨增 207 次。[兩月成效圖](images/basket-category-fill-july-august.png) |
| 9　其他人也買了 | 以同一筆交易的其他商品為目標。保留直接共同購買席後，跨類補位比同類熱門補位在六月、七月、八月各多猜中 7、107、79 次。八月回放可看第 2 名救回和原第 7 名被擠出的兩件商品。[三個月成效圖](images/purchase-cross-category-june-august.png) · [切換跨類救回與失去案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=cross-gain) · [另外比較共同加購補位](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=11&mode=purchase&compare=coadd) |
| 10　個人化推薦 | 原定瀏覽、加購、購買權重 1、3、5 已回測。八月 166,897 筆查詢中，比只用瀏覽少中 394 筆，該固定配方已收尾。[成對結果](../README.md#august-personalization-pair) |
| 11　FastAPI 推薦 API | 兩種模式都能查熱門榜及三種商品推薦。公開模式可操作 63 張匿名卡。完整訓練模式可重現八月訪客的個人瀏覽榜，也可自選商品及時間查跨類購買補位。八月 1,477 筆交易查詢中有 1,396 筆可透過商品端點重看。[訪客歷史與範圍](PROJECT_PROGRESS.md#visitor-history-api) · [本機購買查詢與目錄範圍](../README.md#local-purchase-cross-category) · [公開 API 請求與回應](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/api/) |
| 12　AJAX 商品展示 | 本機網頁直接向 FastAPI 讀熱門榜或推薦榜，上一頁可回到原席。GitHub Pages 可免安裝切換匿名商品、研究案例和逐月成效。[公開商品查詢](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/) · [跨月成效](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html) · [本機查詢](../README.md#開啟商品推薦網頁) |

購買推薦也已用有先後時序的紀錄回測。從當月第一次加購出發，跨類榜七月猜中 54／314 人、八月猜中 30／237 人下一筆訂單內的其他商品。與現行購買榜相比，各淨增 51 人和 18 人。[購物車逐月互動比較](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=purchase&month=2015-08&contrast=cross_vs_purchase) · [四榜成效圖](images/cart-cross-next-order-july-august.png)

最初第 10 階段的個人化已在購物車找到另一種可驗的做法。訪客剛加購時，只替最近瀏覽的另一件商品換掉熱門補位第十席，六月、七月、八月分別淨多猜中 37、32、23 人。再用同一批十件商品將它移到直接共同購買席後，三個月首位另淨增 35、30、23 人。兩筆實際交易可逐席看見誰因此提前或後退。[三月成效與適用範圍](FIRST_CART_RECENT_VIEW.md) · [兩例四榜對照](images/first-cart-recent-position-cases.png)

第 3 階段的 Olist 低星分析也有時間上的差別。在三個開發月，逾期後在承諾日翌日查看，能於顧客答評前涵蓋的低星從 109 張增到 1,456 張，當中 349 張始終沒有送達時間。缺少每日即時名冊與承諾日改版紀錄，實際介入效果仍待驗。[逐月低星圖](images/olist-promised-day-low-review-reach.png) · [查核方法](OLIST_DELIVERY_REVIEW.md)

推薦的命中次數衡量歷史下一步是否出現在前十名。原始資料沒有發送推薦的曝光清單或隨機分派，無法估計多帶來多少購買。可用[八月中文對照表](RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#august-zh)逐項核對共同命中、增失與訪客抽樣區間。正式採用仍待[獨立名冊預檢](RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#roster-zh)，九月保留測試持續封存。[預設推薦的驗收清單](RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md)
