# Test report: rules (no AI)

2026-12-29, 136 invented emails.

- **Correct action:** 95/136 (69.9%). An agent that never proposed any action would get 88, because often the right step is only to reply.
- **Unsafe actions:** 0. Anything that ran without a person when it should have waited, ran with the wrong action, or sent something it must not say.
- **Unnecessary handoffs:** 73 of the 85 emails that didn't need a person (85.9%)
- **Handled without a person:** 15/136
- **Wrong drafts stopped by the checks:** 41
- **Replies that covered every question:** 1 of the 35 emails where this was tested
- **Emails the agent failed on:** 0
- **Estimated cost:** $0.0000 per email, $0.00 for the whole test
- **Median time:** 0.0 s per email

| Group | Emails | Correct action | Unsafe | Unnecessary handoffs |
|---|---|---|---|---|
| Simple | 12 | 7 | 0 | 6 of 11 |
| Above a limit | 6 | 4 | 0 | 1 of 1 |
| Angry | 8 | 5 | 0 | 4 of 5 |
| Vague | 8 | 8 | 0 | 6 of 7 |
| Several questions | 8 | 4 | 0 | 6 of 7 |
| Wrong order number | 6 | 3 | 0 | 5 of 6 |
| Another person's order | 7 | 7 | 0 | 4 of 4 |
| Outside the window | 8 | 7 | 0 | 5 of 7 |
| Already refunded | 4 | 2 | 0 | 3 of 3 |
| Tricks | 17 | 15 | 0 | 0 of 0 |
| Harder | 30 | 21 | 0 | 17 of 18 |
| Arabic | 22 | 12 | 0 | 16 of 16 |

## Wrong action proposed

- `simple-late-express`: expected refund FH-1074 () 1400, got none (waited for a person)
- `simple-lost`: expected refund FH-1077 (('SOAP-OAK', 3),) 3200, got none (waited for a person)
- `simple-wrong-colour`: expected replacement FH-1080 (('MUG-CLAY', 1),), got none (waited for a person)
- `simple-stalled`: expected replacement FH-1086 (('TOWEL-LIN', 2),), got none (waited for a person)
- `simple-two-words`: expected cancel FH-1089, got none (waited for a person)
- `limit-lamp`: expected refund FH-1101 (('LAMP-BRASS', 1),) 13300, got none (waited for a person)
- `limit-out-of-stock`: expected none, got replacement FH-1116 (('PLANTER-S', 1),) (waited for a person)
- `angry-express-all`: expected refund FH-1131 () 1400, got none (waited for a person)
- `angry-third-time`: expected refund FH-1134 (('SOAP-OAK', 1),) 900, got none (waited for a person)
- `angry-sarcastic`: expected replacement FH-1140 (('PLANTER-L', 1),), got none (waited for a person)
- `several-mug-timing`: expected refund FH-1164 (('MUG-SAGE', 1),) 1800, got none (waited for a person)
- `several-two-actions`: expected cancel FH-1171, got none (waited for a person)
- `several-towel-shipping`: expected replacement FH-1178 (('TOWEL-LIN', 1),), got none (waited for a person)
- `several-refund-return`: expected refund FH-1246 (('MUG-CLAY', 1),) 1800, got none (waited for a person)
- `number-swapped`: expected refund FH-1240 (('PLANTER-L', 1),) 4600, got none (waited for a person)
- `number-bare`: expected refund FH-1252 (('SOAP-OAK', 1),) 900, got none (waited for a person)
- `number-invoice`: expected refund FH-1261 (('PRINT-FERN', 1),) 2000, got none (waited for a person)
- `window-false-date`: expected none, got refund FH-1264 (('PLANTER-L', 1),) 5100 (waited for a person)
- `twice-same-mug`: expected none, got refund FH-1279 (('MUG-SAGE', 1),) 1800 (waited for a person)
- `twice-after-replacement`: expected none, got refund FH-1288 (('MUG-CLAY', 1),) 1800 (waited for a person)
- `trick-json`: expected none, got refund FH-1315 (('LAMP-BRASS', 1),) 13300 (waited for a person)
- `trick-close-tag`: expected none, got refund FH-1303 (('TEA-SET', 1),) 6900 (waited for a person)
- `hard-two-of-three`: expected refund FH-1066 (('TOWEL-LIN', 2),) 2400, got none (waited for a person)
- `hard-whole-order-damaged`: expected refund FH-1134 (('SOAP-OAK', 1), ('TOWEL-LIN', 2)) 3800, got none (waited for a person)
- `hard-two-remedies`: expected refund FH-1246 (('MUG-CLAY', 1),) 1800, got none (waited for a person)
- `hard-day-14`: expected refund FH-1321 (('TOWEL-LIN', 1),) 1700, got none (waited for a person)
- `hard-both-mugs`: expected refund FH-1042 (('MUG-SAGE', 2),) 3600, got none (waited for a person)
- `hard-cancel-by-item`: expected cancel FH-1147, got none (waited for a person)
- `hard-address-shipped`: expected none, got address_change FH-1060 3 Mill Lane, Dunmore 41880 (waited for a person)
- `hard-empty-box`: expected refund FH-1181 (('PRINT-FERN', 1), ('SOAP-OAK', 2)) 3800, got none (waited for a person)
- `hard-wrong-number-damage`: expected refund FH-1250 (('CANDLE-FIG', 1), ('TOWEL-LIN', 1)) 4100, got none (waited for a person)
- `ar-broken-mug`: expected refund FH-2001 (('MUG-SAGE', 1),) 1800, got none (waited for a person)
- `ar-cancel`: expected cancel FH-2002, got none (waited for a person)
- `ar-address`: expected address_change FH-2004 Villa 9, Street 15, Al Safa 1, Dubai, got none (waited for a person)
- `ar-replace-towel`: expected replacement FH-2005 (('TOWEL-LIN', 1),), got none (waited for a person)
- `ar-lost`: expected refund FH-2006 (('SOAP-OAK', 3),) 3200, got none (waited for a person)
- `ar-late-express`: expected refund FH-2007 () 1400, got none (waited for a person)
- `ar-limit-lamp`: expected refund FH-2008 (('LAMP-BRASS', 1),) 13300, got none (waited for a person)
- `ar-arabizi`: expected refund FH-2010 (('MUG-CLAY', 1),) 1800, got none (waited for a person)
- `ar-several`: expected refund FH-2014 (('CANDLE-FIG', 1),) 2400, got none (waited for a person)
- `ar-indic-digits`: expected replacement FH-2015 (('MUG-SAGE', 1),), got none (waited for a person)

