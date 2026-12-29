# ApprovalQ: Problem Scorecard (Week 1, Task 1)

**Status:** Updated after Discovery Session 1 (Choice A selected). Finalize `Clear metric` after Discovery Session 2.  
**Rule from guidelines:** Score each criterion 0, 1, or 2. Pass mark is **12 out of 16**.

## Problem in One Paragraph
A family-run, multi-site construction company has one supervisor per site. While the owner is in meetings, supervisors, labour, suppliers, and clients call or message him roughly 4–5 times every hour. Site-to-site requests to move tools, material, or labour are approved informally on WhatsApp with no written movement log, and supplier/labour payment notes arrive as messy Hinglish text with spelling variants and occasional arithmetic typos. **ApprovalQ** reads these messy messages, checks site inventory and balance arithmetic in plain Python, and presents short Approve / Reject / Ask cards to the owner while logging every approved movement.

## Scores

| Criterion | Score | Reason |
|---|---|---|
| Real user | **2** | The owner (my father) handles these requests himself and supports the project. *(Confirm Week 2 live trial in Session 2.)* |
| Frequency | **2** | Receives ~4–5 calls/messages every hour from supervisors, labour, suppliers, and clients. |
| Messy data | **2** | Real Hinglish chats with abbreviations (`lab.`, `bal.`, `karcha`, `dal do`, `dawan ji return`), spelling variants (`Supplier B`/`D`), and arithmetic typos (`187000` vs `81000`). |
| Existing system | **2** | WhatsApp chat export + Google Sheets (with CSV fallback) for site inventory and ledger. |
| Clear metric | **1** *(pending Session 2)* | Time from supervisor request to owner decision + % of transfers logged can be measured directly. **Becomes 2** once the owner explicitly agrees in Session 2. |
| AI is necessary | **2** | Unstructured Hinglish, typos, ambiguous entities (`Contact 1-5`, `"woh wala pipe"`), and intent detection cannot be handled reliably by fixed rules. |
| Risk to manage | **2** | Wrong tool/labour transfer or wrong payment note costs money and site delays; human approval is mandatory before any action or reply. |
| Fits 3 weeks | **2** | Scoped to **Choice A**: Site-to-Site Transfers + Movement Log as the primary single workflow (with Supplier Note math check as a slim secondary slice on the same pipeline). |
| **Total** | **15 / 16** | Passes the **12 / 16** gate (moves to **16 / 16** after Session 2 metric sign-off). |

## Remaining Week 1 Task 1 Items
1. Complete Discovery Session 2 using `docs/discovery_notes/session_2_template.md` and log the agreed metric + baseline observation.
2. Update `Clear metric` from `1` to `2` once confirmed.
