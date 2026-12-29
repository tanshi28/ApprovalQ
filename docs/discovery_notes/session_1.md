# Discovery Session 1 Notes (Anonymised)

**User / Proxy Customer:** Owner of a medium-scale, multi-site construction company (family-run business).  
**Format:** Owner walkthrough + review of real WhatsApp/email messages shared by the owner.

## 1. Current Workflow & Pain Points
- The company runs multiple active construction sites, with one supervisor assigned per site (e.g., 4 sites, 4 supervisors).
- **Frequency:** The owner receives roughly **4–5 calls or WhatsApp messages every hour** from supervisors, labour, suppliers, or clients while often occupied in meetings with clients, architects, or suppliers.
- **Core Pain #1 (Selected Primary Workflow — Choice A):** Moving tools, material, and labour between sites.
  - When Site A needs a tool, material, or extra labour, its supervisor asks other supervisors if it is available, then messages the owner for approval.
  - The owner approves informally on WhatsApp/calls, so **no written movement log** is kept, leading to misplaced tools and confusion over where equipment or workers currently are.
- **Secondary Pain (Thin Slice):** Supplier balance and labour payment notes.
  - Labour is paid daily/frequently, while suppliers are paid monthly based on running balances sent by supervisors in messy Hinglish text (`lab.`, `bal.`, `karcha`).
  - Notes contain spelling variants and occasional arithmetic typos (e.g., `187000/-` typed where the calculated net total is `81000`).

## 2. Confirmed Domain Rules & Glossary
- `lab.` = labour
- `bal.` = balance
- `karcha` = expense (`side karcha` = site expense)
- `bhiya ji` = owner
- `dawan ji return` = client return payment (**subtracted** when calculating totals)
- `dal do` = pay / add payment to the named worker's account (e.g., `Worker 1 plumber 5000/- dal do`)
- `Supplier B` and `Supplier D` in the raw sample are two different spellings of the **same supplier**.
- `Contact 1` to `Contact 5` can be either labour or supplier depending on context.

## 3. Data Sources & Guardrails Identified
- **Input channel:** WhatsApp messages (chat export for evals/MVP; Telegram or simple web inbox for live pilot).
- **Must never happen:** Never trigger any real payment, never change stock without owner approval, and never send external messages to supervisors/suppliers automatically.
- **Missing real data noted:** The initial real message dump contained payment notes, supplier balances, client disputes, and payment chasing, with few site-to-site transfer requests. Synthetic transfer examples will be generated for the evaluation set and reviewed by the student.

## 4. Open Items for Discovery Session 2
1. Agree on **one exact primary success metric** with the owner (see `session_2_template.md`).
2. Observe 3–5 live incoming requests or timestamped WhatsApp messages to record an actual "before" baseline (not estimated).
3. Confirm the owner's availability to test the live deployment in Week 2 and send a brief confirmation at the end of Week 3.
