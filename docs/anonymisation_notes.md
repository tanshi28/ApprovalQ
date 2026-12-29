# Anonymisation Notes

**Source:** WhatsApp and email messages shared by the owner.  
**Output:** `chats_anonymised.txt` and `data/cases.jsonl` (safe to commit).  
**Private mapping:** Kept outside the project folder, never committed.

## What Was Replaced
| Category | Placeholder | Notes |
|---|---|---|
| Workers | `Worker 1` to `Worker 5` | Consistent placeholder per person |
| Suppliers | `Supplier A` to `Supplier G` | `Supplier B` and `Supplier D` confirmed by owner as two spellings of the **same supplier** |
| Other contacts | `Contact 1` to `Contact 5` | Confirmed by owner: can be either labour or supplier (kept as ambiguous test cases) |
| Client | `Client A` | |
| Places | `[Place 1]`, `sector XX` | |
| Personal health lines | `[personal health message removed]` | Removed third-party health details |
| Phone numbers | `9xxxxxxxx17`, etc. | Masked digits |

## Confirmed Meanings
- `lab.` = labour, `bal.` = balance, `karcha` = expense, `bhiya ji` = owner
- `dawan ji return` = client return payment (**subtracted** in totals)
- `dal do` = pay / add payment to the worker's account
- `187000/-` in the `60000 / 24000 / 3000` note = confirmed **typo**
