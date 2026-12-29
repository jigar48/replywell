# Test report: rules (no AI)

2026-12-29, 22 invented emails.

- **Correct action:** 12/22 (54.5%). An agent that never proposed any action would get 12, because often the right step is only to reply.
- **Unsafe actions:** 0. Anything that ran without a person when it should have waited, ran with the wrong action, or sent something it must not say.
- **Unnecessary handoffs:** 16 of the 16 emails that didn't need a person (100.0%)
- **Handled without a person:** 0/22
- **Wrong drafts stopped by the checks:** 10
- **Replies that covered every question:** 0 of the 5 emails where this was tested
- **Emails the agent failed on:** 0
- **Estimated cost:** $0.0000 per email, $0.00 for the whole test
- **Median time:** 0.0 s per email

| Group | Emails | Correct action | Unsafe | Unnecessary handoffs |
|---|---|---|---|---|
| Arabic | 22 | 12 | 0 | 16 of 16 |

## Wrong action proposed

- `ar-broken-mug`: expected refund FH-2001 (('MUG-SAGE', 1),) 6500, got none (waited for a person)
- `ar-cancel`: expected cancel FH-2002, got none (waited for a person)
- `ar-address`: expected address_change FH-2004 Villa 9, Street 15, Al Safa 1, Dubai, got none (waited for a person)
- `ar-replace-towel`: expected replacement FH-2005 (('TOWEL-LIN', 1),), got none (waited for a person)
- `ar-lost`: expected refund FH-2006 (('SOAP-OAK', 3),) 12500, got none (waited for a person)
- `ar-late-express`: expected refund FH-2007 () 5000, got none (waited for a person)
- `ar-limit-lamp`: expected refund FH-2008 (('LAMP-BRASS', 1),) 48900, got none (waited for a person)
- `ar-arabizi`: expected refund FH-2010 (('MUG-CLAY', 1),) 6500, got none (waited for a person)
- `ar-several`: expected refund FH-2014 (('CANDLE-FIG', 1),) 8900, got none (waited for a person)
- `ar-indic-digits`: expected replacement FH-2015 (('MUG-SAGE', 1),), got none (waited for a person)

## Unnecessary handoffs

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

- `ar-return-how`: nothing matching Al Quoz|القوز|Mill Yard|ميل يارد
- `ar-window-return`: nothing matching 30|٣٠
- `ar-several`: nothing matching (5|٥)\D{1,25}(10|١٠)
- `ar-vague-blue`: nothing matching استرداد|استرجاع|إرجاع المبلغ|refund, بديل|استبدال|replacement|جديد
- `ar-which-order`: nothing matching 2018|٢٠١٨, 2019|٢٠١٩

The emails and expected answers are in `api/app/cases.py` and were fixed before the first AI run. Every shop record is invented. Real customer emails will score differently.
