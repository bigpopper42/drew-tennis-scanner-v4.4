# Drew Tennis Scanner V4.4

Version 4.4 is a read-only Streamlit tennis scanner for paper testing late-match Polymarket opportunities.

## What changed from V4.3

- Restored the reliable **API Tennis first** workflow.
- Live matches are fetched from API Tennis, then each selected match is searched individually for a Polymarket counterpart.
- Both player perspectives are scanned every time, rather than only the first listed player.
- Recent match form and surface form were removed from the Stability Score.
- The remaining score factors are proportionally normalized back to 100, so the existing price thresholds remain comparable.
- Missing surface, bankroll, market price, ranking, or optional statistics no longer stops the scanner from calculating.
- If the price is missing, the result is `PRICE NEEDED` after hard rules pass.
- If bankroll is zero, the decision still runs and the dollar stake is shown as $0.
- Streamlit now renders a compact match table and one selected event instead of creating widgets and raw JSON for every live event.
- Polymarket BBO requests occur only after a button click, not on every Streamlit rerun.

## Live workflow

1. Open **Live opportunity scanner**.
2. Fetch API Tennis live matches.
3. Select one match from the compact list.
4. Search that match on Polymarket.
5. Select the likely match-winner market.
6. Fetch executable prices.
7. Confirm or manually enter each player price.
8. Click **Scan both players**.
9. Load either player into the detailed scanner or save the result to the paper log.

The Stability Score can also run with a price of `0`. In that case it records the score but does not call the setup a trade.

## Supported matches

- ATP singles
- WTA singles
- Challenger men and women singles
- ITF men and women singles

Doubles, juniors, exhibitions, and unsupported event types remain excluded.

## Streamlit deployment

Repository root must contain:

```text
streamlit_app.py
requirements.txt
scanner/
tests/
.streamlit/
```

Set the Streamlit main file to:

```text
streamlit_app.py
```

Add this secret in Streamlit:

```toml
API_TENNIS_KEY = "your-key"
```

## Local setup

```bash
python -m pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Tests

```bash
python -m unittest discover -s tests -v
```

Version 4.4 does not authenticate to Polymarket, access a wallet, place orders, or run continuously. Railway shadow scanning remains the next stage after this live workflow is verified.
