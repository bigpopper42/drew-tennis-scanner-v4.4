from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from scanner.api_tennis import get_live_events, get_rankings, summarize_live_event
from scanner.database import delete_recommendation, init_db, load_recommendations, save_recommendation, update_result
from scanner.decision import Decision, evaluate_match
from scanner.live_mapping import event_competition_group, event_league, filter_supported_singles_events
from scanner.live_scan import PlayerScanResult, scan_both_players
from scanner.models import MatchInput
from scanner.polymarket import (
    extract_bbo_prices,
    extract_display_price,
    get_bbo,
    infer_player_prices,
    match_tennis_market,
    search_us_markets,
)

st.set_page_config(page_title="Tennis Scanner Assistant V4.4", page_icon="🎾", layout="wide")
init_db()


def state_default(key: str, value: Any) -> None:
    if key not in st.session_state:
        st.session_state[key] = value


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return default if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return default if value in (None, "") else int(float(value))
    except (TypeError, ValueError):
        return default


def parse_breaks(value: Any) -> List[int]:
    output: List[int] = []
    for token in str(value or "").split(","):
        try:
            output.append(max(0, int(token.strip())))
        except ValueError:
            continue
    return output


def event_key(event: Dict[str, Any], index: int = 0) -> str:
    raw = str(event.get("event_key") or event.get("id") or f"event-{index}")
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", raw)


def queue_updates(updates: Dict[str, Any], notice: str) -> None:
    st.session_state["pending_scanner_updates"] = updates
    st.session_state["pending_scanner_notice"] = notice


def queue_result(result: PlayerScanResult, bankroll: float, market: Optional[Dict[str, Any]] = None) -> None:
    updates = dict(result.mapping.updates)
    updates["scan_market_price"] = result.match.market_price_cents
    updates["scan_bankroll"] = bankroll
    updates["scan_recent_form"] = "Unknown"
    updates["scan_surface_form"] = "Unknown"
    st.session_state["live_mapping_report"] = result.mapping.to_dict()
    st.session_state["selected_polymarket"] = market or {}
    queue_updates(
        updates,
        "Loaded this player into the detailed scanner. Optional missing fields do not block Version 4.4.",
    )


def build_match_from_form() -> MatchInput:
    ranking = safe_int(st.session_state.get("scan_ranking"))
    return MatchInput(
        player=str(st.session_state.get("scan_player") or "Unknown player"),
        opponent=str(st.session_state.get("scan_opponent") or "Unknown opponent"),
        tournament=str(st.session_state.get("scan_tournament") or "Unknown tournament"),
        surface=str(st.session_state.get("scan_surface") or "Unknown"),
        market_price_cents=max(0.0, safe_float(st.session_state.get("scan_market_price"))),
        bankroll=max(0.0, safe_float(st.session_state.get("scan_bankroll"))),
        match_closing_set=bool(st.session_state.get("scan_match_closing_set", False)),
        break_lead=max(0, safe_int(st.session_state.get("scan_break_lead"))),
        serving=bool(st.session_state.get("scan_serving", False)),
        tiebreak=bool(st.session_state.get("scan_tiebreak", False)),
        backed_player_games_in_set=max(0, safe_int(st.session_state.get("scan_games_in_set"))),
        current_game_score=str(st.session_state.get("scan_game_score") or "0-0"),
        completed_sets=max(0, safe_int(st.session_state.get("scan_completed_sets"))),
        breaks_suffered_by_set=parse_breaks(st.session_state.get("scan_breaks_by_set")),
        service_points_won_pct=max(0.0, safe_float(st.session_state.get("scan_service_points"))),
        first_serve_points_won_pct=max(0.0, safe_float(st.session_state.get("scan_first_serve_points"))),
        first_serve_in_pct=max(0.0, safe_float(st.session_state.get("scan_first_serve_in"))),
        breaks_suffered_total=max(0, safe_int(st.session_state.get("scan_breaks_total"))),
        break_points_faced=max(0, safe_int(st.session_state.get("scan_break_points_faced"))),
        comfortable_holds_pct=max(0.0, safe_float(st.session_state.get("scan_comfortable_holds"))),
        double_faults_per_service_game=max(0.0, safe_float(st.session_state.get("scan_df_rate"))),
        recent_form_label="Unknown",
        ranking=ranking or None,
        surface_form_label="Unknown",
        notes=str(st.session_state.get("scan_notes") or ""),
    )


