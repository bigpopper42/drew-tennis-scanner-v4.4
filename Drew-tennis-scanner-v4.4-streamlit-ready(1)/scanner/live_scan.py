from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

from .decision import Decision, evaluate_match
from .live_mapping import LiveMappingResult, build_live_scanner_mapping
from .models import MatchInput


@dataclass
class PlayerScanResult:
    player: str
    opponent: str
    mapping: LiveMappingResult
    match: MatchInput
    decision: Decision


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _breaks_by_set(value: Any) -> List[int]:
    if isinstance(value, list):
        return [_as_int(item) for item in value]
    text = str(value or "").strip()
    if not text:
        return []
    values: List[int] = []
    for token in text.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            values.append(int(token))
        except ValueError:
            continue
    return values


def match_from_mapping(
    updates: Mapping[str, Any],
    *,
    market_price_cents: float = 0.0,
    bankroll: float = 0.0,
    notes: str = "",
) -> MatchInput:
    """Build a safe MatchInput from live data, even when optional fields are absent."""

    return MatchInput(
        player=str(updates.get("scan_player") or "Unknown player"),
        opponent=str(updates.get("scan_opponent") or "Unknown opponent"),
        tournament=str(updates.get("scan_tournament") or "Unknown tournament"),
        surface=str(updates.get("scan_surface") or "Unknown"),
        market_price_cents=max(0.0, _as_float(market_price_cents)),
        bankroll=max(0.0, _as_float(bankroll)),
        match_closing_set=bool(updates.get("scan_match_closing_set", False)),
        break_lead=max(0, _as_int(updates.get("scan_break_lead"))),
        serving=bool(updates.get("scan_serving", False)),
        tiebreak=bool(updates.get("scan_tiebreak", False)),
        backed_player_games_in_set=max(0, _as_int(updates.get("scan_games_in_set"))),
        current_game_score=str(updates.get("scan_game_score") or "0-0"),
        completed_sets=max(0, _as_int(updates.get("scan_completed_sets"))),
        breaks_suffered_by_set=_breaks_by_set(updates.get("scan_breaks_by_set")),
        service_points_won_pct=max(0.0, _as_float(updates.get("scan_service_points"))),
        first_serve_points_won_pct=max(0.0, _as_float(updates.get("scan_first_serve_points"))),
        first_serve_in_pct=max(0.0, _as_float(updates.get("scan_first_serve_in"))),
        breaks_suffered_total=max(0, _as_int(updates.get("scan_breaks_total"))),
        break_points_faced=max(0, _as_int(updates.get("scan_break_points_faced"))),
        comfortable_holds_pct=max(0.0, _as_float(updates.get("scan_comfortable_holds"))),
        double_faults_per_service_game=max(0.0, _as_float(updates.get("scan_df_rate"))),
        recent_form_label="Unknown",
        ranking=_as_int(updates.get("scan_ranking")) or None,
        surface_form_label="Unknown",
        notes=notes,
    )


def scan_both_players(
    event: Dict[str, Any],
    rankings: Optional[Mapping[Any, Any]] = None,
    *,
    price_by_player: Optional[Mapping[str, float]] = None,
    bankroll: float = 0.0,
) -> List[PlayerScanResult]:
    """Build and evaluate both player perspectives for one API Tennis event."""

    players = [
        str(event.get("event_first_player") or "").strip(),
        str(event.get("event_second_player") or "").strip(),
    ]
    prices = price_by_player or {}
    results: List[PlayerScanResult] = []
    for player in players:
        if not player:
            continue
        mapping = build_live_scanner_mapping(event, player, rankings)
        match = match_from_mapping(
            mapping.updates,
            market_price_cents=_as_float(prices.get(player)),
            bankroll=bankroll,
            notes="Automatically scanned from the API Tennis live feed.",
        )
        results.append(
            PlayerScanResult(
                player=match.player,
                opponent=match.opponent,
                mapping=mapping,
                match=match,
                decision=evaluate_match(match),
            )
        )
    return results
