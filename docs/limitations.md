# Known Limitations

1. **Synthetic transfer dataset:** Because the owner's initial real WhatsApp export contained supplier balances, labour payments, client disputes, and payment chasing without site-to-site transfer requests, transfer cases in `data/cases.jsonl` are synthetic Hinglish messages based on the owner's workflow description. Synthetic checks validate logic on seeded examples, not unseen real-world fraud or behaviour.
2. **Phone calls are outside WhatsApp logs:** The owner receives 4–5 calls/messages per hour; decisions made strictly over voice calls will not appear in WhatsApp `.txt` exports unless logged manually.
3. **WhatsApp live automation:** Live pilot integration uses WhatsApp `.txt` chat-export upload and the dashboard (or optional Telegram bot) rather than automated WhatsApp Business group scraping, which requires Meta verification.
4. **Single-container SQLite concurrency:** SQLite is simple and ideal for a single small-office owner dashboard; migrating to PostgreSQL is recommended if many concurrent supervisors upload simultaneously.
5. **No automatic stock or payment execution:** By design (Human-in-the-Loop guardrail), approving a transfer logs the movement and prepares draft replies, and approving a supplier note writes a ledger record only.