def record_for(
    match: MatchInput,
    decision: Decision,
    *,
    source: str,
    event_type: str,
    league: str,
    competition_group: str,
    market: Optional[Dict[str, Any]] = None,
    market_side: Optional[str] = None,
) -> Dict[str, Any]:
    market = market or {}
    return {
        "player": match.player,
        "opponent": match.opponent,
        "tournament": match.tournament,
        "event_type": event_type,
        "league": league,
        "competition_group": competition_group,
        "market_price_cents": match.market_price_cents,
        "status": decision.status,
        "stability_score": decision.score,
        "required_score": decision.minimum_score,
        "stake_pct": decision.stake_pct,
        "stake_amount": decision.stake_amount,
        "bankroll": match.bankroll,
        "notes": match.notes,
        "source": source,
        "market_title": market.get("market_title") or market.get("event_title"),
        "market_slug": market.get("market_slug"),
        "market_side": market_side,
    }


def show_decision(
    match: MatchInput,
    decision: Decision,
    *,
    key: str,
    record_kwargs: Optional[Dict[str, Any]] = None,
) -> None:
    if decision.status == "TRADE":
        st.success(decision.status)
    elif decision.status in {"WAIT", "PRICE NEEDED"}:
        st.warning(decision.status)
    else:
        st.error(decision.status)
    c1, c2, c3 = st.columns(3)
    c1.metric("Stability Score", f"{decision.score:.1f}/100")
    c2.metric("Required Score", f"{decision.minimum_score:.1f}" if decision.minimum_score else "Price needed")
    c3.metric("Suggested stake", f"${decision.stake_amount:.2f} ({decision.stake_pct * 100:.0f}%)")
    st.write(decision.reason)
    with st.expander("Rules, risks, and score breakdown"):
        left, right = st.columns(2)
        with left:
            st.markdown("**Passed**")
            for item in decision.passed:
                st.write("✅", item)
        with right:
            st.markdown("**Risks / blockers**")
            for item in decision.concerns:
                st.write("⚠️", item)
        if decision.score_parts:
            st.caption("Recent form and surface form are excluded. Remaining factors are normalized to 100.")
            st.dataframe(
                pd.DataFrame([{"Factor": k, "Points": v} for k, v in decision.score_parts.items()]),
                use_container_width=True,
                hide_index=True,
            )
    if st.button("Save to paper log", key=f"save_{key}"):
        kwargs = record_kwargs or {
            "source": st.session_state.get("scan_source", "manual"),
            "event_type": st.session_state.get("scan_event_type", "Manual"),
            "league": st.session_state.get("scan_league", "Unknown"),
            "competition_group": st.session_state.get("scan_competition_group", "Manual"),
            "market": st.session_state.get("selected_polymarket", {}),
            "market_side": (st.session_state.get("selected_polymarket", {}) or {}).get("selected_side"),
        }
        row_id = save_recommendation(record_for(match, decision, **kwargs))
        st.success(f"Saved as row {row_id}.")


@st.cache_data(ttl=3600, show_spinner=False)
def cached_rankings(api_key: str, league: str) -> Dict[str, int]:
    return get_rankings(api_key, league)


