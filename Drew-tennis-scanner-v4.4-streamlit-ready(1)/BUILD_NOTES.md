# Version 4.4 Build Notes

## User-reported problems addressed

1. Polymarket-first reconciliation was returning markets but not matching them reliably.
   - The UI now starts with API Tennis and searches Polymarket for the selected API event.
2. API Tennis did not reliably provide recent form or surface data.
   - Both were removed from the Stability Score.
3. Minor missing fields stopped analysis.
   - Optional fields no longer block score calculation. Hard tennis rules still control eligibility.
4. Only the first player was being scanned.
   - Every live event is evaluated from both player perspectives.
5. Streamlit stopped responding after live events loaded.
   - The app now renders one selected match, avoids a widget tree for every match, hides raw JSON unless requested, and never fetches BBO prices during an ordinary rerun.

## Stability Score

The remaining raw factors total 92 points. Version 4.4 scales them by `100 / 92` so the result remains on a 100-point scale. Price thresholds are unchanged.

## Validation

- Python compilation
- 19 unit tests
- Streamlit AppTest initial render
- Seven-event sample mapping
- Five supported singles matches
- Ten player perspectives evaluated without exceptions
