# 從最初的十二階段，到今天能操作的作品

第一個 Git 版本只有規劃書和 `.gitignore`，十二個階段都標成尚未開始。下表沿用當時的階段編號；後來的實驗文件另有自己的編號。現在可以開公開展示看實際榜單、用 SQL 核對商業指標，以及在本機呼叫推薦 API。[第一版規劃](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/blob/5efc15ce85efa2929808c2d71b9d1a57be510ba0/README.md) · [開啟公開展示](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)

| 最初規劃 | 現況與可查證的成果 |
| --- | --- |
| 1　資料與專案環境 | Olist 九張資料表可在 MySQL 重建。Notebook、SQL 和本機安裝入口都已納入版本管理。[資料表關係](olist_core_erd.png) · [環境與匯入](LOCAL_SETUP.md) |
| 2　Olist SQL 與商業分析 | 十個商業查詢和八張 EDA 圖有實際結果。品類銷售額按商品售價加總，已送達訂單客單價則先加總同單商品及運費。[商業 SQL](../sql/03_business_analysis.sql) · [圖表與計算口徑](STAGE3_BUSINESS_ANALYSIS.md) |
| 3　訂單預測與顧客分群 | 延遲提醒、低評分分類與 RFM 都有離線交付。每日 10% 的研究示例在 242 筆訂單中留 24 席；UCI 跨年配對的 2,663 位顧客中，289 位三項分級都相同。[延遲提醒對帳](STAGE4_OFFLINE_DAILY_ACCEPTANCE.md) · [低評分模型適用範圍](STAGE5_MODEL_APPLICABILITY.md) · [RFM 跨年比較](STAGE6_UCI_RFM_TEMPORAL_V1.md) |
| 4　營運 Dashboard | 暫緩。每日完整訂單名冊、資料首次可查時間與日結對帳仍待上游提供；現階段可看既有商業分析圖表。[資料缺口](PROJECT_PROGRESS.md#daily10-source-check) |
| 5　Retailrocket 行為分析 | 已用同一訪客、同一商品和明確觀察窗重建購物漏斗。七月 534,999 組可追滿 24 小時的瀏覽中，10,552 組後續加購，3,845 組在加購後購買。[互動漏斗](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/) · [重建 SQL](../sql/retailrocket_item_funnel.sql) |
| 6　首頁熱門商品 | 瀏覽、加購與購買熱門前十名已公開，可直接點商品。新訪客首看榜與回訪者榜有成對開發回測，首頁預設仍用原榜。[熱門商品](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) · [新訪客雙榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/home-first-view/) |
| 7　其他人也看了 | 共同瀏覽商品頁、近鄰模型與匿名回放均可查看。保留直接共同瀏覽席、其餘優先補同類，冷暖兩組在六月至八月都增加下一件瀏覽命中。[三個月成效圖](images/product-category-fill-june-august.png) · [新增與失去案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/) |
| 8　其他人也加入購物車 | 同一對商品至少由兩位不同訪客共同加購才建立直接配對。保留直接席、以同類代替全站熱門補位，七月淨增 269 次、八月淨增 207 次。[兩月成效圖](images/basket-category-fill-july-august.png) |
| 9　其他人也買了 | 以同一筆交易的其他商品為目標。保留共同購買席後，六月、七月用同類熱門補位命中較多，八月用共同加購補位命中較多。可在本機選訓練商品逐席比較，也能免安裝看新增與擠失兩例。[三榜月度成效](images/purchase-fallback-june-august.png) · [公開回放](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/) |
| 10　個人化推薦 | 原定瀏覽、加購、購買權重 1、3、5 已回測。八月 166,897 筆查詢中，比只用瀏覽少中 394 筆，該固定配方已收尾。[成對結果](../README.md#august-personalization-pair) |
| 11　FastAPI 推薦 API | 兩種模式都能查熱門榜及三種商品推薦。完整訓練模式也能依指定時點重現八月訪客的個人瀏覽榜。公開模式提供 63 張商品卡及可直接查看的 HTTP 範例。[訪客歷史與範圍](PROJECT_PROGRESS.md#visitor-history-api) · [API 請求與回應](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/api/) |
| 12　AJAX 商品展示 | 本機網頁直接向 FastAPI 讀熱門榜或推薦榜，上一頁可回到原席。GitHub Pages 可免安裝切換匿名商品、研究案例和逐月成效。[公開商品查詢](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/) · [跨月成效](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html) · [本機查詢](../README.md#開啟商品推薦網頁) |

推薦的命中次數衡量歷史下一步是否出現在前十名。原始資料沒有發送推薦的曝光清單或隨機分派，無法估計多帶來多少購買。正式採用仍待獨立名冊，九月保留測試持續封存。[預設推薦的驗收清單](RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md)