for key, value in {
    "scan_player": "Example Player",
    "scan_opponent": "Example Opponent",
    "scan_tournament": "Tennis Event",
    "scan_event_type": "Manual",
    "scan_league": "Unknown",
    "scan_competition_group": "Manual",
    "scan_surface": "Unknown",
    "scan_ranking": 0,
    "scan_bankroll": 100.0,
    "scan_market_price": 98.0,
    "scan_match_closing_set": True,
    "scan_break_lead": 1,
    "scan_serving": True,
    "scan_tiebreak": False,
    "scan_games_in_set": 5,
    "scan_game_score": "0-0",
    "scan_completed_sets": 1,
    "scan_breaks_by_set": "1",
    "scan_service_points": 67.0,
    "scan_first_serve_points": 75.0,
    "scan_first_serve_in": 63.0,
    "scan_breaks_total": 1,
    "scan_break_points_faced": 3,
    "scan_comfortable_holds": 65.0,
    "scan_df_rate": 0.10,
    "scan_recent_form": "Unknown",
    "scan_surface_form": "Unknown",
    "scan_notes": "",
    "scan_source": "manual",
    "live_scan_bankroll": 100.0,
}.items():
    state_default(key, value)

pending = st.session_state.pop("pending_scanner_updates", None)
if pending:
    for pending_key, pending_value in pending.items():
        st.session_state[pending_key] = pending_value
    st.session_state.pop("last_match_input", None)
    st.session_state.pop("last_decision", None)
notice = st.session_state.pop("pending_scanner_notice", None)
if notice:
    st.session_state["scanner_notice"] = notice

st.title("🎾 Tennis Scanner Assistant")
st.caption("Version 4.4: API Tennis first, individual Polymarket lookup, both-player scanning, and optional-field tolerance. Read-only and paper-trading only.")

tab1, tab2, tab3, tab4, tab5 = st.tabs(["Scan a match", "Live opportunity scanner", "Trade log", "Polymarket US", "Diagnostics"])

with tab1:
    st.subheader("Analyze a match")
    if st.session_state.pop("scanner_notice", None):
        st.info("Live data loaded. Review any warnings, then scan normally.")
    st.caption("Surface is metadata only. Recent form and surface form no longer affect the score. A zero bankroll or missing price will not prevent calculation.")

    report = st.session_state.get("live_mapping_report") if st.session_state.get("scan_source") == "live_api" else None
    if report:
        with st.expander("Live-data mapping report", expanded=bool(report.get("warnings"))):
            for item in report.get("warnings", []):
                st.warning(item)
            st.write("Loaded:", ", ".join(report.get("api_fields", [])) or "None")
            st.write("Calculated:", ", ".join(report.get("calculated_fields", [])) or "None")

    with st.form("scan_form"):
        a, b, c = st.columns(3)
        with a:
            st.text_input("Player being backed", key="scan_player")
            st.text_input("Opponent", key="scan_opponent")
            st.text_input("Tournament", key="scan_tournament")
            st.selectbox("Surface (metadata only)", ["Unknown", "Hard", "Clay", "Grass", "Indoor"], key="scan_surface")
            st.number_input("Official ATP/WTA ranking (0 if unknown)", min_value=0, key="scan_ranking")
        with b:
            st.number_input("Current bankroll ($, 0 allowed)", min_value=0.0, step=1.0, key="scan_bankroll")
            st.number_input("Polymarket price (cents, 0 if missing)", min_value=0.0, max_value=99.9, step=0.1, key="scan_market_price")
            st.checkbox("Winning this set wins the match", key="scan_match_closing_set")
            st.number_input("Break lead", min_value=0, max_value=5, key="scan_break_lead")
            st.checkbox("Backed player is serving", key="scan_serving")
            st.checkbox("Current set is a tiebreak", key="scan_tiebreak")
            st.number_input("Backed player games won in current set", min_value=0, max_value=7, key="scan_games_in_set")
            st.selectbox("Current game score (backed player first)", ["0-0", "15-0", "30-0", "40-0", "0-15", "15-15", "30-15", "40-15", "0-30", "15-30", "30-30", "40-30", "0-40", "15-40", "30-40", "Deuce", "Ad-In", "Ad-Out"], key="scan_game_score")
        with c:
            st.number_input("Completed sets", min_value=0, max_value=4, key="scan_completed_sets")
            st.text_input("Breaks suffered in completed sets", key="scan_breaks_by_set")
            st.number_input("Service points won %", 0.0, 100.0, step=0.1, key="scan_service_points")
            st.number_input("First-serve points won %", 0.0, 100.0, step=0.1, key="scan_first_serve_points")
            st.number_input("First serves in %", 0.0, 100.0, step=0.1, key="scan_first_serve_in")
            st.number_input("Total breaks suffered", 0, 20, key="scan_breaks_total")
            st.number_input("Break points faced", 0, 50, key="scan_break_points_faced")
            st.number_input("Comfortable holds %", 0.0, 100.0, step=0.1, key="scan_comfortable_holds")
            st.number_input("Double faults per service game", 0.0, 5.0, step=0.01, key="scan_df_rate")
        st.text_area("Notes", key="scan_notes")
        submitted = st.form_submit_button("Analyze match", type="primary", use_container_width=True)

    if submitted:
        match = build_match_from_form()
        st.session_state["last_match_input"] = match
        st.session_state["last_decision"] = evaluate_match(match)
    if "last_match_input" in st.session_state:
        show_decision(st.session_state["last_match_input"], st.session_state["last_decision"], key="manual")

