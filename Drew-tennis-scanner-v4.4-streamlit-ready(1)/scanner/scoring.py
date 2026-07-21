from typing import Dict, List, Tuple

from .models import MatchInput


# Version 4.4 removes recent match form and surface form from the Stability Score.
# The remaining factors have a raw maximum of 92 points. They are proportionally
# normalized back to a 100-point scale so the existing price thresholds remain
# comparable with earlier paper-trading results.
RAW_MAX_SCORE = 92.0
NORMALIZATION_FACTOR = 100.0 / RAW_MAX_SCORE


def band(value: float, rows: List[Tuple[float, float]]) -> float:
    for minimum, points in rows:
        if value >= minimum:
            return points
    return 0.0


def calculate_stability_score(match: MatchInput):
    raw: Dict[str, float] = {}
    raw["Overall service points won"] = band(
        match.service_points_won_pct,
        [(70, 28), (68, 26), (66, 24), (64, 21), (63, 18), (62, 15), (61, 12)],
    )
    raw["First-serve points won"] = band(
        match.first_serve_points_won_pct,
        [(80, 14), (76, 12), (72, 10), (68, 8), (64, 5), (0, 1)],
    )
    raw["Breaks suffered"] = {0: 14, 1: 11, 2: 7, 3: 3}.get(match.breaks_suffered_total, 0)
    break_points = match.break_points_faced
    raw["Break points faced"] = (
        9
        if break_points <= 1
        else 8
        if break_points == 2
        else 7
        if break_points == 3
        else 5
        if break_points == 4
        else 3
        if break_points == 5
        else 1
        if break_points <= 7
        else 0
    )

    state = (
        12
        if match.break_lead >= 2 and match.serving
        else 10
        if match.break_lead >= 2
        else 8
        if match.break_lead == 1 and match.serving
        else 6
        if match.break_lead == 1
        else 0
    )
    if match.break_lead == 1 and match.backed_player_games_in_set == 4:
        state = max(0, state - 1)
    raw["Match-state strength"] = state

    raw["Comfortable holds"] = band(match.comfortable_holds_pct, [(75, 5), (60, 4), (45, 2)])
    raw["First-serve percentage"] = band(match.first_serve_in_pct, [(70, 4), (65, 3), (60, 2), (55, 1)])
    double_fault_rate = match.double_faults_per_service_game
    raw["Double-fault rate"] = (
        3
        if double_fault_rate <= 0.15
        else 2
        if double_fault_rate <= 0.30
        else 1
        if double_fault_rate <= 0.45
        else 0
    )

    ranking = match.ranking
    raw["Ranking"] = (
        0
        if not ranking
        else 3
        if ranking <= 10
        else 2.5
        if ranking <= 40
        else 2
        if ranking <= 100
        else 1
        if ranking <= 150
        else 0.5
        if ranking <= 300
        else 0
    )

    scaled = {
        factor: round(points * NORMALIZATION_FACTOR, 2)
        for factor, points in raw.items()
    }
    score = min(100.0, round(sum(raw.values()) * NORMALIZATION_FACTOR, 2))
    return score, scaled


def price_minimum_score(price: float) -> float:
    return 75 if price >= 98 else 80 if price >= 96 else 86 if price >= 93 else 92 if price >= 90 else 101


def position_size(score: float) -> float:
    return 0.07 if score >= 92 else 0.05 if score >= 83 else 0.03 if score >= 75 else 0
