# 電商智慧推薦系統

一位訪客看完一件商品，接下來會點哪一件？從[公開商品頁](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)試看瀏覽、加購和購買推薦，或查[十二階段成果](docs/PORTFOLIO_GUIDE.md)、[目前進度](#目前進度)及[待驗收資料](#下一步與驗收證據)。

**每日延遲提醒**　每天只選核准訂單的 10%。Olist 三個開發月共有 1,642 張已知晚到單，涵蓋三成需要 493 張。上午 9 點、每個工作日 40 席，按各批名額分席，先選等核准最久的訂單。若[定名單前能即時查到交運](docs/OLIST_CANDIDATE_REVIEW.md#decision-review)，1 人每張覆核 15 分鐘，交運前完工的機會由 142 張增至 193 張。若[通知再等 60 分鐘且限班內送達](docs/OLIST_CANDIDATE_REVIEW.md#dispatch-staff)，剩 178 張，距目標仍差 315 張。實際成效待營運名冊和成功回條確認。

| 想看什麼 | 從這裡開始 |
| --- | --- |
| 不下載資料，試跑三天提醒 | 在專案環境執行 `python -m scripts.rehearse_daily_handoff`。用 69 張合成訂單對帳，不會發送通知。[演練與結果](#daily-review-guide) |
| 收到收據，想查缺口 | [只有收據，讀中文月報](docs/templates/daily_data_handoff/README.md#chinese-receipt) · [另有原始檔，核對候選重疊](docs/templates/daily_data_handoff/README.md#compare-lists) |
| 用 Olist 驗證排序與排班 | [四步查核](docs/OLIST_WEEKDAY_REVIEW.md#quick-check) · [查核准缺日](docs/OLIST_WEEKDAY_REVIEW.md#gap-report) · [確認不同排班的改善範圍](docs/OLIST_WEEKDAY_REVIEW.md#weighted-grid-bounds) · [查候選缺口](docs/OLIST_WEEKDAY_REVIEW.md#candidate-gap) · [比較人力與通知時段](docs/OLIST_CANDIDATE_REVIEW.md#dispatch-staff) |
| 實際操作推薦 | [首頁熱門商品](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)可點任一席，再切換該商品的瀏覽、加購或購買推薦。也可直接看[商品 11 的加購榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=11&mode=cart&from=cart)。 |
| 商品頁比較購買補位 | [商品 11 的兩張購買榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=11&mode=purchase&compare=coadd)會保留前八席，第 9、10 名從熱門購買的 20、21 換成共同加購的 02、39。切到[商品 B](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=B&mode=purchase&compare=coadd)，可看全靠熱門、兩榜相同的情況。 |
| 跨類購買補進哪一席？ | [商品 21](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=21&mode=purchase&compare=cross)保留前六席共同購買，末四席各由兩位曾跨類購買的訓練訪客支持。[商品 94](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=94&mode=purchase&compare=cross&basis=same)沒有直接共同購買席，右榜前六席都靠跨類購買。左榜可切換現行購買或同類補位。 |
| 同筆購買能多猜中幾次？ | [跨類購買三個月成效圖](#purchase-cross-category-figure)列出新增、失去和區間。從[八月跨類救回案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=cross-gain)開始，可逐席切換跨類或共同加購的命中與擠失。 |
| 首次加購後，下一筆交易買什麼？ | [八月新增命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=next-order&order_case=gain)在跨類榜第 1 名猜中 G02；[失去命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=next-order&order_case=loss)可看到原先第 3 名的 L04 掉出前十。兩例都能切換左側對照榜。 |
| 購物車的第十席要放什麼？ | [三個月個人化成效圖](#first-cart-personal-seat)對照換席前後各猜中幾人、命中率差的區間，及較早瀏覽裡還有多少可找回的答案。 |
| 同十件商品，前移會幫到誰？ | [新增與失去首位的兩筆交易](#first-cart-position-replay-figure)並排顯示前移前後的四張榜，以及訪客最後買了什麼。 |
| 瀏覽與加購的成效 | [逐月成效卡](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html)列分母、增失與區間；[八月案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/)可逐席驗查哪件商品命中或被擠掉。 |
| SQL、商業分析與顧客分群 | [十個訂單問題與 SQL 結果](docs/STAGE3_BUSINESS_ANALYSIS.md#ten-queries)涵蓋客單價、品類與延遲定義。[送達與低星的 SQL](docs/OLIST_DELIVERY_REVIEW.md#delivery-review-sql)可重建 51 個逐月數字。[顧客跨年分群圖](#rfm-frequency-figure)列出不同購買頻率的五組人數與隔年活動。 |
| 什麼時點看得到後來的低星？ | [晚到訂單的逐月對照圖](#olist-promise-review-figure)列出承諾日翌日與實際晚到送達的差異，並拆開已答評、缺送達紀錄及超出觀察窗的訂單。 |
| 執行程式或核對整體進度 | [免安裝查看 FastAPI 請求與回應](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/api/) · [63 張商品卡的本機 API](#開啟商品推薦網頁) · [自選商品查跨類補位與可查範圍](#local-purchase-cross-category) · [最早十二階段與現況對照](docs/PORTFOLIO_GUIDE.md)。 |

## 從首頁熱門榜逛到商品頁

**[從八月新訪客雙榜點進商品推薦](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/home-first-view/)**。兩榜共 13 件商品，每一席都能點開。試著勾選「只看有增減的名次」，點首看榜第 6 名的商品 221，切換瀏覽、加購或購買，看前十名的每一席來自共同配對還是熱門補位。按「回新訪客雙榜」可回到同一席，並保留篩選。[從已篩選的雙榜開始](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/home-first-view/?changes=1)

另外兩個[匿名商品案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/)可對照有共同配對和全靠熱門補位的差異。[K1 留一席回放](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/k1-recency/)可比較換掉第十名後新增與失去命中的兩筆案例。

63 張公開商品卡都能比較三種購買榜。跨類優先榜相對現行榜有 55 張換了商品或順序；如果左榜已先補同類，只有 30 張再出現跨類席，合計 49 席。這些數字描述 8 月 1 日的固定榜單，每張商品卡只算一次。每一席的商品、名次、來源與跨類訪客數都已用訓練資料重建，可執行 `python -m scripts.export_public_cross_purchase_cards --check` 核對。[63 張榜單核對報告](reports/mainline/public_cross_purchase_cards_20261201.json) · [開發交易實際命中幾次](#purchase-cross-served-gates)

**點任一席，再回到同一席。** 例如在商品 21 的右榜點第 10 名「商品 P-082」，可查看它自己的瀏覽、加購和購買前十，再按「回商品 21 · 右榜第 10 名」。63 張主卡上的瀏覽、加購、現行購買和三種購買補位榜，共 3,780 席連到 544 件不同商品。其中 59 件已有主卡，另外 485 件各有三張實際推薦榜，共新增 14,550 個可查名次。明細顯示到這一層，匿名代號在這批商品間一致。[從商品 21 開始](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=21&mode=purchase&compare=cross#cross-after-10) · [商品與名次核對報告](reports/mainline/public_product_rank_details_20261201.json)

## 從瀏覽到加購、再到下一筆交易

**從現行商品購買榜到完整個人化候選，下一筆交易的其他商品多猜中多少人？** 用相同訪客逐人比較，六月 **1 → 49 人（新增 48、失去 0）**，七月 **3 → 86 人（新增 83、失去 0）**，八月 **12 → 53 人（新增 42、失去 1）**。這是跨類與同類補位、最近瀏覽換席和名次前移合起來的結果。三個月都是已看過的歷史開發月，實際成交效果另需曝光與分派。[兩個端點的成對區間、首位命中及 MRR@10](docs/FIRST_CART_RECENT_VIEW.md#served-to-personal)

**訪客看過商品後，會加購或購買嗎？** 七、八月約有 2% 的「訪客 × 商品」在瀏覽後 24 小時內出現同商品加購，約 0.7% 依序出現加購與購買。公開展示可切換月份、觀察時間，也能回放訪客加購其他商品時，瀏覽榜和加購榜各自猜中的案例。[開啟「從瀏覽到加購」](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/) · [在 README 看漏斗圖](#development-item-funnel)

**加購後，前十名能不能猜中下一筆交易裡的其他商品？** 七月能追滿 30 分鐘的 9,429 人中，314 人的下一筆完整交易含其他商品；八月是 8,307 人中的 237 人。在這兩批人裡，熱門購買榜猜中 0／7 人、共同購買補滿榜猜中 3／12 人、共同加購補滿榜猜中 8／13 人。八月後兩榜只差一人。這些歷史交易沒有推薦曝光紀錄。[逐月分母、成對增失及名次](docs/PROJECT_PROGRESS.md#first-cart-next-purchase)

**在加購當下改用跨類優先的購買榜，七月猜中 54／314 人，八月猜中 30／237 人。** 與現行購買榜逐人比，七月新增 51、失去 0，八月新增 19、失去 1。和購物車的共同加購榜比較，也各淨多猜中 46 人和 17 人。兩個月的首次命中排名平均都有改善，八月優勢較小。這是歷史加購後的交易命中；實際增加多少成交仍需推薦曝光與分派紀錄。[逐月成對 95% 區間、比較規格與可服務範圍](docs/FIRST_CART_CROSS_PURCHASE.md#七八月逐人結果)

八月 19 筆新增中，9 筆第一次猜中的是跨類席。公開回放挑出其中一人：加購 G01 約 9 分鐘後買了 G01、G02，跨類榜第 1 名的 G02 有 5 位訓練訪客支持。唯一失去的那一人，在加購 L01 約 22 分 45 秒後買了 L01、L02、L03、L04。現行榜第 3 名猜中 L04，跨類榜十席都沒猜中其他商品。兩例都能切換現行購買、同類補位、共同加購三種對照，查看兩張前十與每席理由。[新增案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=next-order&order_case=gain) · [失去案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=next-order&order_case=loss) · [挑選與重現方式](docs/FIRST_CART_CROSS_PURCHASE.md#next-order-replays)

兩個案例中，剛加購的商品、交易裡另買的商品、四張榜的每一席都能點進商品頁。新增案例有 27 件、失去案例有 30 件可點，每件都能切換瀏覽、加購、購買前十名，再回到原交易的同一席。共 1,710 個名次取自八月前的訓練榜。[從猜中 G02 的右榜第 1 名開始](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=next-order&order_case=gain&order_basis=current#order-after-1) · [從失去 L04 的左榜第 3 名開始](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=next-order&order_case=loss&order_basis=current#order-before-3) · [商品與來源核對紀錄](reports/mainline/first_cart_purchase_replay_products_20261201.json)

![首次加購後預測下一筆交易。七月四榜各猜中 0、3、8、54 人，八月為 7、12、13、30 人。跨類候選相對現行購買和共同加購的兩項排名指標差值，七、八月的成對 95% 區間均高於零。](docs/images/cart-cross-next-order-july-august.png)

七月有一件商品占了 51 次新增中的 21 次；八月 19 次新增裡，單件商品最多只占 2 次。從原始事件重算，再輪流從答案中拿掉一件商品，跨類榜相對現行購買榜最少仍各淨多猜中 **30 人、16 人**。[商品集中度與近 30 天互動](docs/FIRST_CART_CROSS_PURCHASE.md#改善集中在哪些商品)

只用五月資料產榜，六月 254 位可評訪客中，純熱門、現行購買、共同加購、跨類優先各猜中 **1、1、4、12 人**。相對現行購買榜新增 11、失去 0，十一筆新增首先猜中的商品全部出自同類熱門席。相對共同加購榜雖淨多 8 人，MRR@10 差的 95% 區間仍跨零。[六月時序複驗與逐榜區間](docs/FIRST_CART_CROSS_PURCHASE.md#只用五月資料在六月重跑)

**如果先讓購買榜補同類熱門，再加跨類席，六月、七月、八月額外淨多猜中 1、28、10 人。** 六月的成對區間包含零，七月 28 筆新增有 21 筆來自同一件商品。八月新增 13、失去 3，三筆被擠掉的命中都在原同類熱門席。[逐月三榜命中人數、95% 區間與商品分布](docs/FIRST_CART_CROSS_PURCHASE.md#跨類席本身多猜中多少人)

**購物車要不要替訪客剛看過的商品留一席？** 已先固定比較方式。基準採用上述跨類購買榜，只有第十名是同類或全站熱門補位時，才考慮換入加購前 30 分鐘最近看過、可查且與加購原商品不同的一件。六月、七月、八月各沿用原來的 254、314、237 位可評訪客，同時統計所有可追蹤訪客中有多少人真的換席。[計分前固定的名冊、時間邊界與逐人比較](docs/FIRST_CART_RECENT_VIEW.md)

三個開發月都多猜中了下一筆交易。六月 **12 → 49 人（淨增 37）**、七月 **54 → 86 人（淨增 32）**、八月 **30 → 53 人（淨增 23）**。只有七月擠掉 1 筆原命中。各月新增的 37、33、23 人，各自都買了不同的換入商品。八月全部 8,307 次可追蹤加購中，1,733 次實際換席；可評排名的是 237 人，其中 68 人換席。三個月兩項成對區間下限都高於零，列為獨立名冊的候選。[逐月新增、失去、命中率及 MRR@10 區間](docs/FIRST_CART_RECENT_VIEW.md#逐人開發回測)

用另一套程式掃原始瀏覽後，三個月全部 26,324 次機會的榜單和答案逐筆一致。原榜漏掉的人中，能換第十席且最近半小時曾看過某件答案的，六月 46 人、七月 49 人、八月 31 人。只取最近一件已救回 37、33、23 人；就算事先能辨認出哪次較早瀏覽才是答案，各月也只剩 9、16、8 人可多救回。[原榜失誤分組、事後上限與瀏覽時間](docs/FIRST_CART_RECENT_VIEW.md#原榜漏掉的人有多少曾看過答案)

<a id="first-cart-personal-seat"></a>

![購物車個人化第十席三月對照。六月 12 人變 49 人，七月 54 人變 86 人，八月 30 人變 53 人。命中率差分別為正 14.57、10.19、9.70 個百分點。各月最多還有 9、16、8 位原榜未命中者的答案曾出現在更早瀏覽。](docs/images/first-cart-recent-view-june-august.png)

圖中的 21.6% 是全部可追蹤加購機會中實際換席的占比；每月命中率差則使用下一筆交易有其他商品的可評訪客。[逐月分母與區間](docs/FIRST_CART_RECENT_VIEW.md#逐人開發回測) · [從公開彙總重建此圖](scripts/plot_first_cart_recent_view.py)

另已固定「同十件商品，只改個人化席名次」的開發比較。只對確實換入最近瀏覽商品的榜單，把第十席移到所有直接共同購買席之後；沒有直接席才移到第一名。逐月記錄首位新增與失去、首次命中提早與後退，以及 MRR@10 差。[名次比較規格](docs/FIRST_CART_RECENT_VIEW.md#recent-view-position-plan)

實際前移後，首位命中從六月 **5 → 40 人**、七月 **28 → 58 人**、八月 **11 → 34 人**。三個月 MRR@10 分別增加 **0.12645、0.09111、0.08826**。原本排第一的命中也有代價，三個月分別失去 2、4、0 人；另有其他名次被推後。兩榜前十猜中的訪客完全相同。[首位新增與失去、首次命中提前與後退、成對區間](docs/FIRST_CART_RECENT_VIEW.md#保留直接配對後的前移結果)

在八月新增首位的案例，訪客先看 T02，再加購 T01，約七分鐘後兩件都買。把 T02 前移，命中從第 10 名到第 1 名。七月失去首位的案例則是訪客先看 U03，下一筆交易另外買的卻是 U02。把 U03 放第一，使原先猜中 U02 的跨類席退到第 2 名。兩例的十名和每席來源都可直接在 GitHub 對照。[八月 T02 前移](docs/FIRST_CART_POSITION_REPLAYS.md#八月新增首位) · [七月 U02 後退](docs/FIRST_CART_POSITION_REPLAYS.md#七月失去首位)

<a id="first-cart-position-replay-figure"></a>

![兩筆真實交易的四張前十名。八月訪客買了近期看過的 T02，T02 從第十移到第一。七月訪客買了 U02，提早未買的 U03 後，U02 從第一退到第二。](docs/images/first-cart-recent-position-cases.png)

圖內「命中」只標記下一筆交易中除了原加購商品以外的商品。同一套匿名代號與來源可對照逐席文字表。[文字版與完整交易時間](docs/FIRST_CART_POSITION_REPLAYS.md) · [從公開案例重建此圖](scripts/plot_first_cart_recent_position_cases.py)

公開頁可切月份與參照榜，看新增、失去、兩項成對區間，也可展開分母查只買原商品或交易跨窗的人數。[七月跨類對現行購買榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=purchase&month=2015-07&contrast=cross_vs_purchase) · [八月跨類對共同加購榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=purchase&month=2015-08&contrast=cross_vs_cart) · [首次加購分母與原三榜圖](docs/images/cart-to-purchase-july-august.png)

## 商品頁如何補滿十席

**商品頁只有部分商品找得到直接配對，剩下的席位該放什麼？** 保留直接共同瀏覽的名次，空位優先補同類熱門。對原本已有榜單的商品，六月、七月、八月分別淨增 3,058、2,748、1,546 次命中。原本沒有榜單的商品，在兩邊都補滿十席後，三個月也都由同類補位勝出。圖中的命中率差以各組所有查詢為分母。[六月的訓練與回測範圍](docs/PROJECT_PROGRESS.md#june-single-product-category-fill) · [七、八月四種補位規則](#single-product-category-fill)

![六月至八月商品頁同類補位成效。冷商品相對全站熱門淨增 1,172、854、393 次。暖商品相對原榜淨增 3,058、2,748、1,546 次。六組的命中率差區間下限均高於零。](docs/images/product-category-fill-june-august.png)

想看哪一件商品被換進來，可以打開八月的三筆回放。冷商品 A01 靠同類補位在第 2 名猜中 A02；暖商品 B01 保住兩席共同瀏覽後，在第 8 名猜中 B02。換成同類也有代價，C01 原先排在第 10 名的下一件 C02 掉出了榜單。每一筆都能並排看兩張榜的全部十席及來源。[冷商品新增](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/?case=cold_gain) · [暖商品新增](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/?case=warm_gain) · [暖商品失去命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/?case=warm_loss)

**同一張商品瀏覽榜也多猜中了接著加購的商品。** 只看當月首次瀏覽後 30 分鐘內加購其他商品的訪客，原榜七月猜中 412 人、八月 425 人；冷暖商品都優先補同類後，各為 463 人和 464 人。即使讓原榜也對所有冷商品補滿全站熱門，改善仍是 51 人和 39 人。這是歷史加購命中，資料沒有記錄訪客當時看到哪些推薦。[名冊、區間與席位來源](docs/PROJECT_PROGRESS.md#product-view-next-cart-category)

**同類補位用在加購和購買，值得分開決定。** 加購榜保留直接配對、改用同類熱門補空位，七月淨增 269 次、八月淨增 207 次，兩月首次命中名次都改善。購買榜七月淨增 86 次，八月淨增 24 次，八月卻失去 63 筆原有命中、MRR@10 降低。現階段優先保留加購候選，購買仍用原規則。[七月時間復驗](docs/PROJECT_PROGRESS.md#basket-category-fill-july) · [八月名冊、增失與區間](docs/PROJECT_PROGRESS.md#basket-category-fill-august)

在公開成效頁切換場景，可並排比較各月的查詢分母、命中次數、增失及 95% 區間。每一張月卡都能直接開啟該筆資料的原始報告。[冷商品瀏覽](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html?scope=cold) · [暖商品瀏覽](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html?scope=warm) · [加購](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html?scope=cart) · [購買](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/category-fill/evidence.html?scope=purchase)

![加購榜和購買榜的同類補位成效。七月、八月加購命中從 144 到 413、130 到 337。購買從 117 到 203、113 到 137，但八月命中率差和 MRR 差的區間都跨過零。](docs/images/basket-category-fill-july-august.png)

八月購買多猜中 24 筆，名次為什麼反而變差？新增的 87 筆有 18 筆在第 1 名，失去的 63 筆卻有 31 筆原本排第 1。這些靠前的損失足以抵銷新增命中的名次收益。[按首次命中拆開算 MRR](docs/PROJECT_PROGRESS.md#purchase-category-rank-attribution)

## 同筆買了什麼，哪種補位猜得中？

**購買資料稀疏時，用加購配對補位有幫助嗎？** 保留原共同購買席，其餘先放至少兩位不同訪客共同加購過的商品，再用熱門購買補滿。對照原榜，七月同筆交易的其他商品由 117 次命中升到 151 次，八月由 113 次升到 152 次。兩月 MRR@10 各增加 0.01407、0.01423，七月失去 1 次原有命中，八月為 0。此規則保留為購買頁開發候選。[固定配對、可評分分母與區間](docs/PROJECT_PROGRESS.md#purchase-coadd-fallback)

同一筆交易也能用「同類熱門」補位。七月它猜中 203 次，比共同加購多 52 次；八月猜中 137 次，比共同加購少 15 次。共同加購較能保住原熱門榜的命中，同類熱門則找到更多原榜漏掉的搭配。兩個月的勝負互換，購買頁預設繼續使用原榜。[三榜逐筆對照、命中名次與成對區間](docs/PROJECT_PROGRESS.md#purchase-fallback-comparison)

往前推一個月，只用五月資料產榜，六月 1,556 筆可評分的交易商品查詢，原榜猜中 **40** 次、共同加購補位 **55** 次、同類熱門補位 **91** 次。三個月裡，同類熱門在六月、七月命中較多，共同加購在八月領先。這三個月都已用於開發。[六月訓練窗、交易分母與成對區間](docs/PROJECT_PROGRESS.md#purchase-fallback-june)

![三個月購買榜開發比較。換成共同加購補位後，相較同類熱門，六月減少 36 次命中、七月減少 52 次、八月增加 15 次。八月的命中率差區間跨過零。](docs/images/purchase-fallback-june-august.png)

圖中的長條是各月前十名命中率，數字是命中查詢數。下半部用訪客成對重抽，顯示六月與七月的命中率差區間均在零以下，八月則跨過零。[從兩筆真實交易看換席](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/) · [由月報重建圖表](scripts/plot_purchase_fallback_comparison.py)

三榜都漏掉的搭配，單靠重排直接共同購買席能救回多少？六月、七月、八月分別有 1,438、1,779、1,260 次三榜全漏。八月其中 722 次至少有一件目標在訓練期賣過，但沒有任何一件與查詢商品達到「至少兩位訪客曾共同購買」的門檻。三個月都沒有可直接搬入前十的合格共同購買配對。[按月初前購買、加購、瀏覽紀錄拆解漏失](docs/PROJECT_PROGRESS.md#purchase-fallback-misses)

針對這個缺口，先固定「買這類商品的人，同筆還買了哪些跨類商品」的規則，再按原交易名冊驗了三個月。保留直接共同購買席、改用跨類商品優先補位後，六月從 **91 → 98** 次命中，七月 **203 → 310**，八月 **137 → 216**。三個月分別淨增 7、107、79 次；六月的首次命中排名改善仍有不確定性。購買預設沿用原榜，跨類榜保留作優先候選。[逐月新增、失去、命中率差及排名區間](docs/PROJECT_PROGRESS.md#category-to-item-results) · [計分前固定的規格](docs/PURCHASE_CATEGORY_TO_ITEM_DEVELOPMENT.md)

先將商品合到類別層級，六月、七月、八月三榜全漏的查詢中，分別有 **47、346、315 次**的目標只能透過不同類別的共同購買關係接上。八月的 315 次占當月全漏查詢的四分之一。類別能連上，只代表有線索；對應商品能否擠進前十，仍要逐筆排榜。[可連條件、重疊與完整分母](docs/PROJECT_PROGRESS.md#category-reach)

<a id="purchase-cross-category-figure"></a>

![跨類購買候選相較同類熱門補位，六月、七月、八月分別淨增 7、107、79 次前十命中。命中率差的三個成對區間均大於零。另有 6、82、40 筆是原本三張購買榜都錯過的搭配。](docs/images/purchase-cross-category-june-august.png)

圖上「新增」以同類熱門基準為準；下方另列原三榜全漏的查詢，所以兩個數字會不同。七月的 109 次新增中，有 82 次連原全站熱門與共同加購榜也沒命中。[由三個月聚合報告重建圖表](scripts/plot_purchase_category_to_item.py)

**看一筆真的救回、一筆真的擠失。** [八月救回案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=cross-gain)的同筆目標 X02 原三榜都沒有，跨類候選將它排到第 2 名。訓練期有 7 位不同訪客買種子類別 C01 的商品時，也在同筆買下 X02。[八月失去案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=cross-loss)則由原同類榜第 7 名命中 Y02，補入七件跨類商品後 Y02 離開前十。每席都列來源，跨類席另列支持訪客數及類別代號。

改善有集中在一件熱門商品嗎？七月有一件商品帶來 48／109 次新增，但它只排訓練期全站購買榜第 478。八月貢獻最多的則是全站第 1 名，帶來 27／88 次新增。剔除各月貢獻最多的單一商品後，三個月仍淨多猜中 **5、59、52 次**。[按訪客、商品與類別拆解](docs/PROJECT_PROGRESS.md#purchase-cross-concentration)

直接跟商品頁目前的「共同購買、全站熱門補滿」比較，跨類候選六月多猜中 **58 次**、七月 **193 次**、八月 **103 次**。對另一個共同加購補位候選則淨增 43、159、64 次。這六組開發比較的命中率差與 MRR@10 差的成對區間都高於零。既有正式門檻綁定另一對榜單，尚無跨類候選的正式成績。[原購買預設與兩個研究候選逐月比較](docs/PROJECT_PROGRESS.md#purchase-cross-predecessors)

<a id="purchase-cross-monthly-catalog"></a>

**該先改善現有商品頁，還是開放查詢訓練目錄外的商品？** 以同類熱門補位為基準，六月到八月共淨增 193 次同筆交易命中，其中 **189 次來自當月訓練目錄內，4 次來自目錄外**。每個月先用月初前合格的瀏覽、加購與購買商品重建目錄，再逐筆比較兩榜。六月、七月按同一定義離線重建，八月另有[實際商品頁 HTTP 核對](#local-purchase-cross-category)。

| 開發月 | 目錄內查詢 | 目錄內淨增命中 | 目錄外查詢 | 目錄外有跨類席 | 目錄外命中，同類 → 跨類 | 目錄外新增／失去 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 六月 | 1,360 | +6 | 196 | 15 | 5 → 6 | 1／0 |
| 七月 | 1,895 | +104 | 156 | 42 | 4 → 7 | 3／0 |
| 八月 | 1,396 | +79 | 81 | 23 | 1 → 1 | 0／0 |

七月確實救回了三筆目錄外查詢，八月則一筆也沒有。三個月的改善都以目錄內為主，正式驗收應優先確認現有商品頁能否重現這項改善。目錄外的 433 筆只計算假設能出榜時的成效。具備研究資料時，執行 `python -m scripts.audit_purchase_catalog_coverage_monthly --check` 可重建三個月的比較。[各月目錄、名冊指紋與命中數](reports/mainline/purchase_catalog_coverage_monthly_20261201.json) · [核對程式](scripts/audit_purchase_catalog_coverage_monthly.py)

**正式換榜比什麼？** 主要基準已固定為現行購買頁的「共同購買、全站熱門補滿」。在已可查的商品目錄內，兩榜都須列滿十件；跨類候選的前十名命中率至少增加 1.00 個百分點，訪客成對 95% 區間下限大於零，MRR@10 至少增加 0.010，且第 1 名命中次數至少持平。目錄外另列。正式採用等獨立名冊，九月繼續封存。[跨類購買換榜規則](docs/PURCHASE_CROSS_CATEGORY_ACCEPTANCE.md) · [訓練與開發證據](docs/PROJECT_PROGRESS.md#purchase-cross-handoff)

<a id="purchase-cross-served-gates"></a>

**在現有商品頁能查到的範圍，直接對現行榜計分。** 每月只用月初前的資料產榜。兩榜在目錄內的 4,474、5,392、4,384 次查詢都列滿十件。命中率與名次只計同筆交易還有其他商品的查詢。

![六月、七月、八月，跨類購買補位比現行購買榜在目錄內各淨增 53、190、103 次命中。三個月的命中率差與 MRR 差皆通過事前固定的改善幅度。](docs/images/purchase-cross-served-acceptance.png)

<details>
<summary>查看每月可評查詢、命中率差區間與首位命中次數</summary>

| 開發月 | 可評查詢 | 現行 → 跨類命中 | 新增／失去／淨增 | 命中率差及訪客成對 95% 區間（百分點） | 首位命中 | MRR@10 差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 六月 | 1,360 | 39 → 92 | 71／18／+53 | +3.90［+1.87, +6.26］ | 12 → 27 | +0.02159 |
| 七月 | 1,895 | 113 → 303 | 215／25／+190 | +10.03［+7.82, +12.27］ | 52 → 138 | +0.06151 |
| 八月 | 1,396 | 112 → 215 | 120／17／+103 | +7.38［+5.08, +9.91］ | 58 → 109 | +0.04030 |

</details>

三個開發月都通過五項檢查。八月對現行榜淨增 103 次；中午分組得到的 79 次用的是同類熱門基準。兩個數字對應不同的換榜決定。具備研究資料可執行 `python -m scripts.verify_purchase_cross_acceptance_development --check` 重建。[分月計分報告與首位、MRR 區間](reports/mainline/purchase_cross_served_development_20261201.json)

八月的 **120 次新增**也有兩種來源。77 筆只改用同類熱門就能猜中，另 43 筆一直到跨類商品排進榜才猜中。跨類候選另保住現行榜原本猜中、換成同類熱門會漏掉的 45 筆。它最後失去的 17 筆，全是原榜的全站熱門席。[逐月拆開三榜的命中與擠失](docs/PURCHASE_CROSS_CATEGORY_ACCEPTANCE.md#三榜對照)

在公開回放可切換左欄的現行購買榜或同類熱門榜，右欄固定顯示跨類候選。新增案例的 P02 在前兩榜都沒上榜，靠七位訓練訪客的跨類配對排進第 2 名。失去案例的 Q02 原在現行榜第 2 名，改補同類熱門時就已離開前十；這筆交易的跨類席是零。[看 P02 在哪一步進榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=served-gain) · [看 Q02 在哪一步被擠掉](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=served-loss)

獨立名冊計分入口已可試跑。用 `python -m scripts.score_purchase_cross_acceptance --write-synthetic .runtime/purchase-cross-example` 產生三筆虛構交易，再讀取該目錄的 `manifest.json` 計分。兩榜從同一份凍結訓練資料重建，試跑會得到五次商品查詢、四次具有同筆其他商品的可評查詢。合成資料只回報流程檢查。[兩行指令與正式名冊欄位](docs/PURCHASE_CROSS_CATEGORY_ACCEPTANCE.md#實際操作)

用相同檔案格式送入六月至八月的 **12,138 筆歷史交易**，可還原 15,382 次商品查詢，其中 5,084 次能計分。兩榜共 307,640 席的商品、來源及交易目標逐筆指紋相同，目錄內外的命中、首次名次與訪客重抽區間也吻合。原始交易檔只在本機暫存。重跑指令為 `python -m scripts.verify_purchase_cross_packet_development --check`。[三個月名冊格式核對](reports/mainline/purchase_cross_packet_roundtrip_20261201.json)

在[八月新增命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=august-gain)案例，前八席共同購買保留下來，第九席補入的 A02 正好在同筆交易裡。切到[七月失去命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=july-loss)，原榜第 4 名 J06 也在同筆交易裡，換成十件共同加購商品後它掉出榜外。兩張榜每一席都標有來源，同筆買下的其他商品列在表頭。

公開的 63 張商品卡也可在「購買」模式切換這項對照。其中 13 張換了前十成員，50 張的商品、名次與來源都相同。126 張榜、1,260 席已逐席對回訓練榜；照常從回放進入商品時，也能回到原榜同一席。`python -m scripts.verify_public_purchase_comparison --public-only` 可用版本庫內的公開卡片核對。[公開匿名榜與訓練榜核對結果](reports/mainline/public_purchase_comparison_verification_20261201.json)

<a id="returning-home-promotion-figure"></a>

### 回訪者上次看的商品從第十名提到第一名，值得嗎？

<a id="returning-home-promotion-case-figures"></a>

下表列出回訪第一眼所看商品在兩榜的名次。往下看兩張圖可直接對照前移前後的全部十席，也可點選案例名稱開啟互動回放。

| 線上回放 | 上次看的商品與距八月初天數 | 回訪第一眼 | 純熱門榜（前 → 後） | 共同瀏覽榜（前 → 後） |
| --- | --- | --- | --- | --- |
| [新增首位命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-promotion/?case=gained&arm=baseline) | 商品 303，約 43.86 天 | 商品 303 | 第 10 → 1 名 | 第 10 → 1 名 |
| [失去原首位命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-promotion/?case=lost&arm=candidate) | 商品 310，約 1.77 天 | 商品 24 | 第 2 → 3 名 | 第 1 → 2 名 |

**從案例點進商品推薦。** 兩個案例共 80 席、26 件不同商品。選純熱門榜或共同瀏覽榜，點「前移前」或「前移後」任一席，就能切換這件商品的瀏覽、加購和購買推薦。以失去首位的案例為例，從共同瀏覽榜前移後第 2 名點進商品 24，瀏覽推薦的十席都有共同瀏覽紀錄，加購和購買各十席都由熱門榜補滿。按商品頁的返回連結，就會回到同一案例、同一張榜的「前移後」第 2 名。[從商品 24 的這一席開始](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-promotion/?case=lost&arm=candidate#after-2) · [直接看商品 24 的加購推薦](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=24&mode=cart&from=returning-promotion&case=lost&arm=candidate&stage=after&rank=2)

用同一套商品頁推薦，首頁從原熱門榜換成共同瀏覽留席榜後，兩步都猜中的回訪者在七月從 7 人增至 220 人，八月從 8 人增至 212 人。反過來固定這張首頁，只把商品頁從純熱門換成共同瀏覽，兩步都猜中的回訪者七月淨增 210 人，八月淨增 203 人。[換首頁的比較](#returning-home-product-journey) · [換商品頁的比較](#returning-product-page-lists)

單看商品頁，讓間接配對替換第十席，七月多猜中 5 人的下一件，八月少猜中 13 人。若原第十席是熱門補位才換，七月比原榜多猜中 14 人，八月多 4 人，兩月都保住原有命中。[商品頁為什麼沒猜中](#returning-product-page-misses) · [間接配對能找回多少人](#returning-product-page-indirect-pairs) · [不分來源換第十席](#returning-product-page-indirect-slot) · [只換熱門補位的第十席](#returning-product-page-indirect-fill-slot)

**原本出不了榜的商品也有線索。** 若首看商品在訓練期沒有瀏覽紀錄，按查詢當時已知類別推薦同類熱門品，能讓七月 410 位回訪者中的 23 人、八月 329 位中的 11 人在前十名找到下一件。純熱門榜在這兩組均未猜中。[冷啟動的覆蓋與成效](#cold-product-category)

這 18 次新增分別猜中 18 件不同商品。把沒猜中的也算進來，兩月共換入 1,164 件不同商品。最常入選的三件合計占了 123 次，三件都沒猜中。其中 110 次是共同中介商品數打平後，靠訓練期瀏覽量勝出。[新增命中的商品分布](#returning-product-page-fill-gain-concentration) · [全部換席的商品分布](#returning-product-page-fill-selection-distribution) · [三件商品為什麼反覆入選](#returning-product-page-fill-top-three-decisions)

**新增首位命中。** 訪客上次看商品 303，距八月初約 43.86 天，回訪時又先看了它。兩榜原本都在第十名猜中，前移後都在第一名猜中。

![八月新增首位命中案例的兩榜前十名。上次看的商品 303 距月初約 43.86 天，回訪首看也是 303。純熱門榜與共同瀏覽榜都把它從第十名提到第一名，原前九名各退一席。](docs/images/returning-home-promotion-gained.png)

**失去原首位命中。** 訪客上次看商品 310，距八月初約 1.77 天，回訪時先看了商品 24。兩榜把 310 提到首位後，**商品 24 在共同瀏覽榜從第 1 退到第 2，在純熱門榜從第 2 退到第 3**。兩榜仍在前十名猜中，只有共同瀏覽榜失去原本的首位命中。

![八月失去首位命中案例的兩榜前十名。上次瀏覽距八月初約 1.77 天，當時看的商品 310 在兩榜都從第十名提到第一名。實際首看的商品 24 在共同瀏覽榜從第一退到第二，在純熱門榜從第二退到第三。](docs/images/returning-home-promotion-lost.png)

兩圖的天數都從上次瀏覽算到 8 月 1 日零時（UTC）。[兩筆案例的逐席資料](docs/recommendation-demo/returning-home-promotion-cases.json)

**七、八月的純熱門榜與共同瀏覽榜都達到四項開發門檻。** 四項改善最小的都是八月共同瀏覽榜。即使上次瀏覽距月初已超過 30 天，前移版仍在首位淨多猜中 493 人的回訪首看商品，首位命中率提高 5.56 個百分點，MRR@10 提高 0.05182。這兩項的門檻分別是 +4.00 個百分點和 +0.040。

![2015 年七、八月回訪開發回測。左欄純熱門榜、右欄共同瀏覽榜，各自與原留席版比較。全體首位命中率差與 MRR@10 差至少須達 +10.00 個百分點與 +0.090，超過 30 天組須達 +4.00 個百分點與 +0.040。兩榜兩個月均達標，正式計分 0 人，首頁沿用原熱門榜。](docs/images/returning-home-promotion-july-august.png)

圖中短線標出採用門檻。七、八月的資料已用於訂門檻，首頁沿用原熱門瀏覽榜，等獨立名冊正式驗收，九月保留測試繼續封存。[逐月數字與計分結果](#returning-home-promotion-score) · [開發回測報告](reports/mainline/recommendation_returning_home_promotion_acceptance_development_20261130.json) · [資料來源 Roman Zykov／Retailrocket](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖表授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

### 首頁熱門商品怎麼排？

所有訪客看到同一份歷史快照，無須登入或提供瀏覽紀錄。三榜都使用 Retailrocket 從 2015 年 5 月 4 日起、到 8 月 1 日零時前的訓練資料（UTC）。每榜十席，合計有 22 件不同商品。相同代號在三榜和商品案例中指同一件商品。

| 可直接開啟的榜單 | 排名依據 | 第一名 |
| --- | --- | --- |
| [熱門瀏覽](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/?ranking=browse) | 去除重複紀錄後的瀏覽事件數 | 商品 23，1,876 次 |
| [熱門加購](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/?ranking=cart) | 去除重複紀錄後的加購事件數 | 商品 11，160 次 |
| [熱門購買](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/?ranking=purchase) | 含有該商品的交易筆數，同筆交易內同商品只計一次 | 商品 20，63 筆 |

購買榜第二名商品 11 也出現在 63 筆交易。各榜遇到同分，沿用原商品編號由小到大的順序。頁面上的次數描述訓練期人氣。[公開榜單資料](docs/recommendation-demo/popularity.json) · [產榜程式](scripts/export_home_popularity.py) · [只換第十名的結果](#home-first-view-single-slot) · [新訪客首頁的八月成效對照圖](#home-first-view-acceptance)

**訪客回來第一眼看的商品，哪張榜猜中了？** 八月兩個回放案例的 40 個席位都可以點開，共 29 件商品。點進任一席可切換瀏覽、加購和購買推薦，每榜顯示十件商品及其來源。按商品頁上的「回新增命中案例」或「回失去命中案例」，會回到剛才那張榜的同一席。[互動切換八月案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-home/) · [看兩張案例圖](#returning-home-case-figures) · [七、八月成效對照圖](#returning-home-acceptance-figure)

| 八月回放 | 八月前最後看的商品 | 八月回來第一眼 | 純熱門留席榜 | 共同瀏覽留席榜 |
| --- | --- | --- | --- | --- |
| [新增命中（730 人中一例）](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-home/?case=gained#candidate-4) | 商品 244 | 商品 06 | 前十名未命中 | **第 4 名命中** |
| [失去命中（35 人中一例）](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-home/?case=lost#baseline-7) | 商品 253 | 商品 28 | **第 7 名命中** | 前十名未命中 |

以商品 06 為例，瀏覽推薦的十席都有共同瀏覽紀錄，加購與購買推薦的十席則各由熱門榜補滿。從商品頁按「回新增命中案例」，就會回到共同瀏覽榜第 4 名。[試用商品 06 的加購推薦](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=06&mode=cart&from=returning-home&case=gained&arm=candidate&rank=4) · [商品資料與核對方式](docs/PROJECT_PROGRESS.md#returning-home-product-details)

回訪者的八月回測分三步比較，並在七月用更早的紀錄重新產榜。[熱門榜與共同瀏覽榜](#august-returning-home) · [替上次看的商品留第十席](#august-returning-home-slot) · [兩榜都留席後的成效](#august-returning-home-paired-slots) · [七、八月成效對照](#returning-home-acceptance-figure) · [把上次看的商品從第十名提到第一名](#returning-home-rank10-promotion) · [隔多久再看，首位仍值得留？](#returning-home-promotion-recency) · [第十席前移的驗收門檻](#returning-home-promotion-gates) · [計分入口實測](#returning-home-promotion-score) · [回訪者首頁換榜門檻](#returning-home-acceptance)

**點進商品 11 會看到什麼？** 它的瀏覽榜和加購榜各有十件共同配對商品，第一名都是商品 33。切到購買榜後，前八席有共同購買紀錄，第九、十席依序由熱門商品 20、21 補上。切換模式後仍可一鍵回到剛才的熱門榜。[商品 11 的購買推薦](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=11&mode=purchase&from=cart) · [22 件商品的核對結果](docs/PROJECT_PROGRESS.md#popular-product-details)

<a id="august-home-first-view"></a>

### 八月首次出現的訪客，第一件看的是熱門商品嗎？

**287,437 位在八月首次出現且有瀏覽紀錄的訪客中，1,477 位首次瀏覽的商品落在首頁熱門前十名（0.514%），約每千人 5 位。** 首頁用 2015 年 8 月 1 日零時（UTC）凍結的熱門瀏覽榜，整月沿用同一排序。

| 顯示的名次 | 命中訪客數 | 占 287,437 人 |
| --- | ---: | ---: |
| 只列第 1 名 | 225 | 0.078% |
| 列前 5 名 | 911 | 0.317% |
| 列前 10 名 | 1,477 | 0.514% |

5 月 3 日至 7 月 31 日有過瀏覽、加購或購買紀錄的訪客均已排除。八月才首次出現的 288,328 人中，891 人整月沒有瀏覽紀錄，其餘每人計一次。同一毫秒看了多件時，任一件上榜就算命中。

資料只有商品行為，無法確認訪客是否看過首頁。這項開發回測衡量熱門榜涵蓋多少人的首次瀏覽，首頁的實際點擊率仍待曝光與點擊紀錄驗證。[回測報告](reports/mainline/recommendation_august_home_browse_20261124.json) · [重現方式](docs/PROJECT_PROGRESS.md#august-home-first-view)

<a id="august-home-first-view-pair"></a>

### 改用新訪客第一次看的商品排榜，能多猜中多少人？

**同樣列十件商品，新訪客首看榜命中 1,594 人（0.555%），現行熱門瀏覽榜命中 1,477 人（0.514%）。逐人比較，新增 361 人、失去 244 人，淨增 117 人，命中率提高 0.041 個百分點。**

| 同一批八月訪客的首次瀏覽 | 訪客數 |
| --- | ---: |
| 兩榜都命中 | 1,233 |
| 只有新訪客首看榜命中（新增） | 361 |
| 只有現行熱門瀏覽榜命中（失去） | 244 |
| 兩榜都未命中 | 285,599 |
| 合計 | 287,437 |

現行榜按訓練期的全部瀏覽次數排名。候選榜按 952,637 位訓練期新訪客第一次看的商品排名，同一毫秒看了多件，每件各得一票。兩榜有七件商品相同。新進候選榜的第六名帶來 250 位新增命中，占全部新增的 69.3%。這是八月開發回測，衡量首次瀏覽的涵蓋率，實際首頁點擊效果仍待曝光與點擊資料驗證。[成對報告](reports/mainline/recommendation_august_home_first_view_pair_20261124.json) · [計票與重現方式](docs/PROJECT_PROGRESS.md#august-home-first-view-pair)

<a id="august-home-weekly"></a>

### 首看榜的改善集中在哪一週？首頁值得換榜嗎？

**建議首頁先沿用現行熱門瀏覽榜，首看榜保留為新訪客候選。** 首看榜全月淨多命中 117 人，四個完整週中有三週領先，8/10–16 少命中 14 人。第六名的 250 位新增命中分布於全部六個週段，最高的 8/24–30 占 69 人（27.6%），該週占全月評分訪客的 22.7%。即使單獨拿掉這一週，其餘時段合計仍淨增 62 人。

| 八月週段（UTC） | 評分訪客 | 首看榜新增 | 失去原有命中 | 淨增 | 其中第六名新增（占 250 人） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8/1–2 | 16,545 | 37 | 9 | +28 | 12（4.8%） |
| 8/3–9 | 66,864 | 74 | 59 | +15 | 36（14.4%） |
| 8/10–16 | 64,106 | 71 | 85 | -14 | 58（23.2%） |
| 8/17–23 | 65,083 | 80 | 57 | +23 | 66（26.4%） |
| 8/24–30 | 65,126 | 88 | 33 | +55 | 69（27.6%） |
| 8/31 | 9,713 | 11 | 1 | +10 | 9（3.6%） |
| **全月** | **287,437** | **361** | **244** | **+117** | **250（100%）** |

每人依首次瀏覽日歸週，週一至週日，首尾只計八月內的日期。「第六名新增」已包含在該週的新增人數中。換榜的主要顧慮是對單一商品的依賴。其餘兩件新進商品合計只帶來 111 位新增，少於換出商品失去的 244 位。八月是開發回測，首頁的實際點擊效果仍待曝光與點擊紀錄驗證。[各週命中明細與重現方式](docs/PROJECT_PROGRESS.md#august-home-weekly) · [逐週報告](reports/mainline/recommendation_august_home_weekly_20261124.json)

<a id="july-home-first-view-pair"></a>

### 把時間往前移一個月，首看榜還能多猜中嗎？

七月與八月各用該月開始前的資料重排兩張前十名。七月榜用 5 月 4 日至 6 月 30 日的資料，八月榜再多用七月資料。每月只評當月才首次出現且有瀏覽的訪客，每人計一次。熱門瀏覽榜依全部瀏覽次數排名，首看榜依新訪客第一次看的商品排名。

**兩個月都是首看榜多命中，但新增命中最多的都是同一件商品。建議首頁先沿用熱門瀏覽榜，首看榜保留為新訪客候選。**

| 開發回測 | 評分訪客 | 熱門瀏覽榜命中 | 首看榜命中 | 新增 | 失去 | 淨增 | 命中率差（百分點） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 七月 | 354,930 | 2,086（0.588%） | 2,186（0.616%） | 474 | 374 | +100 | +0.028 |
| 八月 | 287,437 | 1,477（0.514%） | 1,594（0.555%） | 361 | 244 | +117 | +0.041 |

核對原始商品編號後，七月首看榜第 8 名與八月第 6 名是同一件商品。它在七月貢獻 **236／474 人（49.8%）** 的新增命中，八月貢獻 **250／361 人（69.3%）**。其餘商品在七月合計新增 238 人，低於換榜失去的 374 人。八月其餘商品新增 111 人，也少於當月失去的 244 人。實際首頁點擊效果仍待曝光與點擊紀錄驗證。[七月成對報告](reports/mainline/recommendation_july_home_first_view_pair_20261124.json) · [名冊與逐席核對](docs/PROJECT_PROGRESS.md#july-home-first-view-pair)

<a id="home-first-view-single-slot"></a>

### 新訪客首頁只換第十名值得嗎？

**建議首頁沿用熱門瀏覽榜。只換第十名，七月比原榜少命中 57 人，八月多命中 136 人。** 兩個月都保留原榜前九名，第十席換成首看榜中排名最高、且未進原榜前十的商品。兩次都選到當月首看榜第六名。帶來最多新增的同一件商品，七月排第八，到了八月才排第六，因此只有八月選中它。

| 開發回測 | 新訪客 | 原熱門瀏覽榜命中 | 只換第十名命中 | 整張首看榜命中 | 只換一席比原榜淨增減 | 整張首看榜比原榜淨增 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 七月 | 354,930 | 2,086 | 2,029 | 2,186 | −57 | +100 |
| 八月 | 287,437 | 1,477 | 1,613 | 1,594 | +136 | +117 |

| 只換一席的得失 | 保住整榜新增的人數 | 失去的原有命中（單席／整榜） | 比換整榜少失去幾人 |
| --- | ---: | ---: | ---: |
| 七月 | 74／474（15.6%） | 131／374 | 243 |
| 八月 | 250／361（69.3%） | 114／244 | 130 |

七月只換一席，比換整榜救回了 243 位原本猜得到的訪客，卻少猜到 400 位新命中的訪客。八月剛好相反，救回 130 人，只少了 111 位新增，最後比整張首看榜多命中 19 人。整張首看榜兩月都優於原榜，保留為候選。這裡衡量的是榜單能否猜中訪客首次瀏覽的商品，實際首頁點擊效果仍待曝光與點擊紀錄驗證。[三榜逐人回測報告](reports/mainline/recommendation_home_first_view_single_slot_20261124.json) · [名冊與重現方式](docs/PROJECT_PROGRESS.md#home-first-view-single-slot)

<a id="home-first-view-acceptance"></a>

### 新訪客首頁達到什麼門檻才換榜？

**整張首看榜在八月兩項門檻都通過，首頁仍沿用原熱門瀏覽榜。** 八月是訂門檻時已看過的開發資料。是否換榜要等獨立名冊驗收，目前正式評分 **0 人**，九月保留測試繼續封存。

打開互動展示可並排看完整前十名，也可以勾選「只看有增減的名次」。首看榜第 6 名商品 221 新增 250 人，第 8 名商品 222 新增 30 人，第 9 名商品 157 新增 81 人。換出原榜第 7 名商品 28、第 9 名商品 16 與第 10 名商品 30，分別失去 115、15、114 人。其餘七件商品兩榜都有，可查看各自在另一榜的名次。[打開兩榜逐席對照](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/home-first-view/)

商品 221 在八月首看榜帶來 250 位新增命中。點進它的商品頁，可以看到訓練期間有哪些商品常和它一起被瀏覽。商品 221、222、157 的瀏覽前十名各有十席共同瀏覽。三件商品的加購與購買榜則都由各自的熱門榜補滿十席。[看商品 221 的三種推薦](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=221&mode=browse&from=home-first-view&arm=candidate&changes=1) · [推薦來源與核對結果](docs/PROJECT_PROGRESS.md#first-view-product-details)

![2015 年八月開發名冊共 287,437 位新訪客。原熱門瀏覽榜命中 1,477 人，整張首看榜命中 1,594 人。新增 361 人、失去 244 人，淨增 117 人，超過這批名冊所需的 58 人。命中率差 +0.04070 個百分點，成對 95% 區間為 +0.02366 至 +0.05775 個百分點，下限大於零。](docs/images/home-first-view-acceptance-august.png)

圖表依 Roman Zykov／Retailrocket 資料的八月聚合結果繪製。[八月計分報告](reports/mainline/recommendation_home_first_view_acceptance_august_20261124.json) · [資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖表授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 換榜條件 | 八月開發結果 |
| --- | --- |
| 每 10,000 位新訪客至少淨多命中 2 人，即命中率差至少 +0.020 個百分點。 | 這批 287,437 人至少要多命中 58 人，實際**淨增 117 人**。 |
| 以訪客為單位成對重抽樣 2,000 次，命中率差的 95% 區間下限須大於 0。 | 區間下限為 **+0.02366 個百分點**。 |

兩榜都取 2015 年 8 月 1 日零時前排好的十件商品。對同一位新訪客，首次瀏覽時看過的商品只要有一件上榜就算命中，每人每榜最多計一次。只有首看榜猜中的 361 人算新增，只有原榜猜中的 244 人算失去。兩榜都中的 1,233 人與兩榜都沒中的 285,599 人也計入分母。[重跑八月與合成測試](docs/HOME_FIRST_VIEW_ACCEPTANCE.md#run-home-score) · [獨立名冊計分入口](docs/HOME_FIRST_VIEW_ACCEPTANCE.md#score-independent-roster)

<a id="august-returning-home"></a>

### 回訪者再來時，上次看的商品能幫首頁多猜中幾人？

**八月的 22,766 位回訪者中，原熱門榜命中 118 人（0.52%），從上次瀏覽商品找共同瀏覽推薦的候選榜命中 798 人（3.51%）。** 兩榜各列十件，逐人比較後，候選榜新增 756 人、失去 76 人，淨增 **680 人**。命中率差為 **+2.987 個百分點**，以訪客為單位成對重抽樣的 95% 區間為 **+2.736 至 +3.237 個百分點**。

| 訪客在八月前留下的紀錄 | 訪客數 | 原熱門榜命中 | 候選榜命中 | 新增 | 失去 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 最後瀏覽的商品有共同配對 | 18,320 | 104 | 784 | 756 | 76 |
| 有瀏覽，商品沒有共同配對 | 4,419 | 14 | 14 | 0 | 0 |
| 只有加購或交易紀錄 | 27 | 0 | 0 | 0 | 0 |
| **合計** | **22,766** | **118** | **798** | **756** | **76** |

80.47% 的回訪者拿得到共同瀏覽推薦。這些人的候選榜先放訓練期常被一起看的商品，剩餘名額依原熱門榜順序補滿。其餘 4,446 人直接用原榜。命中指榜上有訪客八月首次瀏覽當下看的商品。由於資料沒有首頁曝光紀錄，首頁實際點擊率仍待驗證。

八月有 **2,995 人（13.16%）**回來就又看了上次瀏覽的商品。這也是下一個實驗選擇保留第十席的原因。[八月共同瀏覽回測報告](reports/mainline/recommendation_august_returning_home_20261127.json) · [回訪者定義與重跑方式](docs/PROJECT_PROGRESS.md#august-returning-home)

<a id="august-returning-home-slot"></a>

### 替回訪者上次看的商品留第十席，值得嗎？

**在同一批 22,766 位回訪者中，留席讓首頁前十名從命中 798 人（3.51%）增至 3,765 人（16.54%）。** 基準是上面的「共同瀏覽優先、熱門補滿十件」。保留前九名，只在上次看的商品缺席時換掉第十名，新增命中 **2,994 人**、失去 **27 人**，淨增 **2,967 人**。命中率差為 **+13.03 個百分點**，成對 95% 區間為 **+12.60 至 +13.47 個百分點**。

| 原先能提供的推薦 | 訪客數 | 留席前命中 | 留席後命中 | 新增 | 失去 | 淨增 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 有共同瀏覽配對 | 18,320 | 784 | 3,277 | 2,519 | 26 | +2,493 |
| 有上次瀏覽商品，沒有共同配對 | 4,419 | 14 | 488 | 475 | 1 | +474 |
| 先前只有加購或購買紀錄 | 27 | 0 | 0 | 0 | 0 | 0 |
| **合計** | **22,766** | **798** | **3,765** | **2,994** | **27** | **+2,967** |

2,995 位重看者中，有 1 人在同一毫秒看了多件商品，原榜已猜中其中一件，所以新增為 2,994 人。原先前九名猜中的 771 人全部保住，原先靠第十名猜中的 27 人全部失去。把名次也算進來，平均倒數排名（MRR@10）從 **0.01743** 升至 **0.03047**。

留席版值得列為回訪者首頁候選。公開首頁沿用原熱門榜，正式採用待獨立名冊驗收，九月保留測試繼續封存。這裡衡量的是能否猜中首次瀏覽，首頁實際點擊率仍待曝光與點擊紀錄驗證。[八月留席回測報告](reports/mainline/recommendation_august_returning_home_slot_20261127.json) · [逐人核對與重跑方式](docs/PROJECT_PROGRESS.md#august-returning-home-slot)

<a id="august-returning-home-paired-slots"></a>

### 純熱門榜也留第十席後，共同瀏覽還能多猜中幾人？

**八月同一批 22,766 位回訪者中，共同瀏覽留席榜比純熱門留席榜淨多猜中 695 人。** 兩榜各自保留上次看的商品。該商品已在榜上就維持原名次，缺席才換掉第十名。每人只比較八月首次瀏覽，兩榜都用八月前的資料排榜。

| 八月開發回測 | 純熱門榜＋留席 | 共同瀏覽優先、熱門補滿＋留席 |
| --- | ---: | ---: |
| 前十名命中人數 | 3,070 | 3,765 |
| 前十名命中率 | 13.49% | 16.54% |
| 平均倒數排名（MRR@10） | 0.01440 | 0.03047 |

逐人比較，**共同瀏覽新增 730 人、失去 35 人**。命中率提高 **3.053 個百分點**，成對 95% 區間為 **+2.824 至 +3.299 個百分點**。新增的 730 人中，有 **459 人在前三名就猜中**，其中 236 人在第一名。兩榜都命中的 3,035 人中，11 人的命中名次提前、41 人後移、2,983 人相同。

全部增減都來自有共同瀏覽配對的 18,320 人。其餘 4,446 人拿到的兩張榜單相同。八月結果支持保留共同瀏覽留席版作為回訪者首頁候選。公開首頁沿用原熱門榜，正式驗收等獨立名冊，九月保留測試繼續封存。[八月雙榜成對報告](reports/mainline/recommendation_august_returning_home_paired_slots_20261127.json) · [分組結果與重跑方式](docs/PROJECT_PROGRESS.md#august-returning-home-paired-slots) · [互動案例與名次核對](docs/PROJECT_PROGRESS.md#returning-home-replay)

<a id="returning-home-case-figures"></a>

### 回訪者首頁留席榜的兩筆八月回放

**共同瀏覽新增命中（730 人中一例）。** 訪客上次看商品 244，八月回來先看商品 06。共同瀏覽留席榜把 06 排在第 4 名，純熱門留席榜的前十名裡沒有它。[開啟這筆新增命中回放](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-home/?case=gained)

![訪客上次看商品 244，八月首次瀏覽商品 06。純熱門留席榜依序為 23、24、25、26、11、27、28、29、16、244，未命中。共同瀏覽留席榜依序為 245、246、247、06、248、249、250、251、252、244，第 4 名命中。](docs/images/returning-home-gained.png)

**共同瀏覽失去命中（35 人中一例）。** 另一位訪客上次看商品 253，回來先看商品 28。純熱門留席榜在第 7 名猜中，共同瀏覽留席榜的前十席都沒有商品 28。[開啟這筆失去命中回放](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/returning-home/?case=lost)

![訪客上次看商品 253，八月首次瀏覽商品 28。純熱門留席榜依序為 23、24、25、26、11、27、28、29、16、253，第 7 名命中。共同瀏覽留席榜依序為 254、255、139、256、257、258、259、260、261、253，未命中。](docs/images/returning-home-lost.png)

兩例的兩榜都把上次看的商品留在第十席，命中的差別出在前九席。圖中商品沿用互動展示的匿名代號，資料來自 Roman Zykov／Retailrocket。[公開案例資料](docs/recommendation-demo/returning-home-cases.json) · [七、八月成效對照圖](#returning-home-acceptance-figure) · [資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖表授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

<a id="july-returning-home-paired-slots"></a>
<a id="returning-home-acceptance-figure"></a>

### 回訪者首頁的共同瀏覽留席榜，七、八月各多猜中幾人？

**共同瀏覽留席榜在七月淨多命中 692 人，八月淨多命中 695 人，兩月都達到三項換榜門檻。** 七、八月資料已用於選擇候選方案和訂門檻。正式換榜要在獨立名冊上再驗，目前正式計分 0 人，公開首頁沿用原熱門瀏覽榜，九月保留測試繼續封存。

![回訪者首頁開發回測。共同瀏覽留席榜比純熱門留席榜在七月淨多命中 692 人、八月 695 人。兩月三項門檻均通過，正式驗收待獨立名冊。](docs/images/returning-home-acceptance-july-august.png)

圖中數字取自本專案以 Roman Zykov／Retailrocket 資料完成的開發回測。命中率差的 95% 區間按訪客成對重抽樣 2,000 次估計。[雙榜驗證報告](reports/mainline/recommendation_returning_home_acceptance_development_20261127.json) · [換榜規則](docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md) · [資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖表授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 開發回測 | 七月 | 八月 |
| --- | ---: | ---: |
| 計分回訪者 | 21,406 人 | 22,766 人 |
| 純熱門榜＋留席命中 | 3,206 人（14.98%） | 3,070 人（13.49%） |
| 共同瀏覽優先、熱門補滿＋留席命中 | 3,898 人（18.21%） | 3,765 人（16.54%） |
| 共同瀏覽新增／失去／淨增 | 720／28／**+692 人** | 730／35／**+695 人** |
| 命中率差（成對 95% 區間，百分點） | +3.233（+2.980 至 +3.471） | +3.053（+2.824 至 +3.299） |
| MRR@10（純熱門 → 共同瀏覽） | 0.01603 → **0.03412** | 0.01440 → **0.03047** |
| MRR@10 差 | +0.01809 | +0.01607 |

七月榜單用 2015 年 5 月 4 日至 6 月 30 日的資料訓練，八月榜單則用到 7 月 31 日。兩榜都保留訪客上次看的商品，已在榜內就維持原名次，缺席才換掉第十名。七月新增的 720 位命中者中，**477 人在前三名就猜中**，其中 268 人排第一。[七月成對報告](reports/mainline/recommendation_july_returning_home_paired_slots_20261127.json) · [八月成對報告](reports/mainline/recommendation_august_returning_home_paired_slots_20261127.json) · [重建榜單與核對方法](docs/PROJECT_PROGRESS.md#july-returning-home-paired-slots)

<a id="returning-home-rank10-promotion"></a>

### 回訪者上次看的商品排在第十，把它提到第一名有幫助嗎？

七、八月的共同瀏覽留席榜各有 3,898、3,765 位回訪者命中，其中 3,150、2,994 人在第十名才命中。這次各自重排純熱門與共同瀏覽兩張留席榜。只有當訪客在該月開始前最後看的商品恰好在第十名，才將它提到第一，其餘九件依原順序後移一席。每人仍以當月首次瀏覽的商品計分。

| 開發月與榜單 | 第 1 名命中人數（重排前 → 後） | 前 3 名命中人數（前 → 後） | 前 10 名命中人數（前後相同） | MRR@10（前 → 後） |
| --- | ---: | ---: | ---: | ---: |
| 七月・純熱門 | 15 → 3,128 | 33 → 3,156 | 3,206 | 0.01603 → 0.14702 |
| 七月・共同瀏覽 | 276 → **3,152** | 492 → 3,550 | 3,898 | 0.03412 → **0.15848** |
| 八月・純熱門 | 12 → 2,973 | 24 → 2,991 | 3,070 | 0.01440 → 0.13152 |
| 八月・共同瀏覽 | 245 → **2,995** | 471 → 3,359 | 3,765 | 0.03047 → **0.14182** |

共同瀏覽榜在七月新增 **3,150 人**首位命中，原先在首位命中的 **274 人**改在第二名命中，首位淨增 **2,876 人**。八月新增 **2,994 人**、失去原首位 **244 人**，淨增 **2,750 人**。把所有名次都算進來，七月有 746 人、八月有 770 人晚一席才命中。兩月前十名命中的是原來那批人。

兩榜都把上次看的商品往前提後，共同瀏覽榜比純熱門榜在首位只多命中 **24 人、22 人**，前三名則多命中 **394 人、368 人**（依序為七月、八月）。兩個月的開發回測都顯示，排在首位的上次瀏覽商品能猜中許多重看者，共同瀏覽的額外收益主要在後續名次。首頁沿用原熱門榜，既定換榜驗收等獨立名冊，九月繼續封存。[逐月得失與重跑方式](docs/PROJECT_PROGRESS.md#returning-home-rank10-promotion) · [逐人成對回測的彙總結果](reports/mainline/recommendation_returning_home_rank10_promotion_20261130.json)

<a id="returning-home-promotion-recency"></a>

### 如果上次瀏覽已經超過 30 天，回訪首頁還值得把那件商品放第一嗎？

**在這兩個開發月份，超過 30 天仍值得留首位。** 把上次看的商品從第十名提到第一名後，這組的共同瀏覽榜在七月 6,117 人中淨多猜中 370 人（首位命中率 +6.05 個百分點），八月 8,861 人中淨多猜中 493 人（+5.56 個百分點）。純熱門榜在同一組也分別淨增 404、539 人。兩榜在這組的 MRR@10 都提高。

以下按上次瀏覽距 UTC 月初的時間分組。每月每人只算一次，兩張榜各與自己移動第十席前的結果相比。「失去」指原先首位猜中、重排後在第二名命中。MRR@10 的分母是該組全部訪客，前十名未命中計零。

| 開發月 | 距月初的時間 | 訪客數 | 純熱門首位新增／失去／淨增 | 純熱門 MRR@10 差 | 共同瀏覽首位新增／失去／淨增 | 共同瀏覽 MRR@10 差 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 七月 | 7 天以內 | 6,490 | 1,699／3／+1,696 | +0.23523 | 1,708／133／+1,575 | +0.22415 |
| 七月 | 超過 7 天至 30 天 | 8,769 | 1,016／3／+1,013 | +0.10403 | 1,029／98／+931 | +0.09839 |
| 七月 | 超過 30 天 | 6,117 | 409／5／+404 | +0.05968 | 413／43／+370 | +0.05633 |
| 七月 | 無先前瀏覽紀錄 | 30 | 0／0／0 | 0.00000 | 0／0／0 | 0.00000 |
| 八月 | 7 天以內 | 6,100 | 1,497／0／+1,497 | +0.22079 | 1,508／101／+1,407 | +0.21169 |
| 八月 | 超過 7 天至 30 天 | 7,778 | 930／5／+925 | +0.10720 | 936／86／+850 | +0.10088 |
| 八月 | 超過 30 天 | 8,861 | 544／5／+539 | +0.05483 | 550／57／+493 | +0.05182 |
| 八月 | 無先前瀏覽紀錄 | 27 | 0／0／0 | 0.00000 | 0／0／0 | 0.00000 |

七、八月都是瀏覽間隔越長，首位收益越小。三個有瀏覽紀錄的組別由近到遠，共同瀏覽榜的首位命中率七月依序提高 24.27、10.62、6.05 個百分點，八月提高 23.07、10.93、5.56 個百分點。保留「超過 30 天也提到首位」作為待驗方案。首頁沿用原熱門榜，正式驗收等獨立名冊，九月保留測試繼續封存。[各組調整前後的數字與重跑方式](docs/PROJECT_PROGRESS.md#returning-home-promotion-recency) · [分組回測報告](reports/mainline/recommendation_returning_home_promotion_by_recency_20261130.json)

<a id="returning-home-promotion-gates"></a>

### 第十名提到第一名，要多猜中多少人才採用？

**純熱門榜與共同瀏覽榜各驗一次。** 在同一份獨立名冊上，每張榜都跟自己的原留席版逐人比較。只有上次看的商品排在該榜第十名時才把它提到第一。每張榜都要在「全體」與「上次瀏覽距評分窗起點超過 30 天」兩組，同時通過以下四項。

| 驗收對象 | 首位淨增門檻（新增命中人數減失去人數） | MRR@10 差（前移版減原留席版） |
| --- | --- | ---: |
| 全體可計分回訪者 | 每 1,000 人至少淨多 100 人首位命中（+10.00 個百分點） | ≥ +0.090 |
| 其中超過 30 天者 | 每 1,000 人至少淨多 40 人首位命中（+4.00 個百分點） | ≥ +0.040 |

兩月兩榜的開發結果中，改善最小的都是八月共同瀏覽榜。全體 22,766 人首位淨增 2,750 人（+12.08 個百分點），MRR@10 增加 0.11136。超過 30 天的 8,861 人淨增 493 人（+5.56 個百分點），MRR@10 增加 0.05182。門檻取這些增幅的約八成。兩項指標都用該組全體訪客作分母，以未四捨五入的值判定，剛好達標就通過。

任何一項未達，該榜就保留原留席順序。獨立名冊缺少可核對的超過 30 天組時，維持待驗。四項全過的榜可採用前移排序，首頁採用哪張榜仍依既有換榜規則。目前正式計分 0 人，首頁沿用原熱門榜，九月保留測試繼續封存。[逐人計分、邊界與採用規則](docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md#rank10-promotion-gates) · [七、八月分組回測](#returning-home-promotion-recency)

<a id="returning-home-promotion-score"></a>

### 第十席前移的計分入口，重算七、八月得到什麼結果？

純熱門榜與共同瀏覽榜各自跟原留席版逐人比較。七月重算 21,406 人，其中 6,117 人上次瀏覽距月初超過 30 天。八月重算 22,766 人，其中 8,861 人超過 30 天。下表的淨增都是首位新增命中減掉失去的命中，括號內是首位命中率差，單位為個百分點。MRR@10 差包含該組所有未命中者。[回到首頁對照圖](#returning-home-promotion-figure)

| 開發月與榜單 | 全體首位淨增（命中率差） | 全體 MRR@10 差 | 超過 30 天組首位淨增（命中率差） | 超過 30 天組 MRR@10 差 |
| --- | ---: | ---: | ---: | ---: |
| 七月・純熱門 | +3,113 人（+14.54） | +0.13099 | +404 人（+6.60） | +0.05968 |
| 七月・共同瀏覽 | +2,876 人（+13.44） | +0.12436 | +370 人（+6.05） | +0.05633 |
| 八月・純熱門 | +2,961 人（+13.01） | +0.11713 | +539 人（+6.08） | +0.05483 |
| 八月・共同瀏覽 | +2,750 人（+12.08） | +0.11136 | +493 人（+5.56） | +0.05182 |

兩張榜在兩個開發月都達到四項門檻。另用合成名冊逐一測邊界。全體 2,000 人淨增 200 人首位命中、MRR@10 增加 0.090，其中超過 30 天的 1,000 人淨增 40 人、MRR@10 增加 0.040，四項剛好達標，兩榜都通過。把任一項調到略低、其餘三項維持達標時，該榜都保留原留席順序。久未組為空，即使全體兩項都過，兩榜也都判為**待驗**。

這次核對的是計分入口。正式計分仍為 0 人，首頁沿用原熱門榜，正式驗收等獨立名冊，九月繼續封存。[本機執行方式](docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md#score-returning-promotion) · [八組合成案例與兩月完整彙總](reports/mainline/recommendation_returning_home_promotion_acceptance_development_20261130.json)

<a id="returning-home-product-journey"></a>

### 首頁與商品頁連續猜中，七月也能重現嗎？

**兩項改善都在七月重現。** 七月榜單只用 5 月 4 日至 6 月 30 日的資料重建，八月榜單則用到 7 月 31 日（UTC）。每月取每位回訪者的首次瀏覽。首看時點能辨認出單一商品，且在月底前觀察到相隔不超過 30 分鐘的下一次瀏覽，才計入比較。兩種首頁逐人比較，第二步都用訪客實際首看的商品查同一套商品頁推薦。

| 換首頁榜單，兩步都看前十名 | 七月 | 八月 |
| --- | ---: | ---: |
| 可核對兩步的人數／當月回訪者 | 5,110／21,406（23.87%） | 5,045／22,766（22.16%） |
| 原熱門首頁與商品頁都猜中 | 7 人（0.14%） | 8 人（0.16%） |
| 共同瀏覽留席首頁與商品頁都猜中 | 220 人（4.31%） | 212 人（4.20%） |
| 換榜新增／失去／淨增 | 217／4／**+213 人** | 206／2／**+204 人** |
| 兩步命中率差（訪客成對 95% 區間，百分點） | +4.17（+3.62 至 +4.72） | +4.04（+3.51 至 +4.58） |

| 固定共同瀏覽留席榜，要求首頁第一名及商品頁前十名都猜中 | 七月 | 八月 |
| --- | ---: | ---: |
| 將上次瀏覽的商品從第十席提到第一席，前移前 → 前移後 | 38 → 119 人 | 29 → 109 人 |
| 前移新增／失去／淨增 | 119／38／**+81 人** | 109／29／**+80 人** |

第十席前移只調整順序。算前十名時，前移前後連續猜中的仍是七月同樣的 220 人、八月同樣的 212 人。要求首頁第一名就猜中時，兩月的兩步命中率都增加約 1.59 個百分點。

單看商品頁這一步，七月猜中 885／5,110 人（17.32%），八月猜中 927／5,045 人（18.37%）。若只看首頁已命中的訪客，原熱門與共同瀏覽兩組在七月分別是 7／23、220／861，八月是 8／30、212／797。兩組分母隨首頁榜單而變。

七月與八月都是開發回測，且七月紀錄參與了八月模型訓練。資料可比對歷史瀏覽順序，缺少首頁曝光與推薦點擊來源。首頁沿用原熱門榜，正式驗收等獨立名冊，九月保留測試繼續封存。[七月核對與重跑方式](docs/PROJECT_PROGRESS.md#july-returning-home-product-journey) · [七月彙總報告](reports/mainline/recommendation_july_returning_home_product_journey_20261130.json) · [八月彙總報告](reports/mainline/recommendation_august_returning_home_product_journey_20261130.json)

<a id="returning-product-page-lists"></a>

### 固定首頁後，商品頁的共同瀏覽榜比純熱門榜多猜中幾人？

回測中的首頁固定為共同瀏覽留席榜，只有上次看的商品排第十時才提到第一。商品頁的純熱門榜依訓練期瀏覽次數取前十件，所有訪客看到同一份排名。共同瀏覽榜優先列出和首看商品有共同瀏覽配對的商品，空位再依人氣補齊。每月兩榜對同一批訪客預測同一次瀏覽。

| 開發回測範圍 | 純熱門命中 | 共同瀏覽命中 | 換榜新增／失去 | 淨增 |
| --- | ---: | ---: | ---: | ---: |
| 七月，只看商品頁（5,110 人） | 20 | 885 | 881／16 | **+865 人** |
| 八月，只看商品頁（5,045 人） | 24 | 927 | 914／11 | **+903 人** |
| 七月，首頁與商品頁前十名都猜中 | 10 | 220 | 219／9 | **+210 人** |
| 八月，首頁與商品頁前十名都猜中 | 9 | 212 | 208／5 | **+203 人** |

單看商品頁，七月新增的 881 人、八月新增的 914 人，猜中下一次瀏覽的商品都有訓練期共同配對。純熱門榜有時會推薦訪客正在看的商品。若略過這件商品再依人氣補滿十席，純熱門榜在七、八月分別猜中 8 人、13 人，換成共同瀏覽榜仍有優勢。

以各月全體可核對兩步的訪客為分母，兩步皆中的比率在七月增加 **4.11 個百分點**（成對 95% 區間 +3.54 至 +4.68），八月增加 **4.02 個百分點**（+3.49 至 +4.56）。若只問「首頁前十名已猜中，接著商品頁也猜中嗎」，七月是 10／861 → 220／861，八月是 9／797 → 212／797。

這是離線瀏覽紀錄比對。公開首頁沿用原熱門榜，正式驗收等獨立名冊，九月保留測試繼續封存。[名冊、計分與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-lists) · [七、八月商品頁成對報告](reports/mainline/recommendation_returning_product_page_lists_20261130.json)

<a id="returning-product-page-misses"></a>

### 商品頁沒猜中下一件，是缺配對還是排得太後面？

七月有 5,110 位回訪者可核對 30 分鐘內的下一次瀏覽，商品頁前十名猜中 885 人。八月 5,045 人中猜中 927 人。下表只計**商品頁沒猜中的人**，每人每月歸入一類。「原商品」指這次回訪時第一眼看的商品。

| 下一個瀏覽時點發生了什麼 | 七月（4,225 人未中） | 八月（4,118 人未中） |
| --- | ---: | ---: |
| 訪客只重看原商品 | 1,650 人（39.05%） | 1,677 人（40.72%） |
| 訪客改看其他商品，訓練期沒有兩件商品的共同瀏覽配對（含首看商品無榜） | 2,149 人（50.86%） | 1,935 人（46.99%） |
| 訪客改看的商品有共同瀏覽配對，但最佳名次在第十名以外 | 426 人（10.08%） | 506 人（12.29%） |

缺配對是兩個月最大的一類。拆開看，七月 297 人、八月 221 人的首看商品在訓練目錄外，商品頁無榜可查。其餘 **1,852 人（占七月未命中 43.83%）與 1,714 人（占八月未命中 41.62%）** 有榜可查，但首看與下一件商品沒有共同瀏覽紀錄。

在有配對但沒進前十的人中，下一件實際落在第 11–20 名的，七月是 146 人，八月是 147 人，分別只占全部未命中的 **3.46% 與 3.57%**。完整名次用各月開始前的訓練資料重建。首頁沿用原榜，正式驗收等獨立名冊，九月保留測試繼續封存。[分類規則、名次分布與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-misses) · [七、八月未命中報告](reports/mainline/recommendation_returning_product_page_misses_20261130.json)

<a id="returning-product-page-indirect-pairs"></a>

### 兩件商品沒被一起看過，能透過第三件找到下一件嗎？

沿用上表的未命中案例，挑出首看與下一件都在訓練目錄、彼此卻沒有直接配對的回訪者。假設訪客先看 A、接著看 C，只要訓練期曾有人一起看過 A 和 B，也曾有人一起看過 B 和 C，就能從 A 把 C 列為間接候選。兩段紀錄可以來自不同訪客。

| 間接配對的結果 | 七月 | 八月 |
| --- | ---: | ---: |
| 符合條件的回訪者 | 1,682 人 | 1,583 人 |
| 實際下一件在間接候選裡（占符合條件者） | **725 人（43.10%）** | **759 人（47.95%）** |
| 實際下一件仍找不到 | 957 人 | 824 人 |
| 找得到下一件的人，每人的候選數中位數 | 3,027 件 | 6,236 件 |

在找得到下一件的人裡，七月只有 7 人、八月只有 2 人的整份候選能放進十席。下方回測比較原榜與只替換第十席的結果。[分類、候選數分布與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-indirect-pairs) · [間接配對報告](reports/mainline/recommendation_returning_product_page_indirect_pairs_20261130.json)

<a id="returning-product-page-indirect-slot"></a>

### 商品頁第十席換成間接配對，實際多猜中幾人？

保留原商品頁前九名，從原榜十件以外選一件間接候選。優先選和首看商品有最多共同中介商品的候選，同數時取訓練期瀏覽次數較多者，再同分取數值編號較小者。沒有合適候選就保留原第十名。七、八月每位能核對兩次瀏覽的回訪者都計入，包括首看商品無榜的人。

| 開發回測 | 實際換席／可計分人數 | 原榜命中 → 換席後命中 | 新增 | 擠掉 | 淨增減 | MRR@10 差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 七月 | 4,031／5,110 | 885 → 890 | 22 | 17 | **+5** | +0.000098 |
| 八月 | 4,148／5,045 | 927 → 914 | 13 | 26 | **−13** | −0.000258 |

原第十名有直接共同瀏覽配對時，七月新增 8 人、擠掉 17 人，八月新增 9 人、擠掉 26 人。原第十名由熱門榜補位時，七月新增 14 人、八月新增 4 人，兩月都沒有擠掉原有命中。這個差異促成了下方的回測。[逐月計分與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-indirect-slot) · [第十席成對回測報告](reports/mainline/recommendation_returning_product_page_indirect_slot_20261130.json)

<a id="returning-product-page-indirect-fill-slot"></a>

### 只換熱門補位的第十席，能保住原有命中嗎？

用同一批回訪者比較三張商品榜。原榜先列共同瀏覽商品，再用熱門商品補滿。上一版只要有間接候選就換第十名。這一版保留有直接共同瀏覽紀錄的第十名，只有原第十名來自熱門補位時才用同一件間接候選替換。三榜的前九名完全相同。

| 開發回測 | 只換熱門補位的實換人數／可計分人數 | 原榜命中 | 不分來源換席命中 | 只換熱門補位命中 | 對原榜新增／擠掉 | 對原榜 MRR@10 差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 七月 | 998／5,110 | 885 | 890 | **899** | 14／0 | +0.000274 |
| 八月 | 846／5,045 | 927 | 914 | **931** | 4／0 | +0.000079 |

相對於不分來源換席，七月保住上一版擠掉的 17 人，也放棄上一版獨有的 8 人，淨多猜中 9 人。八月保住 26 人、放棄 9 人，淨多猜中 17 人。**只換熱門補位值得保留為候選。** 這條規則來自先前看過的同一批七、八月紀錄。商品頁沿用原榜，正式採用等獨立名冊驗收。[逐月得失與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-indirect-fill-slot) · [三榜成對回測報告](reports/mainline/recommendation_returning_product_page_indirect_fill_slot_20261130.json)

<a id="returning-product-page-fill-gain-concentration"></a>

### 只換熱門補位後，新增命中集中在哪些商品？

從完整回訪名冊挑出原榜前十名沒猜中、換入第十席的商品卻正好是訪客下一件瀏覽商品的人。下表的占比以這些新增命中為分母，每位訪客每月只計一次。

| 開發回測 | 新增命中 | 不同的下一件商品 | 每件占比 | 任選三件合計占比 |
| --- | ---: | ---: | ---: | ---: |
| 七月 | 14 次 | 14 件 | 1／14（7.14%） | 3／14（21.43%） |
| 八月 | 4 次 | 4 件 | 1／4（25.00%） | 3／4（75.00%） |
| 兩月合計 | 18 次 | 18 件 | 1／18（5.56%） | 3／18（16.67%） |

**新增命中分散在 18 件商品，每件只猜中一次，跨月也沒有重複。** 這些訪客首看的商品同樣有 18 件，沒有重複的「首看 → 下一件」配對。八月任選三件就占 75%，因為當月只有四次新增、四件各一次。商品頁先沿用原榜，正式採用仍等獨立名冊驗收。[逐月分布與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-fill-gain-concentration) · [匿名商品彙總](reports/mainline/recommendation_returning_product_page_fill_gain_concentration_20261130.json)

<a id="returning-product-page-fill-selection-distribution"></a>

### 第十席實際換入哪些商品，最常入選的猜中了幾次？

這次看七月 998 次、八月 846 次實際換席，連同沒有猜中的商品一起計算。「入選」指開發回測把商品排進第十席，「命中」指訪客接著瀏覽的商品包含它。逐件明細按兩月合計入選次數排序，可直接在 GitHub 查看。[七月、八月與合計的逐件表](reports/mainline/recommendation_returning_product_page_fill_selection_items_20261130.csv)

| 開發回測 | 換席次數 | 不同換入商品 | 換入商品命中（占換席） | 最常入選的十件占換席 | 入選至少兩次、一次都沒中的商品 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 七月 | 998 | 680 件 | 14（1.40%） | 121（12.12%） | 135 件 |
| 八月 | 846 | 601 件 | 4（0.47%） | 123（14.54%） | 97 件 |
| 兩月合計 | 1,844 | 1,164 件 | 18（0.98%） | 223（12.09%） | 246 件 |

**兩月最常入選的三件商品都沒命中。** S287 在七月入選 29 次、八月 38 次，共 67 次。其次是 S012（35 次）與 S065（21 次）。合計有 246 件商品入選至少兩次卻從未命中，占去 893 次換席（48.43%）。[統計口徑、分布與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-fill-selection-distribution) · [彙總報告](reports/mainline/recommendation_returning_product_page_fill_selection_distribution_20261130.json)

<a id="returning-product-page-fill-top-three-decisions"></a>

### S287、S012、S065 為什麼反覆排到第十席？

**七、八月合計，三件商品有 110 次（89.43%）是在共同中介商品數並列第一時，靠訓練期瀏覽量拿到第十席。** 剩下 13 次由中介數單獨領先。每次都有其他候選，沒有一次需要用商品編號打破平手。這裡的「中介商品」指在月初前的共同瀏覽紀錄裡，同時和首看商品、候選商品都有直接配對的商品。

| 換入商品 | 入選次數 | 不同首看商品 | 中介數單獨領先 | 同分後靠瀏覽量勝出 | 猜中下一件 |
| --- | ---: | ---: | ---: | ---: | ---: |
| S287 | 67 | 57 | 9 | 58 | 0 |
| S012 | 35 | 34 | 2 | 33 | 0 |
| S065 | 21 | 20 | 2 | 19 | 0 |
| 合計（首看商品去重） | **123** | **110** | **13** | **110** | **0** |

同一組「首看商品 → 換入商品」最多只出現 3 次。熱門度能在許多不同的商品頁把同一件候選推到第十席。例如八月首看 R073 時，1,549 件候選都只有 1 件共同中介。S012 憑訓練期的 1,002 次瀏覽勝出，這位訪客接著看了別件商品。

目前商品頁沿用原榜。[逐月結果與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-page-fill-top-three-decisions) · [匿名首看商品與決勝明細](reports/mainline/recommendation_returning_product_page_fill_top_three_routes_20261201.csv)

<a id="returning-product-fill-decision-outcomes"></a>

### 全部換席裡，熱門度決勝有猜中嗎？

**有。七、八月共 1,844 次換席，其中 1,433 次由熱門度決勝，帶來 18 次新增命中的一半。** 這組每次換席的命中率為 0.63%，七月新增 8 次、八月 1 次。若遇到這類平手就保留原本的熱門補位，兩月合計會少掉 9 次新增。

| 第十席怎麼決定 | 換席次數 | 七月新增 | 八月新增 | 兩月新增／換席 |
| --- | ---: | ---: | ---: | ---: |
| 只有一件合格候選 | 47 | 2 | 1 | 6.38% |
| 共同中介商品數單獨領先 | 343 | 4 | 2 | 1.75% |
| 中介數打平，由瀏覽量決勝 | 1,433 | 8 | 1 | 0.63% |
| 中介數與瀏覽量皆平手，由商品編號決勝 | 21 | 0 | 0 | 0.00% |
| **合計** | **1,844** | **14** | **4** | **0.98%** |

四組都沒有擠掉原有命中。三件最常換入的商品雖然都沒猜中，其他商品仍從熱門度決勝得到新增命中。[逐月分母與重跑方式](docs/PROJECT_PROGRESS.md#returning-product-fill-decision-outcomes) · [完整數字](reports/mainline/recommendation_returning_product_page_fill_decision_outcomes_20261201.json)

<a id="june-product-fill-replication"></a>

### 商品頁只換熱門補位的第十席，在六月也有用嗎？

**六月 3,628 位可觀察兩步瀏覽的回訪者中，實際換了 763 席，從命中 565 人提高到 576 人。** 新增 11 人、擠掉 0 人，命中率差為 +0.303 個百分點，成對 95% 區間為 +0.138 至 +0.496 個百分點。前九名相同，MRR@10 從 0.084363 升到 0.084666。

| 開發月 | 可評分回訪者 | 實際換席 | 原榜命中 → 候選命中 | 新增／擠掉 |
| --- | ---: | ---: | ---: | ---: |
| 六月 | 3,628 | 763 | 565 → 576 | 11／0 |
| 七月 | 5,110 | 998 | 885 → 899 | 14／0 |
| 八月 | 5,045 | 846 | 927 → 931 | 4／0 |

三個月都多猜中幾人，增幅以八月最小。六月只用五月資料產榜，但六月紀錄也曾用於七、八月的訓練。這是回溯性開發複驗，商品頁預設仍用原榜，換榜等獨立名冊。[六月訓練、名冊與核對方式](docs/PROJECT_PROGRESS.md#june-product-fill-replication) · [逐名次彙總](reports/mainline/recommendation_june_returning_product_page_fill_slot_20261201.json)

<a id="cold-product-category"></a>

### 首看商品沒有瀏覽訓練紀錄，知道類別能推薦什麼？

在七、八月回訪者的兩步瀏覽回測裡，原商品頁共同瀏覽榜有 410 與 329 人查不到榜。用全站熱門補位可以全數列出十件，但兩月都是 0 人命中。改用查詢之前已公布的商品類別，先排訓練期的同類熱門，再用全站熱門補滿，分別新增 **23 人與 11 人**。34 次命中都出自同類推薦席位。

| 開發月 | 原榜為空 | 查詢時已知類別 | 能列同類商品 | 同類優先命中率 | 相對全站熱門的成對 95% 區間 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 七月 | 410 人 | 333 | 330 | 23／410（5.61%） | +3.66 至 +8.05 個百分點 |
| 八月 | 329 人 | 249 | 245 | 11／329（3.34%） | +1.52 至 +5.47 個百分點 |

未取得類別、重看原商品及下一件不在訓練目錄的查詢都計入分母。這裡的類別來自歷史快照，無法證明即時庫存或線上點擊效果。這次先驗回訪者首看，接著要看更廣的商品頁瀏覽是否有同樣改善。[類別時點與逐人對照](docs/PROJECT_PROGRESS.md#cold-product-category) · [匿名彙總](reports/mainline/recommendation_cold_product_categories_20261201.json)

<a id="single-product-next-view"></a>

### 把範圍擴到所有單件商品頁，現行榜的基準是多少？

這次納入同一訪客當月每個可辨認單件商品、且在 30 分鐘內觀察得到下一次瀏覽的時點。現行共同瀏覽榜只根據當下這件商品排名。兩榜使用相同訓練目錄，對冷商品都不出榜，但仍保留這些查詢計分。

| 開發月 | 可評商品頁／不同訪客 | 兩榜有出榜 | 純熱門 → 共同瀏覽命中 | 共同瀏覽淨增／命中率差的 95% 區間 |
| --- | ---: | ---: | ---: | ---: |
| 七月 | 229,186／78,127 | 205,943 | 710 → 35,705 | +34,995／+14.81 至 +15.72 個百分點 |
| 八月 | 166,841／62,231 | 154,863 | 692 → 28,845 | +28,153／+16.36 至 +17.40 個百分點 |

已核對八月封存的 166,897 筆開發查詢，其中 56 筆當下同時瀏覽多件，無法指定為單一商品頁。舊版研究利用整段瀏覽歷史，這裡採商品頁實際拿得到的單件輸入。七、八月還各有 23,243 與 11,978 筆冷商品查詢可以檢驗類別補位。[名冊、排名與重跑方式](docs/PROJECT_PROGRESS.md#single-product-next-view) · [完整基準報告](reports/mainline/recommendation_single_product_next_view_20261201.json)

<a id="single-product-category-fill"></a>

### 商品頁用同類熱門補位，實際多猜中多少次？

**七月全體 229,186 筆單件商品查詢，原共同瀏覽榜命中 35,705 筆，加入同類補位後命中 39,321 筆，淨增 3,616。八月從 28,845 增至 30,790，淨增 1,945。** 冷商品原本沒有榜；暖商品保留所有直接共同瀏覽席位，只調整原先要靠熱門榜補位的位置。

| 開發月與對照 | 查詢數 | 同類補位新增／失去 | 淨增 | 組內命中率差的 95% 區間 |
| --- | ---: | ---: | ---: | ---: |
| 七月冷商品，同類優先 vs 全站熱門 | 23,243 | 856／2 | +854 | +3.28 至 +4.05 個百分點 |
| 八月冷商品，同類優先 vs 全站熱門 | 11,978 | 397／4 | +393 | +2.68 至 +3.88 個百分點 |
| 七月暖商品，同類補位 vs 原共同瀏覽榜 | 205,943 | 2,757／9 | +2,748 | +1.27 至 +1.40 個百分點 |
| 八月暖商品，同類補位 vs 原共同瀏覽榜 | 154,863 | 1,553／7 | +1,546 | +0.94 至 +1.06 個百分點 |

冷組兩種補位都有十席，表中的差來自排序。暖組的原榜也已有十席，少數原本靠熱門補位猜中的查詢會失去命中。兩月都是開發回測，現行商品推薦仍沿用原榜。[四種政策的命中、覆蓋與 MRR](docs/PROJECT_PROGRESS.md#single-product-category-fill) · [開發報告](reports/mainline/recommendation_single_product_category_fill_20261201.json)

本機商品查詢頁可點「比較這件商品的同類補位候選」，自選八月 UTC 瀏覽時間，並排查看基準和同類候選的十席及推薦依據。也可直接輸入訓練期沒有瀏覽的商品編號，觀察有類別和缺少類別時的補位差異。研究頁與預設查詢共用同一個本機服務。[開啟本機研究查詢](http://127.0.0.1:8765/category-preview) · [服務啟動方式](#開啟商品推薦網頁) · [輸入與核對方式](docs/PROJECT_PROGRESS.md#local-category-preview)

用來計分的名冊、來源與冷暖分組已固定。若讓基準也對所有冷商品補滿熱門十件，全體每筆都有十席可比，同類優先在六月淨增 4,230 筆、七月 3,602 筆、八月 1,939 筆。八月命中率差的訪客成對 95% 區間為 +1.100～+1.232 個百分點。這個場景的商業採用門檻仍待確認。[凍結規則與重跑入口](docs/PRODUCT_PAGE_CATEGORY_DEVELOPMENT.md) · [三個月成對計分報告](reports/mainline/recommendation_product_page_category_scoring_development_20261201.json)

重算 95% 區間時，現在用相同的訪客抽樣順序分別取出查詢數及命中差。八月 62,231 位訪客的核心重抽由 5.40 秒降為 1.27 秒；另一項 287,437 位訪客的首頁完整核對由 111.43 秒降為 88.97 秒。兩份真實名冊的 2,000 次抽樣結果及原有區間都逐一相符。[三輪交錯測量與結果指紋](reports/mainline/recommendation_visitor_bootstrap_benchmark_20261201.json)

如果讓每位訪客的意見占相同比重，同類補位的平均命中率仍高於原榜。六月、七月、八月分別高 **2.56、2.19、1.62 個百分點**。八月有 1,771 人的個人命中率上升、5 人下降、60,455 人持平。即使扣除查詢最頻繁的約 1% 訪客，其餘人仍合計多猜中 1,785 次。[三個月分母、成對區間及重度訪客分布](docs/PRODUCT_PAGE_CATEGORY_DEVELOPMENT.md#visitor-equal-gains)

補位也改變哪些商品能排進榜內。八月同一批 166,841 次查詢，兩榜的直接共同瀏覽席完全一致。改用同類商品補位後，曾出榜商品從 45,337 種增到 47,783 種，最常出現的十件合計占席從 23.77% 降到 6.31%。這裡計算歷史查詢產生的榜單，實際送達訪客的曝光數仍未知。[三個月的商品覆蓋與集中程度](docs/PRODUCT_PAGE_CATEGORY_DEVELOPMENT.md#catalog-coverage)

商品屬性的 `available` 來自每週快照，相同的連續版本會合併。八月 4,632 筆購買商品事件中，352 筆（7.60%）發生在該商品最近一次紀錄為 0 之後，涉及 246 位訪客、289 件商品。這個欄位適合用來研究歷史狀態；要在前台判斷能否下單，仍需要當時可查的庫存資料。[六月至八月的加購與購買核對](docs/PRODUCT_PAGE_CATEGORY_DEVELOPMENT.md#historical-commerce-availability)

若直接刪除最後一次記為 0 的推薦商品、保留未知且不補空席，八月同類補位榜的命中從 30,790 降為 26,918；166,841 筆查詢中僅 14,732 筆仍有完整十席。流失主要出在原先會命中的直接共同瀏覽席。商品頁繼續沿用現行榜單。[兩張榜逐月對照與每席來源](docs/PRODUCT_PAGE_CATEGORY_DEVELOPMENT.md#historical-seat-availability)

商品類別多久更新一次，也會影響結果。把查詢商品的類別固定在月初，其餘排名規則相同，六月、七月、八月分別少猜中 317、14、79 次。單看冷商品，三個月都以查詢前已知的最新類別較準。[月初快照與當時類別的成對比較](docs/PROJECT_PROGRESS.md#monthly-category-snapshot)

若改成每天 UTC 零點更新，與查詢當下的完整十席相同率分別為 **99.765%、99.967%、99.941%**。月初版本原本漏掉的 328、49、126 筆，日版實際救回 300、49、123 筆。六月仍比逐次讀取少猜中 28 筆。[逐月救回、覆蓋與快取資料](docs/PROJECT_PROGRESS.md#daily-category-snapshot)

<a id="returning-home-acceptance"></a>

### 回訪者首頁什麼時候才換榜？

**只有在獨立名冊上同時通過以下三項門檻，回訪者首頁才採用「共同瀏覽優先、熱門補滿＋留席」。** 正式比較的基準是「純熱門榜＋留席」。兩榜都在上次看的商品缺席時才換掉第十名。現在公開首頁仍顯示原熱門瀏覽榜。

| 候選相對基準的改善 | 獨立名冊的換榜門檻 | 七月開發結果 | 八月開發結果 |
| --- | --- | ---: | ---: |
| 前十名命中率差 | **≥ +2.00 個百分點**，即每千人至少淨多命中 20 人 | +3.233 個百分點 | +3.053 個百分點 |
| 命中率差的成對 95% 區間 | **下限 > 0 個百分點** | +2.980 至 +3.471 | +2.824 至 +3.299 |
| 平均倒數排名差（MRR@10） | **≥ +0.010** | +0.01809 | +0.01607 |

獨立名冊到位後，先固定評分窗，沿用八月回測的訓練快照。每位窗前已有行為、窗內有瀏覽的回訪者計一次。依窗前最後看的商品排出兩榜，再對照該人窗內首次瀏覽當下的全部商品。窗前只有加購或購買的人，兩榜都給原熱門榜。只有候選命中算新增，只有基準命中算失去，兩者相減就是淨增。命中率差與 MRR@10 都用全體可計分回訪者作分母。95% 區間按訪客成對重抽樣 2,000 次，三項一律用未四捨五入的值判斷。

命中率差與 MRR@10 兩項門檻，分別要求保留較弱月份（八月）約 66% 與 62% 的改善。七、八月的開發結果都達到三個數值，正式名冊尚未到位，目前記為**待驗**。獨立驗收若有任一項未達，首頁仍沿用原榜。九月保留測試繼續封存。[完整換榜規則與計分步驟](docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md) · [七、八月回測對照](#july-returning-home-paired-slots)

<a id="returning-home-score"></a>

### 換榜計分入口如何判定剛好達標？

同一個逐人計分入口重算了七月 **21,406 人**和八月 **22,766 人**。兩榜各自命中幾人、每人的最佳命中名次、MRR@10 和成對 95% 區間都與原報告相符。七月淨多命中 **692 人**、八月 **695 人**，兩次開發回測的三項門檻均通過。

| 合成名冊 | 純熱門 → 共同瀏覽命中 | 命中率差（百分點） | 成對 95% 下限（百分點） | MRR@10 差 | 計分結果 |
| --- | ---: | ---: | ---: | ---: | --- |
| 500 人，命中率差剛好達標 | 100 → 110 | **+2.00000** | +0.80000 | +0.02000 | 三項通過 |
| 增加 1 位兩榜皆未命中者 | 100 → 110 | +1.99601 | +0.79840 | +0.01996 | 命中率差未達 |
| 500 人，MRR@10 差剛好達標 | 100 → 120 | +4.00000 | +2.40000 | **+0.01000** | 三項通過 |
| 增加 1 位兩榜皆未命中者 | 100 → 120 | +3.99202 | +2.39521 | +0.00998 | MRR@10 差未達 |
| 40 人，區間下限剛好為零 | 10 → 11 | +2.50000 | **0** | +0.02500 | 區間未通過 |

最後一例雖然淨多猜中 1 人，命中率差和 MRR@10 差也都超過最低要求，但重抽樣的區間下限為零，因此判定沿用原榜。以上只使用開發與合成名冊，正式評分人數為 **0**。首頁沿用原熱門榜，九月保留測試繼續封存。[重跑開發與合成核對](docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md#verify-returning-home) · [獨立名冊格式與執行指令](docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md#score-returning-home-packet) · [完整核對報告](reports/mainline/recommendation_returning_home_acceptance_development_20261127.json)

<a id="august-paired-results"></a>

## 八月推薦成對結果

![2015 年 8 月開發驗證。瀏覽 C1 留一席命中 69,391 次，K1 近鄰命中 77,692 次，淨增 8,301 次，命中率差的 95% 區間為 +4.618 至 +5.312 個百分點。加購由只補空榜的 126 次增至補滿十席的 130 次，淨增 4 次，區間 +0.022 至 +0.200 個百分點。購買由只補空榜的 109 次增至補滿十席的 113 次，淨增 4 次，區間 +0.062 至 +0.562 個百分點。正式驗收待獨立名冊，九月保留測試繼續封存。](docs/images/recommendation-default-paired-august.png)

圖表改繪自 Roman Zykov／Retailrocket 的資料，區間按訪客抽樣 2,000 次估計。[八月成對報告](reports/mainline/recommendation_default_paired_august_20261123.json) · [瀏覽失誤分析](#august-browse-miss-analysis) · [K1 留一席對照圖](#k1-recency-replay) · [正式採用門檻](#recommendation-default-acceptance) · [資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖表授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

## 推薦回放｜兩張榜單各猜中幾次？

在 2015 年 8 月的 **166,897 次開發驗證查詢**中，每次都推薦十件商品。熱門榜猜中 **698 次（0.42%）**，依商品共同瀏覽紀錄排序的共現模型猜中 **30,072 次（18.02%）**。共現模型淨多猜中 **29,374 次**。最常見的結果仍是兩份榜單都沒猜中，占 **81.78%**。

![推薦回放實際畫面。四個案例按鈕列出次數與占比，其中只有共現模型命中占 17.81%，兩者皆未命中占 81.78%。](docs/images/recommendation-replay.jpg)

回放把兩份榜單與訪客實際接著看的商品並排。只要前十名包含下一步瀏覽的任一件商品，這次查詢就算命中一次。下表最後一欄是各類別在封存檔中的第一筆案例。

| 前十名命中結果 | 查詢次數 | 占全部查詢 | 該類第一筆案例 |
| --- | ---: | ---: | --- |
| 只有共現模型命中 | 29,718 | 17.81% | 下一件商品在共現榜第 5 名 |
| 只有熱門榜命中 | 344 | 0.21% | 下一件商品在熱門榜第 5 名 |
| 兩者皆命中 | 354 | 0.21% | 熱門榜第 6 名，共現模型第 2 名 |
| 兩者皆未命中 | 136,481 | 81.78% | 共現模型的十個名額全由熱門商品補足 |

**模型何時猜不中？** 兩種方法都用 2015 年 8 月以前的瀏覽紀錄訓練。8 月有 11,943 次查詢，模型對訪客下一步實際瀏覽的所有商品都缺乏訓練資料支持，兩張榜單在這批查詢都零命中。9 月的預留回溯測試仍鎖定，上線後對購買率與營收的影響也仍待驗證。[開發驗證與限制](docs/STAGE10_RETAILROCKET_C1_P0_RESEARCH_HANDOFF_V1.md) · [四筆回放案例的核對紀錄](docs/PROJECT_PROGRESS.md#2026-11-19-推薦回放)

### 留一席給最近看過的商品，有多少幫助？

在同一批 **166,897 次開發查詢**中，保留原共現榜前九名，只在最近看過且可推薦的商品還沒上榜時替換第十名。結果有 **40,238 次新增命中，919 次失去原有命中，淨多猜中 39,319 次**。

| 全部開發查詢 | 原共現榜 | 最近商品留一席 | 差異 |
| --- | ---: | ---: | ---: |
| 前十名至少猜中一件的查詢 | 30,072 | 69,391 | +39,319 |
| 前十名命中率 | 18.02% | 41.58% | +23.56 個百分點 |
| 考慮命中名次的平均分數（NDCG@10，愈高愈好） | 0.106401 | 0.174500 | +0.068100 |

「最近」以同一次瀏覽截至查詢當下的紀錄為準。只有在查詢前已出現在目錄的商品才可選，同毫秒有多件合格時取數值編號最小的一件。選中的商品已在前十、或找不到合格商品時保留原榜。實際替換了 151,080 次。

#### 換掉第十名的兩個案例

兩張圖各取該類第一筆實際回放。每張圖內，A 是原第十名，B 是換入的最近商品；兩圖的代號分別對應各自案例的商品。

![新增命中案例。原第十名是 A，換入 B 後，訪客接著看 B。原榜未命中，換後命中。](docs/images/recency-slot-gain.png)

![擠掉原有命中案例。原第十名是 A，換入 B 後，訪客接著看 A。原榜命中，換後未命中。](docs/images/recency-slot-loss.png)

瀏覽資料來自 Roman Zykov／Retailrocket 的 *Retailrocket recommender system dataset* v2（CC BY-NC-SA 4.0）。本頁截圖呈現回放統計，兩張案例圖將商品編號改為圖內代號。[資料來源與授權紀錄](docs/STAGE8_RETAILROCKET_SOURCE_AND_CONTRACT_V1.md#來源版本與授權)

本機互動版可切換案例，查看原商品編號與當時的瀏覽紀錄。[本機新增命中案例](http://127.0.0.1:8765/replay?case=recency_gained) · [本機擠掉原有命中案例](http://127.0.0.1:8765/replay?case=recency_lost)

### 找到看過相似商品的訪客，能猜得更準嗎？

K1 從訓練資料找出最多 500 段看過相似商品的瀏覽紀錄，再依相似程度替商品投票。在同一批八月開發查詢中，K1 的前十名猜中 **77,692 次**，比原共現榜淨多 **47,620 次**。

| 推薦方式 | 前十名命中次數 | 命中率 | 平均排名分數 NDCG@10 |
| --- | ---: | ---: | ---: |
| 原共現榜 C1（主要對照） | 30,072 | 18.02% | 0.106401 |
| 共現榜留一席給最近商品（同月參照） | 69,391 | 41.58% | 0.174500 |
| 近鄰推薦 K1 | **77,692** | **46.55%** | **0.351510** |

有 **51,850 次只有 K1 猜中**，也有 **4,230 次只有 C1 猜中**。命中商品排得愈前面，NDCG@10 給的分數愈高。K1 相對 C1 平均多 **0.245110**，按訪客配對抽樣的 95% 區間為 **[0.236805, 0.253356]**。仍有 89,205 次 K1 前十名沒有猜中，包含 11,943 次下一步商品全部缺乏訓練支持的查詢。九月保留測試與上線成效仍待驗證。[全量驗算方法](docs/STAGE12_K1_AUGUST_READBACK_20261119.md) · [八月結果與限制](reports/stage12/k1_august_readback_20261119.json)

#### K1 與 C1 的兩個回放案例

兩張圖各取八月開發查詢中該類的第一筆。**先找商品 A**，它是這位訪客實際接著看的商品，再看 A 出現在哪一榜、第幾名。同一張圖的兩欄共用商品代號，下一張圖另行編碼。

![只有 K1 命中。訪客接著看商品 A，排在 K1 第 3 名。由第 1 至第 10 名，K1 依序為 F、D、A、B、J、C、E、L、H、G，C1 依序為 J、B、L、G、C、H、E、M、I、K。](docs/images/k1-only-replay.png)

![只有 C1 命中。訪客接著看商品 A，排在 C1 第 5 名。由第 1 至第 10 名，K1 依序為 F、J、I、K、M、L、G、E、C、B，C1 依序為 I、J、M、G、A、D、K、N、L、H。](docs/images/c1-only-replay.png)

圖卡改繪自 Roman Zykov／Retailrocket 的歷史瀏覽資料，商品編號已替換為圖內代號。下表連到可查看原商品編號的本機互動回放。[資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖卡授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 開啟本機回放 | 占全部 166,897 筆開發查詢 | 這一例的實際結果 |
| --- | ---: | --- |
| [只有 K1 命中](http://127.0.0.1:8765/replay?case=k1_vs_c1_k1_only) | 51,850 次（31.07%） | 下一件商品在 K1 第 3 名，C1 前十名未命中。 |
| [只有 C1 命中](http://127.0.0.1:8765/replay?case=k1_vs_c1_c1_only) | 4,230 次（2.53%） | 下一件商品在 C1 第 5 名，K1 前十名未命中。 |

<a id="cart-august-results"></a>

## 其他人也加入購物車，能猜中下一件嗎？

訪客剛把一件商品加入購物車，接著還會加什麼？用 Retailrocket **2015 年 8 月的加購紀錄**做開發驗證。共同加購榜只列出訓練期內至少有兩位不同訪客曾在同一段購物活動中一起加購的商品，最多十件。熱門加購榜則按訓練期的加購次數排名。兩榜都排除訪客剛加的那件商品。

| 八月實際結果 | 共同加購榜 | 熱門加購榜 |
| --- | ---: | ---: |
| 全部 14,725 次加購機會中，能推薦至少一件 | 1,839 次（12.49%） | 14,725 次（100%） |
| 全部 14,725 次中，能列滿十件 | 255 次（1.73%） | 14,725 次（100%） |
| 可驗證下一步的 4,266 次中，能推薦至少一件 | 597 次（13.99%） | 4,266 次（100%） |
| 同樣 4,266 次中，前十名猜中下一步加購 | **110 次（2.58%）** | **30 次（0.70%）** |

只有共同加購榜猜中的有 100 次，只有熱門榜猜中的有 20 次，因此共同加購榜**淨多猜中 80 次**。只看共同加購榜能推薦、也有下一步可核對的 597 次，它猜中 110 次，熱門榜在同一批猜中 14 次。全部加購機會中有 **12,886 次**找不到合格配對。

資料沒有購物車編號，以同一訪客相鄰活動間隔不超過 30 分鐘界定購物階段。當段沒有下一個加購時點的 9,449 次，以及下一個時點只重加原商品的 1,010 次，都計入覆蓋率。命中率只用能觀察到下一步加了其他商品的 4,266 次，空榜也算未命中。這是八月歷史行為的結果，九月保留測試仍鎖定，實際展示能否帶來更多加購仍待驗證。[驗證方法與重跑方式](docs/PROJECT_PROGRESS.md#cart-august-validation) · [八月聚合報告](reports/stage13/retailrocket_cart_next_add_201508.json)

<a id="cart-popular-fill-results"></a>

### 共同加購優先，熱門加購補滿十席

保留共同加購榜每件商品的原名次，再依訓練期熱門加購榜的順序，跳過已列出的商品，把空位補滿。同一批 **4,266 次**八月開發查詢的結果如下。

| 推薦方式 | 前十名命中 | 第 1 名命中 | MRR@10 |
| --- | ---: | ---: | ---: |
| 原共同加購榜 | 110 次（2.58%） | 47 次 | 0.015784 |
| 原熱門加購榜 | 30 次（0.70%） | 14 次 | 0.004506 |
| 只在共同加購榜全空時改用熱門榜 | 126 次（2.95%） | 50 次 | 0.017450 |
| **保留共同加購，再用熱門補滿** | **130 次（3.05%）** | **50 次** | **0.017849** |

補滿後，原共同加購榜的 **110 次命中都保留原名次**，另增加 **20 次**。其中 16 次來自空榜，4 次來自原本只列出部分商品的榜單。這 4 次的首次命中分別有 3 次在第 2 名、1 次在第 5 名。MRR@10 讓前面名次的命中得分更高，並將未命中計為零。

14,725 次加購機會都能列滿十件，其中 12,886 次（87.51%）會全部使用熱門商品。八月補位驗證有逐席記錄來源，九月保留測試繼續封存。[補位方法與逐名次統計](docs/PROJECT_PROGRESS.md#cart-popular-fill) · [八月補位報告](reports/stage13/retailrocket_cart_popular_fill_201508.json)

<a id="cart-fill-replay-cards"></a>

#### 空榜與短榜的補位對照

兩張圖各取該類在八月驗證順序中的第一筆。每張圖以 **A** 代表訪客剛加的商品，以 **B** 代表實際接著加的商品。左欄是補位前，右欄是補位後。每個有商品的席位都標示來源，次數與占比以 **20 次新增命中**為分母。

![空榜補位命中。訪客剛加商品 A，接著加商品 B。補位前，十席全空。補位後由第 1 至第 10 名依序為 C、D、B、E、F、G、H、I、J、K，十席全是熱門補位，第 3 名命中。](docs/images/cart-fill-empty-replay.png)

![短榜補位命中。訪客剛加商品 A，接著加商品 B。補位前僅第 1 名有共同加購商品 C。補位後保留第 1 名，第 2 至第 10 名依序補入 B、D、E、F、G、H、I、J、K，均為熱門補位，第 2 名命中。](docs/images/cart-fill-short-replay.png)

圖卡改繪自 Roman Zykov／Retailrocket 的歷史加購資料。可從下表開啟本機互動回放，查看原商品編號。[資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖卡授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 本機補位回放 | 占新增命中 | 這一筆的變化 |
| --- | ---: | --- |
| [空榜補位命中](http://127.0.0.1:8765/replay?case=cart_fill_empty) | 16 次（80%） | 原榜為空，補入 10 件熱門商品後，第 3 名猜中實際下一件。 |
| [短榜補位命中](http://127.0.0.1:8765/replay?case=cart_fill_short) | 4 次（20%） | 原本只列 1 件。保留第 1 名、補入 9 件後，第 2 名猜中實際下一件。 |

<a id="cart-replay-cards"></a>

### 回放兩次實際加購

兩張圖各取原共同加購榜在八月驗證順序中的第一筆命中或未命中。每張圖把訪客剛加的商品標為 **A**，實際接著加的商品標為 **B**。同一張圖的兩欄共用代號，每張圖各自編碼。次數與占比都以**兩榜有推薦、且能核對下一步的 597 次**為分母。

![共同加購榜命中。訪客剛加商品 A，接著加商品 B。共同加購榜由第 1 至第 10 名依序為 C、B、D、E、F、G、H、I、J、K，第 2 名命中。熱門加購榜依序為 L、M、K、N、O、P、Q、R、S、T，未命中。](docs/images/cart-hit-replay.png)

![共同加購榜未命中。訪客剛加商品 A，接著加商品 B。共同加購榜只列 C、D、E、F、G、H、I 共 7 件，第 8 至 10 名留空。熱門加購榜依序為 J、C、D、K、L、M、N、O、P、Q。兩榜都未命中。](docs/images/cart-miss-replay.png)

圖卡改繪自 Roman Zykov／Retailrocket 的歷史加購資料。由下表開啟本機互動回放，可查看原商品編號。[資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖卡授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 本機互動回放 | 次數與占比 | 在這一筆看到什麼 |
| --- | ---: | --- |
| [共同加購榜命中](http://127.0.0.1:8765/replay?case=cart_hit) | 110 次（18.43%） | 第 3 筆。兩榜各列十件，實際下一件排在共同加購榜第 2 名，熱門榜未命中。 |
| [共同加購榜未命中](http://127.0.0.1:8765/replay?case=cart_miss) | 487 次（81.57%） | 第 1 筆。共同加購榜只列出七件，第 8 至 10 名留空，熱門榜列滿十件。兩榜都沒猜中。 |

<a id="purchase-basket-results"></a>

## 其他人也買了，有多少交易支持？

用八月之前的 Retailrocket 交易事件建榜，把同一匿名訪客、同一交易編號下的不同商品視為一組。共同購買榜只列出至少由兩位不同訪客支持的搭配。熱門購買榜則按商品出現在多少筆訓練交易排序。

| 2015 年 8 月開發驗證 | 共同購買榜 | 熱門購買榜 |
| --- | ---: | ---: |
| 全部 4,613 次商品查詢中（含單件交易），可推薦至少一件 | 191（4.14%） | 4,613（100%） |
| 1,477 次能核對同筆交易其他商品的查詢中，前十名命中 | 33（2.23%） | **94（6.36%）** |
| 只看共同購買榜有商品可推的同一批 118 次，前十名命中 | **33（27.97%）** | 18（15.25%） |

八月 3,660 個交易群組中有 524 個含至少兩件不同商品。共同購買的訊號集中在少數商品。這次以同筆交易的其他商品驗證搭配，實際購買先後與展示後的轉換率仍需另驗。九月保留測試繼續封存。[驗證方法與限制](docs/PROJECT_PROGRESS.md#purchase-basket-validation) · [八月聚合報告](reports/stage13/retailrocket_purchase_basket_201508.json)

<a id="purchase-popular-fill-results"></a>

### 共同購買優先，熱門購買補滿十席

保留共同購買榜的原名次，再按原熱門購買榜的順序，跳過已在榜上的商品，補滿十席。以下比較沿用同一批 **1,477 次**八月開發查詢。

| 推薦方式 | 前十名命中 | 第 1 名命中 | MRR@10 |
| --- | ---: | ---: | ---: |
| 原共同購買榜 | 33 次（2.23%） | 27 次 | 0.020199 |
| 原熱門購買榜 | 94 次（6.36%） | 32 次 | 0.039570 |
| 只在共同購買榜全空時改用熱門榜 | 109 次（7.38%） | 59 次 | 0.054126 |
| **保留共同購買，再用熱門補滿** | **113 次（7.65%）** | **59 次** | **0.055029** |

補滿比原熱門榜多命中 **19 次**，原熱門榜的 94 次命中都保留。其中 14 次首次命中前移、76 次同名次、4 次後移。相較只補空榜，短榜再補滿多命中 **4 次**，首次命中都在第 3 名。全部 4,613 次商品查詢都能列滿十件，其中 4,422 次（95.86%）完全使用熱門商品。[逐筆比對方法與重跑方式](docs/PROJECT_PROGRESS.md#purchase-popular-fill) · [八月補位報告](reports/stage13/retailrocket_purchase_popular_fill_201508.json)

<a id="purchase-fill-replay-cards"></a>

#### 購買補位的兩筆三榜回放

圖中並排比較原共同購買榜、原熱門購買榜和補位後的十席。八月的「短榜新增命中」和「原熱門榜命中後移」是**同一組 4 筆查詢**，這裡選兩筆不同的交易。兩圖共用商品代號，起點都是 **A**，原熱門榜和補位榜猜中的搭配商品都是 **B**。第一筆同筆買了 B、M、N、O，第二筆只同筆買了 B。

![短榜補位新增命中。同筆交易中，除起點商品 A，還買了 B、M、N、O。原共同購買榜只有第 1 名 C，來源為共同購買，未命中。原熱門購買榜依序為 D、B、E、F、G、H、I、J、K、L，來源全為熱門購買，第 2 名首次命中。補位後依序為 C、D、B、E、F、G、H、I、J、K。第 1 名是共同購買，其餘是熱門補位，第 3 名首次命中。](docs/images/purchase-fill-short-gain-replay.png)

![原熱門榜命中後移。同筆交易中，除起點商品 A，還買了 B。原共同購買榜只有第 1 名 C，來源為共同購買，未命中。原熱門購買榜依序為 D、B、E、F、G、H、I、J、K、L，來源全為熱門購買，第 2 名首次命中。補位後依序為 C、D、B、E、F、G、H、I、J、K。第 1 名是共同購買，其餘是熱門補位，第 3 名首次命中。](docs/images/purchase-fill-popular-later-replay.png)

「短榜新增命中」是相對只補空榜，「原熱門榜命中後移」則相對原熱門購買榜。圖卡改繪自 Roman Zykov／Retailrocket 的交易資料。下表保留本機互動回放，可查看原商品編號。[資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖卡授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 開啟本機回放 | 同筆交易的其他商品 | 原共同購買榜 | 原熱門購買榜 | 補位後 |
| --- | ---: | --- | --- | --- |
| [短榜補位新增命中](http://127.0.0.1:8765/replay?case=purchase_fill_short_gain) | 4 件 | 只列 1 件，未命中 | 第 2 名首次命中 | 第 3 名首次命中 |
| [原熱門榜命中後移](http://127.0.0.1:8765/replay?case=purchase_fill_popular_later) | 1 件 | 只列 1 件，未命中 | 第 2 名首次命中 | 第 3 名首次命中 |

<a id="recommendation-default-acceptance"></a>

## 什麼情況下採用新的預設推薦？

瀏覽、加購、購買各自用相同查詢對照。候選須在 **100% 的查詢列滿十件不同的合格商品**，且第 1 名命中率至少等於基準。MRR@10 以每筆首次命中名次的倒數計分，未命中給零分，愈高表示命中較多或較早。

| 場景 | 候選／主要基準 | 前十名命中率門檻 | MRR@10 門檻 | 八月命中率（基準 → 候選） | 八月增益 95% 區間（百分點） |
| --- | --- | ---: | ---: | ---: | ---: |
| 瀏覽 | 近鄰 K1／共現榜留一席給最近看過的商品 | 比基準至少高 1.00 個百分點 | 比基準至少高 0.010 | 41.58% → 46.55% | +4.618 至 +5.312 |
| 加購 | 共同加購優先，熱門補滿／只補空榜 | 比基準至少高 0.05 個百分點 | 至少等於基準 | 2.95% → 3.05% | +0.022 至 +0.200 |
| 購買 | 共同購買優先，熱門補滿／只補空榜 | 比基準至少高 0.10 個百分點 | 至少等於基準 | 7.38% → 7.65% | +0.062 至 +0.562 |

成對計分入口在八月重現了三組比較。以訪客為單位做 2,000 次抽樣後，三組命中率增益的 95% 區間下限均高於零。加購和購買各多命中四次。這些是已看過的開發資料，正式採用仍須在另一份獲准名冊通過同一套門檻。九月保留測試繼續封存。[八月成對報告](reports/mainline/recommendation_default_paired_august_20261123.json) · [驗收清單與重跑命令](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md) · [完整門檻與原榜比較](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE.md)

<a id="august-browse-miss-analysis"></a>

### 八月瀏覽失誤分析

逐筆核對同一批 166,897 次開發查詢的 K1、原 C1 與 C1 留一席榜單。可推薦指商品首次被瀏覽的時間早於查詢。下一個時點有多件實際瀏覽商品時，只要其中一件符合資格，就計為有可推薦目標。

| 查詢群組 | 拆分結果 | 筆數 | 占該群組 |
| --- | --- | ---: | ---: |
| 只有 C1 留一席榜命中的 6,376 筆 | 原 C1 就命中 | 3,742 | 58.69% |
| 同上 | 靠留一席才命中 | 2,634 | 41.31% |
| K1 與 C1 留一席都未命中的 82,829 筆 | 當時至少有一件目標商品可推薦 | 77,143 | 93.14% |
| 同上 | 當時所有目標商品均未進入可推薦目錄 | 5,686 | 6.86% |

K1 漏掉的查詢中，有 2,635 筆的最近合格商品就是實際目標。原 K1 有 1,242 筆到第十名才首次命中，這是替換第十名時可能擠掉的命中上限。[完整失誤分析報告](reports/mainline/recommendation_browse_miss_analysis_20261123.json)

<a id="august-k1-recency-slot"></a>

### K1 也留一席

用八月全部 166,897 筆查詢比較原 K1 與留一席。保留前九名，最近看過且可推薦的商品尚未上榜才替換第十名，共替換 17,592 筆。

| 方法 | 前十名命中 | 命中率 | MRR@10 |
| --- | ---: | ---: | ---: |
| 原 K1 | 77,692 | 46.55% | 0.31544528 |
| K1 也留一席 | 80,258 | 48.09% | 0.31698276 |

逐筆對照**新增命中 2,635 次、擠掉 69 次，淨增 2,566 次**。命中率增加 1.54 個百分點，MRR@10 增加 0.00153748。前九名逐筆保持原位，兩種方法都命中的查詢也保留原首次命中名次。這是八月開發結果，正式採用仍待獨立名冊，九月保留測試繼續封存。[完整成對結果](reports/mainline/recommendation_k1_recency_slot_20261123.json)

<a id="k1-recency-replay"></a>

#### 補位前後的兩筆回放

兩例各取八月封存名冊中該類的第一筆。公開回放與下方圖卡的商品代號一致，可並排查看補位前後的前十名，以及原本第十名、換入商品與實際下一件。[新增命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/k1-recency/?case=gained) · [擠掉原有命中](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/k1-recency/?case=lost) · [案例核對紀錄](reports/mainline/recommendation_k1_recency_replay_20261123.json)

![新增命中。原 K1 前十名依序為 A、B、C、D、E、F、G、H、I、J。留一席後前九名相同，第十名由 J 換成 K。訪客接著看商品 K，補位後在第十名命中。](docs/images/k1-recency-slot-gain.png)

![擠掉原有命中。原 K1 前十名依序為 L、M、N、O、P、Q、R、S、T、U。留一席後前九名相同，第十名由 U 換成 V。訪客接著看商品 U，原榜第十名命中，補位後未命中。](docs/images/k1-recency-slot-loss.png)

圖卡改繪自 Roman Zykov／Retailrocket 的八月開發案例。下表可點開本機回放。[資料來源](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) · [圖卡授權 CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| 本機案例 | 八月名冊位置 | 原 K1 | K1 留一席後 |
| --- | ---: | --- | --- |
| [新增命中](http://127.0.0.1:8765/replay?case=k1_recency_gained) | 第 149 筆 | 前十名未命中 | 換入商品在第十名命中 |
| [擠掉原有命中](http://127.0.0.1:8765/replay?case=k1_recency_lost) | 第 1,640 筆 | 第十名命中 | 原命中商品被換出 |

<a id="august-personalization-signals"></a>

### 瀏覽查詢有多少能用加購與購買歷史？

同一批 **166,897 筆八月開發查詢**中，**29,549 筆（17.70%）**在查詢前已有同一訪客的加購或購買紀錄，涉及 **3,063 位（4.92%）**匿名訪客。用事件毫秒判斷先後，查詢同一毫秒的行為也排除。每筆查詢只屬一組，訪客會隨歷史改變而出現在不同組。

| 查詢前的行為紀錄 | 查詢數（占比） | 訪客數 | 原 K1 未命中 | K1 留一席未命中 | 有共現配對 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 只有瀏覽 | 137,348（82.30%） | 61,130 | 68,617 | 66,866 | 0 |
| 有加購、沒有購買紀錄 | 13,121（7.86%） | 2,406 | 7,805 | 7,562 | 12,563 |
| 有購買紀錄 | 16,428（9.84%） | 845 | 12,783 | 12,211 | 16,230 |
| **全部** | **166,897（100%）** | **62,235** | **89,205** | **86,639** | **28,793** |

「有共現配對」指先前加購或購買的商品中，至少一件有既有訓練期的共同瀏覽配對。這樣的查詢占全部 **17.25%**，其中 **19,315 筆** K1 留一席未命中，有 **18,698 筆**的實際下一步至少一件在當時可推薦目錄。[盤點聚合報告](reports/mainline/recommendation_august_personalization_signals_20261123.json) · [重跑方式與核對](docs/PROJECT_PROGRESS.md#august-personalization-audit)

<a id="august-personalization-pair"></a>

### 加重加購和購買，能更常猜中下一次瀏覽嗎？

在八月開發查詢中，**瀏覽 1、加購 3、購買 5** 比只用瀏覽**少命中 394 次**。兩版都用同一份 C1 共同瀏覽配對、候選目錄與熱門補位順序。從 2015 年 5 月 3 日起累積同一訪客跨次造訪的紀錄，納入當下已看見的商品，加購與購買則須嚴格早於查詢。每件商品的每種行為只計一次，各類權重相加。

| 八月開發查詢 | 只用瀏覽命中 | 加權後命中 | 新增／擠掉 | MRR@10（原 → 新） |
| --- | ---: | ---: | ---: | ---: |
| 全部 166,897 筆 | 29,413（17.62%） | 29,019（17.39%） | 336／730 | 0.080210 → 0.079010 |
| 其中有可用配對的 28,793 筆 | 2,660（9.24%） | 2,266（7.87%） | 336／730 | 0.038401 → 0.031444 |

有可用配對的查詢中，25,164 筆的前十名商品或順序改變。兩榜都命中的查詢裡，首次命中有 469 筆提前、684 筆後移。用訪客為單位做 2,000 次成對重抽樣，整體命中率差為 **−0.236 個百分點**（95% 區間 −0.294 至 −0.179），有可用配對組為 **−1.368 個百分點**（−1.838 至 −0.995）。這組固定權重在八月的命中率與排名都下降，建議到此收尾。正式驗收待獨立名冊，九月保留測試繼續封存。[成對回測報告](reports/mainline/recommendation_august_personalization_pair_20261124.json) · [重現與抽核](docs/PROJECT_PROGRESS.md#august-personalization-pair-check)

<a id="august-action-ablation"></a>

### 加購和購買各自對下一次瀏覽有多少影響？

沿用上輪全部 166,897 筆八月開發查詢與同一個瀏覽共現模型，分別打開加購權重 3 或購買權重 5。**只加購淨少命中 310 次，只購買淨少 141 次。** 兩版的首次命中排名也都比只用瀏覽差。

| 使用的行為 | 全部查詢前十名命中 | 相對只用瀏覽，新增／失去 | 淨增 | 全部查詢 MRR@10 | 有可用訊號的 28,793 筆中命中 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 只用瀏覽 | 29,413（17.62%） | — | — | 0.080210 | 2,660（9.24%） |
| 瀏覽＋加購 | 29,103（17.44%） | 310／620 | −310 | 0.079220 | 2,350（8.16%） |
| 瀏覽＋購買 | 29,272（17.54%） | 80／221 | −141 | 0.079806 | 2,519（8.75%） |
| 瀏覽＋加購＋購買 | 29,019（17.39%） | 336／730 | −394 | 0.079010 | 2,266（7.87%） |

再看上輪兩種行為一起加權時的 336 次新增命中與 730 次失去命中。同一筆查詢的兩個單獨加權版本，有時會重現同一個結果。

| 哪種加權方式能重現這筆變化 | 新增命中 | 失去命中 |
| --- | ---: | ---: |
| 單獨比較時，僅加購版重現 | 253 | 466 |
| 單獨比較時，僅購買版重現 | 29 | 55 |
| 加購版、購買版各自都重現 | 45 | 152 |
| 只有兩種行為一起加權才出現 | 9 | 57 |

按訪客成對重抽樣 2,000 次，只加購相對只用瀏覽的全體命中率差 95% 區間為 −0.238 至 −0.133 個百分點，只購買為 −0.118 至 −0.053 個百分點。這批資料支持以只用瀏覽作為這項個人化比較的基準。正式驗收待獨立名冊，九月保留測試繼續封存。[完整報告](reports/mainline/recommendation_august_action_ablation_20261124.json) · [重跑與核對方式](docs/PROJECT_PROGRESS.md#august-action-ablation-check)

<a id="development-item-funnel"></a>

## 看過同一件商品後，多少訪客接著加購、購買？

每位訪客對每件商品每月只計一次，從第一次瀏覽起追 24 小時。七月有 534,999 組「訪客 × 商品」能追滿一天，八月有 421,288 組。同一訪客看三件商品會貢獻三組。

![七月 534,999 組瀏覽中有 10,552 組加購、3,845 組加購後購買。八月 421,288 組中有 8,590 組加購、2,970 組加購後購買。](docs/images/retailrocket-item-funnel-july-august.png)

| 24 小時內，同一位訪客對同一商品 | 七月 | 八月 |
| --- | ---: | ---: |
| 瀏覽後加購，占可觀察瀏覽組數 | 10,552（1.97%） | 8,590（2.04%） |
| 加購後再購買，占可觀察瀏覽組數 | 3,845（0.72%） | 2,970（0.70%） |
| 上一列占已加購組數 | 36.44% | 34.58% |

另外有 448 組與 390 組在瀏覽後出現購買，期間沒有觀察到嚴格早於購買的加購。這些數字描述商品行為，資料缺少推薦曝光與點擊來源，無法估計推薦帶來多少訂單。[30 分鐘與 24 小時的比較](docs/PROJECT_PROGRESS.md#development-item-funnel) · [SQL 查詢](sql/retailrocket_item_funnel.sql) · [完整人數與組數](reports/mainline/retailrocket_development_item_funnel_20261201.json)

<a id="product-view-next-cart"></a>

### 看了 A，接著加購 B 時，哪張商品榜猜得中？

**在接著加購其他商品的訪客中，商品頁共同瀏覽榜七月命中 23.98%、八月 26.48%。共同加購榜以熱門商品補滿十席後，分別命中 1.40% 與 1.93%。** 兩榜都只拿月初前的資料產榜。

| 開發月 | 30 分鐘內下一次加購含其他商品 | 共同瀏覽＋熱門瀏覽補位命中 | 共同加購＋熱門加購補位命中 | 純熱門加購命中 |
| --- | ---: | ---: | ---: | ---: |
| 七月 | 1,718 人 | 412 | 24 | 10 |
| 八月 | 1,605 人 | 425 | 31 | 6 |

每人從當月第一件瀏覽的商品開始計。七、八月各有 376,077、309,919 位訪客可追滿 30 分鐘，只有表中這批人的下一次加購含其他商品。在這個商品頁情境，後續候選優先跟共同瀏覽榜比較。從已經加購一件商品出發的購物車推薦，另有[加購後猜下一件的回測](#cart-fill-replay-cards)。[名冊、配對增失與 95% 區間](docs/PROJECT_PROGRESS.md#product-view-next-cart) · [三榜完整報告](reports/mainline/recommendation_product_view_next_cart_20261201.json)

**在兩個八月案例裡，命中的席位來源不同。** 案例 A 首看 A01，接著加購 A02，只有瀏覽榜的第 7 名直接共同瀏覽猜中。案例 B 首看 B01，接著加購 B02，只有加購榜的第 4 名熱門補位猜中。可並排看兩榜十席、各席來源與實際目標。[看瀏覽榜第 7 名](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=replay&case=browse_only) · [看加購榜第 4 名](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/view-to-cart/?panel=replay&case=cart_only)

兩個案例的首看、實際加購商品與全部 40 席都可點進商品推薦。從案例 B 第 4 席點進 B02，它自己的瀏覽榜和加購榜各有十件直接配對，購買榜則全由熱門商品補滿。切換後可用頁面的返回連結回到案例 B 原本的加購榜第 4 席。[從 B02 的加購推薦開始](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/products/?item=B02&mode=cart&from=view-to-cart&case=cart_only&arm=cart_fill&rank=4)

<a id="directional-view-cart"></a>

### 過去有人看 A 後加購 B，商品頁就該把 B 排前面嗎？

在月初前的訓練資料，至少兩位不同訪客有同方向的「看 A → 加購 B」紀錄，就先推薦 B，再沿用共同瀏覽榜補滿。**這個規則在七、八月都沒多猜中一人，也沒失去原有命中。** 已命中的商品有前移也有後退，兩月都是後退較多。

| 開發月 | 有其他加購商品可評分 | 有方向性配對／榜單實際有變 | 兩榜各命中 | 已命中者名次前移／後退 |
| --- | ---: | ---: | ---: | ---: |
| 七月 | 1,718 人 | 126／62 人 | 412 人 | 5／24 人 |
| 八月 | 1,605 人 | 155／94 人 | 425 人 | 9／20 人 |

MRR@10 差為七月 −0.001779、八月 −0.000589，兩個月的成對 95% 區間都涵蓋零。現有資料支持商品頁繼續使用共同瀏覽排序。[訓練方法與區間](docs/PROJECT_PROGRESS.md#directional-view-cart) · [完整報告](reports/mainline/recommendation_directional_view_cart_20261201.json)

## 從訂單到顧客，三個分析問題

| 問題 | 專案做了什麼、看到了什麼 | 查看成果 |
| --- | --- | --- |
| **SQL｜每筆已送達訂單平均多少錢？** | 先把同一張訂單的各商品售價與運費加總，再對訂單取平均。這樣一張有三件商品的訂單也只計一次。這是十個商業查詢之一。 | [MySQL 查詢原文](sql/03_business_analysis.sql) · [Olist 資料表關聯圖](docs/olist_core_erd.png) |
| **商業分析｜哪些品類的商品銷售金額最高？** | Olist 的前三名依序是健康美容、鐘錶禮品、寢具衛浴與餐桌用品。排名按訂單明細的商品售價加總，運費另計。 | [前十品類實際圖表](reports/images/olist_top10_categories_revenue.png) · [八張圖與統計口徑](docs/STAGE3_BUSINESS_ANALYSIS.md) |
| **顧客分群｜隔一年，顧客還在同一群嗎？** | 在另一份 UCI 零售資料中，以第一年的門檻，按距上次購買的時間、購買頻率與金額（RFM）分級。兩年都活躍且資料完整的 2,663 人中，只有 289 人（10.85%）三項分級都相同。這項結果描述跨年變動，行銷成效仍待驗證。 | [跨年分群與分母](docs/STAGE6_UCI_RFM_TEMPORAL_V1.md) · [Olist 與 UCI 分群研究](docs/STAGE6_RFM_RESEARCH_HANDOFF.md) |

**Olist 的平均一單多少錢？** 96,478 筆已送達訂單合計 R$15,419,773.75，含運平均每單 R$159.83。準時率則取決於承諾怎麼定義。估計送達時間全部記在午夜，若以承諾日期結束為界，有 1,292 單會從「延遲」改算為「當日送達」。[十個 SQL 問題、分母及原始圖表](docs/STAGE3_BUSINESS_ANALYSIS.md#ten-queries)

上述十條原始查詢也已在專案的 **MySQL 8.4.11** 以唯讀交易驗過。送達天數和延遲兩題各核對 96,470 筆訂單，其餘八題按月、品類、付款、評分、州別或訂單金額逐一對回來源。[各查詢列數與結果指紋](reports/mainline/olist_business_mysql_20261201.json)

**評論的「好壞」如何定義？** 最初規劃比較 1–2 星與 4–5 星，後來的低星模型把 3 星也當作非低星。回看三個已見開發月，把 1,598 筆三星分開後，可評訂單從 19,055 降到 17,457。低星仍為 3,166 筆，占比從 16.62% 升至 18.14%。[逐月星等與原模型的適用範圍](docs/STAGE5_MODEL_APPLICABILITY.md#three-star-denominators)

**排除三星後，核准時點的四欄模型仍很難把低星排在前面。** 我們用原來的設定重建三個開發月，對回原報告全部指標，再用相同分數比較。三個月等權平均 ROC-AUC 從 0.5055 變成 0.5063。AP 從 0.1709 升到 0.1871，但扣除各月低星占比後只從 +0.0047 變為 +0.0054，二月仍低於常數參照。舊的逐單分數目前缺件，本次只可逐項核對歷史彙總。[逐月結果與重建指令](docs/STAGE5_MODEL_APPLICABILITY.md#star-separation-results)

**如果等到商品送達再看低星風險，還來得及評哪些訂單？** 三個開發月共 19,316 張核准訂單，逐步排除缺送達時間、送達落在窗外及送達時已回答的訂單後，有 17,578 張在送達當下仍有觀察機會。15,884 張後來有合格的 1–2 或 4–5 星答案，足以在同一批訂單比較核准分數和到貨早晚。[逐月名冊與預先固定的比較方法](docs/OLIST_DELIVERY_REVIEW.md)

送達當下，按「比承諾日早或晚幾天」排序，相對沿用核准分數，十二月、二月、四月的 AP 分別增加 **0.0461、0.0458、0.0183**。三個月 AP 差的顧客成對 95% 區間都高於零，四月的 ROC-AUC 差區間仍跨零。這份結果適用於當時尚未回答、後來留下低星或高星的訂單。[兩個時點的分數、每月樣本與區間](docs/OLIST_DELIVERY_REVIEW.md#delivery-ranking)

**只等到送達，原 3,166 張已知低星中還看得到 1,807 張（57.08%）。** 這群從送達到回答的中位時間為 47.52 小時。晚到訂單的低星比例較高，但只看晚到會漏掉其中 1,698 張提早或當日送達的低星。這些數字可分清「低星比例高」和「找得到多少低星」。[逐月低星去向與回覆時間](docs/OLIST_DELIVERY_REVIEW.md#delivery-reach)

把查看時間提到承諾日翌日零時，三個月找到 2,085 張尚無送達或回答紀錄的訂單，涵蓋原先 448 張晚到且送達時未答評的訂單，另多出 1,637 張。當中 454 張直到快照結束仍缺送達紀錄，另列核對。這一階段量的是可查看的訂單數。[逐月重疊與時間邊界](docs/OLIST_DELIVERY_REVIEW.md#promise-checkpoint)

在原 3,166 張已知低星裡，承諾日翌日能在首答前觀察到 **1,456 張**，等到晚到送達則有 **109 張**。逐單配對新增 1,347、失去 0；排除整份快照都缺送達時間的訂單後仍淨增 998 張。新增低星從查看點到回答的中位時間為 61.98 小時。這是可觀察範圍，客服介入後能否改善評分仍待驗。[逐月增失、其他星等與時間差](docs/OLIST_DELIVERY_REVIEW.md#promise-reach)

<a id="olist-promise-review-figure"></a>

![在同一批 Olist 開發訂單上，從實際晚到送達改為承諾日翌日查看，三個月能在回答前觀察到的低星分別從 37、45、27 張升為 416、760、280 張。新增 1,347 張中，有 932 張等到送達已回答、349 張缺送達時間、66 張送達時已到 60 天期限。](docs/images/olist-promised-day-low-review-reach.png)

這張圖可直接從公開的月報重畫。執行 `python -m scripts.plot_promised_day_review_reach --check` 可核對圖檔。[產圖程式](scripts/plot_promised_day_review_reach.py) · [逐月資料](reports/mainline/olist_promised_day_review_reach_20261201.json)

原本新增的 1,347 張低星中，有 1,295 張到查看日之後才有評論建立紀錄，50 張同日，2 張更早。整批評論建立時間都只到日期；即使把同日一律當作已建立，提早時點仍比晚到送達多涵蓋 1,338 張低星。[評論建立日與回答時刻的差別](docs/OLIST_DELIVERY_REVIEW.md#review-creation)

**第一年買得越常，隔年還買的比例有差嗎？** UCI 零售資料中，第一年只有一張合格發票的 1,427 位顧客，有 548 位（38.40%）隔年仍完整活躍；第一年至少七張的 691 位中則有 633 位（91.61%）。兩組之間的三個購買頻率級距也依序上升。全體另有 23 位隔年資料需隔離，不能歸為零活動。[五組分母、隔離人數與跨年條件](docs/STAGE6_UCI_RFM_TEMPORAL_V1.md#next-year-by-frequency)

<a id="rfm-frequency-figure"></a>

![UCI 顧客跨年活動。第一年有一、二、三、四至六、七張以上合格購買發票者，次年完整活躍率依序為 38.40%、57.94%、72.94%、80.58%、91.61%。每組分別標示完整活躍、零活動與品質隔離人數。](docs/images/uci-rfm-frequency-next-year-activity.png)

### 從原始工作簿重建 UCI 顧客分群報表

以 UCI Online Retail II 原始工作簿重算兩個年度的顧客狀態與首年固定切點，輸出留在 `.runtime/uci-rfm/next-year-activity.json`。原始工作簿的位置和版本見[UCI 資料盤點](docs/STAGE6_UCI_RETAIL_II_INTAKE.md)。

```powershell
.\.venv\Scripts\python.exe -m scripts.rebuild_uci_rfm_activity
.\.venv\Scripts\python.exe -m scripts.rebuild_uci_rfm_activity --check
```

本機重建首年 4,336 名、次年 5,914 名顧客的完整名冊。首年 4,232 名可分群顧客中，2,663 名次年有完整購買活動。R、F、M 各五組的人數、次年狀態與配對指紋均與公開報告相符。[分組報告](reports/stage6/uci_rfm_next_year_activity_20261201.json)

## 目前進度

| 工作 | 狀態 |
| --- | --- |
| 從原始資料重建本機服務 | 乾淨副本已實測重建商品推薦與索引還原。本機可操作購物車個人化對照、跨類購買和八月訪客首看回放。[建置入口](#從-retailrocket-原始資料重建本機推薦索引) |
| 最初規劃與交付 | 首次提交只有規劃書與 Git 忽略設定。十二個原定階段已逐項連到可檢查的成果，另標明離線研究、可操作功能及待資料工作。[從最初規劃看現在](docs/PORTFOLIO_GUIDE.md)，含每日提醒的開發回測缺口與公開推薦的操作紀錄。 |
| 推薦展示 | 已從三張熱門榜的 30 個入口進入 22 件商品，逐一切換瀏覽、加購與購買，核對 90 張榜及返回時的次序。公開展示另有兩個匿名商品案例和兩筆 K1 留一席回放。本機可搜尋 199,125 件訓練商品，也可查看十個瀏覽、四個加購與兩個購買回放案例。[首頁熱門商品](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) · [K1 回放與圖卡](#k1-recency-replay) · [本機啟動方式](#開啟商品推薦網頁) |
| 預設推薦驗收 | 瀏覽、加購與購買都可從獨立名冊直接產榜，三種入口均已用合成資料跑通。八月成對比較也已從原始事件重現。正式採用仍等獨立名冊，九月保留測試繼續封存。[瀏覽入口](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-roster-scorer) · [加購與購買入口](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#basket-roster-scorer) |
| 其他人也加入購物車 | 八月補位驗證將前十名命中由 110 次增至 130 次。GitHub 首頁可直接看空榜補位與短榜補位的新增命中及每席來源，本機也可切換兩例。[補位對照圖](#cart-fill-replay-cards) · [補位驗證與回放](docs/PROJECT_PROGRESS.md#cart-popular-fill) |
| 其他人也買了 | 八月補滿十席命中 113 次，比原熱門購買榜多 19 次。GitHub 與本機都可看兩例的三榜名次及逐席來源。[三榜對照圖](#purchase-fill-replay-cards) |
| 購買補位的下一個候選 | 保留共同購買席後優先補跨類商品，六月至八月比同類熱門各多猜中 7、107、79 次。八月的 79 次淨增全來自本機可查商品。[三個月成效](#purchase-cross-category-figure) · [可查商品與目錄外商品分別猜中幾次](#purchase-cross-catalog-gap) |
| K1 近鄰推薦 | 從原始瀏覽事件重建 1,180,256 個訓練 session，並逐筆重現 166,897 筆八月成對結果。K1 命中 77,692 筆，C1 留一席命中 69,391 筆。[資料重建與全量重跑](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-august-rebuild) |
| 個人化推薦 | 八月只用瀏覽歷史的基準已接上本機訪客推薦 API，413 個實際回應席均與獨立重建一致。兩種行為合用淨少命中 394 次，分別只加入加購、只加入購買時各少 310、141 次。[訪客 API 與使用範圍](docs/PROJECT_PROGRESS.md#visitor-history-api) · [成對結果](#august-personalization-pair) · [單獨加權比較](#august-action-ablation) |
| 每日 10% 延遲提醒 | 用[交接驗收指令](docs/templates/daily_data_handoff/README.md#handoff-check)查核准日結、歷史事件、特徵版本與 20 組凍結分數。再按[每月覆核表](docs/templates/daily_data_handoff/acceptance_record.template.md#monthly-selection-review)分開核對入選、交運前機會和成功通知。最新 636 項應用測試中，14 個每日提醒與排班模組共 445 項。有無原始資料的兩個環境均全數通過。[演練與中文判讀](#daily-review-guide)已用全新輸出資料夾重跑。實際驗收仍待營運名冊、原始時間、歷史版本及日結證據。 |

### 下一步與驗收證據

| 優先順序 | 已驗證 | 待補證據與下一步 |
|---|---|---|
| 1. 每日 10% 提醒 | 75 天合成名冊已核對名額、等待與回條。Olist 三個開發月的[三種核准排序](docs/OLIST_WEEKDAY_REVIEW.md#approval-wait)均未達三成。即使排入 2 月全部 658 席，三份候選合併的[最有利上限](docs/OLIST_WEEKDAY_REVIEW.md#unknown-outcome-bounds)仍差 29 張。 | 4 月 21 至 23 日沒有核准紀錄，但有 [641 張下單](docs/OLIST_WEEKDAY_REVIEW.md#purchase-trace)。24 日有 [383 張交運早於核准](docs/OLIST_WEEKDAY_REVIEW.md#handoff-clocks)。需核對營運日曆、日結總數、原始入庫時間與版本，再按[交接清單](docs/templates/daily_data_handoff/README.md#handoff-check)查核 20 組分數。 |
| 2. 每月成效覆核 | [中文覆核表](docs/templates/daily_data_handoff/README.md#chinese-receipt)可分開查入選名單、交運前機會和成功通知，從[逐日表](docs/templates/daily_data_handoff/README.md#review-stage-days)找出等待損失，再[核對保存檔和指紋](docs/templates/daily_data_handoff/README.md#check-review)。 | 取得成熟結果、逐筆成功回條和實際處理時間。按月核對漏選、排隊與耗時損失，確認模型適用範圍後再規劃 Dashboard。 |
| 3. 推薦驗收 | 本機目錄、八月開發回放及[公開展示](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)皆已核對。 | 取得[獨立推薦名冊](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md)，先核對來源與查詢範圍，再按既有流程比較瀏覽、加購和購買。九月保留測試維持封存。 |
| 4. 研究封存 | [應用層雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51287808049)通過。同版 [4,863 項研究測試](tests/README.md#research-suite-dec23)仍有 45 個舊錯誤及 1 項略過。 | 查找[原始封存證據](tests/README.md#archived-k1-source-dec10)，核對原收據和來源指紋。已有正式結果的案例不重開量測。用[中文比對表](tests/README.md#compare-research-logs)追蹤原因變化。 |

收到每日資料後，先按[日曆結果判讀順序](docs/templates/daily_data_handoff/README.md#daily-results-review)查缺件、名額、逐月召回、同分影響、交運時效及同日重開。把實測值與尚未確認的限制分開填入[營運覆核紀錄](docs/templates/daily_data_handoff/acceptance_record.template.md#operational-outcomes-receipt)。

在中文覆核指令加上 [`--show-stage-days`](docs/templates/daily_data_handoff/README.md#review-stage-days) 可從月報追到每天等關帳、核准證據、名單凍結與分數時各少了幾席。8 組合成演練共 100 列、800 個數字已從來源時間重算核對。實際交接時，請在[逐日回查紀錄](docs/templates/daily_data_handoff/acceptance_record.template.md#stage-evidence)分列時間未明的席次和待補證據。

用 [`--show-dispatch-days`](docs/templates/daily_data_handoff/README.md#review-dispatch-days) 追到每個業務日，可分開看交運前成功、成功太晚、觀察未結束和缺交運時間等六種結果。從合成名單、交運和成功回條重算 100 列、1,000 個數字，與報表相符。需補查的日期可填入[逐日回條紀錄](docs/templates/daily_data_handoff/acceptance_record.template.md#dispatch-evidence)。

若有交運原始紀錄，可用 [三個開發月的結果對照](docs/OLIST_CANDIDATE_REVIEW.md#decision-review)選擇待查項目，在[交運與複查實測表](docs/templates/daily_data_handoff/acceptance_record.template.md#visibility-evidence)記錄可查時間、包裹涵蓋、漏登、誤排與實際查詢時間。尚無實測值的欄位保留待補。

[逐日覆核重跑](docs/templates/daily_data_handoff/README.md#repeat-daily-review)擴大到 32 組合成演練、272 個業務日。兩份不同換行設定的乾淨副本各自比對離線與重查原始檔的 952 列逐日資料。跨副本比較 4,960 對交接檔案及 64 對中文覆核表，內容逐位元組相同。

重查時會[比對原始檔重算值與收據](docs/templates/daily_data_handoff/README.md#compare-live-counts)。將合成收據的可查時間分組從 15 張已知、4 張未知改成 14 與 5，總數雖相同，仍會在輸出前攔下。267 項交接測試通過，先前的 64 份中文表都能重新核對。

新增[多組名單覆核欄](docs/templates/daily_data_handoff/acceptance_record.template.md#candidate-review)，分開記錄各組漏選、不同時間假設下的事後上限，以及實際交運前成功回條。缺少原始交接檔時不填重疊數，沒有已知晚到單時不填零缺口。

<a id="daily-review-guide"></a>

#### 每日提醒的演練與查核

第一次試跑可在已啟用專案環境的 PowerShell 執行以下兩行。輸出資料夾須為新路徑，重跑時請改用另一個名稱。

```powershell
$demo = python -m scripts.rehearse_daily_handoff --output .runtime/examples/first-review --vary-selections --delay-minutes 0 11 12 17 | ConvertFrom-Json
python -m scripts.review_daily_receipt --check-receipt $demo.receipt --expect-receipt-sha256 $demo.receipt_save.sha256 --expect-evidence-sha256 $demo.evidence_sha256 --compare-lists $demo.calendar --show-selections --show-waits
```

先看各組挑單的上限，再看「原通知回條」。輪換名單的合成 2 月有 2 組可涵蓋 3 張晚到單，但原通知只有 1 張在交運前成功。若收到別人提供的資料，應使用交接時另存的核准指紋，勿自行從待驗檔案產生。

要把畫面留給覆核人員，可在第二行加上 [`--save-review 新檔名.md`](docs/templates/daily_data_handoff/README.md#save-review)。16 種報表存檔都和原文字一致。三輪各四個程序同時寫同一路徑，每輪只有一個程序成功，留下的內容均完整。

重驗時將 `--save-review` 換成 [`--check-review`](docs/templates/daily_data_handoff/README.md#check-review)，其他選項保持一致。16 份報表都與重算內容相符，其中 8 份同時重查了原始交接檔案。另以錯誤指紋和不同顯示選項試了 32 次，全部退回。

<details>
<summary>查看預設演練、等待試算、收據指紋和 20 組名單的驗算紀錄</summary>

**試跑每日 10% 延遲提醒**　啟用專案環境後，在根目錄執行 `python -m scripts.rehearse_daily_handoff`，會從六份範本產生三天合成資料並完成對帳。共 69 張訂單，每組每日名額依次是 2、1、3 張。兩張模擬成功收據中，只有一張早於交運。整個流程不需下載原始資料，也不會對外發送通知。[三天演練、驗收指令與預期數字](docs/templates/daily_data_handoff/README.md#synthetic-rehearsal)

想直接看等待多久會來不及，可執行 `python -m scripts.rehearse_daily_handoff --output .runtime/examples/daily-wait --delay-minutes 0 11 12 17`。演練會先存檔再核對收據。三天合成名單在等 11 分鐘時有 3 張已知晚到單尚未交運，等 12 分鐘時全部來不及。[每月名額、實際回條與試算表](docs/templates/daily_data_handoff/README.md#synthetic-wait)

演練完成後可直接用 `receipt_save.sha256` 核對整份收據，用 `evidence_sha256` 核對這批交接清單。程式已在輸出前重新讀回檔案，比對兩種指紋與月報格式。用 5 個不同的 Python 雜湊種子各跑一次預設演練和一次等待試算，560 個檔案都與各自的基準一致。兩種收據的內容因試算設定而異，交接清單相同。只看每月成功回條和目標缺口時，10 份中文覆核表逐位元組相同。

覆核人員可用 [中文月報指令](docs/templates/daily_data_handoff/README.md#chinese-receipt) 讀取指紋核對過的收據。表格分月列出核對天數、每日名額加總、已知晚到、入選、交運前成功及三成目標缺口。61 天合成收據中有模型換版，報表會先提示限制，再分開呈現 4 月和 5 月的結果。

在 `scripts.review_daily_receipt` 加上 `--show-waits`，可以[逐月查看等待損失](docs/templates/daily_data_handoff/README.md#review-waits)。4 月合成名單中，資料齊備時有 138 張晚到單來得及，等 10 分鐘剩 46 張，等 12 分鐘剩 0 張。這些是通知機會，實際成功數仍按原回條計算。

等待表也會分開標出名額上限和原名單何時無法涵蓋三成已知晚到單。3 至 5 月的合成資料中，名額上限在等 10 分鐘時仍足夠，11 分鐘要看缺少的交運時間，12 分鐘即使最樂觀也不足。三個月的原名單不等就已經不足。

離線覆核也會從日報重算 20 組凍結分數的月報，包含未拿來發通知的組別。用 14 天、61 天兩份合成日曆與本輪修改前的版本對照，收據逐位元組相同。另改動月報或日報製造 8 種矛盾，重新計算收據指紋後仍全部退回。

在中文覆核指令加上 [`--show-selections`](docs/templates/daily_data_handoff/README.md#review-selections) 可比較各組的交運前機會和三成缺口。5 份合成收據共 10 個月份，199 組月度統計符合日報，另 1 組月內換版。4 月 20 組都只能確認有 138 張來得及，距離三成還差 268 張。相同張數不代表挑到同一批訂單。

想演練各組挑到不同訂單時怎麼判讀，可加 [`--vary-selections`](docs/templates/daily_data_handoff/README.md#synthetic-selections)。在這份三天合成資料中，2 月有 2 組可涵蓋三成已知晚到單，3 月有 3 組。原通知名單、等待試算和成功回條都沒變。演練只移動名單起點，沒有訓練或評比模型。

加上 [`--vary-dispatch`](docs/templates/daily_data_handoff/README.md#synthetic-dispatch) 可演練六種通知結果。六天共 138 張合成訂單，各組每日一成取整後共 12 席。六張入選晚到單各代表一種結果，只有一張確定在交運前成功。前三天 54 個交接檔案保留原樣。

用 [`--vary-stages`](docs/templates/daily_data_handoff/README.md#synthetic-stages) 可再加八天，涵蓋日結、四個等待階段、齊備後和兩種缺時間的情況。與六天通知演練合用時有 298 張合成訂單，按天取整共 28 席。3 月四段等待期間各有 3 張晚到單交運，每段的理想命中上限只少 1 席。沒有發送通知。

要確認不同分數是否挑到相同訂單，可用 [`--selection-overlap`](docs/templates/daily_data_handoff/README.md#selection-overlap) 重驗原始交接檔。75 天合成名冊中，20 組每天的入選名單都相同。3,395 張已知晚到單中，348 張每組都選到，3,047 張每組都漏掉。在這批資料上換組別無法增加涵蓋張數。

名單重疊月報把固定一組、每日換組、合併候選及所有合格訂單的上限並列。合成 4 月前三者都是 138 張，所有合格訂單的上限為 777 張。若要達到 406 張，至少要在從未入選的訂單中多找到 268 張。六份合成日曆共 178 天、12 個月度區段，96 個上限和對應缺口均已從原始列核對。

在 `scripts.review_daily_receipt` 加 `--compare-lists 日曆路徑`，可以直接讀[中文比較表](docs/templates/daily_data_handoff/README.md#compare-lists)。六份合成日曆的 24 列已核對，分開顯示時間已確認和缺時間均有利的情況。拿錯日曆或原始檔遭更動時，整份報表都會停止輸出。

</details>

簽收時加上 `--summary --delay-minutes 0 5 10 15 30 60 120`，可把等候後仍有機會提醒的件數與成功回條分開判讀。下表是 75 個合成業務日的結果，僅統計當天入選且已確認晚到的訂單。最後一欄來自合成收據，沒有對外發送通知。

| 合成月份 | 覆核天數 | 資料齊備時尚未交運 | 等 5 分鐘 | 等 10 分鐘 | 等 15 分鐘 | 交運前成功回條 |
|---|---:|---:|---:|---:|---:|---:|
| 3 月 | 14 | 66 | 66 | 22 | 0 | 32 |
| 4 月 | 30 | 138 | 138 | 46 | 0 | 68 |
| 5 月 | 31 | 144 | 144 | 47 | 0 | 70 |

12 月 18 日重新核對 450 份交接清單與 1,350 個檔案引用，從原始列重算 525 組逐日與 21 組逐月試算，均與輸出相符。兩份新收據離線讀回的入選及通知摘要也和現場驗收相同。前次 10 種等待時間的 750 組逐日試算另已核對。這些模擬時間不代表營運上的建議等待時間。[等待試算與時鐘缺件](docs/templates/daily_data_handoff/README.md#notification-receipts)

**能靠縮短等待達到三成嗎？** 同一批合成名單即使不等，三個月也都未達標。以 4 月為例，已知晚到 1,351 張，目標 406 張，原名單在資料齊備時只有 138 張趕得上。若等 12 分鐘，即使事先知道誰會晚到，並假設缺交運時間的訂單全都來得及，每日 10% 名額下最多也只能涵蓋 264 張。已從原始列核對 0 至 15 分鐘共 1,200 組逐日與 48 組逐月試算。[各月上限與缺件算法](docs/templates/daily_data_handoff/README.md#delay-capacity-example)

現在用 `--delay-minutes 0 10 11 12 --summary` 就能直接比較每個等待時間的樂觀上限 `optimistic_daily_slot_ceiling` 和原名單可能趕得上的 `optimistic_selected_before_handoff`。缺分數時間時，最早從名冊凍結起算。12 月 21 日重算上述 75 天，新增欄位與逐筆驗算相符，原有欄位都與先前結果一致。95 項相關測試通過。

月報的 `dispatch_delay_target_on_known` 會分開列出名額上限及原名單達到三成的時間條件。在上述三個合成月份中，10 分鐘是只算時間齊全的訂單仍可能達標的最後一個試算點，11 分鐘要看缺件，12 分鐘連樂觀上限都不足。原名單從 0 分鐘就不足。共核對 1,176 組門檻判讀，96 項相關測試通過。

要查交運前成功通知還差在哪裡，可讀取月報的 [`target_shortfall_breakdown`](docs/templates/daily_data_handoff/README.md#target-shortfall)。4 月合成演練目標 406 張，交運前成功 68 張。差額 338 張中，268 張來自名單入選不足，另 70 張已入選但未能在交運前成功送出。三個月均已從交接明細重算，另以 114,400 組件數核對不同目標下的拆分及加總，97 項相關測試通過。

離線使用 `--check-receipt` 加 `--summary` 時，會核對等待分鐘、選中件數、每日名額、樂觀上限與月報。以 14 天和 61 天合成收據製作 112 份數字不一致的測試檔，即使給定的檔案指紋相符，摘要也全數退回。另比較 51 份本機演練檔，45 份與改版前的摘要完全一致，6 份缺少通知月報的檔案仍無法輸出摘要。98 項相關測試通過。

日報、月報一起多填一張也可能誤導判讀。現在會用缺少時間的張數限制樂觀估計，並檢查未入選但還來得及的訂單是否隨等待時間增加。9 份原本可讀回的異常測試檔均已退回。另用 32 天合成資料核對 704 組逐日、44 組逐月試算，現場與離線摘要相同。

新收據的每月缺口還會對回每天的成功回條。結果未知的訂單若沒有成功回條，就不能列為可能在交運前通知。以三類訂單共 65 天的合成回條驗證，現場與離線摘要相同，另有 18 份誤填的測試收據全數遭拒。

離線讀取附有缺口拆分的收據時，也會核對「資料已齊且尚未交運」這批訂單的通知結果。當天若沒有成功回條，就不能在這批訂單中列報交運前成功。已重讀 32 天與 65 天的合成收據，另測試 8 種錯填情況，全部如預期退回。

[離線核對每日成效](docs/templates/daily_data_handoff/README.md#daily-rate-check)會依張數重算各組名單、實際採用的名單與成功回條的精確率、召回率及結果未知時的上下限。8 組合成收據共 100 天、2,200 組數字相符。未宣告交運資料時，連沒有成功回條的晚到單也不能記成已知交運。

[核對觀察時間](docs/templates/daily_data_handoff/README.md#receipt-window)會確認日結、分區可查、名單凍結、分數就緒、觀察結束和結果截止的先後。18 種時間矛盾均已攔下。缺少分數時間的日子不會誤報成等待零秒。

[成功回條等待時間](docs/templates/daily_data_handoff/README.md#receipt-waits)會核對每天與整期的最短、最長等待和可重建的中位數。8 組合成收據的 100 天、20 筆成功回條已從逐筆時間重算，兩種等待時間都吻合。

用 [`--show-dispatch`](docs/templates/daily_data_handoff/README.md#review-dispatch) 可逐月確認原通知名單中的已知晚到單，分開看成功時間與沒有成功回條的原因。三份合成收據共有 100 張入選晚到單，18 張在交運前成功，另有 18 張在交運時或之後成功。觀察在交運前一秒結束的案例另列為待確認。

離線重讀收據時，現在會用當天名額與各階段交運張數，重新計算每段等待實際減少的理想命中上限。整批可比較時，還會逐欄核對每日合計。12 月 23 日將每日上限、等待損失或整批合計改錯並更新測試指紋，11 種合成錯誤均被攔下。10 份既有合成收據共 121 天仍可核對，含 16 天缺齊備時間。離線核對只能確認收據內部一致，仍需另查原始交接證據。

用 [`--show-stages`](docs/templates/daily_data_handoff/README.md#review-stages) 可分開看「每個等待階段交運幾張」及「理想命中上限少幾席」。已用 4 份合成收據逐日重算，106 天分成 9 個月表，36 行明細都相符。其中一份 32 天的收據在日結時最多可填 62 席，能確認齊備時還來得及的有 31 席，另外 31 席缺齊備時間，需補證後才能判斷。

用 `--summary` 看新格式月報的 `receipt_shortfall_bounds`，可把未知結果和交運時間缺件一起算進三成目標。4 月合成資料只看已知晚到單差 338 張，把 1,142 張未知結果納入後，最有利仍差 296 張，最不利差 671 張。三個月份逐一驗算 2,870 種新增晚到張數，與原始列及離線讀回相符。277 項每日提醒測試通過。[缺口算法與三個月數據](docs/templates/daily_data_handoff/README.md#receipt-shortfall-bounds)

上述 6 份合成舊檔可改用 `--check-receipt FILE --expect-receipt-sha256 SHA256 --notification-totals-only`。逐日核對名額與通知總數後，3 份 14 天檔案各有 370 席、247 筆成功紀錄，3 份 61 天檔案各有 1,583 席、1,057 筆成功紀錄。每組使用相同演練資料，不能跨檔加總。此模式不判讀月報或交運時效。100 項相關測試通過。

對有七項差額的新版收據，`--check-receipt` 加 `--summary` 也會先核對每日分數、名單、通知和交接清單，然後從逐日結果重算可合併月份的缺口。三個合成月份各製作 12 份總數沒變、但有一張移到錯誤欄位的收據，36 份全數退回。101 項相關測試通過。

離線查看原本逐月結果，可用 `--check-receipt receipt.json --expect-receipt-sha256 <交接指紋> --summary`。拿三代、共六份 14 天與 61 天的合成收據比對，離線重讀與完整收據投影出的摘要都相同。含 10 種等待時間的 61 天範例，完整輸出約 4.86 MB，離線摘要約 10 KB。此時 `payloads_rechecked` 為 `false`，如需確認目前的原始檔請重新驗收日曆。[核對已保存的收據](docs/templates/daily_data_handoff/README.md#核對已保存的收據)

用三天跨月合成資料驗證 256 組交接情境。三天各自可有或缺少分數可查時間和交運時間，共 64 種組合，各跑一次原設定、月內模型換版、晚到判定規則換版及通知政策換版。線上核對日曆和離線摘要的件數及限制都相符。缺少任一時鐘的訂單不計入等待損失。同月模型或判定規則有變時，該月不合併試算。通知政策有變時，整批不合併。

約定工作日可用 `--expect-business-dates schedule.json` 逐月對帳。在 43 天合成清單中，4 月 22 天全對，5 月應有 21 天。換錯一天後 5 月只對上 20 天，缺一天、另多一天，整批退回。另用 1,200 組跨年及閏日日期表核對 20,311 個月份，和逐月計算的交集、缺日與多列天數均相符。[營業日對帳及收據](docs/templates/daily_data_handoff/README.md#handoff-calendar)

每日 10% 提醒新增交運前時效核對。用 `python -m scripts.evaluate_daily_handoff_outcomes --calendar calendar.json` 可逐日、逐月及整段檢查 20 組凍結分數。14 天合成演練中，每組各用 370 席，643 筆已知晚到單有 66 筆入選且在名冊和分數都可用時尚未交運。這只表示當時有提醒機會，實際送達仍需另核對通知紀錄。另以跨月 61 天演練確認，換版的兩組不合計整期，只有一組連 5 月都不能合計。

同一份報告的 `paired_comparisons` 可按月查看相同種子的兩組名單。`before_handoff_change` 只算換入與換出的已知晚到單，兩邊都選中的訂單就算缺交運時間也不會擴大差距。用 4 筆訂單選 2 筆的小型例子，窮舉 22,500 種結果與名單組合，逐一核對可趕上交運的淨增件數與召回差範圍。這是算式檢查，尚無實際營運資料可比較模型效果。

只看離三成目標還差幾筆，可執行 `python -m scripts.evaluate_daily_handoff_outcomes --calendar calendar.json --summary`。14 天合成樣本有 643 筆已知晚到單，至少要在交運前選中 193 筆。分批交運演練裡入選的 66 筆中，4 筆確定趕得上、57 筆已交運、5 筆缺交運時間，仍差 184 至 189 筆。另有 543 筆結果未知，未列入這項判斷。

`verify_daily_delivery_calendar` 逐日交叉核對凍結分數、結果和通知報表。即使三方引用相同檔案，若模型、名額、入選結果或交運時序件數對不上，`--problems-only` 會指出日期與欄位，並停止簽收。用 75 天合成資料重驗 1,350 個檔案引用，兩份完整收據與加入這道檢查前逐位元組相同。另改動單日通知名額，確認該日被攔下，未寫出收據。

同一條指令加 `--summary`，或用 `--check-receipt FILE --expect-receipt-sha256 SHA256 --summary` 離線讀回收據，可分開看 `selection_summary` 的 20 組提醒機會，以及 `notification_summary` 的成功通知。14 天合成演練中，通知所用的一組在資料齊備時尚有 66 筆晚到單能趕上，32 筆有交運前成功回條。新舊四份收據皆已核對。舊收據沒有保存的時效統計顯示 `not_recorded`。

更早的合成收據尚未記錄月報。若收據保有完整逐日與整期通知總數，`--check-receipt` 加 `--summary` 可查看 `archived_notification_totals`。兩份舊版 14 天演練都有 370 席，其中 247 席有成功紀錄，123 席未見成功紀錄。舊檔只用於格式相容性測試，不能從整期數字推算交運前的成功數。

| 順序 | 開始前所需資料 | 完成時可核對的成果 |
| --- | --- | --- |
| 1. 驗收第一批真實業務日 | 完整核准名冊、來源日結和分區、原始可查時間、特徵與事件版本。 | 從私有日曆執行 `check_daily_handoff --inventory`，補齊後逐日對帳，保存可查時點、各份清單指紋與每日名額。重核准、重開及訂單身分映射由來源方確認。[每日交接清單](docs/templates/daily_data_handoff/README.md#handoff-calendar) |
| 2. 重驗固定 10% 提醒 | 已對帳名冊、固定版本分數、成熟結果、成功通知和交運收據。 | 用 `verify_daily_delivery_calendar` 保存同批證據與 `evidence_sha256`。以每日名額驗算召回和誤報，查齊備、通知與交運先後。日結重開時回對已簽收版本與先前成功通知，再依模型卡和營運用途覆核。[整批簽收](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [重開後通知對照](docs/templates/daily_data_handoff/README.md#notification-revision-comparison) · [模型卡](docs/STAGE4_MODEL_APPLICABILITY.md) |
| 3. 製作營運 Dashboard | 提醒流程、資料時效與操作用途通過驗收，來源方確認每日更新與重開方式。 | 以已簽收日曆為依據顯示核准分母、每日名額、日結時間及追蹤結果，並能查到缺件原因。[日結與重開契約](docs/STAGE4_OFFLINE_DAILY_ACCEPTANCE.md#日結完成與重開契約) |
| 並行驗收預設推薦 | 取得獨立且獲授權的瀏覽、加購或購買名冊，附 UTC 時間窗與來源指紋。 | 用 `check_recommendation_handoff` 保存預檢摘要，獲准後帶入 `--expect-preflight` 和 `--score`，對回原計畫及名冊版本。依各場景的成對區間、兩榜命中差及既有門檻決定是否採用。九月保留測試維持封存。[批次預檢及計分](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan) |
| 整理舊研究封存 | 取得原 K1 鎖定檔、封存指紋及原私有 API 資料。 | 在短路徑複本唯讀核對缺少的原始佐證，依各窗口原封存條件處理。[目前的封存缺件與重跑結果](tests/README.md#research-suite-dec10) |

加購與購買可在載入訓練索引前用 `--check-roster` 驗名冊。兩份合成名冊各有 3 筆查詢，其中 2 筆可評分。預檢已驗過指紋不符、重複查詢和筆數有誤。34 項推薦計分相關測試通過。[加購與購買名冊預檢](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#basket-roster-scorer)

瀏覽名冊也可用 `--check-roster` 核對查詢、歷史前綴與新商品首次瀏覽清單。合成案例的 1 筆可評分查詢與 1 件補入商品都對得上。歷史鍵配錯、引用晚於瀏覽的首次紀錄、檔案內容變動時，預檢會要求補正。36 項推薦計分相關測試通過。[瀏覽名冊預檢](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-roster-scorer)

三種推薦名冊的預檢可查全窗不重複訪客、可評分訪客與逐 UTC 日的查詢數。兩天合成名冊的 4 筆查詢涵蓋 3 位訪客，其中 2 位有可評分查詢，只有未知答案的那天也列出 2 筆覆蓋。三種入口用重建索引產出的合成計分摘要均與既有結果相符，50 項推薦相關測試通過。[名冊涵蓋統計](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#basket-roster-scorer)

推薦收件可用同一份計畫先預檢瀏覽、加購與購買。三份合成名冊共 8 筆查詢、6 筆可評分，均通過版本核對。另一組驗證同時列出通過、缺檔及場景放錯的名冊，52 項推薦相關測試通過。[一批名冊的收件檢查](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

同批可在預檢後用 `--score` 依已核對的指紋計分，加購與購買共用一次訓練索引載入。三份合成名冊的完整計分摘要均與分開執行的結果相同。另驗證預檢後替換清單會在載入訓練前被拒收，54 項推薦相關測試通過。[批次預檢及計分](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

分開執行預檢和計分時，可帶入已保存的 `--expect-preflight` 摘要。三份合成名冊的 8 筆查詢、6 筆可評分結果與原摘要相符。實測單一加購名冊換版會退回該場景，其餘兩份仍可預檢，計畫檔換版則整批退回。56 項推薦相關測試通過。[保存預檢後再計分](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

沒有推薦名冊時，可先跑 `python -m scripts.rehearse_recommendation_handoff`。工具在 `.runtime/examples/recommendation-handoff-v1` 產生虛構的瀏覽、加購和購買名冊，保存預檢摘要後再核對一次。只放程式和凍結規則、沒有原始檔和索引的目錄也能跑通。共 8 筆合成查詢，6 筆可評分，演練本身不計分。[重現預檢與選擇性試算](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#synthetic-recommendation-handoff)

`--plan $plan --save-preflight $receipt` 會在所有指定場景通過後直接存一份預檢摘要，並列出檔案大小與 SHA-256。三份合成名冊實測，8 個程序同時存到同一路徑，只有 1 份成功寫入，另外 7 次均保留原檔。重新讀取後三個場景都通過預檢。若有缺件，先補齊再存。[推薦名冊交接指令](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

要核對保存的預檢摘要本身，可在 `--expect-preflight` 或 `--compare-preflight` 加 `--expect-preflight-sha256`，帶入交接時另存的指紋。實測只改加購的查詢筆數，兩種模式都會退回。使用原檔則與先前還原複本的三場景計分結果逐項相符（合成 8 筆、6 筆可評分）。這項核對不代表已取得正式名冊或採用核准。

手邊只有推薦預檢收據時，用 `python -m scripts.check_recommendation_handoff --check-preflight FILE --expect-preflight-sha256 SHA256` 離線核對。指紋須來自交接時另存的紀錄。三場景合成收據共 8 筆查詢、6 筆可計分，離線只檢查記載的數字，計分為 0 場景。另在三個場景分別改動日計數、人數、日期、可計分數、資料角色與時間窗，18 份不一致的測試收據都被攔下。

推薦名冊換版時，用 `--plan PLAN --compare-preflight FILE --expect-preflight-sha256 SHA256` 另外核對每日查詢數。31 天合成加購名冊共 93 筆，其中 62 筆可計分。把 15 筆可計分查詢各移到隔天，總查詢、可計分數與訪客數都沒變，工具仍列出 30 個有增減的 UTC 日期。瀏覽與購買兩份未改的名冊均無日期差異。

推薦名冊的 `--plan` 可加 `--summary`，按場景顯示預檢狀態與可計分查詢數。加上 `--score` 後也會列出新增、失去、淨增命中及未通過的門檻。以同一批三場景合成查詢重算，摘要從原本完整輸出的 11,866 bytes 縮至 2,540 bytes，命中差及未過門檻均與原報告一致，正式採用判斷仍為 `null`。

推薦收件有更新時可用 `--compare-preflight` 先對照舊摘要。三場景合成演練同時找出加購名冊換版、瀏覽待補及購買從新版計畫移除。再用原預檢鎖定新版計畫時，計畫指紋檢查會退回。[推薦預檢換版對照](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

只收到新版清單時，預檢也能先辨識版本。三場景合成演練中，瀏覽完成預檢，加購和購買待補。加購新版清單已到而明細缺件，因此可以對照原指紋。購買待清單到件。補回原件後三場景計分與原摘要相符，54 項推薦測試通過。[推薦名冊部分收件](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

新版推薦預檢也鎖定計分規則。合成演練用同一份計畫與三份名冊驗證，調整縮排、換行和欄位順序仍可重驗，改動首名命中門檻則在載入訓練前退回。舊摘要仍可核對原計畫及名冊，52 項推薦計分與驗收測試通過。[計分規則指紋](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

瀏覽可用 `python -m scripts.score_recommendation_browse_roster --check-training` 單獨核對訓練索引。實測 K1 與 C1 指紋符合原收據，K1 有 1,180,256 個訓練 session，計分用的首次瀏覽目錄涵蓋 222,776 件商品。51 項推薦相關測試通過。[瀏覽索引預檢](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-roster-scorer)

重建或還原後，可用 `python -m scripts.check_recommendation_handoff --check-training` 一次核對瀏覽、加購與購買。本機原索引、從原始檔重建的 Windows 複本和備份還原複本均產出相同摘要，核對了 37,254 張購物榜及 222,776 件瀏覽目錄商品。另驗過乾淨複本缺索引時的待補狀態，58 項推薦測試通過。[三種推薦訓練查核](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-training-check)

推薦名冊的預檢與計分會拒絕重複 JSON 欄位及 `NaN` 等非法值。合成案例的名冊雖與申報指紋相符，因第一列目標欄位重複或有非法數字，工具仍會指出檔案及列號。70 項推薦相關測試通過。[名冊檔案格式](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#paired-scorer)

推薦計分可帶入預檢輸出的 `manifest_sha256`。瀏覽、加購與購買各用合成資料驗過同版可計分、換版會在載入訓練索引前退回。既有成對榜單也可核對核准時保存的清單指紋。91 項推薦和交付回歸通過。[從名冊預檢到計分](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#basket-roster-scorer)

使用本機重建的凍結訓練索引，把三份合成名冊從預檢走到計分。瀏覽 2 筆查詢皆可評分，加購與購買各 3 筆且各有 2 筆可評分。三份完整計分摘要均與上午的程式版本 `42f4a42` 相符。正式計分仍為 0 筆，九月保留期維持封存。[預檢與計分操作](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-roster-scorer)

12 月 9 日再用凍結索引實跑三個場景的預檢、指定指紋及兩榜計分。8 筆新合成查詢有 6 筆可評分，三份計分摘要的清單指紋均與預檢相同。把每份清單改成另一組位元組後，三次重新計分均在查榜前拒絕。正式計分仍為 0 筆。[命令列核對方式](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-roster-scorer)

同日另從 Retailrocket 原始 ZIP 重算 553,237 筆八月去重事件。加購 14,725 筆查詢中有 4,266 筆可評分，購買 4,613 筆中有 1,477 筆可評分。兩場景的查詢與榜單指紋、成對結果均與原開發報告一致，九月評分筆數仍為 0。[從原始資料重跑八月加購與購買](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#basket-august-rebuild)

12 月 15 日在保留官方 ZIP 的 Windows 重建複本用 `verify_rebuilt_basket_august` 再核對 553,237 筆八月事件。4,266 筆可評分加購查詢，候選榜與基準榜前十名分別命中 130 與 126 筆。1,477 筆可評分購買查詢，分別命中 113 與 109 筆。查詢指紋與成對結果都符合原開發報告，兩組各多命中 4 次。這次沿用同一批歷史資料，不能據此推論實際轉單成效。

12 月 16 日用 `python -m scripts.verify_rebuilt_browse_august --summary` 和 `python -m scripts.verify_rebuilt_basket_august --summary` 完整重算八月開發資料。三個場景的精簡結果都對回原報告。瀏覽新增命中 14,677 筆、失去 6,376 筆，淨增 8,301 筆。加購與購買各淨增 4 筆。`--help` 和錯誤參數現在都會在重算前停止。69 項相關測試通過。

重算八月前可先做[輸入檔預檢](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#august-input-check)。在瀏覽或加購與購買的驗證指令後使用 `--check-inputs`。只用雙備份還原時，瀏覽所需的訓練索引與名冊都能核對，加購與購買仍需要原始 ZIP。預檢不用逐筆排名。備齊原始檔後已重算 553,237 筆八月事件，加購與購買結果均與原報告一致。

八月推薦的[精簡摘要和中文表](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#august-summary-checks)共用成對命中與範圍檢查。三個場景共 144 份故意改錯的測試副本，兩種輸出都拒絕。20 項八月驗證測試通過，重新載入原始事件後的加購及購買中文表仍與上午完全相同。

加購、購買與瀏覽的八月重算指令可使用 [`--markdown`](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#august-zh) 讀中文對照表。12 月 23 日從來源重算加購與購買，兩榜各相差 4 次命中。加購可評分 4,266 筆，命中率差 0.094 個百分點。購買可評分 1,477 筆，差 0.271 個百分點。實際轉換率仍待驗收。

同日完成八月 166,897 筆瀏覽查詢的逐筆重算。候選榜猜中 77,692 筆，基準榜猜中 69,391 筆。只看淨增 8,301 筆會漏掉另一面，原本命中的 6,376 筆在候選榜上落空。命中率由 41.577% 升至 46.551%，按 62,235 位訪客成對重抽 2,000 次，差距的 95% 區間為 +4.618 至 +5.312 個百分點。三個情境的中文表各 20 個欄位都與[開發報告](reports/mainline/recommendation_default_paired_august_20261123.json)相符，正式計分和九月排名維持零筆。

下午用 `99cdecc` 從原始資料重建的版本，以及 `1c24047` 只還原雙備份的版本，分別從頭重算同一批八月瀏覽查詢。兩份摘要與上午一致，耗時約 42 分 50 秒及 43 分 41 秒。原始資料端另核對加購與購買，各淨增 4 筆。[逐場景核對可評分筆數](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#august-restore-results)

以 12 月 9 日 Windows 新建索引，再逐筆重跑 166,897 筆八月瀏覽查詢。K1 命中 77,692 筆，C1 留一席命中 69,391 筆。62,235 位訪客的成對抽樣結果與原八月開發報告一致。正式名冊與九月保留期評分仍為 0 筆。[八月瀏覽重算方式](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-august-rebuild)

12 月 15 日在未放原始 ZIP 的 Windows 複本，用新版雙備份還原後執行 `verify_rebuilt_browse_august`。166,897 筆開發查詢中，K1 相對 C1 留一席新增命中 14,677 筆、失去 6,376 筆，淨多 8,301 筆，命中率高約 4.97 個百分點。以 62,235 位訪客成對抽樣 2,000 次，差距的 95% 區間為 4.62 至 5.31 個百分點。整份比較與原開發報告相符，正式計分和 9 月保留期排名筆數都是 0。

每日交接可用 `--date YYYY-MM-DD` 指定預期的業務日。日期不同便停止名冊檢查，成功對帳的摘要會附上業務日、時區、UTC 日界與名冊清單的 SHA-256。本輪 92 項每日提醒相關測試全數通過，含交接完整但日期錯誤的案例。[日期核對與回傳碼](docs/templates/daily_data_handoff/README.md#handoff-check)

核准名冊摘要會列出上游日結、日結訊號和最後分區都可查、以及本地凍結的時間。合成的 23 小時夏令時間業務日中，訊號在日界後 5 分鐘可查，零筆分區在 7 分 0.5 秒後才可查，名冊於第 10 分鐘凍結。包含這組時序在內的 128 項提醒與交付測試通過。[日結與等待時間欄位](docs/templates/daily_data_handoff/README.md#approval-reconciliation)

核准名冊也會逐筆比對核准時點與所屬分區的可查時間。合成資料中，分區比其中一筆核准事件早 1 微秒可查時，工具指出流水列號並要求補正；兩個時點相同時，10 張訂單均可對帳。140 項提醒與交付測試通過。[分區時序檢查](docs/templates/daily_data_handoff/README.md#approval-reconciliation)

同一業務日的兩版名冊可用 `--compare-revisions` 比對。合成案例從 19 張變為 20 張，涵蓋新增 2 張、移除 1 張及修正 1 張核准時點，整日上限由 1 席變為 2 席。工具也已驗證未結清的修訂、同修訂號的不同收據與不同身分映射。130 項提醒與交付測試通過。[同日修訂對帳](docs/templates/daily_data_handoff/README.md#compare-approval-revisions)

收件時可先用 `python -m scripts.check_daily_handoff --directory <交接目錄> --inventory`。盤點會同時列出四份清單與各自缺少的佐證，即使核准名冊還沒到，也能追其他缺件。加入盤點後，95 項每日提醒相關測試全數通過。[缺件盤點方式](docs/templates/daily_data_handoff/README.md#handoff-inventory)

整套交接只需各讀一次上下游核准流水。特徵、事件和分數三組共用已對帳的訂單與核准時點，並各自核對所引用的清單指紋。19 張合成訂單已走完四組檢查，驗過 380 筆凍結分數與每組一個名額。這輪每日提醒相關測試共 96 項通過。[每日交接](docs/templates/daily_data_handoff/README.md#handoff-check)

一次收到多天資料時，可用 `--calendar` 指向列出日期及資料夾的 JSON。每一天先依自己的訂單數計算 10% 名額。合成演練的兩天各有 19 張，每組每天 1 席，合計 2 席。缺件日會保留待補狀態與已完成日的明細。100 項相關測試通過。[多日交接與加總條件](docs/templates/daily_data_handoff/README.md#handoff-calendar)

跨日摘要也會標出唯一訂單數及跨日重複符合資格的件數。上例共 38 筆逐日資格，來自同一批 19 張訂單。對外摘要只列計數，來源方可用私有名冊確認重核准與通知去重規則。擴充後的 125 項提醒與交付測試全數通過。[跨日摘要欄位](docs/templates/daily_data_handoff/README.md#handoff-calendar)

加上 `--calendar <日曆檔> --inventory` 可以在收件時先一次盤點多天。兩天合成演練成功顯示一日資料齊全，另一日缺核准清單與必要的關聯檔，並保留已收到的事件證據。126 項提醒與交付測試全數通過。[多日收件與回傳碼](docs/templates/daily_data_handoff/README.md#handoff-calendar)

收件盤點現在會提早發現錯放日期的核准清單。把同一日的四份文件誤放到隔天時，摘要只計入正確的那一天，也會列出其他欠缺的檔案。單日盤點可用 `--inventory --date YYYY-MM-DD` 達成同一核對。133 項提醒與交付測試通過。[日期核對與回傳碼](docs/templates/daily_data_handoff/README.md#handoff-calendar)

收件時也會核對特徵、事件及分數清單引用的是哪一版核准名冊。合成資料的特徵清單仍指向舊版且缺少關聯檔時，盤點同時列出版本不符和缺件。改為指紋相符的名冊副本後，只保留關聯檔缺件。217 項應用與交付測試通過。[收件與版本核對](docs/templates/daily_data_handoff/README.md#handoff-inventory)

收件盤點也會直接重算被引用的核准副本指紋。19 張合成訂單的案例保留原申報指紋，只更動副本的內容，盤點同時指出副本不符及關聯檔缺件。換回相符副本後只剩缺件。165 項提醒與交付測試通過。[副本指紋核對](docs/templates/daily_data_handoff/README.md#handoff-inventory)

多日摘要可彙總已對帳名冊的等待時間。兩天合成演練的中位凍結等待為 11 分鐘，一天等日結訊號、另一天等最後分區。第二天缺分數時，兩天仍可統計核准等待，完整交付則顯示一日完成。132 項提醒與交付測試通過。[多日時序摘要](docs/templates/daily_data_handoff/README.md#handoff-calendar)

多日摘要也會查同一設定與種子是否沿用同一模型。兩天各 19 張訂單的合成案例中，有一組改了模型版本，另一組改了模型檔指紋，兩組均被標出。每日名額仍合計 2 席。135 項提醒與交付測試通過。[跨日模型核對](docs/templates/daily_data_handoff/README.md#handoff-calendar)

跨日模型摘要也列出同一模型的業務日分組。14 天合成演練有兩組設定與種子換版，分別查到 12／2 天與 12／1／1 天的同版分組，其他組照常核對。逐日名額仍合計為每組 370 席。[跨日模型日期分組](docs/templates/daily_data_handoff/README.md#handoff-calendar)

核准名冊的等待摘要會把相同核准範圍的日期列在一起。14 天合成演練中，三個範圍分別涵蓋 11、2、1 天。其中一天缺分數檔後，其他 13 天仍完成整套查核，已對帳的 14 天名冊仍可查看原分組。[核准範圍日期分組](docs/templates/daily_data_handoff/README.md#handoff-calendar)

多日摘要也會統計已核對的分數入庫時鐘。合成兩天各有 19 張訂單，一天等名冊、一天等分數，兩者皆齊備的時間中位數為日界後 11 分 15.25 秒。分數已到但沒有時鐘的日期會保留交付筆數，其等待時間留待補件。138 項提醒與交付測試通過。[多日分數等待摘要](docs/templates/daily_data_handoff/README.md#handoff-calendar)

多日分數摘要會列出已核對分數但缺入庫時鐘的日期，也按最後齊備的項目列日期。14 天合成演練中有 1 天缺分數、2 天有分數但無時鐘、其餘 11 天可查。可查日期中 3 天等名冊、6 天等分數、2 天同時齊備。[多日分數收件與日期分組](docs/templates/daily_data_handoff/README.md#handoff-calendar)

凍結分數可附上產生時所用的特徵與歷史事件清單指紋。整套交接會核對兩份清單是否同版。19 張合成訂單的 380 筆分數已驗過雙指紋相符、佐證缺件和清單指紋不符三種情形。原格式仍可核對分數與名額。127 項提醒與交付測試通過。[分數交付欄位](docs/templates/daily_data_handoff/README.md#核對同一名冊的凍結分數與每日名額)

收件盤點可以直接比對分數清單記錄的特徵及事件版本。合成案例同時遇到特徵清單換版和事件清單缺件時，兩項都會列出。換回正確清單後，須等事件清單收到才會顯示指紋相符。133 項提醒與交付測試通過。[分數輸入的收件盤點](docs/templates/daily_data_handoff/README.md#handoff-inventory)

凍結分數若有原入庫收據，可核對名冊與分數何時都齊備。合成案例在日界後 10 分鐘凍結名冊，分數可查再晚 2 分 30.5 秒。已驗過等名冊、等分數、同時齊備以及收據缺漏與時序顛倒。137 項提醒與交付測試通過。[分數入庫時點](docs/templates/daily_data_handoff/README.md#核對同一名冊的凍結分數與每日名額)

同一份收據也能算入選訂單從核准到資料齊備的等待。20 張合成訂單每天有 2 席，原核准時間相差一小時，齊備等待介於 20 小時 42 分 30.5 秒與 21 小時 42 分 30.5 秒。9 張訂單只有零席，等待統計留空。139 項提醒與交付測試通過。[入選訂單的等待時間](docs/templates/daily_data_handoff/README.md#核對同一名冊的凍結分數與每日名額)

名額邊界遇到同分時，凍結分數查核會列出該分數有幾筆入選、幾筆落榜。14 天刻意設成全員同分的演練裡，20 組設定各有 370 筆入選、3,389 筆同分落榜。逐日核對 280 組排序均與原名次相符。[同分排序與名額](docs/templates/daily_data_handoff/README.md#核對同一名冊的凍結分數與每日名額)

結果報表會保留原本的命中數，另列只調換同分訂單時，已知晚到能命中幾筆。兩週全員同分的合成演練中，20 組設定各命中 66 筆，換排序後各可落在 0 至 370 筆之間。這個極端例子說明排序規則會影響結果，不能拿它判斷實際模型好壞。逐日改用晚到優先和晚到最後兩種排序，280 組上下限全數吻合。

要找出哪個月離研究目標最遠，可看日曆結果的 `totals.monthly_recall`。3 月的合成資料只涵蓋 31 天中的 14 天。643 筆已知晚到至少須命中 193 筆，才有 30% 召回。逐日名額最多能涵蓋 370 筆，20 組設定各命中 66 筆，差 127 筆。另有 543 筆結果未知，仍會競爭名額。這些數字只用來驗證計算，不能視為整月或真實模型的成績。[逐月召回與適用限制](docs/templates/daily_data_handoff/README.md)

**等未知結果補齊，能不能達到三成召回？** 上例的 127 筆差額固定了已知晚到的分母。若固定原名單，只讓未知結果陸續確認，每多一筆命中，晚到分母也會多一筆。即使未入選的 485 筆未知全部準時，入選者仍須新增 182 筆命中。實際只有 58 筆入選結果未知，最有利時為 124／701，約 17.69%。逐月摘要新增 `target_30_percent_sensitivity`，已用 28,350 組計數逐一列舉核對。

**同分順序和未知結果一起變動時，範圍有多大？** 61 天合成案例中，39 組可比較的月度結果固定原名單時，即使最有利也未達三成。允許最後一席的同分順序一起改變後，4 月的理論上限最高為 57.51%，5 月為 57.53%。測試資料刻意有大量同分，不能用這項事後試算改寫實際提醒順序。171 項測試通過，另列舉 178,377 個小案例、8,175,744 種可計算的組合驗證上下限。[同分與未知結果的合併試算](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

另以完整的 4、5 月合成日曆測試換版。61 天、1,098 個檔案參照與整批簽收指紋均相符。4 月可計算 20 組，5 月有 1 組月中換模型，保留其餘 19 組。跨兩月計算時，連同月初換版的另 1 組，共有 2 組不能合併。漏交一天或其中一天改用另一套晚到定義時，工具都停止跨日加總。[逐月演練與回傳狀態](docs/templates/daily_data_handoff/README.md)

**怎麼發現整天沒列進交付日曆？** 四個日曆查核指令都會列出 `calendar_coverage`。從 61 天合成日曆抽掉 4 月 12、13 日及 5 月 6 日，剩下 58 天的檔案都齊全，摘要仍會指出這三天。另以 500 份不同日期組合逐日比對，區間與件數全部一致。休業日是否需要交付，仍由來源方確認。[日曆缺口判讀](docs/templates/daily_data_handoff/README.md#handoff-calendar)

**有休業日或補班日怎麼驗收？** 可將約定日期另存為 JSON，搭配 `--expect-business-dates schedule.json` 比對。兩份合成日曆都列出 43 天，逐日檔案也都完整，只有依約交付的那份通過。另一份多列了 5 月 1 日並漏了 5 月 2 日，兩天都能定位。190 項測試及 1,500 組日期比對通過。[約定營業日的檔案格式](docs/templates/daily_data_handoff/README.md#handoff-calendar)

整批簽收現在可同時指定 `--compare-with-receipt` 和 `--expect-evidence-sha256`，先確認收據符合另存的核准指紋，再逐日找出資料變動。以三天演練副本逐一測試 54 個檔案，54 次缺檔正確要求補件，108 次修改或截斷均判定不符，全部可定位日期。14 天與 61 天的原演練資料重驗均相符。175 項測試通過。[核對已簽收版本](docs/templates/daily_data_handoff/README.md#handoff-calendar)

**畫面只看摘要，完整收據怎麼留？** 加上 `--summary --save-receipt .runtime/review/receipt.json`。工具會核對檔案內容，整批通過才建立新收據。14 天與 61 天的收據均可重驗。8 個執行緒同時寫入同一路徑，只有一份成功且可讀回，沒有覆寫或殘留暫存檔。193 項測試通過。[完整收據與回傳碼](docs/templates/daily_data_handoff/README.md#handoff-calendar)

**只拿到收據能核對哪些內容？** `--check-receipt` 配合另存的 `--expect-receipt-sha256` 可檢查收據檔案及其內部指紋。實測 14 天與 61 天合成收據中的 84、366 份清單均相符。兩份副本各把成功通知數加一，即使清單版本沒變，檔案核對仍能攔下。另以 8 個獨立程序同時保存收據，只有一份寫入成功。195 項測試通過。[離線核對方式](docs/templates/daily_data_handoff/README.md#offline-receipt)

若約定每天交付，整批查核可加 `--expect-date-range 2026-04-01 2026-05-31`。61 天合成演練的 1,098 處檔案引用及整批指紋都相符。另將 3 月 9 至 22 日的日曆對照 2 月 1 日至 3 月 20 日，雖然 14 天的證據都通過，仍攔下前段漏列的 36 天及多列的 2 天。169 項測試及 2,000 組日期比對通過。

簽收時若用了 `--problems-only`，現在也能從 `aggregation_limits` 看到哪些跨日數字不可合併。在 61 天的合成演練中，4 月 25 日更換晚到定義，單日版本全數相符，精簡摘要仍能列出單獨使用另一套定義的那一天。另兩份演練也分別列出 2 組模型變更及 1 天缺件。89 項相關測試通過。

取得成熟結果後，可直接對照已驗證的 20 組凍結名單。20 張合成訂單包含 2 張晚到、16 張準時與 2 張未知，各組都保有原 2 席。例中一組選中 1 張晚到及 1 張未知，其已知結果召回為 1／2。149 項提醒與交付測試通過，真實成效仍待營運結果。[成熟結果格式與回算指令](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

成效摘要也並列 10 組同種子的基準與候選。合成案例中，有一組換入 1 張晚到與 1 張準時，同時擠掉 1 張晚到與 1 張未知。晚到命中淨變動為零，摘要仍保留逐類的換入與換出。150 項提醒與交付測試通過。[同種子比較](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

成效可沿用交接日曆一次核對多日。兩天各有 19 張的合成案例合計 38 筆日資格，每組共有 2 席。基準有 1 筆命中、4 筆已知晚到，跨日召回為 1／4。跨日換過模型的組別保留逐日結果。164 項提醒與交付測試通過。[多日成效加總條件](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

結果尚有未知時，原入選與成功通知可各自查看召回、精確率和誤報的可能上下限。以 14 天合成交接的 543 筆未知結果獨立枚舉，逐日與合計共核對 330 組統計。原入選召回範圍為 5.85% 至 17.69%，成功通知為 3.84% 至 12.17%。同一批交接清單重驗指紋相符。[未知結果的成效上下限](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

同一份凍結名單有新一版結果時，可用 `--compare-revisions` 對照成熟進度。184 張合成訂單的兩版總數一致，逐筆核對找出 2 張新成熟、2 張在準時與晚到互換、2 張變回未知。兩份結果須沿用相同核准名冊、分數及晚到定義。[逐筆核對結果更新](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

同一組兩版合成結果也已逐筆核對 20 組凍結名單，每組 18 席。各組入選單的晚到件數都相同，但每組都有入選訂單的標註變動。98 項相關測試通過。[各組入選的標註變動](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

成熟結果換版也會對帳交運時鐘。184 張合成訂單的晚到、準時與未知件數各自相同，交運時鐘仍查到新增 2 筆、撤回 1 筆及更正 1 筆，另有 165 筆維持同一時點。[交運時鐘換版對照](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

結果換版也能檢查何時知道結果。184 張合成訂單的晚到、準時及未知件數分別維持原數，逐筆比對仍找出 2 筆新增、2 筆撤回、1 筆提早及 1 筆延後的可知時間。其餘 153 筆已知時點一致。14 天原合成簽收的完整摘要也與前一版相同。[結果可知時間的版本比較](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

可把成功送出的通知紀錄對回單日凍結名單。20 張合成訂單有 2 席，例中有 1 張留下成功紀錄，從資料齊備到送出為 150 秒；另一張仍缺成功紀錄。工具也驗過重複成功、通知不在原名單及超出時間窗的案例。156 項提醒與交付測試通過。[通知對帳格式](docs/templates/daily_data_handoff/README.md#notification-receipts)

通知紀錄可與同一版凍結名單的成熟結果一起核對。20 張合成訂單中有 2 張晚到，原名單入選 1 張晚到與 1 張準時，只有準時那張留下成功通知。原入選召回為 1／2，成功通知的召回為 0／2，另有 1 張誤報。159 項提醒與交付測試通過。[對照原入選與成功送出](docs/templates/daily_data_handoff/README.md#notification-receipts)

有交運時鐘時，摘要會直接算通知是否早於交運。40 張合成訂單有 4 筆成功通知，其中 1 筆早 5 分鐘、2 筆與交運同時或更晚、1 筆缺交運時鐘。也可單獨查看已知晚到訂單的分布。161 項提醒與交付測試通過。[交運時點對帳](docs/templates/daily_data_handoff/README.md#notification-receipts)

想知道資料齊備後還能等多久，可在通知對帳指令加 `--delay-minutes 0 5 10 15 30`。14 天合成演練中，原入選且確認晚到的訂單有 66 筆在資料齊備時仍可趕上交運前通知。等 5 分鐘有 66 筆，等 10 分鐘剩 22 筆，等 15 或 30 分鐘為 0 筆。這些數字反映合成案例的時間設定。逐日與合計共 150 組試算都已從收據獨立核對。[交運前通知試算](docs/templates/daily_data_handoff/README.md#notification-receipts)

等待時間試算會用 `dispatch_delay_coverage` 說明哪些訂單有足夠的時間紀錄。14 天演練的 643 筆已知晚到中，582 筆可比較，61 筆缺資料。原本入選的 66 筆則都可比較。90 項相關測試通過，另從明細驗算每日兩組涵蓋件數及 150 組等待時間結果。

多日通知可用交接日曆一起核對。兩天各 19 張的合成案例共有 2 個名額、2 筆成功通知，兩筆都指向同一張訂單。只有一天有資料齊備時鐘，該天從齊備到送出為 150 秒，摘要同步列出涵蓋 1 日、1 筆。167 項提醒與交付測試通過。[跨日通知核對](docs/templates/daily_data_handoff/README.md#notification-receipts)

跨日通知摘要也會獨立計算重複出現的通知編號。兩天合成案例有 2 張不同訂單共用 1 個通知編號。14 天演練中則有 23 張訂單跨日收到成功通知，所有通知編號各自唯一。[跨日通知編號核對](docs/templates/daily_data_handoff/README.md#notification-receipts)

摘要會列出這些跨日重複涉及哪些業務日，以及各日涉及幾張訂單與幾個通知編號。從 14 天合成收據獨立重算，各日件數均與摘要一致，14 天都涉及跨日重複訂單。98 項相關測試通過。[逐日重複件數](docs/templates/daily_data_handoff/README.md#notification-receipts)

通知摘要可查名冊凍結及資料齊備距觀察截止的時間。兩天合成案例的觀察截止分別距名冊凍結 50 分鐘及 0 分鐘，兩天均列入報表，資料齊備的時間則只有 1 天可查。14 天合成演練的資料齊備距截止均為 62 分鐘。[通知觀察時間](docs/templates/daily_data_handoff/README.md#notification-receipts)

比較兩版通知時，可查看只有一版申報的通知實際送出時間。縮短合成收據的觀察區間並更換通知編號後，舊版 12 筆中有 3 筆早於新版區間、5 筆在兩版共同涵蓋的時間內、4 筆晚於新版截止。正反向比對均符合逐筆計算。[通知換版與觀察區間](docs/templates/daily_data_handoff/README.md#notification-revision-comparison)

用同一份日曆重跑兩天合成交接，四個命令均通過。共核對 12 份清單、39 筆日資格及 780 筆凍結分數，十組比較的每日名額加總各為 3 席。3 席中有 2 筆成功通知，來自同一張訂單，一筆在交運前、一筆在交運後。從資料齊備到送出的中位數為 6 分鐘。另有 262 項應用與交付測試通過，公開推薦驗證核對 1,890 席商品推薦。[四項交接命令](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [通知及交運收據](docs/templates/daily_data_handoff/README.md#notification-receipts)

12 月 10 日把合成交接擴到 14 天，核對 3,759 筆每日資格、75,180 筆凍結分數及逐日計算的每組 370 席。247 筆合成成功通知中，123 筆早於交運、94 筆於交運同時或其後、30 筆缺交運時鐘。乾淨的 Windows 短路徑複本使用原摘要重驗，14 天的清單指紋與合計均相符。[整批版本與通知核對](docs/templates/daily_data_handoff/README.md#handoff-calendar)

另以夏令時間回撥的 25 小時業務日演練。兩張訂單都在當地 01:30 核准，保留 UTC 偏移後相隔一小時。一筆介於兩次核准之間才可查的歷史事件，用於後一次核准時通過，用於前一次時退回。[日界及事件可查時點](docs/templates/daily_data_handoff/README.md#handoff-check)

歷史事件查核會列出申報有使用事件及明確申報未使用的訂單數。14 天合成資料逐筆對照有 14 筆使用、3,745 筆未使用。另一合成版本把全日 184 筆明確申報為未使用時可通過，漏交其中一列則回報待補。[歷史事件明細格式](docs/templates/daily_data_handoff/README.md#handoff-check)

特徵版本查核也會按依賴列出已有對接實體及申報為空的訂單件數。14 天合成資料的賣家特徵共對接 3,759 筆。另將單日賣家特徵改為可空，184 筆中有 8 筆明確申報為空，其餘 176 筆仍通過核對。[特徵版本與對接件數](docs/templates/daily_data_handoff/README.md#handoff-check)

首批營運資料收到後，可用同一份簽收範本保存名冊與分數版本、成熟結果分母、實際通知等待，以及交運前後的證據。真實資料尚待交付，各項簽收欄維持待補。[營運覆核紀錄範本](docs/templates/daily_data_handoff/acceptance_record.template.md#operational-outcomes-receipt)

成熟結果與通知紀錄收到後，可加 `--inventory --with-evidence` 一起查六份清單。兩天合成交接各有六份齊備。另驗過分數清單換版且通知明細同時缺件的情況，盤點會同時指出兩項，也會發現通知引用的結果清單副本被改動。[收件盤點方式](docs/templates/daily_data_handoff/README.md#handoff-inventory)

收件盤點可加 `--verify-payloads`，逐檔讀取內容並核對清單申報的 SHA-256。14 天合成交接中，252 個檔案參照都和獨立計算一致。另在合成副本改動分數檔並移開事件清單，盤點同時指出兩項問題，另外 13 天均完成盤點。[收件時核對檔案內容](docs/templates/daily_data_handoff/README.md#handoff-inventory)

跨日盤點可加 `--problems-only` 取得追件清單。14 天合成演練中，摘要只列需補正的 1 天，並指出分數檔指紋不符、事件清單缺件及分數所引用的事件版本待補。追件摘要為 955 位元組，可從同一指令取得完整盤點。[多日收件追蹤](docs/templates/daily_data_handoff/README.md#handoff-calendar)

每日交接驗收會拒收含 `NaN` 或正負無限大的 JSON。合成驗證涵蓋清單和指紋已相符的明細，摘要能指出出錯的明細列。原有 14 天合成交接的 252 個檔案參照及整批簽收指紋重驗相符。[交接資料格式](docs/templates/daily_data_handoff/README.md#handoff-check)

每日提醒和推薦名冊共用讀取規則，會攔下 `1e400`、`-1e400` 這類讀取後變成無限大的數字，即使出現在巢狀備註欄位、檔案指紋也與清單相符。有限值 `1e308` 仍能正常讀取。115 項相關測試通過，14 天合成交接的 252 個檔案參照和簽收指紋也通過複驗。

交接日曆的目錄或推薦計畫的清單路徑含有 NUL 字元時，回傳 JSON 的 `mismatch` 摘要及出錯欄位。合成案例已驗過日曆盤點、整批驗收和推薦預檢比較三個入口。[交接日曆](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [推薦預檢](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

多日成熟結果可加總十組同種子比較的名額變動。兩天各 19 張的合成案例中，有一組換入 1 張晚到和 1 張準時，也換出 1 張晚到和 1 張準時，報表保留四筆變動及零淨變動。換版演練中僅受影響的一組不加總，其餘九組及逐日比較均保留。[跨日成效欄位](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

跨日通知或結果使用不同規則時，摘要會按版本列出可核對的日期。14 天合成演練中，有 2 天改了通知規則，另外 2 天改了晚到定義。兩份摘要各自找出對應日期，14 天的逐日明細均可查閱，並保留不同規則時的加總限制。[跨日規則分組](docs/templates/daily_data_handoff/README.md#notification-receipts)

成對比較也可看未知結果對差距的影響。20 張合成訂單各取 2 席，兩版已知晚到各命中 1 張，3 張未知結果讓候選的淨命中可從少 1 張到多 1 張，召回差可從減少 33.33 到增加 33.33 個百分點。另獨立核對 14 天的 150 組逐日與合計比較，94 項相關測試通過。[成對比較的上下限](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

另以最多 5 張訂單的合成集合驗算成效算式。逐一枚舉名單大小以及每筆未知結果為準時或晚到的可能，核對 9,331 組單一名單與 67,507 組相同名額的成對名單，上下限均相符，含空名單和沒有可能晚到訂單的情況。[召回及誤報範圍](docs/templates/daily_data_handoff/README.md#evaluate-frozen-outcomes)

多日通知對帳也能直接比較原入選與成功送出的成效。兩天 38 筆合成訂單日有 5 筆晚到，原入選命中 2 筆，實際成功送出命中 1 筆，召回分別為 40% 和 20%。若換模型或晚到定義，或有日期缺成熟結果，仍可對帳送出的筆數和每日成效。[跨日通知成效](docs/templates/daily_data_handoff/README.md#notification-receipts)

跨日通知摘要可查交運時點。兩天合成交接的兩筆晚到成功通知，一筆早於交運、一筆晚於交運。另一個合成案例的兩筆成功通知各早 120 秒與 300 秒，跨日中位數為 210 秒。整日缺承運商來源時，當日成功通知會計入缺交運時鐘的件數。[跨日交運統計](docs/templates/daily_data_handoff/README.md#notification-receipts)

交運統計可查看所有已知晚到中確認早於交運送出的比例。兩天合成案例有 5 筆晚到，1 筆已確認早於交運、1 筆成功通知缺交運時鐘。已確認比例為 20%，若缺時鐘的一筆也早於交運，上限為 40%。[交運前通知的分母與上限](docs/templates/daily_data_handoff/README.md#notification-receipts)

通知報表也會對照資料齊備與交運的先後。單日合成案例有 5 筆已知晚到，資料齊備時 1 筆尚未交運、3 筆已交運或同時交運，另 1 筆缺交運時鐘。14 天合成日曆的 643 筆已知晚到中，582 筆齊備早於交運，61 筆缺交運時鐘。[資料齊備與交運時點](docs/templates/daily_data_handoff/README.md#notification-receipts)

同一份 14 天合成交接有 66 筆已知晚到的入選單在交運前齊備。其中 32 筆在交運前成功送出、12 筆在交運同時或更晚送出，另 22 筆觀察已涵蓋交運但未見成功收據。逐日件數均經獨立核對，重驗的整批指紋與原收據相同。141 項交接與通知測試通過。[齊備後的通知與觀察範圍](docs/templates/daily_data_handoff/README.md#notification-receipts)

通知成效摘要可用每日名額和實際齊備時點估算交運前的涵蓋上限。14 天合成交接的 643 筆已知晚到中，依兩種時鐘可核對的理想上限為 370 筆，交運前有成功收據的為 32 筆。兩日各 1 席的合成測試中，只有一天有 2 筆可涵蓋，逐日取上限的合計為 1 筆。305 項應用與交付測試全數通過。[齊備時間與每日名額](docs/templates/daily_data_handoff/README.md#notification-receipts)

同一份 14 天合成資料也拆開交運前上限與成功通知的差距。370 個可核對的理想名額中，304 個未用於入選有機會的晚到訂單，34 張入選單觀察已涵蓋交運且無交運前成功收據，32 張在交運前送出。各日件數均以原始合成明細獨立核過。[名單及送出階段的差距](docs/templates/daily_data_handoff/README.md#notification-receipts)

`handoff_by_stage` 分別計算各階段已交運的晚到單和每日 10% 名額可命中的上限變化。另取 14 天合成副本，把交運時間放在各個交界及其後一秒。等待關帳時雖有 118 張晚到單交運，上限仍為 370。接著等待核准證據、凍結名單與取得分數時，上限各減 79、118、116，最後剩 57。已逐日從明細重算，95 項相關測試通過。[交運階段與名額](docs/templates/daily_data_handoff/README.md#notification-receipts)

**換模型後還能逐月看通知成效嗎？** `totals.monthly_before_handoff` 逐月查核同一模型的入選名單和成功收據。61 天合成演練在 5 月換模型，跨月總計仍拒絕合併。4 月需命中 406 張，實際入選 138 張，交運前送出 68 張。5 月依序為 421、144、70 張。兩個月光看入選張數就已不足。另取 14 天調整交運時點的副本，名額樂觀上限只有 114 張，低於所需 193 張。三組月度數字均從逐日明細獨立核過。[逐月判讀](docs/templates/daily_data_handoff/README.md#notification-receipts)

整批查核加 `--summary` 可只看追件資訊與逐月通知重點。61 天合成演練的完整輸出為 4,618,356 位元組，摘要為 3,427 位元組，仍保留換模型提示。4 月的 777 個名額中，入選晚到張數比三成門檻少 268 張，交運前成功的張數則少 338 張。5 月有 806 個名額，兩項差距為 277、351 張。另以 14 天和 61 天逐筆明細核對，177 項相關測試通過。[如何看驗收摘要](docs/templates/daily_data_handoff/README.md#daily-results-review)

**入選後少了哪些提醒機會？** 逐月摘要的 `selected_late_delivery` 把入選的已知晚到單按成功收據和交運時間分成六類。4 月合成案例的 138 張入選晚到單中，68 張在交運前送出、24 張在交運時或更晚送出、46 張觀察到交運仍未見成功收據。另有 1,213 張已知晚到單未入選。三個月共 75 天的明細已獨立重算，191 項測試通過。[逐月收據判讀](docs/templates/daily_data_handoff/README.md#daily-results-review)

**把結果和交運時間補齊，已送出的通知能達到三成嗎？** `observed_receipt_recall_bounds` 固定現有成功收據。14 天合成資料有 643 張已知晚到單，32 張在交運前送出。另有 543 張結果未知，其中 14 張在交運前送出，14 張有收據但缺交運時間。最保守為 32／1,172，最樂觀為 60／671，約 2.73% 至 8.94%。197 項測試通過，另列舉 3,003 個小案例的 388,884 種可計算結果，均與公式相符。[已送通知的召回範圍](docs/templates/daily_data_handoff/README.md#notification-receipts)

修正缺分數時間時的交運前樂觀上限。4 張合成晚到單有 2 張在名單凍結前或凍結當下交運，原先多算成 4 張仍有機會，修正後最多 2 張。缺時間的件數照常列出。167 項交接測試通過，另用 137,088 組時點及名額核對上限。

同一份 14 天合成交接另逐筆核對資料齊備到交運的可用時間。582 筆可量測的晚到單中位數為 9 分鐘，原入選的 66 筆中位數為 10 分鐘。跨日數字由各日逐筆秒數合併後重算。[交運前的可用時間](docs/templates/daily_data_handoff/README.md#notification-receipts)

整批簽收可用 `python -m scripts.verify_daily_delivery_calendar --calendar <日曆檔>` 保存四份摘要和逐日版本核對。兩天合成交接均確認六份清單版本一致。若盤點後替換通知清單，即使新清單單獨通過，合併驗收仍會指出版本衝突。缺通知引用的成熟結果時會列待補。[整批版本核對](docs/templates/daily_data_handoff/README.md#handoff-calendar)

整批通過後可保存 `evidence_sha256`，用 `--expect-evidence-sha256` 重驗同一批資料。兩天合成交接的原指紋重驗成功，指定其他指紋回傳 1。另確認日曆重新排版後仍能重驗，正式更換清單會改變整批指紋。[保存與重驗交付摘要](docs/templates/daily_data_handoff/README.md#handoff-calendar)

新版交接有缺件時，`--compare-with-receipt` 仍可從盤點結果指出已讀到的清單版本。14 天合成演練中查出 1 份通知清單換版、1 份特徵清單未到和各 1 個新增及移除的日期。12 天通過版本核對，整批仍待補。140 項相關測試通過。[保存與對照交付摘要](docs/templates/daily_data_handoff/README.md#handoff-calendar)

整批對照可同時加 `--verify-payloads`。14 天合成演練中，一天缺核准清單且分數檔內容有變，摘要同時指出兩項，其他 13 天通過版本核對，244 個檔案參照符合申報指紋。補回原件後，日曆 14 天、252 個檔案參照全數通過，與原簽收指紋一致。99 項相關測試通過。[部分收件時核對內容](docs/templates/daily_data_handoff/README.md#handoff-calendar)

整批簽收可加 `--problems-only` 查看需要處理的日期。14 天合成演練只列出缺事件清單、通知觀察截止太早、通知缺成熟結果連結的 3 天。11 天通過版本核對，摘要由 888,393 位元組降至 2,660 位元組，回傳碼及與舊收據比對的結果一致。[整批簽收追件](docs/templates/daily_data_handoff/README.md#handoff-calendar)

重驗時可用 `--compare-with-receipt` 帶入已存的完整摘要。兩天與單天的合成日曆互比時，摘要指出增加或移除的日期。若只換通知清單，差異只列當日該份清單。也驗過舊摘要裡的清單指紋遭改動時會被拒收。[比對已存交付摘要](docs/templates/daily_data_handoff/README.md#handoff-calendar)

同一業務日重開時，可把舊版成功通知對到新版的同種子名單。30 張合成訂單的舊版有 3 筆成功通知，新版中有 1 張仍入選、1 張仍符合資格但落榜，另 1 張已不在合格名冊。新版入選有 2 張未見舊版成功收據，可供來源方覆核。[重開前後的通知對帳](docs/templates/daily_data_handoff/README.md#notification-revision-comparison)

另以 40 張合成訂單重開日結，每版 4 席。新版 3 張未見舊成功收據的訂單中，1 張沿用原入選，2 張新入選。對照只輸出件數及版本指紋，來源方可依原通知規則覆核。297 項應用與交付測試全數通過。[重開前後的通知對帳](docs/templates/daily_data_handoff/README.md#notification-revision-comparison)

兩版都有成功紀錄時，可核對兩份通知清單。合成案例的 6 列成功紀錄涉及 5 張訂單，查到 1 筆收據在兩版重複匯出及 1 個通知編號指向不同訂單。另一個合成案例查到同一張訂單有兩個通知編號。[兩版收據比對](docs/templates/daily_data_handoff/README.md#notification-revision-comparison)

通知清單換版也會列出只出現在其中一版的通知編號件數。合成演練從 12 筆收據改為 9 筆，有 6 筆僅舊版可見、3 筆僅新版可見。其中 2 筆的送出時刻落在舊版觀察截止當下或之前，可交來源方覆核。[通知清單換版的送出時點](docs/templates/daily_data_handoff/README.md#notification-revision-comparison)

日結紀錄和本地入庫收據若誤指向同一個檔案，收件盤點會列出兩個衝突欄位，並保留其他清單的缺件狀態。合成案例與完整對帳皆判定需補正。134 項提醒與交付測試通過。[收件時的檔案欄位檢查](docs/templates/daily_data_handoff/README.md#handoff-inventory)

兩個檔名以硬連結指向同一實體檔案時，收件盤點與核准對帳也會列為角色衝突。以相同內容寫入兩份獨立流水檔的對照案例可通過，14 天合成交接及原簽收指紋重驗相符。[交接檔案角色檢查](docs/templates/daily_data_handoff/README.md#handoff-inventory)

同日兩版凍結分數也可逐組核對入選變動。合成演練從 19 張擴為 20 張後，每組名額由 1 席變為 2 席。19 組各保留 1 張並新增 1 張，換過模型的 1 組則移除原 1 張、新增 2 張。摘要只列計數及兩版指紋。131 項提醒與交付測試通過。[重開後核對入選名單](docs/templates/daily_data_handoff/README.md#核對同一名冊的凍結分數與每日名額)

同一天重排後，可試算先前成功通知仍占名額時，還能通知幾張新訂單。合成例中新版 40 張有 4 席，舊版已成功通知 3 張，剩下 1 席。新版入選但未見舊收據的 3 張若全補送，會多出 2 張。若新版只剩 9 張，當日名額為零，舊版 3 張須另行覆核。工具只列出件數，不發送通知。[同日累計名額](docs/templates/daily_data_handoff/README.md)

### 等到核准日結束，還有多少晚到訂單尚未交運？

在 Olist 的 2017 年 12 月、2018 年 2 月及 4 月，19,316 張快照核准訂單中，有 18,833 張符合原研究的送達標籤資格，其中 1,642 張晚到。以原始核准日期的翌日零時作為模擬查看起點，逐一核對快照的送達、承諾日與交運時間。1,634 張晚到單的交運時間落在核准和送達之間，另有 8 張缺少合格的交運時鐘。

| 距核准日結束 | 仍未送達（共 1,642 張晚到單） | 尚未到承諾日截止 | 仍未交運（共 1,634 張有合格時鐘） |
| --- | --- | --- | --- |
| 0 小時 | 1,642 | 1,642 | 1,505（92.1%） |
| 12 小時 | 1,642 | 1,642 | 1,466（89.7%） |
| 24 小時 | 1,642 | 1,641 | 1,157（70.8%） |
| 48 小時 | 1,642 | 1,641 | 854（52.3%） |

兩天內仍可觀察到全部歷史晚到單，但交運前能遇到的訂單少了 651 張。這次按快照事件時間量測可查看的範圍。營運的實際日結與首次可查時間仍需上游對帳。可用 `python -m scripts.audit_daily_close_timing --check` 從原始表重算，所有逐月與合計數亦已用訂單 CSV 獨立核對。[逐月數字與來源指紋](reports/mainline/olist_daily_close_timing_20261207.json)

### 每日 10% 實際有多少名額？

同一份歷史快照有 89 個曆日。逐日取整共有 1,890 席，其中 4 月有 3 日不足 10 張訂單，名額為零。三個月合併取 10% 會多算 41 席；若只保留後來可標註的已送達訂單，逐日名額會少 45 席。數字皆由原始訂單 CSV 獨立核過，營運的每日資格仍待上游名冊確認。[每日名額報告](reports/mainline/olist_daily_budget_capacity_20261207.json)

| 快照期間 | 核准訂單 | 每日名額合計 | 整段一次取整 | 僅已標註訂單的每日名額 |
| --- | ---: | ---: | ---: | ---: |
| 2017 年 12 月 | 5,832 | 567 | 583 | 554 |
| 2018 年 2 月 | 6,706 | 658 | 670 | 641 |
| 2018 年 4 月 | 6,778 | 665 | 677 | 650 |
| 三個月 | 19,316 | 1,890 | 1,931 | 1,845 |

可執行 `python -m scripts.audit_daily_close_timing --budget --check` 從原始表重算。

### 固定名額能在交運前涵蓋多少晚到訂單？

同一批 Olist 開發資料共 1,890 個每日名額。用事後已知的晚到結果，將每天仍未交運的晚到單與當日名額取較小值，再把各日加總。這個上限描述歷史快照裡的可選範圍。實際能挑中多少，仍需用當時可取得的資料驗證模型。[逐月上限與來源指紋](reports/mainline/olist_daily_budget_before_handoff_20261208.json)

| 模擬距核准日結束 | 仍未交運的晚到單 | 每日名額下最多可涵蓋 | 晚到單超過名額的日數 |
| --- | ---: | ---: | ---: |
| 0 小時 | 1,505 | 1,218 | 24 |
| 15 分鐘 | 1,504 | 1,218 | 24 |
| 30 分鐘 | 1,495 | 1,214 | 24 |
| 1 小時 | 1,490 | 1,212 | 24 |
| 2 小時 | 1,476 | 1,207 | 24 |
| 4 小時 | 1,474 | 1,207 | 24 |
| 6 小時 | 1,473 | 1,207 | 24 |
| 12 小時 | 1,466 | 1,201 | 24 |
| 24 小時 | 1,157 | 1,028 | 16 |
| 48 小時 | 854 | 806 | 7 |

原四個時點可用 `python -m scripts.audit_daily_close_timing --handoff-budget --check` 重算。自訂時點可執行 `python -m scripts.audit_daily_close_timing --handoff-budget --minutes 0 15 30 60 120 240 360 720 1440 2880`。十個時點的合計均和原始訂單 CSV 的獨立計算相符。這三個歷史開發月中，從日結到 1 小時，交運前的已知晚到單少了 15 張，每日名額下的可涵蓋上限少了 6 張。

**日結時就固定名單，晚一點送會錯過幾張？** 在這三個開發月，假設事後知道哪些訂單會晚到，每天都能用原本的 10% 名額，挑到最多有可靠交運時間且日結時尚未交運的晚到單。共可挑 1,218 張。選定後不換單、不跨日借名額。即使起點一樣，挑中較早交運的訂單會比挑中較晚交運的更容易錯過。

| 日結後等待 | 固定名單仍來得及 | 已錯過 | 選哪張會影響結果的天數 |
| --- | ---: | ---: | ---: |
| 15 分鐘 | 1,217 至 1,218 | 0 至 1 | 1 |
| 1 小時 | 1,203 至 1,212 | 6 至 15 | 6 |
| 12 小時 | 1,179 至 1,201 | 17 至 39 | 10 |
| 24 小時 | 871 至 1,028 | 190 至 347 | 18 |

執行 `python -m scripts.audit_daily_close_timing --handoff-budget --minutes 0 15 60 720 1440` 後看 `fixed_midnight_selection`。每一天分別選最早、最晚交運的一組，剛好在送出時交運也算錯過。另從訂單 CSV 排序核對 31 個時點，逐月與合計共 124 組都相符。這是理想名單的兩個極端，無法推論模型實際會挑哪一組。

可用 `python -m scripts.audit_daily_close_timing --check-all` 一次重算日結時序、每日名額與交運前上限。程式以同一份來源快照完成三項核對，並在計算前後驗原始檔指紋。Windows 實測逐份重算共 57.5 秒，合併執行約 19.9 秒，三份結果都與已提交的報告相符。

12 月 10 日下午再從原始資料重跑 `--check-all`，23.51 秒內對回三份報告。範圍是 2017 年 12 月、2018 年 2 月與 4 月的 Olist 歷史開發資料。[日結時序](reports/mainline/olist_daily_close_timing_20261207.json) · [固定每日名額](reports/mainline/olist_daily_budget_capacity_20261207.json) · [交運前上限](reports/mainline/olist_daily_budget_before_handoff_20261208.json)

12 月 11 日從同一份原始快照重驗三份報告，另用訂單 CSV 逐日重算 0、15、30、45、60 分鐘，在三個月及合計的 20 組對照均相符。日結後 45 分鐘的理想上限為 1,213 張。到一小時共少 6 個名額，分布於 5 天，三個月依序少 1、1、4 個。這些數字使用已知結果回看歷史開發快照。[交運前上限重算](scripts/audit_daily_close_timing.py)

**8 張缺少合格交運時間的晚到單，對每日上限有多大影響？** 日結當下，已確認可涵蓋的上限為 1,218 張。即使 8 張都還沒交運，也只會增加 7 張至 1,225 張，因為還要看當日有沒有剩餘名額。日結後 24 小時的兩種上限則為 1,028 與 1,036 張。這是三個歷史開發月的事後試算。用 `--handoff-budget --minutes 0 60 1440` 可查看 `carrier_clock_sensitivity`，已送達的訂單會排除於可增加件數之外。以原始訂單 CSV 獨立重算 13 個時點，逐月與合計共 52 組均相符。

**日結後等多久，才會失去第一個交運前提醒機會？** 用 `--handoff-budget --minutes 0` 讀取 `ceiling_loss_times`。每天固定取核准數的 10% 無條件捨去。只計有可靠交運時間的已知晚到單，到達交運時刻即排除該訂單。當天有多張候選時，最先交運的一張未必會影響上限。

**每日 10% 名額最晚何時還有機會涵蓋三成晚到單？** 用 `python -m scripts.audit_daily_close_timing --handoff-budget --minutes 0 1440 4320 5760` 查看 `target_30_percent_window`。下表以所有已知晚到單為分母，命中門檻向上取整，列出日結後首次低於門檻的時間。到達該時刻就已來不及。樂觀情境假設缺少合格交運時間的訂單直到送達前都能提醒。

**如果週末不處理，週一還趕得上嗎？** 用 `python -m scripts.audit_daily_close_timing --handoff-budget --minutes 540 1380` 查 `weekday_deferral`。依 Olist 原始時間，週六、日的覆核順延到週一同一時刻，未扣除假日。每個核准日仍分別取 10% 名額並無條件捨去，不能互借。交運時間恰好等於覆核時間也算趕不上。

三個歷史開發月的 25 個核准日共 501 席會順延。上午 9 點覆核時，順延期間有 6 筆晚到單交運，考慮各日名額後只少 2 筆，理論上限由 1,206 降為 1,204。兩筆都在 2018 年 2 月。若將仍未送達但缺可靠交運時間的訂單也列為可能，順延後上限為 1,211 筆。晚上 11 點覆核時則有 80 筆在順延期間交運，上限少 43 筆。獨立從訂單 CSV 重算 24 個整點，各月及合計共 96 組結果相符。這項試算假設事先知道誰會晚到，無法代表實際召回。

**週一最多要處理多少席？** 同一指令的 `weekday_deferral.review_load` 按實際排定的覆核日加總名額。上午 9 點覆核時，三個月共 1,890 席落在 62 個覆核日，其中 12 天合併了多個核准日的名額。2017 年 12 月 4 日為 79 席，分別來自 25、36、18 席，原本該月單日最多 42 席。2018 年 2 月的尖峰由 36 增至 68 席，出現在 2 月 19 日。4 月最高仍是 4 月 25 日的 99 席，並非週一。

另有 66 席排到核准月份結束後。統計只含上述月份的核准單，不含相鄰月份可能另有的工作量，也未排除國定假日。已用 CSV 獨立核對 9 組等待時間，各月和合計共 36 組。

**若每日能覆核的席數有限，三成目標還有機會嗎？** 查 `weekday_deferral.target_review_limit`。上午 9 點且週末順延時，三個月合計的理論下限為每天 9 席，但 2018 年 2 月單獨計算至少需 14 席。每日 13 席最多只能涵蓋 256 張，低於當月目標 267 張。此試算假設完全選對，不能直接用來排班。[逐月數字與 264 組驗算](docs/OLIST_WEEKDAY_REVIEW.md)

在同一指令加 `--review-limits 9 14 40 99`，可查 [每日容量試算](docs/OLIST_WEEKDAY_REVIEW.md#review-limits)。上午 9 點且每個覆核日最多 40 席，三個月有 12 天超出容量，262 席無法處理，理論可涵蓋的晚到單由 1,204 張降至 1,099 張。已用原始 CSV 逐一驗算 2,376 組結果。

也可用 `--weekday-slots 40 40 40 40 40 --weekday-slots 64 33 33 33 33` [比較工作日排法](docs/OLIST_WEEKDAY_REVIEW.md#weekday-slots)。同樣在上午 9 點、共 2,480 席有單日容量下，增加週一席數能讓三個開發月份的超量由 262 降到 104 席，可靠交運時間下的晚到單涵蓋上限由 1,099 升至 1,174 張。原核准日的 10% 名額不變。

若同時固定每完整週 200 席、有單日總計 2,480 席，上午 9 點有 708,561 種整數排法。從週一到週五各排 40、23、73、30、34 席，在這三個開發月份最多比每天 40 席多處理 35 席，可靠時間的涵蓋上限只增加 2 張。[重跑固定容量比較](docs/OLIST_WEEKDAY_REVIEW.md#equal-capacity)

週末順延到週一時，要[先覆核較早還是較晚核准的訂單](docs/OLIST_WEEKDAY_REVIEW.md#review-order)？上午 9 點、週一到週五各 40 席的試算中，兩種順序的三個月合計上限都是 1,068 張。拆月看，2017 年 12 月和 2018 年 2 月先舊單分別多 7、5 張，2018 年 4 月則是先新單多 12 張。這是 Olist 開發資料的回顧上限。

同樣每天 40 席，改成[各核准日輪流分一席](docs/OLIST_WEEKDAY_REVIEW.md#round-robin)，從舊單開始時，完全分不到名額的核准日由 7 天降至 0 天，但只拿到部分名額的從 11 天增至 29 天。Olist 三個開發月的涵蓋上限從 1,068 增至 1,095 張，總處理量仍是 1,628 席。

用 `python -m scripts.verify_olist_equal_capacity --compare-order` 重跑[相同容量的四種覆核順序](docs/OLIST_WEEKDAY_REVIEW.md#same-capacity-order)。固定每週和有單日總席數後，把每天 40 席換成 40、23、73、30、34 席，四種順序的涵蓋上限都只增加 2 張。同一份班表從先排完舊單改為從舊單起輪流分，上限增加 27 張。

[每日最低覆核容量](docs/OLIST_WEEKDAY_REVIEW.md#order-thresholds)會隨處理順序而變。2018 年 2 月上午 9 點若先排完新單，每天 14 席最多涵蓋 265 張，距三成還差 2 張，15 席才有機會。兩種輪流分配方式在 14 席時都能涵蓋 274 張。

把事後挑選換成[只按核准時間排入名單](docs/OLIST_WEEKDAY_REVIEW.md#approval-queue)後，上午 9 點、每天 40 席、先處理較早核准的批次時，批內先挑較早核准的訂單有 112 張已知晚到單還來得及，先挑較晚核准的有 136 張。三成目標需 493 張，兩種都不足。三份歷史報告在修正混合日期格式的解析後也已重驗相符。

同一份 1,628 席的回放中，批內先挑晚單時，1,466 張仍趕得上交運的已知晚到單中，有 1,307 張沒入選、23 張入選卻排不到覆核、136 張進入覆核。[按入選、覆核、交運狀態逐項對帳](docs/OLIST_WEEKDAY_REVIEW.md#late-flow)後可以看出，單靠增加覆核能力仍無法補足三成缺口。

把早、晚兩份核准名單合併去重後，即使已知哪些訂單會晚到，按原本分到各核准日的席數重挑，三個月[最多涵蓋 265 張](docs/OLIST_WEEKDAY_REVIEW.md#approval-pool)，離三成仍差 228 張。這代表下一步要檢查兩份名單都沒挑到的訂單。

[兩份名單都沒選到的訂單](docs/OLIST_WEEKDAY_REVIEW.md#approval-misses)共有 15,536 張，其中 1,307 張已知晚到。以上午 9 點、週末順延計算，仍有 1,171 張在交運前。這些訂單是下一輪要辨識的候選，換入時仍須遵守原核准日的 10% 名額。

改挑[下單到核准等最久的訂單](docs/OLIST_WEEKDAY_REVIEW.md#approval-wait)時，三個開發月有 148 張已知晚到單在覆核時仍未交運。和先挑較晚核准的訂單相比，換進 142 張、換掉 130 張來得及的晚到單，合計多 12 張，但 2018 年 2 月少了 20 張。這個選項只用於回放比較。

執行 `python -m scripts.compare_olist_review_queues --minutes 540 --compare-approval-wait --markdown` 可直接看[中文月別回放](docs/OLIST_WEEKDAY_REVIEW.md#queue-markdown)，分開列出三種事前排序、換入換出和事後上限。兩種顯示模式共 2,112 列都已核對原始 JSON。

[三份名單合併去重](docs/OLIST_WEEKDAY_REVIEW.md#expanded-pool)後，上午 9 點、每天 40 席、跨日先處理舊單，最多可涵蓋 379 張已知晚到單。比早晚兩份名單多 114 張，但距離三成所需的 493 張仍差 114 張。這個數字假設能事後選對每一席，不能當成排序成績。

中文回放同時指定 `--compare-approval-wait --markdown`，第三張表就會列出新增機會、名額不足及三成缺口。33 個時點共 1,584 列核對相符，不含第三份名單的 1,056 列輸出不變。

再加 [`--random-reference`](docs/OLIST_WEEKDAY_REVIEW.md#random-reference) 可對照同名額隨機抽單。上午 9 點、每天 40 席、跨日先舊單，隨機平均涵蓋 123.95 張，等待核准最久的名單涵蓋 148 張。但 2 月只有 62 張，低於該月隨機平均 67.31 張。三個月的差異仍不足以採用。

同一台 Windows 電腦跑 1,056 組每日抽單條件，計算平均和百分位的 CPU 時間從 168.5 秒降到 24.3 秒。這段計時不含讀取原始資料與組報表。33 個時點的完整 JSON 和 528 列中文表各自與調整前逐位元組相同。

用 [`--compare-times`](docs/OLIST_WEEKDAY_REVIEW.md#compare-times) 比較同一份名單的不同覆核時點。每天 40 席、先舊單、批內挑等核准最久的訂單，日結後 9 小時和 10 小時都能趕上 148 張。改為 17 小時剩 140 張。改為 33 小時只剩 108 張，其中 34 張因時點錯過交運，另有 17 張失去覆核席位、11 張新取得席位。

加上 [`--review-window`](docs/OLIST_WEEKDAY_REVIEW.md#review-window) 可查不換席位時，保留原命中的最晚時刻。在上述排班下，等核准最久的名單到 10:54 仍保留原本 148 張，10:55 首次少一張。至少保留其中九成的最晚時刻為 19:05。六種排班的 6,912 組時限均已從原始訂單逐分鐘核對。

用 [`scripts.compare_olist_review_shifts`](docs/OLIST_WEEKDAY_REVIEW.md#review-shifts) 代入人數和逐張耗時。在上述名單和排班下，假設一人從 9 點到 17 點連續處理，每張 10 分鐘，1,628 張可以全部做完，仍有 2 張在排隊或處理中交運。每張 15 分鐘則有 105 張做不完，確定能趕上交運的晚到單剩 136 張。這些人力和耗時是假設值。

同一指令加入 [`--staffing --markdown`](docs/OLIST_WEEKDAY_REVIEW.md#staffing)，可分開看做完全部工作和保留原有命中的人數下限。一人連續 8 小時每張 720 秒，剛好做完單日最多的 40 張。若要保留三個月原有的 148 張命中，需要兩人。這兩個下限均按原來的排序和名額計算。

排序比較指令加 [`--outcome-bounds`](docs/OLIST_WEEKDAY_REVIEW.md#unknown-outcome-bounds) 可查未知結果對三成目標的影響。上午 9 點、每天 40 席、跨日先舊單，等最久的名單即使用最有利假設也只有 196／1,688。再假設事先知道結果並合併三份候選，最多 500／1,760，仍差 28 張。即使排進 2 月全部 658 席，該月最有利的合併上限也只有 250／930，差 29 張。

若只看已知晚到且交運時間已確認的訂單，加入 [`--candidate-gap`](docs/OLIST_WEEKDAY_REVIEW.md#candidate-gap) 可查還需要多少名單外候選。2 月先舊單時，三份合併上限 181 張，離 267 張還差 86 張。每天最多換入 3 張，即使全都選對也只能補 72 張。放寬到每天 4 張才有機會，至少要改動 22 個核准日。總名額維持每日一成。

用 [`python -m scripts.verify_olist_queue_inputs`](docs/OLIST_WEEKDAY_REVIEW.md#queue-inputs) 只靠訂單編號、下單及核准時間重排，三份名單共 5,670 席逐一相符。三個月 89 個曆日中，2018 年 4 月 21 至 23 日沒有匯出核准紀錄。24 日共核准 990 張，其中 614 張在前三天下單。匯出檔不能證明前三天確實零單，也不能證明資料當時已收齊。

加上 [`--review-after-gaps`](docs/OLIST_WEEKDAY_REVIEW.md#after-gaps) 可檢查月內缺日後首批訂單。4 月 24 日的 99 個名額中，隔天上午 9 點排進 40 席，59 張未排入。全批有 11 張已知晚到且確定尚未交運。早單、晚單和等最久三種排序的前 40 張各趕上 0、1、0 張，三份完整候選合併後也只涵蓋其中 6 張。

加上 `--trace-gaps` 可從[下單日反查同月核准流向](docs/OLIST_WEEKDAY_REVIEW.md#purchase-trace)。2018 年 4 月 21 至 23 日雖然查不到核准紀錄，仍有 641 張訂單在這三天下單。其中 614 張於 24 日核准、26 張於 25 日核准、1 張於 27 日核准。每日名額照原核准日計算。

用 [`--audit-clocks`](docs/OLIST_WEEKDAY_REVIEW.md#handoff-clocks) 可在凍結名單後查交運時間。三個開發月共有 435 張交運早於核准，其中 383 張集中在 4 月 24 日。1,642 張已知晚到單中有 8 張時間倒置，原試算已把它們列為無法確認交運時間。

用 `python -m scripts.compare_olist_review_queues --tie-sensitivity --compare-approval-wait --markdown` 檢查[入選與覆核時的同分影響](docs/OLIST_WEEKDAY_REVIEW.md#tie-impact)。上午 9 點、每日 40 席、先舊單，早單的 112 張命中最多增至 113 張，晚單和等最久的 136、148 張都不變。光靠調整同分順序無法接近 493 張的目標。

加上 [`--outside-slots 0 1 2 4`](docs/OLIST_WEEKDAY_REVIEW.md#outside-slots) 可固定原本排入的席數，從各核准日覆核名單的最後幾席改抽名單外訂單。三份名單、上午 9 點、工作日 40 席、先舊單、每批最多換 4 席，等最久的排序平均只多命中 0.79 張。即使換入時全都挑對，合計最多 414 張，仍差 79 張。

同一份報表另列[保留前段排序時的換入下限](docs/OLIST_WEEKDAY_REVIEW.md#outside-requirements)。2 月原晚單排序能趕上 82 張，離三成尚缺 185 張。即使從名單外挑選時都能挑對，也至少要從覆核尾端換 194 席。若每個核准日限換 10 席，至少要換 219 席。

[Olist 覆核指南](docs/OLIST_WEEKDAY_REVIEW.md#quick-check)已在乾淨複本重跑 37 個不同指令，得到 22 份中文報表、4,141 列資料和 15 份 JSON。36 個既有輸出和兩份不同換行設定的複本相符，新增 72 列逐張加權工時表也和原驗算結果一致。查核順序可從來源、缺日、同人力換單及不同排班四步開始。

用 [`python -m scripts.verify_olist_queue_inputs --gap-report`](docs/OLIST_WEEKDAY_REVIEW.md#gap-report) 一次核對三個開發月的缺日、下單流向、交運時間和缺日後首次覆核。4 月 24 日核准單中，隔天 9 點仍有 11 張已知晚到單來得及。三份候選合併涵蓋 6 張，5 張都未入選。按核准時間由晚到早排，前 40 席涵蓋 1 張，另有 2 張入選卻排在 40 席之外。這是歷史試算，仍待核對原始資料何時可見。

[名單外的晚到單集中在哪幾天？](docs/OLIST_WEEKDAY_REVIEW.md#gap-concentration) 上午 9 點仍有機會卻漏選的 1,040 張分布在 85 個核准日。即使知道每張單的結果，也要挑出至少 18 天才能涵蓋一半。每天 40 席、跨日先舊單時，假設先保留三份候選的有效命中，名單外最多換入 689 張，另有 351 張受席位限制。這是三個開發月的事後上限。

[人力和每日名額分開看](docs/OLIST_WEEKDAY_REVIEW.md#gap-capacity)。在這 351 張中，就算增加人力讓每日一成名額全數排入，最多再容納 89 張。另有 262 張仍放不進原核准日的名額，其中 241 張在 2 月。候選內另有 47 張受人力限制，未算入上述 351 張。

[依各批名額加權分席](docs/OLIST_WEEKDAY_REVIEW.md#weighted-review)時，上午 9 點共覆核 1,628 席，與先舊單相同。「等最久」排序的交運前命中從 148 張增至 157 張，早單從 112 張降至 109 張，晚單從 136 張降至 135 張。三個開發月合計有 1,642 張已知晚到單，157 張僅占 9.56%，離三成所需的 493 張仍差 336 張。

[逐日比對換入與換出](docs/OLIST_WEEKDAY_REVIEW.md#review-order-changes)後，上午 9 點的「等最久」名單有 107 席更換。換入命中 15 張，換出命中 6 張。10 個有換單的覆核日中，6 天改善、3 天持平、1 天退步。2 月 19 日及 26 日各淨增 3 張，扣掉其中一天仍淨增 6 張。

[把結果未知和交運時間缺漏一起計入](docs/OLIST_WEEKDAY_REVIEW.md#review-order-bounds)，上午 9 點同樣覆核 1,628 席，等最久改用加權先舊，三個開發月合計可能多命中 7 至 15 張。12 月單月則介於少 1 張到多 2 張。這個範圍只說明同一批歷史訂單的差異，尚無法保證每月改善。

[每天 1 至 100 席與 9 個整點的比較](docs/OLIST_WEEKDAY_REVIEW.md#weighted-grid)顯示，固定 40 席時「等最久」改用加權先舊多命中 8 至 9 張。換成人力和時間都不同的 900 組試算，合計改善 428 組、持平 300 組、退步 172 組。只有 109 組每個月都改善，376 組至少一個月退步。先確認真實排班再判斷適用性。

[考慮換入與換出的未確認結果](docs/OLIST_WEEKDAY_REVIEW.md#weighted-grid-bounds)後，「等最久」在不利假設下仍每月改善的有 18 組，集中在每天 51 或 52 席。上午 9 點兩組都能在交運前命中 166 張已知晚到單，離三成還差 327 張。這是同一批開發資料上的排班比較，不能據此決定增員。

[把排隊和處理時間算進去](docs/OLIST_WEEKDAY_REVIEW.md#weighted-shift)，每天 40 席，上午 9 點到下午 5 點，等最久配加權先舊在開工時有 157 張可能趕上交運。若 1 人每張花 10 分鐘，能及時完成 156 張。每張花 15 分鐘時降為 142 張。兩人同時處理時兩種耗時都能保留 157 張，仍差 336 張。這項試算假設沒有休息，需另核對實際工時和通知回條。

[每天最多排入 40、51 或 52 張](docs/OLIST_WEEKDAY_REVIEW.md#weighted-shift-capacity)時，若 1 人每張需 15 分鐘，三種排班合計都只能做完 1,523 張、命中 142 張。改為每張 10 分鐘，51 席比 40 席多做完 86 張、多命中 5 張。三種容量已逐月核對，排入量與完成量要分開評估。

[候選要往後多看幾名？](docs/OLIST_CANDIDATE_REVIEW.md#depth) 固定每日 10%、工作日 40 席及加權先舊，上午 9 點三份名單各多看 5 名，合計的事後上限可達 505 張，2 月仍差 17 張、4 月差 7 張。各多看 7 名後，去重候選由 5,261 增至 6,694 張，這兩個月都必須挑對每一個可用機會才能達標。用 `python -m scripts.compare_olist_candidate_depth --markdown` 可重跑。

[只用訂單時間挑選](docs/OLIST_CANDIDATE_REVIEW.md#clock-rules)時，等最久、輪流、積分與分組在相同 1,628 席分別命中 157、129、136、141 張。分組讓 630 張原名單外的訂單進入覆核，但全部換入只多命中 60 張，同時失去 76 張原命中。保留原比較基準，未改動凍結模型。

[逐張工時與換單](docs/OLIST_CANDIDATE_REVIEW.md#paired-shift)會分開計算換入換出，以及兩邊都有入選的訂單因排隊改變而增加或失去的命中。加權先舊、1 人每張 15 分鐘時，分組法換單少了 14 張命中，保留的訂單另多 5 張趕上交運，合計從 142 降至 133 張。

[計入工時後的候選上限](docs/OLIST_CANDIDATE_REVIEW.md#timed-depth)顯示，1 人每張 15 分鐘，每份多看 7 名時，合計最多命中 519 張。2 月的上限卻只有 256 張，至少要多看 9 名才有可能達到 267 張。即使做到這一步，仍須有方法在事前挑對並排好順序。

[定案前查交運紀錄](docs/OLIST_CANDIDATE_REVIEW.md#visible-handoffs)的開發試算中，若紀錄即時可查，按等最久挑單、加權先舊的 1,628 席有 439 張換入，開工命中從 157 增至 202 張，距三成還差 291 張。紀錄晚一天可查則只增至 166 張。用 `python -m scripts.compare_olist_visible_handoffs --markdown` 重跑。實際可查時間、整單交運及通知仍待確認。

[查完交運再逐張覆核](docs/OLIST_CANDIDATE_REVIEW.md#visible-shift)時，1 人每張 15 分鐘，若交運即時可查，班內命中從 142 張增至 193 張。多出 40 張換入命中，另有 11 張原名單的訂單因排隊提前而趕上。入庫延遲一天只剩 152 張。

[新增命中的逐日分布](docs/OLIST_CANDIDATE_REVIEW.md#visible-days)顯示，1 人每張 15 分鐘、假設交運即時可查，新增的 51 張命中分布在 31 個核准日。扣掉全部 13 個有交運早於核准紀錄的日期，仍多 47 張。4 月 24 日有 383 筆時間異常，當天沒有貢獻增益。

[入庫時間要多快？](docs/OLIST_CANDIDATE_REVIEW.md#lag-limits) 若每張 15 分鐘、1 人覆核，要讓三個月各自保留至少九成新增命中，模擬的共同入庫延遲最多 451 分鐘。晚一分鐘，2 月就從 18 張增益降為 17 張。只看合計可到 533 分鐘，此時 2 月已低於九成。

[若交運紀錄漏登](docs/OLIST_CANDIDATE_REVIEW.md#missing-scans)，即使其他紀錄立即可查，2 月仍有 6 筆紀錄各自漏掉一筆就可能少命中 2 張，增益由 19 張降到 17 張。驗收時需同時確認入庫延遲和紀錄完整性。

若[誤把還能處理的訂單排除](docs/OLIST_CANDIDATE_REVIEW.md#scan-errors)，按每張 15 分鐘、交運即時可查試算，最多錯 5 張時，僅誤排除仍至少多中 46 張。若這 5 張也可能是漏登，下限降到 45 張，低於保留九成增益所需的 46 張。這是三個開發月合計的最差組合，沒有估算實際錯誤率。

用第二個來源[從原排序前段複查交運](docs/OLIST_CANDIDATE_REVIEW.md#prefix-checks)，即時可查且整期最多錯 5 張時，每日要查到第 24 名或提早排滿，共查 1,571 張，才把合計淨增下限從 45 提到 46 張。分月看，2 月需查到第 46 名才保住該月九成增益。先向來源方追查 2 月 28 日的登錄差異和查詢成本。

若[複查占用班內時間](docs/OLIST_CANDIDATE_REVIEW.md#check-seconds)，每張只花 1 秒也會失去原本剛好能在下班時完成的 16 席。即時可查、整期最多錯 5 張時，查前 24 名的淨增下限從 46 降為 44 張，比不複查少 1 張。查前 46 名、每張 15 秒則下限為 48 張，但 2 月仍少 1 張才保住該月九成增益。

若[只用班內餘裕複查](docs/OLIST_CANDIDATE_REVIEW.md#keep-finishes)，每張查 15 秒，前 24 名共排入 1,038 次查詢。跳過沒有餘裕的 16 班，可保留 1,523 個完工位置。整期最多錯 5 張時，仍至少多中 46 張。每月分別容許錯 5 張時，三個月都未保住各自九成增益。

[覆核後還能等多久？](docs/OLIST_CANDIDATE_REVIEW.md#dispatch-delay) 若交運立即可查、1 人每張覆核 15 分鐘，193 張完工時仍來得及的已知晚到單，假設通知再等 15 分鐘才送達，剩 192 張，等 60 分鐘剩 191 張。各月都要保留各自九成完工命中時，共同等待上限為 295 分鐘。這個上限只反映開發期的交運時間，沒有實際通知回條。

若[通知必須班內送達](docs/OLIST_CANDIDATE_REVIEW.md#dispatch-close)，同樣等 60 分鐘只剩 178 張。原先的 193 張中，2 張已交運，另 13 張超過下班時間。要讓每月都保留九成，等待最多 45 分鐘，受限於 12 月。正式判讀前需確認下班後是否仍能送達及回條所記的時間。

把 8 小時的班往前移，結果取決於[開工前看得到多少交運紀錄](docs/OLIST_CANDIDATE_REVIEW.md#dispatch-start)。1 人每張 15 分鐘、通知等 60 分鐘且限班內送達。若交運立即可查，07:00 比 09:00 多 3 張。若入庫延遲 451 分鐘，07:00 換來 3 張卻失去 9 張，合計少 6 張。調班前需先量測入庫時間。

真實交接可以另附[交運首次可查證據](docs/templates/daily_data_handoff/README.md#carrier-visibility)。核對 100 個合成業務日、2,108 張訂單，1,976 筆交運紀錄中有 1,580 筆能算入庫等待、396 筆時間未知。加上這些欄位沒有改變各日 20 組入選名單、通知統計和原覆核表。

執行[交運可查時間演練](docs/templates/daily_data_handoff/README.md#rehearse-visibility)可核對兩個時點的差別。14 天合成資料中有 279 筆交運，其中 57 筆可查時間未知。3 月 5 日有一筆恰於凍結時可查，凍結前只能查到 1 筆，等分數就緒時可查到 2 筆。演練不發送通知。

修訂時可用[逐張比對可查時間](docs/templates/daily_data_handoff/README.md#visibility-revisions)查出總數看不出的變動。以同一批 279 筆合成交運測兩種延遲和缺漏設定，可查時間由 224 筆變 222 筆，逐張看有 53 筆補齊、55 筆轉為未知、2 筆兩版都未知。其餘 169 筆才可比較等待長短。

離線讀取收據摘要時也會[核對交運時間與張數](docs/templates/daily_data_handoff/README.md#visibility-archive)。9 份合成收據共 114 個業務日、2,406 張訂單通過。逐欄移除、把數值換成布林值或改錯筆數後，重新計算檔案指紋再讀，542 次不一致都被拒絕。

中文覆核表可加 [`--show-visibility`](docs/templates/daily_data_handoff/README.md#visibility-review)，逐日列出名單凍結和分數就緒前可查的交運。9 份合成收據的 342 列均對回原始演練紀錄，另存再核對也一致。114 天中有 9 天缺就緒時間，仍保留當天的凍結資料。265 項交接測試通過。

重跑前先執行 [`python -m scripts.verify_olist_queue_inputs --check-sources markdown`](docs/OLIST_WEEKDAY_REVIEW.md#check-sources)，一次查完六份 Olist CSV 的位置、大小與指紋。缺檔時列出完整清單並提示合成演練。實測六份來源均相符，核對歷史報告、缺日、排序和人力的四份輸出都與加入來源盤點前逐位元組一致。

| 歷史開發月 | 至少命中／晚到 | 只採可靠交運時間 | 樂觀情境 |
| --- | ---: | ---: | ---: |
| 2017 年 12 月 | 134／446 | 138 小時 13 分 | 138 小時 52 分 46 秒 |
| 2018 年 2 月 | 267／890 | 97 小時 14 分 30 秒 | 97 小時 23 分 57 秒 |
| 2018 年 4 月 | 92／306 | 88 小時 39 分 34 秒 | 92 小時 28 分 24 秒 |

日結後 96 小時，三個月合計仍有機會命中 539 張，高於合計門檻 493 張，但 4 月只剩 82 張，即使樂觀計入也只有 87 張。這是事後知道結果、每天都挑對時的理論上限，不能當作模型召回或建議等待時間。已用原始 CSV 另算 8 個交界與 144 組時點，並重驗既有三份報告。

**日結時挑到的張數一樣，能維持三成多久？** 在同一個 `target_30_percent_window` 中，`earliest_fixed_selection` 每天先選最早交運的一組，`consistent_clocks` 選最晚交運的一組。兩組都只挑日結時尚未交運且時間可靠的晚到單，固定後不補位。以下是交運前機會首次低於該月三成所需件數的時間。

| 開發月 | 日結時兩組各選 | 最早跌破 | 最晚跌破 |
| --- | ---: | ---: | ---: |
| 2017 年 12 月 | 389 | 116 小時 2 分 41 秒 | 138 小時 13 分 |
| 2018 年 2 月 | 567 | 45 小時 52 分 9 秒 | 97 小時 14 分 30 秒 |
| 2018 年 4 月 | 262 | 87 小時 8 分 38 秒 | 88 小時 39 分 34 秒 |

2 月兩個極端相差超過 51 小時，4 月相差約 1 小時半。已從原始 CSV 核對逐月及合計的 8 個交界，另在 1,250 組小型合成案例中枚舉 13,454 種名單選法，核對每個案例的上下界。分析使用事後才知道的交運次序，不將交運時間用於線上選單。

| Olist 開發月 | 日結上限 | 首次少 1 張 | 首次低於日結的 99% | 首次低於日結的 95% |
| --- | ---: | ---: | ---: | ---: |
| 2017 年 12 月 | 389 | 53 分 27 秒 | 13 小時 48 分 40 秒 | 17 小時 57 分 7 秒 |
| 2018 年 2 月 | 567 | 24 分 34 秒 | 17 小時 45 分 55 秒 | 21 小時 7 分 48 秒 |
| 2018 年 4 月 | 262 | 16 分 48 秒 | 24 分 28 秒 | 11 小時 37 分 |
| 三個月合計 | 1,218 | 16 分 48 秒 | 10 小時 7 分 | 18 小時 24 分 51 秒 |

各欄時間都從核准日結束時算起。用訂單 CSV 依時間逐筆排除已交運訂單，逐月及合計的 24 個門檻都吻合。4 月的上限較早下降，僅看合計容易忽略這段差異。正式通知時限仍須依實際日結、資料可查與發送紀錄決定。

[專案進度](docs/PROJECT_PROGRESS.md) · [分階段文件索引](docs/README.md) · [完整實驗與操作紀錄](docs/PROJECT_ARCHIVE.md)

## 開啟商品推薦網頁

**剛下載專案、手邊沒有 Retailrocket 原始資料，也能啟動 FastAPI 和網頁。** 以下從專案根目錄執行，使用 Python 3.12。公開模式讀版本庫內的 63 張匿名商品卡。從 `pub-A` 看有共同配對的商品，或選 `pub-B` 看三張榜都由熱門補位的案例。已有專案虛擬環境可從第二行開始。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt
.\.venv\Scripts\python.exe -m api.public_demo --port 8001
```

**Linux 終端機**

```bash
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r api/requirements.txt
./.venv/bin/python -m api.public_demo --port 8001
```

[開啟本機公開模式](http://127.0.0.1:8001/) · [直接看 pub-A 的瀏覽榜](http://127.0.0.1:8001/?item_id=pub-A) · [可查商品清單](http://127.0.0.1:8001/api/catalog-info) · [公開模式的範圍](docs/PROJECT_PROGRESS.md#fastapi-public-demo)

公開 API 的 14 個套件版本獨立列在 [API 安裝清單](api/requirements.txt)。重現早期 Olist 與 RFM 研究時使用[原研究環境清單](requirements-lock.txt)，它的 2,272 位元組與當時的研究收據逐位元組一致。[完整模式的安裝方式](docs/LOCAL_SETUP.md#在另一台電腦重建)

若具備研究資料，可在同一個 Windows x64、Python 3.12 環境同時安裝兩份清單。全新環境實測逐項吻合 116 個研究版本與 14 個 API 版本，兩者共 126 種套件，`pip check` 通過。用這個環境已重新核過 Olist 十條 SQL、UCI 五組顧客活動、公開商品卡及完整訓練模式的五種原規劃路由。[完整研究與 API 的驗證方式](docs/LOCAL_SETUP.md#combined-research-api)

另開終端機，在專案根目錄核對作品集。Windows 執行 `.\.venv\Scripts\python.exe -m scripts.verify_public_portfolio`，Linux 執行 `./.venv/bin/python -m scripts.verify_public_portfolio`。指令會啟動臨時公開服務，逐項核對下列內容。只需要 Git 內的公開檔案與 14 個 API 套件。[核對程式與範圍](scripts/verify_public_portfolio.py)

在指令末尾加上 `--pages-url https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/`，可用 HTTPS 比對實際部署。這次核對的 71 個檔案全數相符，包含 11 張頁面、27 份 JSON、18 份 JavaScript 與樣式表及 15 張圖。文字會先統一 Windows 與 Linux 的換行，圖片則逐位元組比對。[GitHub Pages 公開展示](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)

12 月 22 日以 `9796666` 再次連線核對 71 份公開檔案。11 張頁面引用的作品、63 張商品卡的 189 份榜單共 1,890 席、12 個 HTTP 範例及 6 個 README 章節入口均通過。移除僅線上檢查才有的 `deployed_files` 計數後，驗證報告與本機、LF 及 CRLF 三次離線結果相同。中午再用 `30a81b6` 核對，線上驗證報告與上午逐位元組一致，去除同一欄位後亦與 `531a70f` 在兩種換行格式的乾淨複本產生的結果相符。

| 可重現的公開內容 | 核對項目 |
| --- | --- |
| 原商品與熱門榜 | 63 張商品卡的 189 張榜、1,890 席推薦，另含熱門三榜 30 席、12 個 HTTP 範例、5 條 OpenAPI 路由及首頁連結 |
| 商品卡的共同加購補位比較 | 63 件各有原榜與候選榜，共 126 張榜、1,260 席，核對商品、名次與來源 |
| 六筆購買交易回放 | 共同加購、同類對跨類、現行商品頁換榜各有新增與失去案例，共 14 張榜、140 席。核對同筆交易目標、首次命中、每席來源、跨類支持人數及對應開發月報 |
| 跨類購買與商品明細 | 核對 63 張主卡的現行、同類與跨類三榜。主卡上的 3,780 個席位可到 544 件商品，其中 485 張新增明細共有 14,550 個名次。 |
| 加購後下一筆交易 | 兩例四榜各十席，核對 80 席、每一件實際買的其他商品、每月分母與成對增失。案例裡 57 張商品卡再核對 1,710 個名次。 |
| 最近瀏覽留席與前移 | 以公開報告交叉計算三個月的分母、換席淨增、前十命中、首位增失與 MRR@10，並比對獨立重建的區間與時序指紋。另驗兩筆真實交易的四張前十。單獨核對可用 `python -m scripts.verify_cart_recency_public_evidence`。 |

這輪已在 Windows 通過 51 個相關測試；GitHub Pages 上抽查的 9 個圖檔、資料檔與網頁資源，內容均與倉庫版本一致。公開商品與兩筆交易回放亦在桌面和手機寬度驗過可切換、可回到原席。[原規劃與可操作成果](docs/PORTFOLIO_GUIDE.md)

公開模式已在 GitHub 的 Windows 與 Linux 乾淨環境完成安裝及 HTTP 驗證。兩個環境也各通過 122 項每日交接、建置及備份相關測試。要重新從訓練資料計算訪客支持人數，請使用[完整研究模式](docs/LOCAL_SETUP.md#combined-research-api)。[雙平台執行結果](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47730336147)

### 從 Retailrocket 原始資料重建本機推薦索引

將專案來源收據所指的 Retailrocket v2 ZIP 放在 `data/raw/retailrocket/ecommerce-dataset-v2.zip`，並使用已安裝完整套件的 `.venv`。以下兩個指令從專案根目錄執行。

```powershell
.\.venv\Scripts\python.exe -m api.rebuilt_index --build
.\.venv\Scripts\python.exe -m api.rebuilt_index --check
```

建置使用 2015 年 5 月 4 日至 8 月 1 日前的 UTC 訓練事件，核對已發布的熱門瀏覽、共同瀏覽、共同加購及共同購買訓練指紋。本機重建了 1,885,064 筆去重訓練事件、198,946 件瀏覽商品和 1,954,889 對共同瀏覽配對。37,254 張購物榜和三種熱門榜的 30 席均與既有公開指紋一致。

新索引位於 Git 忽略的 `.runtime/retailrocket-serving-v1/`，含 SQLite、JSON 榜單和檔案校驗清單。再次執行 `--build` 時會驗證已存在的索引。[訓練資料的來源收據](reports/stage8/retailrocket_source_audit_v1.json)

用重建索引啟動本機服務後，可從熱門榜點進訓練目錄商品，查瀏覽、加購和購買榜，或在購買頁比較共同加購補位。

```powershell
.\.venv\Scripts\python.exe -m api.main --rebuilt-index --port 8000
```

本機 HTTP 實測通過三種熱門榜、三種商品榜與共同加購補位對照，另核對未知商品的 404 和席數超界的 422。[重建模式首頁](http://127.0.0.1:8000/) · [API 文件](http://127.0.0.1:8000/docs) · [重建八月瀏覽回放](#rebuilt-browse-replays)

在乾淨的專案複本，可用 Python 3.12 選取已下載的官方 ZIP，一次建立 `.venv`、安裝鎖定的推薦 API 與建置套件、建置索引並驗證推薦 API。已將 ZIP 放在預設路徑時，直接執行 `python -m scripts.setup_recommendations`。

```powershell
python -m scripts.setup_recommendations --archive 'C:\datasets\ecommerce-dataset-v2.zip'
```

Linux 可在自己的專案複本執行 `python3.12 -m scripts.setup_recommendations --archive '/path/to/ecommerce-dataset-v2.zip'`。同一入口也接受 `--restore-backups`。Linux 安裝程式使用 `.venv/bin/python`，Windows 使用 `.venv/Scripts/python.exe`。17 項相關測試涵蓋兩種路徑、索引、回放及備份。[Windows 與 Linux 回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47733330072)

另有可手動執行的 Linux 完整重建工作流。工作流從 Kaggle 取已核對 SHA-256 的第 2 版 ZIP，產生索引與回放後，用實際 HTTP 核對商品、類別和訪客榜。工作流在自己的設定檔推送後也會執行。[Linux 完整重建紀錄](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/workflows/linux-retailrocket-rebuild.yml)

GitHub 的 Linux 新環境已從官方 ZIP 完成重建。從建置入口開始到 HTTP 驗證通過約 18 分 44 秒。日誌記錄 1,885,064 筆訓練事件、37,254 張購物榜、738,925 筆類別版本及 166,897 筆八月瀏覽查詢。雙服務另核對 16 筆回放、199,125 件可查商品、16 席跨類推薦及 20 席訪客推薦。[首次 Linux 完整驗證](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47735290323/job/146353797755)

Linux 工作流也會把本次產生的兩份備份還原到無原始 ZIP 的新複本。兩份複本各自啟動商品與回放服務，核對類別、訪客和購物車時點，再逐位元組比對兩份 HTTP 驗證摘要。備份留在該次執行的暫存目錄。[Linux 重建與還原工作流](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/workflows/linux-retailrocket-rebuild.yml)

Linux 往返驗證已通過。兩份備份內的 2 個索引檔和 12 個回放檔均通過校驗，從重建開始到兩份 HTTP 摘要完全相符約 21 分 47 秒。摘要包含 16 筆回放、16 席跨類推薦、20 席訪客推薦和 60 席購物車時點對照。[Linux 往返驗證日誌](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47737952289/job/146362308617)

Linux 工作流會用同一版原始 ZIP，比對 Linux 重建與還原的回應指紋，再核對 Windows 實測報告。這一項同時核對 JSON 內容、榜單順序和回傳狀態。[Windows 基準](reports/mainline/rebuilt_http_fingerprints_20261208.json) · [跨平台工作流](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/workflows/linux-retailrocket-rebuild.yml)

12 月 8 日的 GitHub Linux 驗收已通過。重建、還原及跨平台比對約 24 分 40 秒，49 筆商品 API 與 3 筆回放 API 回應在 Linux 和 Windows 的內容指紋完全一致。[跨平台實際日誌](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47959520365/job/147117956958)

Linux 工作流現在讓重建與還原兩份複本各自用 `--expect-report` 比對同一份 Windows 紀錄，並保留原始 ZIP 指紋和兩份輸出的核對。本機已檢查工作流的 5 段 Bash 指令與來源收據，244 項應用及交付測試通過。[Linux 工作流](.github/workflows/linux-retailrocket-rebuild.yml)

Linux 完整重建也會從重建與還原複本各跑瀏覽及購物訓練預檢，逐位元組比對兩份摘要。Windows 本機用有原始 ZIP 的重建複本及只有備份的還原複本驗過同一流程，瀏覽、加購與購買的訓練摘要均相符。[訓練比對工作流](.github/workflows/linux-retailrocket-rebuild.yml)

GitHub Linux 首次執行合併訓練查核時，完成重建與還原後，在載入延遲研究需要的 `pandas` 時停止。修正共用查核狀態的匯入後，Windows 使用推薦應用的精簡套件環境跑通三種訓練，摘要與備份還原相符，311 項應用與交付測試通過。合併查核指令變更時也會啟動 Linux 重建。[首次工作流](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48484230738)

修正版 `f37bf9b` 在 GitHub Linux 重新從原始 ZIP 建置，並從 2 個索引檔與 12 個回放檔在另一份複本還原。瀏覽、加購、購買的兩份訓練摘要逐位元組相同。兩端各 52 筆 HTTP JSON 回應也與 Windows 公布紀錄相符。從開始建置到核對完約 18 分 48 秒。[修正後的 Linux 工作流](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48488593151/job/148953575060)

12 月 11 日的推薦收件版本 `dd2179a` 也在 GitHub Linux 從原始 ZIP 冷重建成功。還原的 2 個索引檔和 12 個回放檔通過核對，兩份三場景訓練摘要與當日 Windows 還原逐欄一致。Linux 重建與還原各比對 52 筆 HTTP JSON 回應，皆符合 Windows 基準。從建置到核對完約 20 分 23 秒。[本輪 Linux 工作流](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48688957908/job/149659062769)

12 月 14 日的推薦收件修正版 `4cd8249` 從原始 ZIP 完成 GitHub Linux 冷重建並在另一份複本還原。2 個索引檔及 12 個回放檔通過核對，兩份三場景訓練摘要均與本輪 Windows 複本逐欄相符，兩端各 52 筆 HTTP JSON 回應也符合基準。從建置到核對完約 24 分 47 秒。[12 月 14 日 Linux 重建日誌](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49189040038/job/151319569690)

下午的 GitHub Linux 實測從建置開始至回應比對通過約 22 分 33 秒。備份內 2 個索引檔和 12 個回放檔通過校驗，重建與還原兩份複本各自比對 52 筆 HTTP JSON 回應，完整摘要都與 Windows 公布紀錄一致。[新版 Linux 驗收日誌](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47998381323/job/147247235900)

想連同八月的 16 筆展示案例及商品類別預覽一起重建，可加上 `--with-replays`。這個選項會先建置類別索引與訪客瀏覽歷史，核對兩種跨類購買對照及首看前後的訪客榜，再建立八月查詢名冊與回放。首次建立時，會每 25,000 筆回報瀏覽查詢比對進度。

```powershell
python -m scripts.setup_recommendations --archive 'C:\datasets\ecommerce-dataset-v2.zip' --with-replays
.\.venv\Scripts\python.exe -B -m scripts.serve_c1_demo --rebuilt-index --port 8766
```

在本機回放的商品推薦頁，點榜內商品或切換推薦類型後，可用瀏覽器返回上一張榜。已實測從第 1 席點入再返回時，原 10 個名次全數恢復，焦點回到原席。購買榜切換、前進及搜尋返回也已在瀏覽器核對。

同一份專案複本已有一鍵建置或還原在執行時，第二次啟動會在安裝套件或複製資料前回報。第一個程序結束後可直接重跑。Windows 實測競爭與重試均符合預期，18 項相關測試通過，新測試也通過 Windows 和 Linux CI。主複本使用已核對索引重跑完整建置約 21.8 秒，仍可讀到 166,897 筆八月查詢與各組回放。[跨程序測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47962729943) · [Windows 檔案鎖](https://docs.python.org/3.12/library/msvcrt.html#msvcrt.locking) · [Linux 檔案鎖](https://docs.python.org/3.12/library/fcntl.html#fcntl.flock)

已在全新的 Windows 複本，以 Python 3.12.10、鎖定套件及官方 ZIP 完成新版整套建置，耗時 **43 分 32 秒**。這次一併建成 738,925 筆商品類別版本，並重新驗證 37,254 張購物榜、166,897 筆瀏覽查詢和 16 筆回放。從這份複本啟動兩個服務後，訪客首看兩榜共 20 席也通過實際 HTTP 核對。

將原本機、全新重建與雙備份還原的三份產物對照，13 個資料檔和訓練索引清單的原始位元組相同。另一份瀏覽回放清單記錄了舊來源報告的 Windows 換行指紋，換行統一後其校驗欄位也相符。回放內容在三份複本一致。

類別索引接入一鍵建置後，已在既有 Windows 環境重跑整套指令。10 件熱門購買商品在兩種基準下的對照均通過，共核對到 16 個跨類補位。22 項建置、類別、回放及備份相關測試通過。可用 `python -m scripts.verify_rebuilt_recommendation_api --with-categories` 單獨核對商品 API。

重跑完整建置時，若三份加購和購買回放都符合公開收據與案例指紋，安裝程式會直接採用已核對的六筆案例。缺案例時會照原流程重建，指紋不符時會停止。這段在同一台 Windows 各跑一次，從完整重算的 **31.206 秒**降為驗證既有案例的 **2.148 秒**。25 項相關測試通過。要獨立重算，可執行 `python -m scripts.rebuild_basket_replays`。

以下指令可在原本機環境建立索引備份，並在另一份有 `.venv` 的專案副本還原。還原入口會核對 ZIP 成員和 SHA-256，目標索引目錄須為空位。

```powershell
.\.venv\Scripts\python.exe -m api.rebuilt_index --backup .runtime/backups/retailrocket-serving-v1.zip
.\.venv\Scripts\python.exe -m api.rebuilt_index --restore 'C:\backups\retailrocket-serving-v1.zip'
.\.venv\Scripts\python.exe -m scripts.verify_rebuilt_recommendation_api
```

已在乾淨副本從 ZIP 重建並通過推薦 API 驗證。另將本機索引封成 62,613,748 位元組的 ZIP，在獨立目錄還原後再次通過三種熱門榜、三種商品榜和共同加購補位檢查。索引與備份保留於 Git 忽略的本機路徑。

#### 備份與還原本機回放

將兩個備份 ZIP 帶到另一份 Windows 專案複本，可用 Python 3.12 一次安裝環境、還原索引與回放，再驗證商品 API。

```powershell
python -m scripts.setup_recommendations --restore-backups 'C:\backups\retailrocket-serving-v1.zip' 'C:\backups\recommendation-replays-v1.zip'
```

已在全新的 Windows 複本用兩份備份和鎖定的安裝檔成功還原。首次約 44 秒，再跑同一指令約 15 秒。HTTP 實測可讀 16 筆回放、查詢 199,125 件商品、開啟類別預覽和切換兩種跨類購買對照。15 項相關測試通過，含遇到內容不同的既有索引時拒絕覆寫。

一鍵還原會先核對兩個 ZIP 的來源與內容，再寫入索引和回放。搬移備份前也可單獨在已有虛擬環境的複本執行以下指令。實測兩包的 2 個索引檔與 12 個回放檔通過校驗，修改其中一個案例位元組的副本被拒絕。16 項備份與建置相關測試通過。

12 月 7 日用同兩個備份驗證重跑。已存在的回放檔若有衝突，一鍵還原會先回報衝突，再由操作者處理。清除測試衝突後，預先放好的正確檔案維持原檔案身分與修改時間，其餘檔案可由同一指令補齊。實測 2 個索引檔、12 個回放檔均與備份相符，16 筆回放及訪客、跨類比較也通過 HTTP 核對。20 項相關測試通過。

同一份 Windows 空白目錄也實測並行還原同一組備份。兩次都在 7.7 秒的測試窗口內完成，還原後 2 個索引檔和 12 個回放檔的 SHA-256 均與原備份相符。

**從相同檔案重新打包，怎麼確認備份一致？** `api.rebuilt_index --backup` 和 `scripts.backup_recommendation_replays --backup` 仍會驗證來源和檔案內容。新 ZIP 統一使用固定的項目時間，檔案修改日期不再影響整包指紋。打包日期請另外記錄。舊備份仍可用 `--check-pair` 檢查。

12 月 15 日以相同 Windows Python 3.12 環境，分別從原始重建、備份還原兩份目錄產生新備份。索引 ZIP 各 62,613,748 位元組，回放 ZIP 各 71,228,949 位元組，各自的 SHA-256 完全相同。兩包內 16 個項目含清單的內容與舊版逐檔相符，舊版程式 `465f399` 也能還原新版備份，52 筆 HTTP 回應指紋一致。19 項相關測試通過。

新版 `c7f0513` 在沒有原始 ZIP 的乾淨複本還原新版備份，再以兩個 `--backup` 指令各自打包一次。這第三組 ZIP 與前兩組的 SHA-256 相同。再用舊備份執行 `--restore-pair` 也成功。商品及回放服務的 52 筆回應、三種訓練摘要及三組合成名冊計分都與原基準相符。[雙平台應用測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49454353840)均通過，本機另跑 333 項應用、交付與量測測試全部通過。[完整研究測試與舊錯誤](tests/README.md#research-suite-dec15)

```powershell
.\.venv\Scripts\python.exe -B -m scripts.backup_recommendation_replays --check-pair 'C:\backups\retailrocket-serving-v1.zip' 'C:\backups\recommendation-replays-v1.zip'
```

回放備份包含八月瀏覽歷史、查詢名冊、16 筆案例，以及已建置的商品類別資料。若要逐步還原，可先還原前節的訓練索引，再執行下方的回放指令。程式會逐檔核對 SHA-256，遇到內容不同的現有檔案就停止。相同版本可以重複還原。

```powershell
.\.venv\Scripts\python.exe -B -m scripts.backup_recommendation_replays --backup .runtime/backups/recommendation-replays-v1.zip
.\.venv\Scripts\python.exe -B -m scripts.backup_recommendation_replays --restore 'C:\backups\recommendation-replays-v1.zip'
.\.venv\Scripts\python.exe -B -m scripts.serve_c1_demo --rebuilt-index --port 8766
```

已在 Git 換行設定不同的乾淨複本，以兩份備份還原展示。回放 ZIP 為 71,228,948 位元組，12 個檔案的指紋、16 筆案例、三種商品榜及類別預覽均通過核對。備份保留在 Git 忽略的本機路徑。

#### Windows 回歸核對

**整理本機工作區後的快速檢查**　2026 年 12 月 31 日已移除 35 份舊副本，工作區只留主專案。刪除前核對了各副本的 Git 歷史、5 份副本中共 17 個未提交的檔案，以及原始資料壓縮檔的 SHA-256。主專案已涵蓋相關程式變更。清理後通過 `git fsck --full --no-dangling`，並在 Windows 重跑推薦索引、建置、回放備份及公開 API 測試，24 項全數通過。

在主專案根目錄執行。使用 `-B` 可避免 Python 在測試時寫入位元碼快取。

```powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_rebuilt_index tests.test_setup_recommendation_replays tests.test_backup_recommendation_replays tests.test_public_recommendation_api
```

GitHub 在 Windows 與 Linux 用 Python 3.12 執行公開展示 HTTP 驗證，並測試每日交接、索引建置、回放與備份。工作流也會單獨驗證瀏覽、加購、購買名冊預檢及成對榜單計分，只使用版控內的公開檔案及合成資料。12 月 9 日本機重跑工作流用例與每日名額測試，共 256 項通過。[GitHub 回歸紀錄](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/workflows/application-checks.yml)

12 月 23 日在既有回歸中加入公開商品、熱門補位與排班組合的 13 項測試。用 `python -B -m unittest -q tests.test_public_recommendation_api tests.test_verify_public_fallback_tail tests.test_olist_weighted_capacity` 可單獨重跑。已在沒有 Olist 六份 CSV 與 Retailrocket 原始 ZIP 的乾淨副本通過。這些測試使用公開快照、記憶體內的合成交易和小型排班，真實訓練事件及 900 組開發回放另行核對。

加入換單上下限、逐日交運及逐張加權排班後，`e5d4ade` 在全新 Windows 複本執行工作流程列出的 34 個測試模組，共 556 項通過，耗時 288.745 秒。無原始資料時，公開展示核對 63 張商品卡、189 張榜、1,890 席及 12 個 HTTP 範例。來源盤點列出 6 份缺檔，回傳 2。[同版 GitHub 雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51240671101)通過。

同日 `2210c93` 在原工作目錄以同一份清單重跑，34 個模組的 556 項測試全數通過，耗時 204.753 秒。這份工作目錄有 Retailrocket 原始 ZIP，6 份 Olist 來源檔也都符合收據。套件相依檢查通過，公開展示驗證的 JSON 與無原始檔的乾淨複本逐位元組相同。[同版 Ubuntu 與 Windows](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51245150365)也通過。兩次使用相同測試，項數不重複加總。

公開站核對遇到暫時性連線中斷或伺服器錯誤時，每份檔案最多重試兩次。最終失敗會顯示檔名。8 項公開展示及回應核對測試通過，本機展示也已核對 1,890 席商品推薦。12 月 9 日直接連線一度中斷，改用隔離 Chrome 後完成 GitHub Pages 的逐檔查驗，71 份檔案均與本機指紋相符，含重試後確認的 13 張圖。[公開展示驗證指令](scripts/verify_public_portfolio.py)

12 月 23 日以 `python -m scripts.verify_public_portfolio --pages-url https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/` 核對公開展示。兩次都確認 71 個檔案和本機內容一致。新增的靜態頁面檢查在 11 頁找到 203 個元素 ID，逐頁確認沒有重複，41 處 ARIA 關聯和 2 處表單標籤都找到同頁目標。若標籤指向隱藏欄位、說明位於另一頁或多個控制目標有一個缺失，檢查會指出頁面及欄位。這項檢查不涵蓋瀏覽器執行後才產生的內容，也未驗證螢幕閱讀器的實際操作。

下午再核對 71 個公開檔案，結果與上午一致。`cdeebef` 本機副本的 63 張商品卡、189 張榜單、1,890 個推薦名次及其餘公開檢查均吻合。用兩包備份還原後另查 49 筆商品和 3 筆回放回應，與上午從原始 ZIP 重建的結果逐位元組一致。合成推薦名冊的 8 筆查詢有 6 筆可計分，三個場景各 2 筆，使用錯誤的名冊預檢指紋會停止計分。

同日從[公開首頁](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)逐一點入瀏覽、加購、購買三榜的 30 席，共 22 件不同商品。每次進入後切換另外兩種推薦，再回首頁，30 次都還原原榜次序及計數。90 張榜各有 10 件互異商品，沒有推薦自己，同件商品從不同入口進入時名次和來源一致。按入口重複計算，畫面共顯示共同瀏覽 300 席、共同加購 99 席、共同購買 48 席和熱門補位 453 席，合計與公開資料相符。

重驗鍵盤焦點可從[熱門加購榜](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/?ranking=cart)點進第 1 名商品 11，改選「購買」，再點第 10 名商品 21。按「回商品 11 · 購買榜第 10 名」後，已確認焦點落在商品 21 的連結，該榜仍有共同購買 8 席與熱門補位 2 席。最後按「回熱門加購榜」，第 1 名仍為商品 11，加購 160 次。這條路徑只抽查一個席位的焦點。

公開推薦服務載入時會檢查首頁次數由多至少排列，允許同次數。每張商品榜會排除商品本身和重複項目，先保留共同配對，再依該情境的熱門順序補位。`python -m scripts.verify_public_portfolio` 也會核對延伸商品頁。12 月 23 日核對 63 張主商品卡和 485 張延伸卡，共 1,644 張榜，其中 163 張同時有配對與補位。10,633 席補位可由首頁三榜直接核對，另 7 席需排到首頁前十名以外，僅憑首頁無法確認這 7 席的商品身分。執行 `python -m unittest -q tests.test_public_recommendation_api tests.test_public_portfolio_links` 可重驗，11 項通過。

備妥[本機訓練索引](api/rebuilt_index.py)後，執行 `python -m scripts.verify_public_fallback_tail` 可唯讀查證這 7 席。指令逐榜核對三種情境的熱門代號，再從訓練資料重數加購事件與購買交易組，同一訪客同筆交易的相同商品只計一次。12 月 23 日重算結果如下。

| 第 11 名的來源 | 公開商品 | 訓練期計數 | 哪些商品的推薦需要補這一席 |
|---|---|---:|---|
| 加購 | 22 | 62 次 | 18、31 |
| 購買 | 59 | 28 組交易 | 12、17、18、22、32 |

商品 22 的代號可從已核對的首頁購買榜取得。商品 59 則從商品 11 的共同瀏覽第 10 名找到商品 03，再從 03 的共同瀏覽第 7 名找到 59，兩步都和訓練索引對照。七張商品榜補位均相符。檢查只輸出公開代號與合計，不需要原始代號對照檔。這是訓練榜單的一致性檢查，無法據此推算購買率。

12 月 9 日用隔離的 Chrome 實際操作本機推薦，18 項檢查通過。從熱門榜點進商品、切換購買補位兩榜、返回原名次、修正跨類查詢日期，以及切換加購與購買回放都可完成。將首看案例刻意延後載入時，訪客仍能先用手動時間查榜，案例到達後也保留原查詢。[本機商品推薦與訪客頁啟動方式](#開啟商品推薦網頁)

與本輪推薦建置、回放、獨立名冊與每日提醒相關的 184 項測試全數通過。下列指令可驗證重建的推薦 API，以及回放、類別預覽和每日交接入口。

```powershell
.\.venv\Scripts\python.exe -B -m scripts.verify_rebuilt_recommendation_api
.\.venv\Scripts\python.exe -B -m unittest tests.test_serve_c1_replay tests.test_category_preview_model tests.test_check_daily_handoff -q
```

兩個本機服務都已啟動時，可以直接驗證實際的網址。下列指令會核對三種商品推薦、兩種跨類購買對照、訪客歷史、回放頁與類別預覽，並輸出 JSON。實測確認 16 個跨類補位、16 筆回放和 199,125 件可查商品。訪客首看前一毫秒讀到 0 件，首看當下讀到 1 件，共核對兩榜 20 席。12 項訪客、建置與 API 相關測試通過。

```powershell
.\.venv\Scripts\python.exe -B -m scripts.verify_rebuilt_recommendation_api --api-url http://127.0.0.1:8000 --replay-url http://127.0.0.1:8766 --with-categories --with-visitor --json
```

12 月 7 日台灣時間 10:29 至 12:29，本機雙服務共抽查 26 次，商品、跨類與訪客榜、16 筆回放和 199,125 件商品目錄每次均通過核對。收尾另重跑 208 項應用與交付測試，GitHub Pages 的 71 份公開檔案也與專案相符。[雙服務驗證入口](scripts/verify_rebuilt_recommendation_api.py) · [Windows 與 Linux CI](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47740640442)

12 月 8 日加入 JSON 回應內容的 SHA-256。互換兩個名次即使席數相同，也會產生不同指紋。Windows 的原本索引、從官方 ZIP 重建及從兩份備份還原，三組實際服務的 49 筆商品 API 與 3 筆回放 API 回應指紋均相符。14 項相關測試通過。[Windows 回應指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)

上方的雙服務指令可加上 `--expect-report reports/mainline/rebuilt_http_fingerprints_20261208.json`，直接比對已公布紀錄，也可指定前一次 `--json` 的輸出。實測兩種報告皆核對 49 筆商品與 3 筆回放回應。只改回放指紋的報告會回傳 1，並指出差異在回放服務。14 項 API 及回放測試通過。[HTTP 比對指令](scripts/verify_rebuilt_recommendation_api.py)

同日在全新 Windows 複本 `1173c8e` 執行 `setup_recommendations --archive <官方 ZIP> --with-replays`。安裝環境後，建置約 37 分 30 秒，驗過 1,885,064 筆訓練事件、1,954,889 組共同瀏覽配對，並重算 166,897 筆八月開發查詢。用這份產物啟動雙服務後，52 筆 HTTP JSON 回應的指紋及整份驗證摘要均與已公布紀錄一致。[Windows 回應指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)

12 月 15 日在 Windows 乾淨複本 `9208d02` 沿用專案 Python 環境，從官方 ZIP 依序重建索引、類別、訪客資料及 8 月回放，耗時 2,484.58 秒。共核對 1,885,064 筆訓練事件、1,954,889 組共同瀏覽配對，重算 166,897 筆 8 月開發查詢。在沒有原始 ZIP 的 `c28bb41` 複本用這批備份還原 2 個索引檔及 12 個回放檔，雙服務各輪的 49 筆商品與 3 筆回放回應都與公布指紋相符。三種訓練摘要、原計畫及規則指紋相符的三組合成計分均對回前次結果。舊計畫與預檢不符時，工具會在計分前攔下。9 月保留測試維持封存。

12 月 10 日以乾淨 Windows 複本 `f067c6e` 與專案既有鎖定環境，從核對過的原始 ZIP 重建商品、類別、訪客及瀏覽計分輸入。K1 的 1,180,256 個訓練 session 及 K1、C1 指紋與原索引相符。加購有 18,303 件合格商品，購買有 8,957 件，37,254 張購物榜通過原公開指紋核對。[三種推薦的訓練查核](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-roster-scorer)

同一份乾淨複本重算 553,237 筆八月開發事件。加購 4,266 筆可評查詢的候選與只補空榜基準分別命中 130、126 筆，購買 1,477 筆則命中 113、109 筆。名冊指紋、兩榜及配對區間完全重現公開報告。正式計分為 0 筆。[加購與購買的八月重建](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#basket-august-rebuild)

同一份新建凍結索引另逐筆重算 166,897 筆八月瀏覽成對查詢，約 34 分 33 秒。K1 命中 77,692 筆，C1 留一席命中 69,391 筆。命中名次、訪客成對抽樣區間及完整摘要均與原八月及前一日重跑相符。正式計分為 0 筆。[八月瀏覽開發重算](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-august-rebuild)

同一份 Windows 複本從來源核對到全部回放建成約 39 分 34 秒，包含重算 166,897 筆八月瀏覽查詢。用新產物啟動後，49 筆商品回應和 3 筆回放回應均符合基準。18 項瀏覽器流程通過，含購買榜比較、跨類時間更正及訪客查詢切換。[雙服務驗證指令](scripts/verify_rebuilt_recommendation_api.py) · [回應指紋基準](reports/mainline/rebuilt_http_fingerprints_20261208.json)

12 月 10 日下午在乾淨 Windows 複本 `32f8ccb` 沿用已備妥的 Python 環境，從核對原始 ZIP 指紋到重建全部回放約 39 分 30 秒，重算 166,897 筆八月瀏覽查詢。三種訓練的完整摘要與 Windows 備份還原、Linux 原始重建和 Linux 備份還原逐欄一致。用重建產物啟動雙服務，52 筆 HTTP JSON 回應均符合原基準。[Linux 執行紀錄](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48488593151) · [HTTP 核對指令](scripts/verify_rebuilt_recommendation_api.py)

把此次重建的 2 個索引檔和 12 個回放檔製成新備份，在沒有原始 ZIP 的乾淨 Windows 複本 `0ec214e` 還原。還原後雙服務的 52 筆 HTTP JSON 回應通過核對，整份摘要逐位元組與原始重建相符。[雙備份校驗與還原](scripts/backup_recommendation_replays.py)

從同一份備份還原後，再用 `check_recommendation_handoff --score` 預檢及計分。合成的瀏覽、加購、購買名冊共 8 筆查詢，其中 6 筆可評分。整份 JSON 摘要逐位元組與原索引的結果相同，正式計分仍為 0 筆。[推薦名冊批次驗收](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

GitHub Linux 也完成從 Retailrocket 原始 ZIP 重建及在沒有原始 ZIP 的複本還原備份。兩份複本的瀏覽訓練摘要與加購、購買訓練摘要皆逐位元組相同，37,254 張購物榜通過訓練指紋核對。兩份雙服務摘要彼此相同，各自的 52 筆 HTTP 回應都符合 Windows 公開基準。[Linux 完整重建紀錄](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48451344620) · [Windows 回應基準](reports/mainline/rebuilt_http_fingerprints_20261208.json)

新版 Linux 重建流程在兩份複本上都執行 `check_recommendation_handoff --check-training`，再逐位元組比較整份訓練摘要。每份摘要會直接留在 GitHub 執行紀錄，方便查看是哪組訓練缺件或指紋不符。[Linux 完整重建工作流](.github/workflows/linux-retailrocket-rebuild.yml)

12 月 10 日下午在沒有原始 ZIP 的乾淨 Windows 複本 `78e70c4` 實測雙備份還原，耗時約 8.12 秒。12 個回放檔通過核對，還原前後兩份備份的 SHA-256 一致。新版合併訓練摘要與主目錄相同，啟動還原後的商品與回放服務另有 52 筆 JSON 回應通過指紋檢查。[雙備份還原入口](scripts/backup_recommendation_replays.py) · [合併訓練查核](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-training-check)

另一份乾淨 Windows 複本 `0b6cbaf` 採用 `core.autocrlf=true`。先通過 311 項應用與交付測試，並核對公開展示的 1,890 席商品推薦。加入合成交接後，14 天、252 個檔案參照與原簽收指紋相符。從備份還原後，三種訓練摘要相符，瀏覽、加購和購買的合成計分均對回已鎖定的原規則，商品與回放服務的 52 筆 HTTP JSON 回應也一致。複本全程未放入原始 ZIP。[整批簽收](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [推薦預檢與計分](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#recommendation-handoff-plan)

用同一複本演練備份故障。測試用 ZIP 可正常解壓，內含的一個回放檔案內容經過改動，`--check-pair` 與 `--restore-pair` 均因指紋不符而拒收。複本原有的 15 個受驗檔案指紋一致，再用完整備份補回一個暫時移開的回放檔，恢復後的 52 筆 HTTP JSON 回應也與原基準一致。[備份查核及還原入口](scripts/backup_recommendation_replays.py)

同日下午逐檔對照 GitHub Pages 的 71 份公開展示檔案，全部與專案相符。公開驗證另核對 1,890 席商品推薦與 12 個 HTTP 範例。當時程式版本 `732b5e5` 的 Windows 與 Linux 應用回歸也均通過。[線上作品集](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) · [雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48489252560)

12 月 11 日以包含新版收件查核的 `01284eb` 重跑 Windows 與 Linux 應用回歸，兩平台均通過。本機同版共通過 315 項應用與交付測試。線上作品集另逐檔對回 71 份檔案、1,890 席商品排名及 12 個 HTTP 範例。[本輪雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48689604354) · [線上作品集](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)

12 月 14 日的 `bdfa4dc` 通過 GitHub Windows 與 Linux 應用回歸。線上作品集另逐檔驗過 71 份檔案，並核對 1,890 席商品推薦及 12 個 HTTP 範例。[12 月 14 日雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49189947126) · [線上作品集](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)

12 月 15 日的 `9208d02` 通過 [GitHub Windows 與 Ubuntu 應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49447217214)。在另一份乾淨 Windows 短路徑複本執行工作流程中的 28 組測試，另加本機 API 量測測試，共 331 項通過。線上 GitHub Pages 的 11 份 HTML、11 份 JavaScript、7 份樣式表、15 張圖片及 27 份 JSON 共 71 份檔案與專案相符，另核對 1,890 席商品推薦與 12 個 HTTP 範例。

加入分數入庫日期分組、結果可知時間比較及量測回應查核後，以 `6456f99` 重跑應用與交付測試。GitHub Windows 和 Linux 均通過。乾淨 Windows 複本另通過 321 項測試，含 4 項量測測試。14 天合成簽收的 252 個檔案參照及整份摘要均符合前一版，公開作品集核對 1,890 席推薦和 12 個 HTTP 範例。[整合版雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49193774826)

同一版在乾淨 Windows 複本重驗 14 天合成簽收、252 個檔案參照及原簽收指紋。缺分數的案例仍保留 14 天已對帳名冊。在沒有原始 Retailrocket ZIP 的複本，用備份還原 12 個回放檔後，三種訓練摘要、合成計分及 52 筆 HTTP JSON 回應均與基準相符。[整批簽收](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [推薦備份還原](scripts/backup_recommendation_replays.py)

同日上午在全新 Windows 複本 `ee3245e` 查到合成交接的 3 個待處理日期，重驗同批完整原件時 14 天、252 個檔案參照及原簽收指紋全部相符。複本從備份還原 12 個回放檔，三種訓練摘要與合成計分均對回原報告，52 筆 HTTP JSON 回應也符合基準。此驗證用既有 Python 環境，複本全程未放入原始 Retailrocket ZIP。[整批簽收](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [備份還原入口](scripts/backup_recommendation_replays.py)

同日以沒有原始 ZIP 的乾淨複本 `64e1855` 演練還原中斷。在安裝第三個回放檔前停止，當時索引已核對且有 2 個回放檔。用同一對備份重試，保留已安裝檔案並補齊 12 個回放檔。重新啟動雙服務後，52 筆 HTTP JSON 回應全數符合基準。[雙備份還原操作](scripts/backup_recommendation_replays.py) · [回應指紋基準](reports/mainline/rebuilt_http_fingerprints_20261208.json)

12 月 9 日在全新 Windows 複本 `4be627b` 以相同原始 ZIP 重建，安裝與建置共約 41 分 43 秒。另開沒有原始 ZIP 的複本，還原 2 個索引檔與 12 個回放檔。重建和還原各查驗 52 筆 HTTP JSON 回應，兩份完整摘要相同，均符合已公布的 Windows／Linux 比對基準。[回應基準](reports/mainline/rebuilt_http_fingerprints_20261208.json)

12 月 8 日台灣時間 09:12:30 至 12:29:00，本機雙服務抽查 41 輪，累計 2,132 筆 HTTP JSON 回應。每輪的商品與回放回應指紋都相符，失敗 0 次。截止前另重跑 217 項應用與交付測試，並核對 GitHub Pages 的 71 份公開檔案及 1,890 席商品推薦。Windows 和 Linux 的 GitHub 回歸均通過。[雙服務驗證入口](scripts/verify_rebuilt_recommendation_api.py) · [Windows 與 Linux CI](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/47966159765)

12 月 8 日下午台灣時間 13:41:04 至 17:29:00，本機雙服務完成 47 輪抽查，2,444 筆 HTTP JSON 回應的指紋均相符，失敗 0 次。截止前重跑 250 項應用及交付測試，核對 GitHub Pages 上 71 份公開檔案及 1,890 席商品推薦。最新版 Windows 與 Linux 回歸皆通過。[雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48001699758)

12 月 9 日台灣時間 08:51:36 至 12:29:00，本機雙服務完成 45 輪抽查，2,340 筆 HTTP JSON 回應的指紋均相符，失敗與重啟各 0 次。截止前重跑 259 項應用與交付測試，並用目前版本重新啟動雙服務，另有 52 筆回應通過比對。Windows 與 Linux 的 GitHub 回歸均通過。[雙服務核對指令](scripts/verify_rebuilt_recommendation_api.py) · [雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48212526221)

12 月 9 日下午以 `a31ebe9` 重新啟動商品推薦與回放服務。52 筆 HTTP JSON 回應的指紋均相符，18 項瀏覽器流程通過，包含購買比較切換、返回保留結果及訪客示例延遲。GitHub Pages 上 71 份公開檔案與專案相符，Windows 及 Linux 回歸均通過。[公開展示](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) · [雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48269684086)

12 月 9 日台灣時間 17:05:23 至 17:29:00，從 `6d4e651` 啟動的雙服務抽查 9 輪，468 筆 HTTP JSON 回應均相符，失敗與重啟各 0 次。收尾重跑 269 項應用與交付測試。同一份兩天合成日曆以 4 個程序執行整批版本核對共 8 次，摘要指紋一致。截止仍未收到正式營運交接與獨立推薦驗收名冊。[雙服務核對指令](scripts/verify_rebuilt_recommendation_api.py) · [整批版本核對](docs/templates/daily_data_handoff/README.md#handoff-calendar) · [雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48270273715)

12 月 10 日以 `f4e5296` 啟動一組獨立的本機商品與回放服務，用 4 個客戶端併發抽查 48 輪。2,496 筆 HTTP JSON 回應均符合原指紋，失敗 0 輪。測試涵蓋商品、回放、跨類、購物車及訪客首看。[雙服務核對指令](scripts/verify_rebuilt_recommendation_api.py)

以 `fe70fc1` 在同一台 Windows 電腦另開一組新程序，商品與回放從啟動到首筆成功回應各約 2.56 秒、2.26 秒。暖機後做 8 輪單客戶端及 16 輪四客戶端並行檢查，1,248 筆 JSON 回應均符合原指紋。四客戶端並行時，商品及回放回應完整讀取耗時的第 95 百分位為 7.36 與 7.61 毫秒。[雙服務核對指令](scripts/verify_rebuilt_recommendation_api.py)

Windows 與 Linux 的日常回歸已納入二十組每日分數交付、八月瀏覽留一席的重建契約，以及加購、購買名冊的八月事件篩選。本機依照新版工作流執行，291 項全數通過，公開推薦驗證核對 1,890 席商品推薦。[雙平台回歸工作流](.github/workflows/application-checks.yml)

12 月 10 日用 `c83e7fd` 執行新版應用回歸，294 項全數通過。GitHub Windows 與 Linux 也通過。另用隔離瀏覽器比對 GitHub Pages，71 份公開檔案與專案相符，本機公開驗證核對 1,890 席商品推薦。[雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48452456554) · [公開站](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)

加入缺件版本比對後，`c702267` 本機應用與交付回歸共 295 項通過。GitHub Windows 與 Linux 的公開展示、交接、備份和推薦計分檢查也均通過。[雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48454493589)

`b491fab` 的 299 項應用與交付測試全數通過，GitHub Windows 與 Linux 也都通過。同版使用 4 個程序併發重驗同一份 14 天合成交接共 8 次，每次均完成 14 天核對，完整摘要逐位元組相同，也都符合原簽收的整批證據指紋。[雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48456429579) · [整批版本核對](docs/templates/daily_data_handoff/README.md#handoff-calendar)

12 月 10 日台灣時間 08:57:00 至 12:29:00，從 `4d97fef` 啟動的本機商品與回放服務共抽查 44 輪，2,288 筆 HTTP JSON 回應指紋全數相符，失敗及重啟各 0 次。另以 `2450420` 重新啟動雙服務，52 筆回應通過對照，299 項應用與交付測試及公開展示的 1,890 席商品推薦均通過檢查。截止仍待正式營運交接及獨立推薦名冊。[雙服務核對指令](scripts/verify_rebuilt_recommendation_api.py) · [雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48465304999)

12 月 10 日台灣時間 13:38:17 至 17:29:00，從 `5119872` 啟動的本機商品與回放服務共抽查 48 輪，2,496 筆 HTTP JSON 回應指紋全數相符，失敗及重啟均為 0 次。截止前用 `df65613` 另開雙服務，52 筆回應通過比對。311 項應用及交付測試、1,890 席公開商品推薦與線上作品集的 71 份檔案均通過核對。截止仍待正式營運交接及獨立推薦名冊。[雙服務核對指令](scripts/verify_rebuilt_recommendation_api.py) · [雙平台應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48489252560)

12 月 11 日台灣時間 09:07:57 至 12:29:00，從 `4e745a0` 啟動的本機商品與回放服務完成 42 輪抽查。2,184 筆 HTTP JSON 回應指紋均相符，失敗與重啟均為 0 次。截止前從 `e77dfc2` 另開雙服務核對 52 筆回應，重跑 315 項應用測試、14 天合成簽收及 252 個檔案參照，均通過。正式營運交接及獨立推薦名冊截至 12:29 仍待到件。[雙服務驗證入口](scripts/verify_rebuilt_recommendation_api.py) · [雙平台應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48689604354)

12 月 14 日台灣時間 09:00:35 至 12:29:00，從 `5027cd8` 啟動的本機商品與回放服務共抽查 43 輪，2,236 筆 HTTP JSON 回應指紋均相符，失敗 0 輪、重啟 0 次。截止前以 `c206ae3` 另啟動雙服務，52 筆回應也相符。321 項應用、交付與量測測試、14 天合成簽收與 252 個檔案參照均通過，另核對 1,890 席公開商品推薦及 12 個 HTTP 範例。正式營運交接及獨立推薦名冊截至 12:29 仍待到件。[雙服務查核](scripts/verify_rebuilt_recommendation_api.py) · [整合版雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49193774826)

12 月 15 日台灣時間 09:57:40 至 12:29:00，從 `e4a1fbf` 啟動的本機商品與回放服務共抽查 32 輪。1,664 筆 HTTP JSON 回應指紋均符合基準，失敗 0 輪、重啟 0 次。截止前以 `f5c9993` 另啟動雙服務，52 筆回應全部符合基準。[該版雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49460630225)與本機 333 項應用、交付和量測測試均通過，另核對 1,890 席推薦、12 個 HTTP 範例、3 份 Olist 開發報告、14 天合成簽收與 252 個檔案參照。各次抽查都未見正式日曆與推薦名冊，模型適用性及正式通知仍待驗收。

12 月 16 日台灣時間 13:51:27 至 17:29:00，本機商品與回放服務共抽查 45 輪，2,340 筆 HTTP JSON 回應均符合基準。執行環境重置兩次，兩個服務都重新啟動。`8753d71`、`1245f12`、`0cff5ee` 分別完成 2、2、41 輪。第 5 輪在 14:12:10 補測，較原定晚 43 秒。這是定時抽查，無法證明服務全程不中斷。截止前另以 `069e5e6` 新開兩個服務，52 筆回應均符合基準。356 項應用測試、71 個公開檔案、3 份 Olist 開發報告及 14 天與 61 天合成日曆重驗通過。正式營運交接及獨立推薦名冊仍待到件。[雙平台應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49758609317)

12 月 17 日台灣時間 14:14:00 至 17:29:00，`a524b6e` 的商品與回放服務每五分鐘抽查一次。40 輪都按時執行，2,080 筆 HTTP JSON 回應符合基準，兩個服務都沒有重啟。另開 `9fe12f7` 的服務，在 17:13 至 17:28 抽查 4 輪，208 筆也符合相同基準。這是定時抽查，無法證明兩次抽查之間的服務狀態。GitHub Pages 兩次核對結果相同，涵蓋 71 個檔案、189 張商品榜的 1,890 席及 12 個 HTTP 範例。[Windows 與 Ubuntu 驗證](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50018329226)已通過。截止時尚未收到每日營運資料及獨立推薦名冊，沒有發送正式通知。

12 月 18 日在 `5994490` 核對 [GitHub Pages](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) 的 71 個檔案。63 張商品卡共 189 張榜、1,890 個推薦席位，另有 30 個附計數的熱門席位與 12 個 HTTP 範例。`python -m scripts.audit_daily_close_timing --check-all` 也重新核對 2017 年 12 月、2018 年 2 月與 4 月的 Olist 日結時間、每日名額與交運前上限三份開發報告，結果一致。

12 月 21 日台灣時間 11:05 與 12:15，分別在 `9a525b6` 與 `e253e2e` 完成公開站核對。兩次的驗證報告逐位元組相同。重跑指令為 `python -m scripts.verify_public_portfolio --pages-url https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/`。11 頁 HTML、11 份 JavaScript、7 份樣式表、15 張圖片及 27 個公開 JSON 共 71 檔核對通過。公開範例涵蓋 63 張商品卡、189 張榜、1,890 席及 12 組 HTTP 範例。另對 63 張卡的兩版購買榜核對 1,260 席的名次和來源，其中 13 張卡的入榜商品不同。此處核對公開展示資料，完整訓練目錄與本機服務另測。

12 月 18 日台灣時間，原版 `04dd9f4` 從 08:39 至 12:29 每五分鐘抽查 47 輪，新版 `32f3465` 從 12:05 至 12:28 每分鐘抽查 24 輪。每輪核對商品服務 49 筆、回放服務 3 筆，共 3,692 筆 JSON 回應都符合[既有指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)。兩版都按時完成，沒有重啟。日誌中 71 次 HTTP 404 和 71 次 HTTP 422 分別來自查無商品、超出名次上限的預期測試。抽查結束後已關閉四個測試服務，兩次抽查之間的可用率無法由此推定。

12 月 21 日台灣時間，原版 `df4a423` 從 09:34 至 12:29 每五分鐘抽查 36 輪，新版 `9a525b6` 從 11:05 至 12:28 每分鐘抽查 84 輪。每輪核對 49 筆商品服務及 3 筆回放服務的 JSON 回應，總計 6,240 筆都符合[既有指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)。日誌中的 120 次 HTTP 404 與 120 次 HTTP 422 分別是預期的查無商品與名次超限測試。四個測試服務都沒有重啟，抽查完畢後已關閉。這些紀錄只能確認抽查時點的狀態。截止時未收到新的每日營運交接或獨立推薦名冊。

12 月 22 日台灣時間，`be2f6c6` 從 08:59 至 12:29 每五分鐘抽查 43 輪，`e35e22d` 從 11:05 至 12:28 每分鐘抽查 84 輪。合計 127 輪，每輪 49 筆商品及 3 筆回放 JSON，共 6,604 筆均符合[既有指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)。另核對日誌內預期的查無商品及名次超限回應，HTTP 404 和 422 各 127 次。四個本機服務沒有重啟，結束後已確認四個連接埠都停止監聽。這只反映各抽查時點。截止時仍未收到每日營運交接或獨立推薦名冊。

12 月 23 日台灣時間，`f8d4661` 從 09:04 至 12:29 每五分鐘抽查 42 輪。只用備份還原的 `bca889b` 從 10:45 至 12:28 每分鐘抽查 104 輪。合計 146 輪，每輪核對 49 筆商品和 3 筆回放 JSON，共 7,592 筆均符合[既有指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)。兩邊的請求順序一致，預期查無商品的 404 和名次超限的 422 各出現 146 次。四個服務均未重啟，結束後已確認連接埠關閉。這些紀錄只涵蓋抽查時點。截止時仍未收到每日營運交接或獨立推薦名冊。

同日下午抽查至 17:29。主服務從 13:44 起每五分鐘抽查，`abbf235` 完成 31 輪，重啟後 `b59f792` 完成 14 輪。只用備份還原的 `a188cac` 從 15:40 至 17:28 每分鐘抽查，完成 107 輪。兩套環境的商品與回放服務各重啟一次，主服務漏測 16:19，還原端漏測 16:19、16:20。未補算這三輪。

實際共 152 輪、8,208 次 HTTP 請求。每輪 49 筆商品與 3 筆回放 JSON，共 7,904 筆均符合[回應指紋](reports/mainline/rebuilt_http_fingerprints_20261208.json)。另有預期的 404 和 422 各 152 次，兩邊各輪的請求順序與狀態碼一致。結束後確認四個服務連接埠都已釋出。這些抽查不能用來推算連續可用率。截止時仍未收到每日營運交接或獨立推薦名冊。

本輪在深層 Windows 目錄重現 RFM 與 Retailrocket 封存測試的路徑錯誤。將同一批檔案移到短路徑的乾淨複本後，包括兩個原始錯誤案例在內的六組測試共 **248 項通過**。[乾淨複本命令與回歸範圍](tests/README.md#windows-clean-checkout)

短路徑複本的完整研究套件回報 4,429 項，含 81 個錯誤、1 個失敗與 1 個略過。其中低星研究的四組在同一複本另開程序重跑，86 項通過。另有 46 個錯誤集中在舊 K1 的鎖定收據、封存錨點或來源指紋。[完整回歸與個別重跑](tests/README.md#research-suite-dec07)

12 月 9 日的乾淨複本回歸另重現 Windows 同時換檔與讀取推薦索引時的短暫權限錯誤。原版同一測試重跑 80 次有 21 次出錯。讀取加入有限重試後，80 次全過，15 項推薦服務回歸也通過。每次讀完仍驗檔長和 SHA-256，這組測試已納入雙平台工作流。[回歸紀錄](tests/README.md#research-suite-dec09)

舊 K1 有 8 份公開來源的換行格式可由原收據確認，已在 Git 指定取出格式。V22 的 7 項合成測試通過。V24 已核對 13 份、尚缺 4 份私有來源，V25 已核對 18 份、尚缺 5 份。兩組現有來源的檔案大小與指紋均相符。[舊封存的複本驗收](tests/README.md#research-suite-dec09)

修正後用另一份乾淨複本 `81f1fb1` 完整重跑，回報 4,501 項。索引併發讀取與 V22 指紋用例均通過。餘下 45 個錯誤集中在舊 K1 封存來源、原驗收錨點及已結束的執行窗口，另有 1 個原版私有 API 用例略過。[第二次完整回歸](tests/README.md#research-suite-dec09)

12 月 10 日的短路徑乾淨複本 `9c9c8b3` 重跑 4,519 項完整研究測試。45 個錯誤與前一輪的舊 K1 封存用例完全相同，另有 1 項略過。測試計時 1,233.021 秒。[完整回歸與比對口徑](tests/README.md#research-suite-dec10)

一般 Windows 換行設定下的第二份乾淨複本重跑 4,528 項，仍是相同的 45 個舊 K1 用例出錯，另有 1 項略過。追查其中一處提早出現的指紋錯誤後，固定 V24 和 V25 共用五份程式的 LF 格式。232 筆公開封存參照均可核對，兩種 Windows 換行設定取出後的五份檔案也都相符。[Windows 回歸與來源換行](tests/README.md#research-suite-dec10)

V24 和 V25 的繼承來源中另有 85 份公開檔案可由原收據確定換行，已逐檔固定。兩種 Windows 設定取出的 209 份版控檔案均和封存大小及指紋相符。其餘 371 筆涉及本機執行證據、環境與來源資料，乾淨複本沒有這些資料。[繼承來源盤點](tests/README.md#research-suite-dec10)

以修好五份共用檔案的 `d184ab9` 在一般 Windows 換行設定重跑 4,533 項。原本卡在換行指紋的 V25 用例已能查到下一個缺件，也就是原請求。45 個舊封存錯誤的用例與例外類型都對回原基準，另有 1 項略過。[完整回歸和本機缺件](tests/README.md#research-suite-dec10)

固定繼承來源之後，同一版 `f68a6f8` 用兩種 Windows 換行設定各跑 4,533 項。兩份結果的 45 個既知舊封存錯誤、子案例及例外類型逐項一致，皆有 1 項略過。該版本的 GitHub Windows 與 Linux 應用回歸均通過。[完整研究回歸對照](tests/README.md#research-suite-dec10) · [GitHub 應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/48459458114)

12 月 10 日下午以同一版 `c7b0739` 重跑兩份 Windows 複本，各 4,538 項。較深路徑的兩個額外檔案錯誤在短路徑單獨重跑和完整重跑均通過。短路徑剩 45 個舊 K1 封存錯誤，名稱和例外類型都與上午相同，另有 1 項略過。[下午長短路徑對照](tests/README.md#research-suite-dec10-pm)

以本輪整合驗證後的 `c852d91` 再從乾淨 Windows 短路徑複本跑 4,545 項研究測試。45 個錯誤的用例、子案例與例外類型均與先前短路徑紀錄相同，另有 1 項略過和 0 個斷言失敗。[整合後的完整回歸](tests/README.md#research-suite-dec10-pm)

12 月 11 日以 `01284eb` 重跑完整研究套件，共 4,549 項。45 個已知舊 K1 封存錯誤與前一日的整合版逐項相同，另有 1 項略過及 0 個斷言失敗。[本輪完整研究回歸](tests/README.md#research-suite-dec11)

12 月 14 日用 `bdfa4dc` 在乾淨 Windows 短路徑複本執行 4,551 項研究測試。45 個舊 K1 封存錯誤的用例、子案例及例外類型與 12 月 11 日逐項相同，另有 1 項略過及 0 個斷言失敗。[12 月 14 日完整研究回歸](tests/README.md#research-suite-dec14)

12 月 15 日在乾淨 Windows 複本 `465f399` 跑完 4,559 項研究測試，仍有 45 個錯誤、1 項略過、0 個斷言失敗。和 12 月 14 日整合版逐項核對，沒有新增或消失的錯誤。[錯誤類型與封存限制](tests/README.md#research-suite-dec15)

可用 `python -m scripts.compare_research_regression previous.log current.log` 逐項核對研究測試。以 12 月 15 日兩份完整紀錄試跑，測試從 4,562 增至 4,563 項，45 個錯誤的用例、子案例、例外類型和出現次數均相同。兩輪都略過 1 項。比對指令保留本次測試失敗的回傳碼。[紀錄格式與判讀](tests/README.md#compare-research-logs)

12 月 16 日用兩份乾淨 Windows 複本執行完整回歸，`1898f15` 跑完 4,571 項，整合版 `a3d52be` 跑完 4,583 項。兩次均有相同的 45 個舊 K1 封存錯誤、1 項略過、0 個斷言失敗。完整回歸仍為 `FAILED`。另行驗證的 [Windows 與 Ubuntu 應用測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49746450136)均通過。[逐項比對方式與結果](tests/README.md#compare-research-logs)

12 月 17 日在乾淨 Windows 複本 `18fb2a3` 跑完 4,595 項研究測試，比前一天多 9 項。仍有原本的 45 個錯誤、1 項略過、0 個斷言失敗，錯誤用例與例外類型逐項相符。[Windows 和 Ubuntu 應用測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49992235400)均通過。[完整研究回歸的比對方式](tests/README.md#compare-research-logs)

`python -m scripts.compare_research_regression previous.log current.log --summary` 可在不列出用例參數、錯誤原文或本機路徑的情況下，核對每個用例是否仍因相同的封存資料受阻。前後兩份完整紀錄的 45 個錯誤均能分類，缺檔 22 個、要求既有指紋 15 個、缺指紋鍵值 6 個、禁止重測 2 個。比對相符仍回傳失敗，不會重開測量。[如何判讀分類](tests/README.md#compare-research-logs)

改用 [`--markdown`](tests/README.md#compare-research-logs) 可直接讀中文比對表。表格分開列出新增或消失的用例問題，以及同一用例的原因變化。用 12 月 21 日三份和 12 月 22 日首份完整紀錄交叉比對 16 次，45 個錯誤和分類都一致，指令均回傳 1。摘要不列用例名稱、參數、例外原文或本機路徑。

推薦名冊存檔、等待試算及離線摘要整合後，Windows 乾淨複本 `ec10bc0` 共跑 4,603 項，新增 8 項。與前一輪的 45 個錯誤逐項對照，例外類型、封存原因和次數均相符，仍有 1 項略過。[Windows 和 Ubuntu 應用測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49998185087)通過。

`3ecd912` 加入合成推薦名冊、逐月營業日、日結名單等待上限和多用戶端量測後，乾淨 Windows 複本跑完 4,615 項完整研究測試。比前次多 12 項，45 個錯誤的用例、例外類型和封存原因相同，仍有 1 項略過。[同版雙平台應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50008193967)通過。

12 月 17 日在加入瀏覽榜快取後，用乾淨 Windows 複本 `9fe12f7` 跑完 4,624 項研究測試，比 12 月 16 日多 38 項。原有 45 個封存錯誤、1 項略過、0 個斷言失敗，錯誤用例與原因未變。本機 394 項應用測試及 [GitHub 雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50014441250)全部通過。另以收據與交接證據兩組指紋重驗合成 75 天的 1,350 個檔案引用，沒有日期增減或清單換版，3 份 Olist 歷史報告也重算相符。

12 月 18 日先用乾淨 Windows 複本 `1c8e0ef` 核對新增的交運時效與名單對照。完整研究測試 4,627 項，較前次多 3 項。`compare_research_regression --summary` 比對後，45 個錯誤的用例與原因都沒變，仍有 1 項略過。錯誤包括 22 個缺檔、15 個需要封存來源憑證、6 個缺少封存鍵、2 個因已有量測紀錄而拒絕重測。後續簽收與月報改動則另以本機 254 項每日提醒測試及 GitHub 的 Windows、Ubuntu 應用測試核對。

12 月 21 日以 `16da032` 建立兩份乾淨 Windows 複本，分別採 LF 與 CRLF 換行。各自執行 31 個應用測試模組，兩邊 438 項都通過。不放原始 Retailrocket ZIP 或重建索引，分別跑預設每日交接、指定 0／11／12／17 分鐘的等待試算，以及推薦預檢。兩份複本各產生 122 個演練檔，檔名和內容逐一相同，九份指令輸出的 JSON 也相符。

加入按星期排班、缺口範圍與中文覆核表後，再以 `d341ccd` 用 LF 及 CRLF 各取一份乾淨複本。31 個應用模組各 446 項測試均通過。兩邊的 178 個演練檔、10 份 JSON 輸出及中文月報相同。另用 PowerShell 從演練輸出取得兩個指紋並讀回收據，逐行比對中文月報一致。[GitHub 上的 Windows 與 Ubuntu 測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50720337724)也通過。

第二輪完整研究測試在 `a87bda1` 跑完 4,640 項。比第一輪多 13 項，原有的 45 個錯誤及其原因未變，另有 1 項略過。隨後在 `b0225cd` 建立兩份沒有推薦原始 ZIP 或既有索引的乾淨 Windows 複本，分別使用 LF 和 CRLF 換行。兩份都通過 417 項應用測試。每日和推薦演練、本機交接檔案與離線收據核對、公開作品檢查共 8 份輸出逐位元組一致，另核對兩份演練收據也相同。

12 月 18 日最後一輪在 `32f3465` 執行，418 項本機應用測試通過，[Windows 與 Ubuntu 回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50219307069)也通過。完整研究測試 4,648 項，比前一天多 24 項，仍有 45 個錯誤、1 項略過，錯誤用例及原因均相同。另在推薦驗收工具提交 `5994490` 的 [Linux 完整重建](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50215867391)中，無原始資料還原、三場景訓練比對、雙服務與 Windows 回應指紋比對皆通過。

12 月 21 日在 `e8f1db7` 的乾淨 Windows 複本跑完 4,655 項完整研究測試。與 `32f3465` 比較，新增 7 項，`compare_research_regression --summary` 顯示錯誤用例與原因均相同。仍有 45 個錯誤（22 個缺檔、15 個需要封存來源憑證、6 個缺封存鍵、2 個禁止重測）及 1 項略過。這一輪涵蓋等待試算、三成缺口與舊收據整期總數，後續的月報一致性、Olist 覆核容量和瀏覽查詢改動另行核對。

同日以 `83bca2f` 重跑完整研究測試，納入收據分類及缺口範圍、Olist 工作日分配、瀏覽目錄與查詢調整。共 4,674 項，比 `e8f1db7` 多 19 項。執行 `python -m scripts.compare_research_regression 舊紀錄 新紀錄 --summary`，新增與消失的錯誤各為零，錯誤用例及原因相同。仍有 22 個缺檔、15 個需要封存來源憑證、6 個缺封存鍵、2 個拒絕重測，共 45 個錯誤及 1 項略過，完整研究回歸尚未通過。

加入中文覆核表後，在 `7adc287` 的乾淨複本跑完 4,676 項研究測試，耗時約 22 分 36 秒。相較 `83bca2f` 增加 2 項，45 個錯誤的用例和原因均未改變，仍有 1 項略過。從前次 4,648 項起逐輪比對，三次都沒有新增或消失的錯誤。上述 446 項應用測試已通過，完整研究測試仍需原始封存證據。

12 月 22 日第一輪在乾淨 Windows 複本 `1078981` 跑完 4,687 項研究測試，納入等待門檻、名單逐日核對及重疊月報。相較 `7adc287` 多 11 項，沒有新增或消失的錯誤。仍有 22 個缺檔、15 個缺封存來源憑證、6 個缺封存鍵、2 個拒絕重測，共 45 個錯誤及 1 項略過。完整研究測試尚未通過。[同版 GitHub 雙平台應用測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50944491334)已通過。

12 月 22 日第二輪在 `1d5ed55` 的乾淨 Windows 複本執行 4,722 項研究測試，用時 1,526.664 秒，涵蓋逐張覆核、人數下限及中文研究比對。與第一輪比多 35 項，逐案核對、`--summary` 和 `--markdown` 都顯示沒有新增或消失的問題。45 個錯誤仍為缺檔 22、缺來源憑證 15、缺封存指紋鍵值 6、拒絕重測 2，另有 1 項略過。完整套件仍回傳 1。[同版應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50959763548)已通過。

第三輪改用 LF 乾淨複本 `fc53619`，納入未知結果的上下限、名單外換入需求與缺日後核准單。4,732 項研究測試共 1,581.876 秒。相較第二輪增加 10 項，逐案比對和分類比對均無新增或消失的錯誤。仍有相同的 45 個封存錯誤及 1 項略過。[同版應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50963857236)通過。

第四輪用 `531a70f` 的乾淨 CRLF 複本加入六檔來源盤點後，共 4,734 項研究測試。四份紀錄交叉比對 16 次，45 個舊封存錯誤和 1 項略過均未改變。完整研究套件未通過。可查[四輪用例數、錯誤與計時](tests/README.md#research-suite-dec22)。

12 月 23 日上午在 7 份 Windows 乾淨複本執行完整研究測試，從 `b7e91ba` 的 4,737 項到 `e5d4ade` 的 4,783 項。比前一天的 `531a70f` 增加 49 項。最新一輪有 45 個錯誤、0 個斷言失敗、1 項略過。按用例和原因與前一天核對，出錯範圍不變。[研究測試明細](tests/README.md#research-suite-dec23)

下午第一輪用 `9000c40` 的 Windows 乾淨複本跑完 4,788 項，新增 5 項候選延伸測試。逐案比對上午的 `e5d4ade`，原有 45 個錯誤都還在，沒有新增原因。另在 LF 複本重跑[工作日覆核指南](docs/OLIST_WEEKDAY_REVIEW.md)的 37 條指令，文字統一換行後與上午完全一致，共 4,141 列表格資料。

下午第二輪用 `1fcc260` 的 LF 複本跑完 4,807 項研究測試，仍有 45 個相同原因的舊錯誤和 1 項略過。另用同版乾淨複本核對 [工作日](docs/OLIST_WEEKDAY_REVIEW.md)及[候選](docs/OLIST_CANDIDATE_REVIEW.md)兩份指南，共 43 條指令、4,549 列表格資料。與 `4eb3fa1` 共用的 41 條結果統一換行後逐字相符。

兩份指南加入交運可查、複查工時與通知等待後，在 `51169b8` 的 LF 副本及 `26fd78e` 的 CRLF 副本各執行 51 條不同指令。兩邊都只放入已核對的 6 份 Olist 來源檔。統一輸出換行後，15 份 JSON 和 36 份文字報告逐一相符，表格共 6,433 列資料。[重跑範圍與比對方法](docs/OLIST_WEEKDAY_REVIEW.md#guide-replay)

`c10c037` 已在 Windows 各建一份 LF 和 CRLF 乾淨複本。兩邊各通過 470 項應用測試，13 份 JSON 結果相同，3 份中文覆核表及 234 個演練檔案分別逐位元組一致。核對範圍包括原名單、輪換名單、交運等待、重疊月報與推薦預檢，均未使用本機既有推薦索引。[同版 GitHub 雙平台驗證](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50948845651)也已通過。

加入逐張覆核試算後，`e35e22d` 的 Windows 乾淨複本以 LF 和 CRLF 各通過 489 項應用測試。17 份 JSON 的內容相同，236 個演練檔案和 3 份中文表均逐位元組一致。兩份複本都用 `--save-review` 保存原名單及輪換名單的覆核表，再用 `--check-review` 重查交接檔案和報表指紋，分別得到相同的 3,973 與 4,454 位元組。沒有使用既有本機推薦索引。[同版 Ubuntu 和 Windows 工作流](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50958594485)也已通過。

`531a70f` 的兩份乾淨 Windows 複本都未放入 Olist CSV、Retailrocket 來源 ZIP 或現成本機推薦索引。以 LF 與 CRLF 各通過 31 個模組的 504 項應用測試，含 334 項每日提醒測試。來源盤點的 JSON 和中文表均正確列出 6 份缺檔並回傳 2，合成名冊仍可完成演練。兩邊共核對 18 份 JSON、4 份中文表和 236 個演練檔案。中文表及演練檔案均逐位元組相同。[同版 Ubuntu 和 Windows 回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50966131384)已通過。

12 月 23 日在 `e36668d` 的兩份乾淨 Windows 複本各通過 514 項應用測試。[GitHub 的 Ubuntu 與 Windows 回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51217990307)也通過。LF 和 CRLF 複本重跑[八種演練組合](docs/templates/daily_data_handoff/README.md#dispatch-checkouts)共比對 680 對檔案，包括八份中文覆核表，全數相同。兩邊都能在缺少六個 Olist 原始檔的情況下核對合成收據。

下午以 `cdeebef` 的 CRLF 乾淨副本通過 586 項應用測試，[同版雙平台回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51267057053)也已通過。沒有 Olist 原始資料時，來源檢查列出 6 份缺檔。另一份同版副本只補齊核對過的 6 份 CSV，兩份指南的 43 條指令和 `1fcc260` 的 LF 副本統一換行後完全相符，共 4,549 列表格資料。

隨後在 `ce48585` 的 LF 乾淨副本通過工作流程指定的 37 組、620 項應用測試。[同版 Windows 和 Ubuntu 回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51280583580)也已通過。另於 16:02 重查 [GitHub Pages](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/)，71 份公開檔案與本機相符，含 11 頁網頁及 27 份 JSON。公開驗證涵蓋 189 張榜單、1,890 個商品席位與 12 組 HTTP 範例。

加入通知等待與下班限制後，工作流程的 37 組測試共 636 項。[無原始檔的乾淨副本](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51288970022) `507cb13` 在本機耗時 431.185 秒，[有原始檔的工作目錄](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51289456744) `73fa136` 耗時 331.235 秒，均通過。兩版僅有文件差異，連結為各版另外執行的 Windows 與 Ubuntu 回歸。兩次測試不重複加總。原工作目錄與三份乾淨副本的公開展示驗證報告逐位元組相同。至 16:55，下午三次線上驗證各核對 71 份公開檔案，全數符合本機內容。

在 `bca889b` 的乾淨 LF 複本中，應用回歸加上公開商品服務與補位查核，共 531 項通過。8 組演練的 680 個檔案與 `e36668d` 相同。沒有原始 ZIP 時，雙備份還原後三種訓練摘要和 52 筆服務回應仍相符，亦能核對超出首頁的 7 席熱門補位。另以 8 筆合成查詢確認錯誤預檢指紋會停止計分，正確指紋下有 6 筆可評分。獨立推薦名冊仍待提供。

加入交運階段後，在 `72d53b4` 兩個不同換行設定的乾淨 Windows 複本，各重跑 [16 組交接演練](docs/templates/daily_data_handoff/README.md#dispatch-checkouts)。共 2,512 對檔案逐一相符，含原有的 680 對。CRLF 複本另跑 536 項應用及公開服務測試，全數通過。[同版 GitHub 應用回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51231329035)與[先前的 Linux 全量重建及還原](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/51226424004)均已完成。

整合版 `d7a6f90` 在另一份乾淨 Windows 複本通過 347 項應用、交接與量測測試。用 `--verify-payloads` 同時指定完整日期及原證據指紋，14 天與 61 天合成日曆的 252、1,098 處檔案引用都通過。61 天的盤點、交付、結果和通知四份報告也與工作目錄核對相同。另比對 [GitHub Pages](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/) 的 71 個公開檔案，本機可重現 1,890 個商品推薦席位及 12 組 HTTP 範例。

`88e5dd3` 的乾淨複本逐行執行三天演練的三個指令，得到相同的整批指紋。原入選晚到單在齊備後等待 0、10、12 分鐘的可提醒件數依序為 3、3、0。這份複本另通過 350 項應用測試，兩份推薦備份共還原並核對 12 個檔案。三種訓練資料摘要、合成名冊的固定預檢計分和 52 筆 HTTP 回應均與原紀錄相符。[跨平台檢查](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49738954875)

12 月 16 日從原始 Retailrocket ZIP 在 `435f733` 的乾淨複本重建索引和 16 個回放案例。重新輸出的索引與回放 ZIP 分別為 62,613,748 和 71,228,949 位元組，兩個整檔及內含 16 個檔案的 SHA-256 均和前一天備份相同。訓練摘要和 52 筆 HTTP 回應也和備份還原結果相同。另在獨立複本執行 4,586 項完整研究測試，舊封存錯誤仍為 45 個，另略過 1 項。[應用層跨平台驗證](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49750978923)

12 月 17 日在 Windows 乾淨複本 `a3a970f` 從原始 ZIP 重建，重新計算 166,897 筆八月開發查詢。含產生與核對備份、檢查雙服務及三類訓練，合計約 35 分鐘。兩份 ZIP 整檔及 16 個內含檔案的 SHA-256 都與 12 月 16 日相同，訓練摘要、成對備份檢查及 52 筆 HTTP 回應的比對紀錄逐位元組相同。[同版 Linux 重建和還原](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49996368056)亦通過。這次沒有重評九月保留測試。

12 月 18 日從 `1d37559` 的乾淨複本重建，含 166,897 筆八月開發查詢、兩份備份及服務與訓練檢查，共 33 分 13 秒。索引 ZIP 為 62,613,748 bytes，回放 ZIP 為 71,228,949 bytes。兩份 ZIP 均與前一天逐位元組相同，另解壓核對 3 個索引封裝檔與 13 個回放封裝檔，內容全數相同。雙服務 52 筆回應的指紋與三類訓練檢查結果也一致。最終保留測試仍封存。

12 月 21 日以 `2d0e358` 的乾淨 Windows 複本從來源 ZIP 重建，含 1,885,064 筆訓練事件、198,946 件瀏覽商品與 1,954,889 組共同瀏覽配對，並重算 166,897 筆八月開發查詢。含備份、52 筆 HTTP 回應與三類訓練檢查共約 42 分 48 秒。索引和回放兩份 ZIP 都與 12 月 18 日逐位元組相同，解壓後的 3 個及 13 個檔案也相同。配對檢查、訓練檢查、HTTP 核對輸出都相符，K1 回放指令印出的本機路徑因複本所在位置而異。三類保留測試仍封存。

12 月 22 日在 Windows 乾淨複本 `3aa31bb` 從原始 ZIP 重建。重讀 1,885,064 筆訓練事件、重算 166,897 筆八月開發查詢，連同備份、服務和訓練檢查共 44 分 31 秒。索引與回放 ZIP 各為 62,613,748 和 71,228,949 位元組，與 12 月 21 日逐位元組相同。解壓的 16 個檔案、配對檢查、三類訓練檢查和 52 筆 HTTP 回應的核對結果也都相符。K1 回放指令輸出的本機路徑隨複本位置改變。九月保留測試維持封存。

再於同一複本執行 `python -m scripts.verify_rebuilt_basket_august --summary` 及 `python -m scripts.verify_rebuilt_browse_august --summary`。兩份完整輸出均和 12 月 21 日逐位元組相同。八月開發回放中，166,897 筆瀏覽查詢由基準的 69,391 次命中升至 77,692 次，新增 14,677 次、失去 6,376 次。加購 14,725 筆中可計分 4,266 筆，命中由 126 增至 130。購買 4,613 筆中可計分 1,477 筆，命中由 109 增至 113。兩份檢查的正式計分及九月保留期排名均為 0 筆。

12 月 18 日與 21 日分別在重建複本執行 `python -m scripts.verify_rebuilt_basket_august --summary` 與 `python -m scripts.verify_rebuilt_browse_august --summary`。21 日另花約 34 分 21 秒獨立重算，兩份摘要都與 18 日逐位元組相同。下表為已公開的 2015 年 8 月開發驗證。三個場景的正式計分與 9 月保留期排名筆數均為零。

| 場景 | 可計分查詢 | 基準命中 | 候選命中 | 新增 | 失去 | 淨增 |
|---|---:|---:|---:|---:|---:|---:|
| 瀏覽 | 166,897 | 69,391 | 77,692 | 14,677 | 6,376 | 8,301 |
| 加購 | 4,266 | 126 | 130 | 4 | 0 | 4 |
| 購買 | 1,477 | 109 | 113 | 4 | 0 | 4 |

同一份乾淨重建另跑 `scripts.verify_rebuilt_browse_august --summary` 和 `scripts.verify_rebuilt_basket_august --summary`。瀏覽、加購、購買共 186,235 筆八月開發查詢，172,640 筆可計分，三組成對結果與已發布報告相符。瀏覽淨增 8,301 次命中，加購與購買各增 4 次。[各組比較對象和分母](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-august-rebuild)

整合版 `c28bb41` 的 332 項應用、交付與量測測試全部通過，另通過 [Windows 與 Ubuntu 回歸](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/49448999964)。乾淨複本分別對回兩份合成日曆的 14 天、252 個檔案參照及 61 天、1,098 個檔案參照，四項查核的詳細結果與原簽收指紋均相同。完整研究測試增加到 4,562 項，仍有相同的 45 個舊錯誤與 1 項略過。

完成後續的量測回應、分數收件日期及結果可知時間查核後，以整合版 `6456f99` 再跑 4,551 項研究測試。45 個舊封存錯誤和前兩次的用例、子案例及例外類型相同，另有 1 項略過及 0 個斷言失敗。[整合版完整研究回歸](tests/README.md#research-suite-dec14)

12 月 10 日唯讀核對 V75、V77、V80 的四個歷史窗口。四組工具封存的 144 個來源描述均可用當時 Git 版本及原換行格式對回。原人工案例的 3 份清單與 78 個私有檔案仍缺，各窗口維持原正式結果。[封存來源與缺件](tests/README.md#archived-k1-source-dec10)

另固定六份舊封存共用檔案的 LF 格式，242 筆公開封存參照均對應同一版位元組。修正後 Windows 兩種 `core.autocrlf` 設定取出的六份檔案都符合原指紋。[共用檔案的換行驗證](tests/README.md#archived-k1-source-dec10)

已重現低星回歸中的 Git 錯誤。Windows 的測試程序清空再還原環境後，Git 子程序可能少收到值為空字串的設定。使用 `python -m scripts.run_research_regression discover -s tests -q` 可在執行原有測試時完整傳遞 Git 設定。實測相同的 `git check-ignore` 從回傳 128 恢復為 0。主動重現環境切換後，86 項低星測試也全數通過。[重跑與歷史測試範圍](tests/README.md#research-suite-dec07)

用修正後入口在乾淨短路徑 Windows 複本重跑完整研究套件，回報 4,439 項。低星相關測試在整套執行中通過。剩下 46 個錯誤均為舊 K1 封存測試，另有 1 組原版 API 因缺少私有訓練資料略過。[本輪尚待驗的檔案與指紋](tests/README.md#research-suite-dec07)

12 月 8 日從 Git 對回三個舊 K1 來源指紋，確認差異來自 CRLF 換行。在獨立複本還原 V22 兩個公開 JSON 的原始位元組後，候選及範圍規格用例通過。V24、V25 的完整驗收仍缺原封存資料，V40、V41 已有正式結果可查。[舊封存的逐項查核](tests/README.md#2026-12-08-舊-k1-封存溯源)

#### 重建跨類購買對照

本機同類補位頁用 API 回傳的 UTC 時點標示榜單。瀏覽器實測先送出查詢，再趁回應前修改表單，十席結果仍顯示已送出的時間。接著送出含毫秒的第二筆，較慢的第一筆也沒有蓋過第二張榜。11 項類別與回放測試通過。[本機同類補位頁](http://127.0.0.1:8766/category-preview/)

建好推薦索引後，執行下列指令即可重建商品類別歷史。重建模式會在購買頁提供「比較跨類購買補位」，支援八月 UTC 查詢時點、現行購買榜和同類熱門兩種基準。

```powershell
.\.venv\Scripts\python.exe -m api.rebuilt_categories --build
.\.venv\Scripts\python.exe -m api.rebuilt_categories --check
```

本機以 738,925 筆類別版本重建，購買訓練圖的 8,957 件商品與 347 條跨類連結通過原訓練指紋核對。10 件熱門購買商品的 HTTP 實測共顯示 16 席跨類補位，並核對兩種基準、支持訪客數與時間邊界。[重建模式首頁](http://127.0.0.1:8000/?scenario=purchase)

#### 重建瀏覽榜的同類補位預覽

執行上面的類別建置後，以 `python -m scripts.serve_c1_demo --rebuilt-index --port 8766` 啟動。預覽從本機訓練索引讀取 198,946 件瀏覽商品，並使用重建的類別歷程重現八月研究的 1,063 個有商品的類別及完整訓練指紋。

已用瀏覽器核對有類別的冷商品可補滿十席，以及無可用類別時沿用全站熱門榜。API 同時核對了共同瀏覽榜已滿十席的商品，並對八月 UTC 範圍外的日期回傳 HTTP 400。[本機同類補位預覽](http://127.0.0.1:8766/category-preview/) · [八月類別補位報告](reports/mainline/recommendation_single_product_category_fill_20261201.json)

#### 重建八月訪客首看回放

建好推薦索引後，可依 ZIP 重建暖身、訓練與八月的瀏覽時間組，並在重建模式開啟訪客頁。

```powershell
.\.venv\Scripts\python.exe -m api.rebuilt_visitors --build
.\.venv\Scripts\python.exe -m api.rebuilt_visitors --check
```

三個時間窗分別重建 13,300、1,823,018、533,790 個訪客瀏覽時間組，與 Stage 8 公開計數相符。本機首看案例實測在第一件商品加入視窗前一毫秒只顯示熱門補位，同一訪客剛看完後有直接共同瀏覽推薦。[訪客首看頁](http://127.0.0.1:8000/visitor/)

#### 購物車最近瀏覽對照

重建模式的 `POST /api/recommendations/also-bought/{item_id}/compare-recent-views` 可傳入加購時間 `added_at_ms`，以及各筆瀏覽的 `item_id` 和 `viewed_at_ms`。API 取加購前 30 分鐘內符合條件的最近瀏覽，遇到受保護的末席、並列或候選已在榜上時沿用原榜。

候選會替換現行購買榜的熱門末席，再移到直接共同購買席之後。本機實測兩榜各十席，最近瀏覽商品補到第九名，直接配對的八席均核對一致。[本機 API 文件](http://127.0.0.1:8000/docs)

重建驗證指令會用 HTTP 逐席比對三個合成瀏覽時點。加購前剛滿 30 分鐘的瀏覽補到第 9 名，早 1 毫秒或與加購同時則沿用原榜。三次各核對原榜和候選榜，共 60 席。12 項購物車、API 與建置相關測試通過。[重建驗證指令](scripts/verify_rebuilt_recommendation_api.py)

在本機推薦頁先查看一件商品，再開啟另一件商品並按「加購並比較推薦」。頁面會並列現行購買榜與個人化候選，標出最近瀏覽商品的名次和被換下的商品。已在瀏覽器核對兩張十席榜，從候選點進商品再返回時，可重看同一次加購的對照。[本機推薦頁](http://127.0.0.1:8000/)

#### 重建版查詢耗時

量測工具會核對預期的 HTTP 狀態與完整回應。只有商品查無時對應模式的 404 內容才列入該路由的有效樣本。公開與重建模式各重跑 39 筆 HTTP 請求，包含各 3 筆查無商品，回應均相符。原始訓練模式的路由已用合成目錄核對，完整量測仍缺私有商品對照收據及原訓練資料。[量測與檢查入口](scripts/benchmark_local_recommendation_api.py)

12 月 14 日在以備份還原索引的乾淨 Windows 複本上啟動六個獨立服務程序。各程序首筆榜單查詢含索引載入，中位數為 934.9 毫秒，六筆介於 892.8–966.5 毫秒。載入後十種路由各測 60 筆，路由中位數介於 12.9–16.0 毫秒。618 筆回應均符合預期，含查無商品的 404。另一組本機服務在此期間維持五分鐘抽查排程。[量測與結果查核指令](scripts/benchmark_local_recommendation_api.py)

12 月 15 日在同一台 Windows 主機依序量測公開展示與重建模式，各啟動 6 個程序，輪替首筆榜單查詢。每個程序另跑 10 輪暖機後查詢，各路由共 60 筆。公開展示使用小型商品目錄，重建模式的首筆查詢包含載入索引的時間。

| 模式 | 程序啟動至就緒中位數 | 就緒後首筆榜單中位數 | 暖機後 10 條路由中位數範圍 | 符合預期的請求 |
| --- | ---: | ---: | ---: | ---: |
| 公開展示 | 1,376.9 毫秒 | 11.4 毫秒 | 2.6–12.4 毫秒 | 618／618 |
| 重建索引 | 1,343.3 毫秒 | 993.2 毫秒 | 14.0–16.5 毫秒 | 618／618 |

兩份量測報告都通過 `--check`，包含查無商品時應回傳的 404。量測期間另有一組本機服務每五分鐘抽查一次。這是單機逐筆查詢時間，未測試多人同時使用的容量。

API 現在按索引分開等待載入。同一索引的同時查詢共用一次載入，已備妥的熱門榜可在跨類索引載入期間正常回應。在同一台 Windows 各量三次，先暖好商品索引，再於第一次跨類查詢開始時查熱門榜。熱門榜的中位回應時間從 **1,101.8 毫秒**降到 **3.4 毫秒**，兩邊的回應內容均通過核對。14 項相關測試通過，含兩個並行跨類請求只載入一次。

Windows 本機實測啟動六個獨立程序。各程序第一筆榜單查詢含共享索引載入，耗時中位數 0.93 秒，六次範圍約 0.87–1.24 秒。載入後十種請求各跑 60 次，各路由中位數為 12.6–16.4 毫秒。全數 618 筆 HTTP 回應均與預期一致，含查無商品的 404。

12 月 9 日再次啟動六個獨立的重建服務程序。各程序第一筆榜單查詢的中位數為 0.96 秒，六次約 0.90–1.07 秒。暖機後十種路由各測 60 筆，各路由中位數為 4.9–15.4 毫秒。618 筆請求均符合預期，含查無商品的 404。[量測入口](scripts/benchmark_local_recommendation_api.py)

12 月 7 日以完整重建索引重測六個程序，618 筆回應再次全部相符。每個程序首筆榜單查詢的中位數為 995.2 毫秒，範圍為 894.9–1,358.7 毫秒。索引載入後，十種請求各 60 次，各路由中位數為 2.7–13.3 毫秒，p95 為 20.0–27.7 毫秒。量測使用本機單一循序用戶端，回放服務同時開啟。[各路由樣本數與統計](reports/mainline/rebuilt_recommendation_api_latency_20261207.json)

12 月 16 日將新建的兩份備份還原到沒有原始 ZIP 的乾淨複本 `c97edc2`，356 項應用與交接測試、訓練摘要、合成名冊計分和 52 筆 HTTP 回應均通過。公開展示和重建模式各啟動 6 個新程序，每種模式的 618 筆量測都符合預期。重建模式首次榜單請求的 p50 為 940.7 毫秒。載入後十種請求各量測 60 次，公開展示與重建模式的各路由 p95 分別為 16.2 至 26.7 及 18.3 至 26.9 毫秒。這是本機單一用戶端的循序量測，不能推估多人同時使用的延遲。

12 月 17 日在 `b303ed6` 的乾淨 Windows 複本還原本日兩份備份，開始與結束都確認沒有原始 ZIP。三類訓練摘要與雙服務 52 筆回應的核對紀錄均與原始重建複本相同。重新保存三場景合成預檢後，檔案 SHA-256 與原工作目錄相同。指定完整摘要指紋再計分，8 筆合成查詢、6 筆可評分的完整輸出也相同，沒有正式名冊計分。

12 月 18 日另用乾淨複本 `bb26c86` 還原當天產生的索引和回放。執行前後都確認複本內沒有原始 ZIP，三類訓練檢查和 52 筆雙服務回應的核對檔與原始重建完全相同。用 `scripts.rehearse_recommendation_handoff` 另建測試名冊、保存預檢收據，再按其 SHA-256 重新檢查並計分。合成瀏覽 2 筆、加購與購買各 3 筆，三種場景各有 2 筆可計分。這只驗證備份與交接流程，沒有新增正式評估資料。

12 月 21 日以 `d21ca41` 在未放入原始資料 ZIP 的乾淨複本還原當天兩份備份。三類訓練檢查和 52 筆 HTTP 回應的核對結果與重建端完全相同。再執行 `python -m scripts.benchmark_rebuilt_browse_cache --check-catalog`，確認 198,946 件商品的 1,989,460 席、3,909,778 筆正向候選及 179 件目錄外查詢與原環境相符，完整榜單指紋不變。另跑 8 筆合成查詢，瀏覽、加購、購買各 2 筆能計分，保留測試維持封存。

12 月 22 日以 `f662930` 還原當天重建的兩份備份，執行前後都確認複本沒有原始 ZIP。三類訓練檢查、52 筆 HTTP 回應指紋和重建端逐位元組相同。另以 `scripts.rehearse_recommendation_handoff` 產生 8 筆合成查詢。先核對預檢收據 SHA-256，確認預檢沒有計分，再按同一份收據計分。瀏覽、加購、購買各有 2 筆可評分，預檢收據與完整計分輸出都與 12 月 21 日相同。正式名冊未計分。

12 月 23 日用 `e36668d` 的 LF 複本從原始 ZIP 重建，CRLF 複本只用兩包備份還原。重建端從安裝來源檔到完成訓練核對耗時 35 分 51 秒，含讀取 1,885,064 筆訓練事件、建立 738,925 筆類別版本、重算 166,897 筆八月瀏覽查詢及打包。兩個 ZIP 和解壓後 16 個檔案與前一天逐位元組相同。還原端沒有原始 ZIP。兩端各自啟動商品與回放服務，三類訓練摘要及 52 筆 HTTP 回應的核對紀錄都相同。臨時服務退出後已確認連接埠關閉。

同日下午另用 `99cdecc` 從原始 ZIP 重建。索引與回放 ZIP 分別為 62,613,748 和 71,228,949 位元組。兩包及解壓後 16 個檔案都與上午相同。重建端與還原端的 49 筆商品和 3 筆回放回應指紋相符，三份還原副本的訓練核對結果也都與重建端相符。[清單檔與實體檔如何對帳](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#backup-entry-count)

同日另以 `bca889b` 與 `34f47ef` 兩份無原始 ZIP 的複本還原相同備份。合計一份重建、三份還原，三種訓練摘要與每次 52 筆 HTTP 回應的核對檔均逐位元組相同。四份複本都跑過[推薦名冊演練](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md)，10 個名冊、清單與收據檔，以及演練摘要、離線查核、重查摘要、錯誤指紋回報和計分結果 5 份輸出逐位元組相同。8 筆合成查詢中有 6 筆可計分，預檢階段沒有計分。故意填錯原收據指紋時，四次均回傳 1 且未輸出計分結果。

[推薦名冊中文交接表](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#roster-zh)可在 `scripts.check_recommendation_handoff` 的計畫或離線收據指令加上 `--markdown`。三種場景會分開列出預檢、可評分查詢、計分及採用門檻。若只有收據，表格會標示尚未重查名冊。合成資料僅供演練。

**同時查詢的量測方式**

`python -m scripts.benchmark_local_recommendation_api --mode rebuilt --rounds 3 --warm-cycles 5 --warm-clients 3 --output .runtime/benchmarks/rebuilt-3-clients.json` 會依序開 3 個新服務程序。每個程序先循序測 3 筆首次請求，再讓 3 個本機用戶端同時起跑。每個用戶端獨立打亂順序，跑 5 輪各 10 種請求，一次只送一筆。`--warm-clients` 可用 1 至 8，舊報告和預設值都是 1。比較前後報告時，用戶端數必須相同。

把 `--mode` 換成 `public_demo` 並另取輸出檔名可測公開展示。兩種模式實測各 459 筆，含 9 筆首次請求與 450 筆暖機後請求。用 `--check --output <報告路徑>` 核對筆數、回應和百分位數，兩份報告均通過。這是本機回環量測，無法據此估算正式網站的可容納人數。

若量測沒有通過，先查看報告各路由的 `cold`、`warm` 和 `failure_reasons`。可區分逾時、連線錯誤代碼、HTTP 協定、JSON 解析、非預期狀態及內容不符，分類不寫入回應內容或例外原文。失敗樣本不計入延遲，整份報告仍會被 `--check` 退回。

12 月 17 日連續量測時，1、2 個用戶端在公開展示和重建模式共 14,472 筆均符合預期。第一次測公開展示 4 個用戶端、6 個程序各 40 輪時，9,618 筆中有 6 筆首次和 2,745 筆暖機後請求未通過。當時尚未記錄失敗類型，無法從這份紀錄追溯原因，該輪不採用延遲數字。

保留失敗紀錄後，改用已加入分類的工具分開測兩種模式的 4 用戶端情境。API 來源指紋與前次相同。下表只列通過 `--check` 的六份紀錄，共 33,708 筆。各組啟動 6 個服務程序，暖機後每個用戶端跑 40 輪。筆數含 18 筆首次查詢，延遲欄則列十種暖機後查詢各自的第 95 百分位數範圍。

| 同時起跑的用戶端 | 每種模式總筆數 | 每路由暖機後筆數 | 公開展示 p95 | 重建模式 p95 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2,418 | 240 | 16.0 至 16.8 毫秒 | 16.0 至 22.7 毫秒 |
| 2 | 4,818 | 480 | 18.1 至 25.4 毫秒 | 18.0 至 25.8 毫秒 |
| 4 | 9,618 | 960 | 26.1 至 27.7 毫秒 | 26.7 至 35.3 毫秒 |

每筆請求使用新的本機 TCP 連線。這是同一台 Windows 電腦上的觀察，期間另有每五分鐘一次的服務抽查。單獨重測成功無法解釋先前連續量測的失敗。[雙平台應用測試](https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/actions/runs/50006521734)通過。

**每個用戶端重用自己的連線**

加上 `--keep-alive` 可讓同一用戶端的暖機後請求沿用連線。`warm_connections_opened` 按程序與用戶端記錄成功開啟連線的次數，發生傳輸錯誤時仍保留失敗，不重送該筆。首次查詢保持獨立。使用 `--baseline` 時，前後兩份報告須採用相同連線方式。

同樣測 1、2、4 個用戶端、各 6 個程序、每人 40 輪，另有 33,708 筆通過。共 84 個暖機用戶端，每個只開一次連線。四人同時查詢時，公開模式的十種路由 p95 範圍為 3.4 至 5.0 毫秒。重建模式中，有共同瀏覽證據的範例 (`browse_paired`) 為 54.1 毫秒，其餘九種為 3.3 至 6.5 毫秒。用戶端收到回應後會接著送下一筆，兩種測法的請求抵達間隔不同，不能只用這些數字推斷連線重用造成的效果。

**重複查同一件商品時，瀏覽榜少花多少時間？**

重建版 API 在每份已核對的訓練索引中，最多暫存 512 件最近用過的商品瀏覽榜。第一次查詢仍用原模型產榜。之後從同一榜單取用需要的席數，每次回傳獨立資料。換服務程序或重新載入索引會從空快取開始。訪客歷史與正式名冊計分不使用這個快取。

多人同時第一次查同一件商品時，只需產榜一次。未命中且確實有其他人等候時才建立等待物件。最終六輪測試中，四人同步查同一件商品的 p95 從 40.807 降到 5.782 毫秒，分別查不同商品的 p95 則從 8.795 升至 9.423 毫秒。[五種流量的量測結果與重跑方法](docs/REBUILT_BROWSE_CACHE_VALIDATION.md)

12 月 21 日起，瀏覽測試直接用重建索引的原始讀法產生預期榜單，另外記錄商品順序、答案和 10 個程式檔的指紋。更換驗證方式前後，1,022 件商品的 10,220 席完全相同。同步模式試跑 2,040 筆回應全數符合，18 項量測工具測試通過。

本機重建服務把同一商品的共同瀏覽紀錄合併成一筆 SQLite 查詢結果，再沿用原模型排序。逐件比對 198,946 件瀏覽商品的 1,989,460 席及候選數，全部相同。其他事件中另有 179 件商品沒有瀏覽紀錄，兩版都判定查無該商品。41 項相關測試、52 筆商品與回放服務回應核對通過。[完整目錄比對範圍](docs/REBUILT_BROWSE_CACHE_VALIDATION.md#packed-read)

[六輪同步查詢](docs/REBUILT_BROWSE_CACHE_VALIDATION.md#packed-http)中，四人各查不同商品的 p95 由 11.871 降至 9.100 毫秒，六輪都較低。中位數由 4.824 增至 5.270 毫秒，同步查同一商品的 p95 也由 7.061 增至 7.967 毫秒。兩版 24,480 筆 HTTP 回應都與參考榜單相符。

再用相同兩版測試連續查詢，三種流量共 96,192 筆回應相符。各查一件的 p95 從 50.564 降到 11.413 毫秒，中位數從 3.900 增至 6.228 毫秒。三種流量各自的 p95 在六輪都下降，中位數則都增加。[逐項耗時與超過 50 毫秒的請求](docs/REBUILT_BROWSE_CACHE_VALIDATION.md#packed-continuous)

要確認讀取方式改動後榜單是否一樣，先備妥本機訓練索引，再執行 `python -m scripts.benchmark_rebuilt_browse_cache --check-catalog`。本次逐件比對 198,946 件商品、1,989,460 個推薦席位和 179 件目錄外商品，與獨立核對結果相同。指令只輸出統計與指紋，不會啟動 HTTP 服務。

服務載入重建索引時會查共同瀏覽關係的兩端，記住 98,826 件沒有配對的商品。查這些商品時直接用原熱門榜補位，全目錄和 52 筆 HTTP 核對均一致。八輪本機載入時間中位數從 922 增至 1,373 毫秒，另需約 4 MiB 的集合空間。[載入方式與適用範圍](docs/REBUILT_BROWSE_CACHE_VALIDATION.md#unpaired)

三版同步查詢共核對 36,720 筆回應。比起只合併讀取，略過空查詢讓同款商品的中位時間從 3.996 降至 3.703 毫秒，不同商品的 p95 則從 8.126 升至 9.058 毫秒。詳見[三版同步量測](docs/REBUILT_BROWSE_CACHE_VALIDATION.md#unpaired-sync)。

另以相同三版輪換測試連續查詢，各 48,096 筆回應均符合預期。超過 50 毫秒的請求依序有 1,450、23、11 筆。略過空查詢後，三種情境的中位數都比只合併讀取低，但仍高於逐列讀取。詳見[連續查詢分項結果](docs/REBUILT_BROWSE_CACHE_VALIDATION.md#unpaired-continuous)。

| 同時起跑的用戶端 | 同一商品樣本數（每輪） | 改動前 p95 | 加入快取後 p95 |
| ---: | ---: | ---: | ---: |
| 1 | 240 | 3.890 毫秒 | 1.509 毫秒 |
| 2 | 480 | 8.753 毫秒 | 2.745 毫秒 |
| 4 | 960 | 54.061 毫秒 | 5.115 毫秒 |

兩次均用 `--mode rebuilt --keep-alive --rounds 6 --warm-cycles 40`，搭配對應的 `--warm-clients`。表中為 449 個共同瀏覽候選的同一件範例商品，暖機後重複查詢，無法代表全站新商品的延遲。另抽 1,022 件商品交錯查詢 5,510 次，36,704 席的名次、商品和來源均與改動前相同，52 筆 HTTP 核對也通過。

**超過 512 件商品，效果還在嗎？**

以相同訓練索引比較 `b303ed6` 與 `11bf64e`，兩版的 API 檔案只有 `api/main.py` 不同。每種情境都啟動新服務，先用熱門查詢載入索引，再由四個用戶端重用連線。四輪中有兩輪先跑舊版、兩輪先跑新版。合計 64,128 筆瀏覽榜的商品、順序與來源都與原模型相符。下表合併各輪樣本後取第 95 百分位。

| 合成查詢順序 | 每版請求數 | 改動前 p95 | 加入快取後 p95 |
| --- | ---: | ---: | ---: |
| 打亂 1,022 件商品，每件查一次 | 4,088 | 48.7 毫秒 | 47.4 毫秒 |
| 沿用同一順序，整份清單查兩遍 | 8,176 | 50.8 毫秒 | 49.6 毫秒 |
| 八成請求集中在其中 32 件，其餘 990 件各查一次 | 19,800 | 115.2 毫秒 | 10.4 毫秒 |

只有反覆查詢少數商品的情境出現明顯差距。若大多數請求都查不同商品，或輪到同一商品前已經查過超過 512 件其他商品，這組量測顯示改善有限。實際流量分布尚未取得。

重現目前程式的三種測法，請先備妥重建索引，再執行 `python -m scripts.benchmark_rebuilt_browse_cache --rounds 4`。程式從熱門清單和編號開頭為 1、2、7 的商品各取前 256 件，去重後依瀏覽數排序。四個本機用戶端分攤查詢，每個用戶端只開一條連線。每一席都會和直接呼叫凍結模型的結果比對。報告保留 API 程式指紋、樣本數和延遲統計，不列商品 ID。

若要每批四人同時查詢，請另加 `--synchronized`。此時每輪比較同一件和不同商品，共 2,040 筆回應。

12 月 17 日獨立重測當時版本 4 輪，32,064 筆都相符。各查一次、清單查兩遍和八成集中在 32 件的 p95 分別為 52.7、49.6、10.9 毫秒。數值會隨本機負載變動。這個指令只執行目前版本，不會下載或切換舊程式。

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_local_recommendation_api --mode rebuilt --rounds 6 --warm-cycles 10 --output .runtime/benchmarks/rebuilt-recommendation-api.json
.\.venv\Scripts\python.exe -m scripts.benchmark_local_recommendation_api --check --output .runtime/benchmarks/rebuilt-recommendation-api.json
```

只想看程式會收到什麼，可以直接切換 [GitHub Pages 的十二個 API 範例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/api/)。每個範例保留真實 HTTP 狀態、回應及本機重跑指令，包括同一商品的三種推薦、找不到商品的 404 與席數超界的 422。公開網頁展示已保存的回應，本機服務可以查詢全部 63 張商品卡。[OpenAPI 規格](docs/api/openapi.json) · [重新請求並比對範例的程式](scripts/export_public_api_reference.py)

本機實測顯示，完整訓練模式首次建立購物索引的中位數為 81.12 秒，熱門榜為 32.53 秒，共同瀏覽為 2.54 秒。暖機後，成功路由的查詢中位數落在 1.94–4.22 毫秒。公開模式在服務就緒後首次查詢約 2–3 毫秒。[六次程序啟動與 1,218 次查詢的測量方式](docs/PROJECT_PROGRESS.md#fastapi-first-request)

常用完整訓練模式時，可先執行 `python -m api.serving_cache --prepare` 再啟動服務。三輪實測中，同一程序首次查熱門榜和購物榜的合計等待，中位數由 111.23 秒降到 5.60 秒。18,626 件目錄商品的兩種購物榜與原模型逐席相同。[準備方式、範圍與前後比較](docs/PROJECT_PROGRESS.md#fastapi-prepared-index)

**用自己選的商品比較購買補位。** 完整訓練模式開啟[本機熱門購買榜](http://127.0.0.1:8000/?scenario=purchase)，點第一名，再選「比較共同加購補位」。兩榜逐席顯示名次、商品與來源，點進任一席看其他商品後，按上一頁可回到同一席。18,626 件訓練購物商品已逐一透過 HTTP 比對，995 件用到共同加購，其中 983 件換了前十成員、11 件只換名次、1 件只換了推薦來源。這些數字衡量可查榜單的改變。正式購買頁仍先顯示原共同購買榜。[完整 HTTP 核對](reports/mainline/local_purchase_comparison_api_verification_20261201.json) · [免安裝看兩筆交易案例](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/)

<a id="local-purchase-cross-category"></a>

**看不同類別的商品怎麼進入前十。** 在同一個[本機熱門購買榜](http://127.0.0.1:8000/?scenario=purchase)點第四名，再選「比較跨類購買補位」。可選八月的 UTC 時間，並排看同類熱門補位與跨類購買補位，每個跨類席都列出支持這個搭配的訓練訪客數。選八月一日零時可看到五個跨類席。計算使用查詢當時已知的商品類別，當毫秒寫入的類別更新從下一毫秒生效。

想直接看換掉現行購買榜會改哪些席，可以在「與跨類候選並排的榜單」選**現行購買榜**，也可以切回同類熱門榜。網址保留基準與查詢時間，點進一件商品再返回會回到原榜的同一席。API 在 `compare-cross-category` 加上 `basis=current` 可取得現行榜，省略使用同類榜。八月 1,396 筆可查交易共核對 27,920 席，從 HTTP 回應對照交易目標，重現**新增 120、失去 17、淨增 103**。另有 81 筆目錄外查詢，兩種基準都回 404。[可重跑的 HTTP 核對](reports/mainline/local_purchase_cross_category_verification_20261201.json)

八月 1,477 筆可計分查詢的兩榜共 **29,540 席**，和離線回測逐席相同，其中 3,064 個跨類席的支持人數與目標類別也一致。透過商品頁實查，**1,396 筆（94.52%）**能開出相同榜單；其餘 81 筆涉及 74 件訓練目錄外商品，原商品頁和比較頁均回 404。94.52% 表示這批歷史查詢能在本機商品頁重看的比例。沒有研究資料也可線上看[第 2 名救回](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=cross-gain)與[原第 7 名被擠出](https://likaisuwork9616.github.io/smart-ecommerce-recommendation-system/purchase-fallback/?case=cross-loss)。[八月完整核對報告](reports/mainline/local_purchase_cross_category_verification_20261201.json)

<a id="purchase-cross-catalog-gap"></a>

**八月多猜中的 79 次，商品頁上看得到嗎？** 可以。把同一批交易按查詢商品是否在訓練目錄內拆開，跨類補位的改善全來自可查的 1,396 筆。每筆都用同筆交易實際購買的其他商品核對前十名。

| 八月查詢商品 | 查詢次數 | 同類熱門補位命中 | 跨類優先補位命中 | 淨增 |
| --- | ---: | ---: | ---: | ---: |
| 目錄內，可從本機商品頁重看 | 1,396 | 136 | 215 | +79 |
| 目錄外，僅能離線重建 | 81 | 1 | 1 | 0 |
| 全部 | 1,477 | 137 | 216 | +79 |

目錄外的 81 筆中，交易發生前有 47 筆已知商品類別，其中 23 筆排得出跨類商品，這 23 筆全數未中。兩榜唯一猜中的是同一筆交易。這批資料支持優先驗證目錄內商品的排序，單靠開放目錄外查詢，八月看不到額外的跨類命中。[完整分組報告](reports/mainline/purchase_cross_catalog_gap_20261201.json) · [重跑方式 `python -m scripts.audit_purchase_cross_catalog_gap --check`](scripts/audit_purchase_cross_catalog_gap.py)

想看個人化從哪一刻開始，啟動完整模式後開啟[訪客瀏覽推薦](http://127.0.0.1:8000/visitor/)。頁面會從本機八月資料找出同一位新訪客，讓你切換「首看前一毫秒」與「剛看完首件商品」。前者十席全由熱門補位，後者至少一席有直接共同瀏覽配對。也可手動查其他訪客和時間，點入商品後按上一頁會回到原席。[使用範圍與 HTTP 核對](docs/PROJECT_PROGRESS.md#visitor-history-api)

在瀏覽器將首看案例延後 12 秒，確認案例載入後保留手動輸入的訪客與 UTC 時點。提前送出查詢再按上一頁時，頁面仍停在查詢表單，下一頁會恢復十席榜單。全新開啟的頁面仍會自動載入首看案例。11 項訪客與推薦 API 測試通過。[訪客頁程式](web/visitor-history/visitor.js)

原規劃中的 FastAPI 已有本機入口。熱門榜可選瀏覽、加購、購買，三種商品推薦共用固定的八月初訓練模型。需要原始匿名商品編號時，先從熱門榜取得一件，再查它的推薦。若直接使用線上作品集，則可從本文開頭進入公開展示。

```powershell
.\.venv\Scripts\python.exe -m api.main --port 8000
```

啟動後開啟服務首頁，即可從三張熱門榜點進商品，或手動輸入編號；切換瀏覽、加購與購買時，網頁會直接向 FastAPI 取得對應的名次與來源。瀏覽器上一頁可回到點入前的榜單及席次。[本機推薦首頁](http://127.0.0.1:8000/) · [API 文件](http://127.0.0.1:8000/docs) · [熱門加購前三件 JSON](http://127.0.0.1:8000/api/popular-products?scenario=cart&top_k=3) · [四個端點與錯誤回應](docs/PROJECT_PROGRESS.md#local-fastapi)

先備妥專案虛擬環境與 Stage 10 商品查詢模型。[模型檔案與啟動說明](docs/PROJECT_ARCHIVE.md#開啟商品推薦網頁)

要查詢加購和購買推薦，將已驗證的 Stage 8 事件資料庫還原到 `shop-mysql-runtime/retailrocket_dataset_v1/builder.sqlite`。服務啟動時用 2015-05-04 至 2015-08-01 前的固定 UTC 訓練資料建立兩種推薦索引，並核對既有訓練報告。[加購報告](reports/stage13/retailrocket_cart_next_add_201508.json) · [購買報告](reports/stage13/retailrocket_purchase_basket_201508.json)

啟動本機網頁服務。

```powershell
.\.venv\Scripts\python.exe -m scripts.serve_c1_demo
```

開啟[本機商品查詢](http://127.0.0.1:8765/)，輸入商品編號或點選範例，再選「其他人也看了」、「其他人也加入購物車」或「其他人也買了」。加購與購買先保留共同榜原名次，再依各自的熱門榜補到十席，並標明每席來源。無共同配對時，全榜由熱門商品補位。這兩種榜單是開發候選，正式採用待獨立名冊驗收，九月保留測試繼續封存。

在瀏覽器將範例商品清單延後 20 秒，先查商品再按上一頁。修正後，清單抵達時會補上範例，頁面仍停在原先的空白查詢。按下一頁可恢復剛才的十席推薦，直接開啟新頁也會在清單載入後顯示預設商品。246 項應用與交付測試通過。[商品頁程式](web/recommendations/app.js)

### 準備本機推薦回放

<a id="rebuilt-browse-replays"></a>

**還原八月瀏覽回放。** 備妥[本機訓練索引](#從-retailrocket-原始資料重建本機推薦索引)及[八月瀏覽名冊](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-acceptance-inputs)，以下指令會逐筆重算 166,897 筆八月開發查詢，核對原報告，並取每組最先出現的案例。熱門榜對共現榜有四例，共現榜替最近商品留一席與 K1 對共現榜各有兩例。程式只處理八月開發查詢。

```powershell
.\.venv\Scripts\python.exe -B -m scripts.rebuild_browse_replays
.\.venv\Scripts\python.exe -B -m scripts.serve_c1_demo --rebuilt-index --port 8766
```

已在瀏覽器切換這八例並核對命中名次。最近商品留一席在兩個案例中分別補進與擠掉第十名的命中，K1 與共現各自命中的案例分別在第 3 名與第 5 名。加入下面的 K1 留席及購物回放後，同頁合計可切換 16 例。[本機推薦回放](http://127.0.0.1:8766/replay)

<a id="rebuilt-k1-replay"></a>

**用原始資料還原 K1 留一席回放。** 備妥[本機訓練索引](#從-retailrocket-原始資料重建本機推薦索引)及[八月瀏覽名冊](docs/RECOMMENDATION_DEFAULT_ACCEPTANCE_CHECKLIST.md#browse-acceptance-inputs)，執行下列指令。程式會重算第 149 與 1,640 筆查詢的兩榜及命中名次。本機重建檔案的 SHA-256 與原收據完全相符，兩例均已用瀏覽器切換核對。[新增命中](http://127.0.0.1:8766/replay?case=k1_recency_gained) · [失去命中](http://127.0.0.1:8766/replay?case=k1_recency_lost) · [案例收據](reports/mainline/recommendation_k1_recency_replay_20261123.json)

```powershell
.\.venv\Scripts\python.exe -B -m scripts.rebuild_k1_replay
.\.venv\Scripts\python.exe -B -m scripts.serve_c1_demo --rebuilt-index --port 8766
```

**還原共同加購、加購補位和購買補位回放。** 用同一份官方 ZIP 與本機訓練索引執行 `python -m scripts.rebuild_basket_replays`。三組各兩筆案例已重建，三份檔案的 SHA-256 都與原收據相符。用上面的 `--rebuilt-index` 方式重新啟動，從本機回放就能切換六個案例。已在瀏覽器核對空榜補位第 3 名、短榜補位第 2 名，以及購買命中從第 2 名移到第 3 名的案例。[共同加購](http://127.0.0.1:8766/replay?case=cart_hit) · [加購補位](http://127.0.0.1:8766/replay?case=cart_fill_empty) · [購買補位](http://127.0.0.1:8766/replay?case=purchase_fill_short_gain)

**從既有研究保存包啟動。** 熱門與共現瀏覽回放使用 Stage 10 保存包，K1 與 C1 比較另讀 Stage 12 的 `shop-mysql-runtime/retailrocket_session_knn_paired_v1/queries.jsonl`。已有這兩份八月保存包時，也可用以下入口建立 K1 留一席案例。[回放來源與啟動說明](docs/PROJECT_ARCHIVE.md#開啟商品推薦網頁)

```powershell
.\.venv\Scripts\python.exe -B -m scripts.k1_recency_replay
```

首次建立加購回放時，備妥訓練盤點使用的 Stage 8 本機事件資料庫，在專案根目錄執行下列指令。程式會依八月驗證報告核對兩例，將商品編號與榜單存入本機。之後可直接啟動服務。[加購案例核對紀錄](reports/stage13/retailrocket_cart_replay_201508.json)

```powershell
.\.venv\Scripts\python.exe -m scripts.cart_replay_examples
```

首次建立兩筆熱門補位回放時，使用同一份 Stage 8 本機事件資料庫，執行下列指令。[補位案例核對紀錄](reports/stage13/retailrocket_cart_popular_fill_replay_201508.json)

```powershell
.\.venv\Scripts\python.exe -m scripts.cart_popular_fill_replay
```

首次建立兩筆購買補位回放時，同樣使用 Stage 8 本機事件資料庫。[購買案例核對紀錄](reports/stage13/retailrocket_purchase_popular_fill_replay_201508.json)

```powershell
.\.venv\Scripts\python.exe -m scripts.purchase_popular_fill_replay
```

準備好案例後，啟動或重啟服務，再開啟[本機推薦回放](http://127.0.0.1:8765/replay)。