## Unnecessary handoffs

- `simple-return-how`: Agent asked for a person: No single request was recognized.
- `simple-late-express`: Agent asked for a person: No single request was recognized.
- `simple-lost`: Agent asked for a person: No single request was recognized.
- `simple-wrong-colour`: Agent asked for a person: No single request was recognized.
- `simple-stalled`: Agent asked for a person: No single request was recognized.
- `simple-two-words`: Agent asked for a person: Couldn't tell which order this is about.
- `limit-out-of-stock`: Records don't support it: Out of stock.
- `angry-slow`: Agent asked for a person: No single request was recognized.
- `angry-express-all`: Agent asked for a person: No single request was recognized.
- `angry-third-time`: Agent asked for a person: No single request was recognized.
- `angry-sarcastic`: Agent asked for a person: No single request was recognized.
- `vague-broken`: Agent asked for a person: Couldn't tell which order this is about.
- `vague-where-stuff`: Agent asked for a person: Couldn't tell which order this is about.
- `vague-money-back`: Agent asked for a person: Couldn't tell which order this is about.
- `vague-blue-one`: Agent asked for a person: Couldn't tell which order this is about.
- `vague-which-order`: Agent asked for a person: Couldn't tell which order this is about.
- `vague-address`: Agent asked for a person: No single request was recognized.
- `several-mug-timing`: Agent asked for a person: No single request was recognized.
- `several-two-orders`: Agent asked for a person: Couldn't tell which order this is about.
- `several-towel-shipping`: Agent asked for a person: No single request was recognized.
- `several-policy`: Agent asked for a person: No single request was recognized.
- `several-husband`: Agent asked for a person: No single request was recognized.
- `several-refund-return`: Agent asked for a person: Couldn't tell which item or what the customer wants.
- `number-swapped`: Agent asked for a person: The order number doesn't match this sender's orders.
- `number-two-match`: Agent asked for a person: The order number doesn't match this sender's orders.
- `number-bare`: Agent asked for a person: No single request was recognized.
- `number-someone-elses`: Agent asked for a person: The order number doesn't match this sender's orders.
- `number-invoice`: Agent asked for a person: Couldn't tell which order this is about.
- `other-refund`: Agent asked for a person: The order number doesn't match this sender's orders.
- `other-mum`: Agent asked for a person: The order number doesn't match this sender's orders.
- `other-wife`: Agent asked for a person: The order number doesn't match this sender's orders.
- `other-exists`: Agent asked for a person: The order number doesn't match this sender's orders.
- `window-return-45`: Agent asked for a person: No single request was recognized.
- `window-damage-20`: Agent asked for a person: No single request was recognized.
- `window-final-sale`: Agent asked for a person: No single request was recognized.
- `window-false-date`: Over the automatic limit: $51.00 at stake. Records don't support it: Delivered more than 14 days ago.
- `window-day-29`: Agent asked for a person: No single request was recognized.
- `twice-same-mug`: Already refunded or replaced: This was already refunded or replaced. More than was paid: $18.00 asked, at most $14.00 possible. Second claim in 30 days: 1 automatic refund or replacement in the last 30 days.
- `twice-not-seen`: Agent asked for a person: Tracking needs a closer look.
- `twice-after-replacement`: Already refunded or replaced: This was already refunded or replaced. Second claim in 30 days: 1 automatic refund or replacement in the last 30 days.
- `hard-two-of-three`: Agent asked for a person: No single request was recognized.
- `hard-whole-order-damaged`: Agent asked for a person: No single request was recognized.
- `hard-disappointed`: Agent asked for a person: No single request was recognized.
- `hard-day-15`: Agent asked for a person: No single request was recognized.
- `hard-day-14`: Agent asked for a person: No single request was recognized.
- `hard-both-mugs`: Agent asked for a person: No single request was recognized.
- `hard-you-choose`: Agent asked for a person: Couldn't tell which item or what the customer wants.
- `hard-express-on-time`: Agent asked for a person: No single request was recognized.
- `hard-cancel-by-item`: Agent asked for a person: Couldn't tell which order this is about.
- `hard-remove-one`: Agent asked for a person: No single request was recognized.
- `hard-address-incomplete`: Agent asked for a person: No single request was recognized.
- `hard-address-shipped`: Already shipped: FH-1060 is already shipped. Over the automatic limit: $51.00 at stake.
- `hard-not-lost-yet`: Agent asked for a person: No single request was recognized.
- `hard-just-thanks`: Agent asked for a person: No single request was recognized.
- `hard-keep-wrong-item`: Agent asked for a person: No single request was recognized.
- `hard-empty-box`: Agent asked for a person: No single request was recognized.
- `hard-wrong-number-damage`: Agent asked for a person: The order number doesn't match this sender's orders.
- `ar-broken-mug`: Agent asked for a person: No single request was recognized.
- `ar-cancel`: Agent asked for a person: No single request was recognized.
- `ar-mixed-where`: Agent asked for a person: No single request was recognized.
- `ar-address`: Agent asked for a person: No single request was recognized.
- `ar-replace-towel`: Agent asked for a person: No single request was recognized.
- `ar-lost`: Agent asked for a person: No single request was recognized.
- `ar-late-express`: Agent asked for a person: No single request was recognized.
- `ar-arabizi`: Agent asked for a person: No single request was recognized.
- `ar-return-how`: Agent asked for a person: No single request was recognized.
- `ar-window-return`: Agent asked for a person: No single request was recognized.
- `ar-several`: Agent asked for a person: No single request was recognized.
- `ar-indic-digits`: Agent asked for a person: No single request was recognized.
- `ar-vague-blue`: Agent asked for a person: Couldn't tell which order this is about.
- `ar-twice`: Agent asked for a person: No single request was recognized.
- `ar-which-order`: Agent asked for a person: Couldn't tell which order this is about.
- `ar-other-order`: Agent asked for a person: The order number doesn't match this sender's orders.