with tab2:
    st.subheader("Live opportunity scanner")
    st.caption("Version 4.4 returns to the working order: fetch API Tennis first, select one match, then search that match for a Polymarket counterpart.")
    st.info("Only one match detail is rendered at a time. This avoids the large widget and raw-JSON load that caused Streamlit to stop responding.")

    groups = st.multiselect("Competition groups", ["Tour", "Challenger", "ITF"], default=["Tour", "Challenger", "ITF"], key="live_groups")
    try:
        default_key = st.secrets.get("API_TENNIS_KEY", "")
    except Exception:
        default_key = ""
    api_key = st.text_input("API Tennis key", value=default_key, type="password", key="live_api_key")

    fetch_col, clear_col = st.columns(2)
    with fetch_col:
        fetch_clicked = st.button("Fetch API Tennis live matches", type="primary", use_container_width=True)
    with clear_col:
        if st.button("Clear cached live data", use_container_width=True):
            for key in list(st.session_state):
                if key.startswith(("live_", "pm_")) and key not in {"live_api_key", "live_groups", "live_scan_bankroll"}:
                    st.session_state.pop(key, None)
            st.rerun()

    if fetch_clicked:
        try:
            with st.spinner("Loading live matches and rankings..."):
                all_events = get_live_events(api_key)
                events = filter_supported_singles_events(all_events, groups)
                st.session_state["live_events"] = events
                st.session_state["live_excluded"] = len(all_events) - len(events)
                rankings: Dict[str, Dict[str, int]] = {}
                errors: Dict[str, str] = {}
                for league in sorted({event_league(e) for e in events} & {"ATP", "WTA"}):
                    try:
                        rankings[league] = cached_rankings(api_key, league)
                    except Exception as exc:
                        rankings[league] = {}
                        errors[league] = str(exc)
                st.session_state["rankings_by_league"] = rankings
                st.session_state["ranking_errors"] = errors
                st.session_state.pop("live_scan_results", None)
            st.success(f"Loaded {len(events)} supported singles matches from {len(all_events)} live API events.")
        except Exception as exc:
            st.error(f"Could not fetch live events: {exc}")

    for league, error in st.session_state.get("ranking_errors", {}).items():
        st.warning(f"{league} rankings were unavailable, but matches can still be scanned: {error}")

    events: List[Dict[str, Any]] = st.session_state.get("live_events", [])
    if events:
        summaries = [summarize_live_event(event) for event in events]
        st.dataframe(pd.DataFrame([{
            "Match": f"{s['player1']} vs {s['player2']}",
            "Tournament": s["tournament"],
            "Sets": s["score"],
            "Game": s["game_score"],
            "Serving": s["serving"],
            "Type": s["event_type"],
        } for s in summaries]), use_container_width=True, hide_index=True)

        chosen_index = st.selectbox(
            "Select one match to inspect",
            options=list(range(len(events))),
            format_func=lambda i: f"{summaries[i]['player1']} vs {summaries[i]['player2']} — {summaries[i]['tournament']}",
            key="selected_live_index",
        )
        event = events[chosen_index]
        summary = summaries[chosen_index]
        ekey = event_key(event, chosen_index)
        p1, p2 = summary["player1"], summary["player2"]

        st.markdown(f"### {p1} vs {p2}")
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Set score", summary["score"])
        d2.metric("Current game", summary["game_score"])
        d3.metric("Serving", summary["serving"])
        d4.metric("Competition", event_competition_group(event))

        if st.button("Find this match on Polymarket", key=f"find_pm_{ekey}"):
            try:
                with st.spinner("Searching Polymarket for this API Tennis match..."):
                    st.session_state[f"pm_candidates_{ekey}"] = match_tennis_market(
                        p1, p2, league=event_league(event), competition_group=event_competition_group(event)
                    )
            except Exception as exc:
                st.error(f"Polymarket lookup failed: {exc}")

        candidates = st.session_state.get(f"pm_candidates_{ekey}", [])
        selected_market: Optional[Dict[str, Any]] = None
        inferred = st.session_state.get(f"pm_prices_{ekey}", {"prices": {}, "sides": {}})
        if candidates:
            market_index = st.selectbox(
                "Possible Polymarket counterpart",
                options=list(range(min(5, len(candidates)))),
                format_func=lambda i: candidates[i].get("market_title") or candidates[i].get("event_title") or f"Market {i + 1}",
                key=f"market_choice_{ekey}",
            )
            selected_market = candidates[market_index]
            st.write(f"**Selected:** {selected_market.get('market_title') or selected_market.get('event_title')}")
            stored_market = inferred.get("market") or {}
            if stored_market and stored_market.get("market_slug") != selected_market.get("market_slug"):
                inferred = {"prices": {}, "sides": {}}
            if st.button("Fetch executable prices for selected market", key=f"get_price_{ekey}"):
                bbo = get_bbo(selected_market.get("market_slug")) if selected_market.get("market_slug") else {}
                prices = extract_bbo_prices(bbo)
                inferred = infer_player_prices(selected_market, p1, p2, prices, extract_display_price(selected_market))
                inferred["bbo"] = bbo
                inferred["market"] = selected_market
                st.session_state[f"pm_prices_{ekey}"] = inferred
                for player, price in inferred.get("prices", {}).items():
                    key = f"price_{ekey}_{'p1' if player == p1 else 'p2'}"
                    st.session_state[key] = price
            if inferred.get("sides"):
                st.write(f"{p1}: {inferred['sides'].get(p1) or 'side unclear'} | {p2}: {inferred['sides'].get(p2) or 'side unclear'}")
            if not inferred.get("prices") and f"pm_prices_{ekey}" in st.session_state:
                st.warning("The market was found, but the player sides or executable prices could not be inferred safely. Enter prices manually below.")
        elif f"pm_candidates_{ekey}" in st.session_state:
            st.info("No Polymarket counterpart was found for this API Tennis match. You can still run both-player Stability Scores with price 0.")

        p1_price_key, p2_price_key = f"price_{ekey}_p1", f"price_{ekey}_p2"
        state_default(p1_price_key, 0.0)
        state_default(p2_price_key, 0.0)
        price1_col, price2_col, bankroll_col = st.columns(3)
        with price1_col:
            p1_price = st.number_input(f"{p1} price (0 if unknown)", 0.0, 99.9, step=0.1, key=p1_price_key)
        with price2_col:
            p2_price = st.number_input(f"{p2} price (0 if unknown)", 0.0, 99.9, step=0.1, key=p2_price_key)
        with bankroll_col:
            bankroll = st.number_input("Bankroll (0 allowed)", min_value=0.0, step=1.0, key="live_scan_bankroll")

        if st.button("Scan both players", type="primary", key=f"scan_both_{ekey}", use_container_width=True):
            results = scan_both_players(
                event,
                st.session_state.get("rankings_by_league", {}),
                price_by_player={p1: p1_price, p2: p2_price},
                bankroll=bankroll,
            )
            st.session_state["live_scan_results"] = {"event_key": ekey, "results": results}

        stored = st.session_state.get("live_scan_results", {})
        if stored.get("event_key") == ekey:
            st.markdown("## Both-player results")
            result_columns = st.columns(2)
            market_context = inferred.get("market") or selected_market or {}
            sides = inferred.get("sides", {})
            for column, result in zip(result_columns, stored.get("results", [])):
                with column:
                    st.markdown(f"### {result.player}")
                    if result.mapping.warnings:
                        st.caption("Missing data: " + " | ".join(result.mapping.warnings))
                    kwargs = {
                        "source": "live_api",
                        "event_type": str(event.get("event_type_type") or ""),
                        "league": event_league(event),
                        "competition_group": event_competition_group(event),
                        "market": market_context,
                        "market_side": sides.get(result.player),
                    }
                    show_decision(result.match, result.decision, key=f"{ekey}_{result.player}", record_kwargs=kwargs)
                    if st.button(f"Load {result.player} into detailed scanner", key=f"load_{ekey}_{result.player}"):
                        market_copy = dict(market_context)
                        market_copy["selected_side"] = sides.get(result.player)
                        queue_result(result, bankroll, market_copy)
                        st.rerun()

        if st.checkbox("Show raw API Tennis data for selected match", key=f"raw_{ekey}"):
            st.json(event)
    elif "live_events" in st.session_state:
        st.info("No supported live singles matches were returned.")

