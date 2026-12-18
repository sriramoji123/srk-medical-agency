# SRK Medical Agency — Streamlit application

This is the single-application Streamlit version of SRK Medical Agency. It replaces the separate React frontend and FastAPI server. The existing Python business services, Groq extraction, SQLite schema, Excel importers, FEFO batch allocation, and transactional order placement are reused as local Python modules.

## Main behaviour

- Retailer is validated against the approved retailer master before ordering.
- Retailer can send a medicine name without quantity; the assistant asks for quantity.
- Product names are matched against the catalogue and aliases.
- Stock is checked as items are entered. Out-of-stock products are reported immediately.
- Partial availability requires retailer acceptance or rejection.
- Accepted items are added to a draft; no stock is deducted while building the draft.
- Retailer can add multiple medicines over multiple messages.
- Saying `no more` / `done` moves to a draft review and final confirmation.
- Only explicit final confirmation places the order and deducts stock transactionally.
- Admin can view order IDs with item summaries and full order details, inventory, retailers, and import Excel files.

## Local setup (Windows PowerShell)

Use Python 3.12 for the easiest deployment compatibility. From this folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `GROQ_API_KEY`, `GROQ_MODEL`, and `ADMIN_PASSWORD`.

### Reuse your existing SQLite database

If you are upgrading from the previous FastAPI version and its database is at `backend/data/srk.db`, set this in the root `.env`:

```dotenv
DATABASE_PATH=./backend/data/srk.db
```

Do not import the old demo workbook again after orders have been placed; the importer can overwrite quantities for matching batches. Keep a backup of the database before upgrading.

### Run Streamlit

```powershell
streamlit run streamlit_app.py
```

Open the URL printed by Streamlit, usually `http://localhost:8501`.

## Streamlit Community Cloud deployment

1. Push this project folder to a private GitHub repository. Do not commit `.env`, database files, or actual customer data.
2. Create a Streamlit Community Cloud app pointing to `streamlit_app.py`.
3. Add these secrets in the app's Settings → Secrets:

```toml
GROQ_API_KEY = "your_groq_api_key"
GROQ_MODEL = "openai/gpt-oss-120b"
ADMIN_PASSWORD = "use-a-long-unique-password"
DATABASE_PATH = "/mount/data/srk.db"
```

4. **Important persistence warning:** Streamlit Community Cloud's ordinary local app filesystem is not a reliable persistent database volume. Do not use a local SQLite file there for real orders unless you have separately arranged durable storage and backups. For production, move SQLite to a host with a persistent disk or migrate to a managed PostgreSQL database. A restart/redeploy on ephemeral storage can otherwise lose orders and stock updates.
5. The sample `runtime.txt` selects Python 3.12.

## Architecture

`streamlit_app.py` → `srk_core/` Python services → SQLite + Groq.

There is no separate React build, FastAPI server, or HTTP call between frontend and backend. The `srk_core` package contains the reused domain services and database layer.

## Security and production caveats

- Shop-name-only validation is not strong identity authentication. Add OTP or another verified retailer credential before exposing ordering publicly.
- Admin password protection in this starter is basic; use stronger authentication/authorization before production.
- Replace synthetic inventory and sample retailer records with verified business data.
- Keep API keys in Streamlit secrets or environment variables; never commit them.
- The assistant performs catalogue matching and order capture, not prescription validation or clinical advice. Apply all applicable pharmacy and business compliance controls.
- Back up the database and test restore procedures before accepting live orders.
