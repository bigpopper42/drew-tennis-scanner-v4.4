import unittest

from scanner.decision import evaluate_match
from scanner.live_scan import scan_both_players
from scanner.models import MatchInput
from scanner.polymarket import infer_player_market_side, infer_player_prices
from scanner.scoring import calculate_stability_score


def eligible_match(**overrides):
    values = dict(
        player="Player A",
        opponent="Player B",
        tournament="Test",
        surface="Unknown",
        market_price_cents=98.0,
        bankroll=100.0,
        match_closing_set=True,
        break_lead=2,
        serving=True,
        tiebreak=False,
        backed_player_games_in_set=5,
        current_game_score="40-0",
        completed_sets=1,
        breaks_suffered_by_set=[0],
        service_points_won_pct=72.0,
        first_serve_points_won_pct=82.0,
        first_serve_in_pct=72.0,
        breaks_suffered_total=0,
        break_points_faced=0,
        comfortable_holds_pct=80.0,
        double_faults_per_service_game=0.1,
        recent_form_label="Very poor",
        ranking=5,
        surface_form_label="Weak",
        notes="",
    )
    values.update(overrides)
    return MatchInput(**values)


def live_event():
    stats = []
    for key in (1, 2):
        for name, value in (
            ("Service Points Won", "70%"),
            ("1st serve points won", "78%"),
            ("1st serve percentage", "65%"),
            ("Double Faults", "1"),
            ("Break Points Saved", "1"),
        ):
            stats.append({
                "player_key": key,
                "stat_period": "Match",
                "stat_name": name,
                "stat_value": value,
                "stat_total": 1,
            })
    return {
        "event_key": 99,
        "event_first_player": "Player A",
        "event_second_player": "Player B",
        "first_player_key": 1,
        "second_player_key": 2,
        "event_type_type": "ATP Singles",
        "tournament_name": "Test Event",
        "event_status": "2nd Set",
        "event_final_result": "1 - 0",
        "event_game_result": "40 - 15",
        "event_serve": "First Player",
        "scores": [
            {"score_set": "1", "score_first": "6", "score_second": "3"},
            {"score_set": "2", "score_first": "5", "score_second": "3"},
        ],
        "pointbypoint": [
            {
                "set_number": "Set 2",
                "player_served": "Second Player",
                "serve_winner": "First Player",
                "points": [],
            },
            {
                "set_number": "Set 2",
                "player_served": "First Player",
                "serve_winner": "First Player",
                "points": [],
            },
        ],
        "statistics": stats,
    }


class StabilityTests(unittest.TestCase):
    def test_form_and_surface_do_not_change_score(self):
        first = eligible_match(recent_form_label="Excellent", surface_form_label="Strong")
        second = eligible_match(recent_form_label="Very poor", surface_form_label="Weak")
        self.assertEqual(calculate_stability_score(first)[0], calculate_stability_score(second)[0])

    def test_maximum_is_normalized_to_100(self):
        score, parts = calculate_stability_score(eligible_match())
        self.assertEqual(score, 100.0)
        self.assertNotIn("Recent form and opponent quality", parts)
        self.assertNotIn("Surface evidence", parts)


class OptionalFieldTests(unittest.TestCase):
    def test_missing_price_still_calculates(self):
        decision = evaluate_match(eligible_match(market_price_cents=0.0))
        self.assertEqual(decision.status, "PRICE NEEDED")
        self.assertGreater(decision.score, 0)

    def test_zero_bankroll_does_not_block_trade(self):
        decision = evaluate_match(eligible_match(bankroll=0.0))
        self.assertEqual(decision.status, "TRADE")
        self.assertEqual(decision.stake_amount, 0.0)

    def test_hard_rule_failure_still_has_score(self):
        decision = evaluate_match(eligible_match(tiebreak=True))
        self.assertEqual(decision.status, "NO TRADE")
        self.assertGreater(decision.score, 0)


class BothPlayerTests(unittest.TestCase):
    def test_both_players_are_scanned(self):
        results = scan_both_players(
            live_event(),
            {"ATP": {1: 10, 2: 20}},
            price_by_player={"Player A": 98.0, "Player B": 2.0},
            bankroll=100.0,
        )
        self.assertEqual([result.player for result in results], ["Player A", "Player B"])
        self.assertEqual(results[0].match.market_price_cents, 98.0)
        self.assertEqual(results[1].match.market_price_cents, 2.0)


class MarketInferenceTests(unittest.TestCase):
    def test_named_question_maps_long_and_short(self):
        row = {
            "market_title": "Will Player A win the match?",
            "event_title": "Player A vs Player B",
            "sides": [{"name": "Yes"}, {"name": "No"}],
        }
        self.assertEqual(infer_player_market_side(row, "Player A", "Player B"), "Long / YES")
        self.assertEqual(infer_player_market_side(row, "Player B", "Player A"), "Short / NO")
        inferred = infer_player_prices(
            row,
            "Player A",
            "Player B",
            {"long_buy_cents": 98.0, "short_buy_cents": 3.0},
        )
        self.assertEqual(inferred["prices"]["Player A"], 98.0)
        self.assertEqual(inferred["prices"]["Player B"], 3.0)


if __name__ == "__main__":
    unittest.main()