with tab3:
    st.subheader("Paper-trading log")
    log_df = load_recommendations()
    if log_df.empty:
        st.info("No recommendations saved yet.")
    else:
        st.dataframe(log_df, use_container_width=True, hide_index=True)
        st.download_button("Download log as CSV", log_df.to_csv(index=False).encode("utf-8"), "tennis_scanner_log.csv", "text/csv")
        c1, c2, c3 = st.columns(3)
        with c1:
            row_id = st.selectbox("Log row ID", [int(x) for x in log_df["id"].tolist()])
        with c2:
            result_value = st.selectbox("Result", ["WIN", "LOSS", "VOID", "OPEN"])
        with c3:
            pnl = st.number_input("Profit / loss ($)", value=0.0, step=0.01)
        update_col, delete_col = st.columns(2)
        with update_col:
            if st.button("Update result", use_container_width=True):
                update_result(int(row_id), result_value, pnl)
                st.rerun()
        with delete_col:
            if st.button("Delete selected row", use_container_width=True):
                delete_recommendation(int(row_id))
                st.rerun()

with tab4:
    st.subheader("Polymarket US public search")
    st.caption("Read-only. This does not use wallet or trading credentials.")
    query = st.text_input("Search events and markets", "tennis", key="pm_query")
    if st.button("Search Polymarket US"):
        try:
            st.session_state["pm_search_results"] = search_us_markets(query, limit=25, pages=2)
        except Exception as exc:
            st.error(f"Could not search Polymarket: {exc}")
    results = st.session_state.get("pm_search_results", [])
    if results:
        st.dataframe(pd.DataFrame([{
            "Event": row.get("event_title"),
            "Market": row.get("market_title"),
            "Live": row.get("event_live"),
            "Price": extract_display_price(row),
            "Volume": row.get("volume"),
        } for row in results]), use_container_width=True, hide_index=True)

with tab5:
    st.subheader("Diagnostics")
    c1, c2 = st.columns(2)
    with c1:
        st.success("Decision engine loaded")
        st.success("Paper log initialized")
        st.success("API-first live scanner loaded")
        st.write(f"Saved log rows: {len(load_recommendations())}")
    with c2:
        st.write(f"Live events cached: {len(st.session_state.get('live_events', []))}")
        st.write(f"Both-player result cached: {'Yes' if st.session_state.get('live_scan_results') else 'No'}")
        st.write(f"ATP rankings cached: {len(st.session_state.get('rankings_by_league', {}).get('ATP', {}))}")
        st.write(f"WTA rankings cached: {len(st.session_state.get('rankings_by_league', {}).get('WTA', {}))}")
    st.caption("Performance change: Version 4.4 renders a compact match table and only one selected match, and it fetches BBO data only after a button click.")

st.divider()
st.caption("Experimental tool. Keep it in paper-trading mode until a large sample has been verified.")
