from dataclasses import dataclass
from typing import Dict, List

from .hard_rules import evaluate_hard_rules
from .models import MatchInput
from .scoring import calculate_stability_score, position_size, price_minimum_score


@dataclass
class Decision:
    status: str
    score: float
    minimum_score: float
    stake_pct: float
    stake_amount: float
    passed: List[str]
    concerns: List[str]
    score_parts: Dict[str, float]
    reason: str


def evaluate_match(match: MatchInput) -> Decision:
    """Evaluate a match without refusing to calculate because optional data is absent.

    Version 4.4 always calculates the Stability Score. Hard rules still control
    eligibility, but missing surface, recent form, bankroll, or market price no
    longer prevents the scan itself from running.
    """

    score, parts = calculate_stability_score(match)
    hard = evaluate_hard_rules(match)
    has_price = match.market_price_cents > 0
    minimum = price_minimum_score(match.market_price_cents) if has_price else 0.0

    concerns: List[str] = []
    if match.service_points_won_pct <= 0:
        concerns.append("Overall service-points-won statistic is unavailable")
    elif match.service_points_won_pct < 64:
        concerns.append("Overall service points won is in or below the 61–63.9% tolerance range")

    if match.first_serve_points_won_pct <= 0:
        concerns.append("First-serve-points-won statistic is unavailable")
    elif match.first_serve_points_won_pct < 68:
        concerns.append("First-serve points won is below the preferred range")

    if match.break_points_faced >= 5:
        concerns.append("Five or more break points faced")
    if match.breaks_suffered_total >= 2:
        concerns.append("Two or more breaks suffered")
    if match.bankroll <= 0:
        concerns.append("Bankroll is missing or zero; the score still runs but stake dollars are not calculated")
    if not has_price:
        concerns.append("Polymarket price is missing; the score still runs but final trade eligibility needs a price")

    if hard.status == "NO TRADE":
        return Decision(
            "NO TRADE",
            score,
            minimum,
            0,
            0,
            hard.passed,
            list(dict.fromkeys(hard.failed + concerns)),
            parts,
            "One or more hard rules failed. The Stability Score is still shown for review.",
        )

    if hard.status == "WAIT":
        return Decision(
            "WAIT",
            score,
            minimum,
            0,
            0,
            hard.passed,
            list(dict.fromkeys(hard.waiting + concerns)),
            parts,
            "The setup is developing but is not eligible yet. The Stability Score is still shown.",
        )

    if not has_price:
        return Decision(
            "PRICE NEEDED",
            score,
            0,
            0,
            0,
            hard.passed,
            list(dict.fromkeys(concerns)) or ["No major soft-rule concerns detected"],
            parts,
            "All hard rules passed. Add an executable Polymarket price to make the final trade decision.",
        )

    if match.market_price_cents < 90:
        status, reason, pct = "NO TRADE", "Version 4.4 does not trade prices below 90 cents.", 0.0
    elif score < minimum:
        status, reason, pct = (
            "NO TRADE",
            f"Stability Score {score:.1f} is below the required {minimum:.1f} for this price.",
            0.0,
        )
    else:
        status, reason, pct = (
            "TRADE",
            "All hard rules passed and the Stability Score meets the price-adjusted threshold.",
            position_size(score),
        )

    if not concerns:
        concerns.append("No major soft-rule concerns detected")

    stake_amount = round(max(0.0, match.bankroll) * pct, 2)
    return Decision(status, score, minimum, pct, stake_amount, hard.passed, concerns, parts, reason)