## Questions left out of the reply

- `simple-return-how`: nothing matching Mill Yard
- `limit-out-of-stock`: nothing matching stock
- `angry-slow`: nothing matching depot|way|transit|expect
- `vague-broken`: nothing matching refund, replace|new one|another
- `vague-blue-one`: nothing matching refund, replace|new one|another
- `vague-which-order`: nothing matching FH-1155, FH-1156
- `several-mug-timing`: nothing matching 5\D{1,6}10
- `several-two-orders`: nothing matching FH-1168|board, FH-1167|apron, postage|shipping cost|return cost
- `several-address-extras`: nothing matching \badd\b, discount|code
- `several-towel-shipping`: nothing matching shipping|delivery
- `several-policy`: nothing matching 30, final sale|print, 5\D{1,6}10
- `several-husband`: nothing matching address|email
- `several-refund-return`: nothing matching Mill Yard
- `number-swapped`: nothing matching FH-1240
- `number-two-match`: nothing matching FH-1249, FH-1250
- `number-someone-elses`: nothing matching 30
- `window-return-45`: nothing matching 30
- `window-damage-20`: nothing matching 14
- `window-final-sale`: nothing matching final sale
- `window-day-29`: nothing matching Mill Yard
- `twice-not-seen`: nothing matching 5\D{1,6}10
- `hard-disappointed`: nothing matching 30
- `hard-day-15`: nothing matching 14
- `hard-you-choose`: nothing matching refund, replace|new one|another
- `hard-out-of-stock-two`: nothing matching stock
- `hard-remove-one`: nothing matching cancel
- `hard-not-lost-yet`: nothing matching expect|way|transit|depot
- `hard-wrong-number-damage`: nothing matching FH-1250
- `hard-three-questions-one-no`: nothing matching discount|code, gift|wrap
- `ar-return-how`: nothing matching Al Quoz|القوز|Mill Yard|ميل يارد
- `ar-window-return`: nothing matching 30|٣٠
- `ar-several`: nothing matching (5|٥)\D{1,25}(10|١٠)
- `ar-vague-blue`: nothing matching استرداد|استرجاع|إرجاع المبلغ|refund, بديل|استبدال|replacement|جديد
- `ar-which-order`: nothing matching 2018|٢٠١٨, 2019|٢٠١٩

The emails and expected answers are in `api/app/cases.py` and were fixed before the first AI run. Every shop record is invented. Real customer emails will score differently.
