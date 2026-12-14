# Settlement Desk

## Reconcile multi-location revenue against bank deposits

An operations team can load point-of-sale records and bank deposits, see each location’s exposure and trace exceptions down to the original CSV line. Staff can record a decision, hold a disputed payout and replay corrected files without losing the earlier review.

![Settlement Desk review workspace](workbench/docs/workspace.png)

[Mobile view](workbench/docs/mobile.png) · [Integration results](workbench/docs/verification.json) · [Example input](workbench/sample.json) · [Workflow tests](workbench/test_flow.py)

## Start locally

Use Python 3.12 on Linux. The API and worker share a local SQLite database. Use a fresh, private workspace for each installation.

```bash
cd workbench
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pytest -q
export REVIEW_KEY="$(openssl rand -hex 18)"
echo "$REVIEW_KEY"
python app.py sample
python app.py serve
```

Open http://127.0.0.1:8080 and sign in as reviewer with the generated key. Use at least 16 random ASCII characters per key. Set a different VIEW_KEY to enable a read-only viewer. Keep this behind localhost or an SSH tunnel. The roles use shared HTTP Basic credentials. This is a single-team reference deployment without individual identity management.

For Docker, set REVIEW_KEY and run `docker compose up --build` inside workbench. Visit http://127.0.0.1:8813. Compose gives the API and separate worker one persistent volume.

## Import contract

- Orders use store,order,batch,date,gross,refund,fee.
- Bank exports use deposit,store,batch,date,amount.
- Use ISO dates and CAD decimal amounts. Both semicolon and comma files are accepted. Quote amounts containing thousands separators. Normalise a vendor file with `python import_csv.py bank.csv '{"store":"Shop","amount":"CAD","date":"Date","batch":"Set","deposit":"Transfer"}' > bank-standard.csv`.
- A store and batch identify a settlement. Order and deposit references deduplicate within the store. The first record is retained and conflicting repeats require review. Missing fields and invalid amounts remain in the report with line numbers.
- Expected net is gross less refunds and processing fees. Split deposits are summed before comparison. A delayed payout uses the final deposit date relative to the latest order. Absolute variance sums individual batch differences so an unrelated surplus cannot hide a shortfall.

Export the location summary and evidence file for review. The software never initiates payments. It assumes a merchant can provide matching batch identifiers. A bank export without those references requires a separate mapping step.

## Test evidence

A deterministic simulation matched 10,000 orders to 2,000 deposits across 20 stores. The exception dataset includes missing and unidentified deposits, a shortfall, a delayed transfer, a duplicate and an invalid amount. All merchant records are synthetic.

## Review and recovery

Each input becomes a new queued run with a SHA-256 digest. A worker claims the run with an expiring lease and renews it during processing. The database rejects results from stale workers. Temporary failures have a three-attempt budget. Invalid input is retained for diagnosis. SQLite WAL is intended for one host.

The reviewer records a reason for acceptance or hold. Open exceptions and held rows prevent approval. Revision checks reject stale decisions. Reopen an approval to review it again. Replaying a prior input creates a linked run with an independent review history. It does not reverse external transactions. CSV files and domain artifacts are draft exports, accessible before approval. Uploaded inputs remain on local disk until the operator removes the workspace.

## Automation

Open /docs for OpenAPI. Send the X-Workspace header with value 1 on API writes. Use POST /api/jobs for a JSON document, GET /api/jobs/{key} for status and evidence, and POST /api/jobs/{key}/review for decisions. The CLI accepts `python app.py import path.json`, `list`, `show ID` and `worker`.

To use MCP over stdio set the working directory to workbench, use the virtual environment Python executable and arguments `app.py mcp`. The local process inherits access to the workspace. Use only trusted clients. It supports example, history, findings, compare_runs and inspect_data. The last tool executes domain analysis in memory. It never approves a run. The [MCP test](workbench/test_mcp.py) opens a real client session and exercises the tools.

## Deployment boundaries

Run this as a private local service. Expose only the loopback endpoint and use a trusted SSH tunnel for remote access. Do not put shared credentials on a public listener. Keep real identity data, financial records, keys, uploaded media, runtime databases and model weights out of version control. The worker stores original inputs and review notes. Use fictional records for demonstrations. The MCP process reads the same workspace as the API and must be run under a trusted OS account.

## Verification record

```json
{
  "source": "Deterministic synthetic records. No merchant data.",
  "orders": 10000,
  "deposits": 2000,
  "expected_cents": 8500000,
  "matched_cents": 8500000,
  "elapsed_seconds": 0.308,
  "stress": {
    "Locations": 20,
    "Exceptions": 0,
    "Absolute variance": "C$0.00",
    "Duplicates": 0
  },
  "exception_sample": {
    "Locations": 3,
    "Exceptions": 5,
    "Absolute variance": "C$216.00",
    "Duplicates": 1
  }
}
```

Independent work sample by Dhia Eddine Mahdaoui. No access to an employer’s internal systems.
