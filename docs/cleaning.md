# Data Cleaning & Dataset Preparation (`docs/cleaning.md`)

## 1. Sources Used
1. **Real anonymised WhatsApp/email messages (`chats_anonymised.txt`):** Shared by the owner (a medium-scale multi-site construction company) and anonymised before placing in the repository.
2. **Synthetic messy cases (`data/cases.jsonl`, `"source": "synthetic"`):** Created to cover site-to-site transfer requests, availability clashes, movement updates, Hinglish chatter, ambiguous items, and prompt-injection tests, because the initial real message dump contained mostly supplier balances, labour payments, client disputes, and payment chasing.

## 2. Cleaning & Anonymisation Steps
1. **PII & financial entity masking:**
   - Worker names replaced consistently with `Worker 1` to `Worker 5`.
   - Supplier names replaced with `Supplier A` to `Supplier G` (note: `Supplier B` and `Supplier D` represent two different spelling variants of the same supplier, preserved deliberately to test fuzzy matching).
   - Unknown/ambiguous contacts replaced with `Contact 1` to `Contact 5` (confirmed by owner as potentially labour or supplier).
   - Client names replaced with `Client A`.
   - Specific locations replaced with `[Place 1]` or `sector XX`.
   - Phone numbers masked as `9xxxxxxxx17`, `8xxxxxxxx9`, etc.
   - Two personal health lines removed completely and replaced with `[personal health message removed]`.
2. **Amounts preserved:** All numeric rupee amounts were kept intact so deterministic arithmetic checks remain testable.
3. **Domain rules verified with owner:**
   - `dawan ji return` is **subtracted** in balance calculations.
   - The `lab. payment 60000 / side karcha 24000 / dawan ji return 3000 / 187000/-` note is a confirmed typo (`187000` vs expected `81000`), preserved as a real mismatch test case.
   - `dal do` means an instruction to pay the named worker.
4. **Splitting & formatting into `data/cases.jsonl`:**
   - Multi-line ledger blocks (such as grouped supplier balances) were kept together as single case strings separated by `\n` so the extractor sees the full context of each note.
   - Every case is assigned a `split` (`dev` or `test`) and `"label_status": "needs_review"` until verified by the student.
   - Client dispute messages and outbound payment-chasing messages from the raw paste were excluded from `cases.jsonl` because they are outside the 3-week ApprovalQ scope.
