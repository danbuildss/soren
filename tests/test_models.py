"""Phase 2: probability validity, determinism and no look-ahead leakage."""

import math

import numpy as np
import pandas as pd
import pytest

from soren.evaluation import metrics as mt
from soren.evaluation.backtest import block_start, common_subset, paired_bootstrap, run_backtest
from soren.models.base import Forecast, ProbabilityError, validate_probs
from soren.models.dixon_coles import DixonColes
from soren.models.elo import Elo, _ordered_probs
from soren.models.frequency import LeagueFrequency
from tests.synthetic import league


def models():
    return [LeagueFrequency(), Elo(min_mapping_matches=150), DixonColes(min_team_matches=6)]


@pytest.fixture(scope="module")
def df():
    return league()


@pytest.fixture(scope="module")
def result(df):
    return run_backtest(df, models(), ["2020-21"], "test")


# ------------------------------------------------------------------ metrics
def test_metrics_known_values():
    y = np.array([0, 1, 2])
    perfect = np.eye(3)
    assert mt.brier(perfect, y) == 0 and mt.rps(perfect, y) == 0
    assert mt.log_loss(perfect, y) == pytest.approx(0, abs=1e-12)
    u = np.full((1, 3), 1 / 3)
    assert mt.brier(u, [0]) == pytest.approx(6 / 9)
    assert mt.rps(u, [0]) == pytest.approx(5 / 18)
    assert mt.rps(u, [1]) == pytest.approx(1 / 9)
    assert mt.log_loss(u, [2]) == pytest.approx(math.log(3))
    # RPS respects order: being one step away is better than two
    assert mt.rps([[0, 1, 0]], [0]) < mt.rps([[0, 0, 1]], [0])


def test_metrics_reject_bad_input():
    with pytest.raises(ValueError):
        mt.brier([[0.5, 0.5, 0.5]], [0])
    with pytest.raises(ValueError):
        mt.rps([[0.2, 0.3, 0.5]], [3])
    with pytest.raises(ValueError):
        mt.log_loss(np.zeros((0, 3)), [])


def test_calibration_table_counts_every_probability():
    p = np.array([[0.5, 0.3, 0.2], [0.1, 0.2, 0.7]])
    rows = mt.calibration_table(p, [0, 2])
    assert sum(r["n"] for r in rows) == 6


def test_paired_bootstrap_is_reproducible():
    a, b = np.linspace(0, 1, 50), np.linspace(0, 1, 50)[::-1]
    assert paired_bootstrap(a, b) == paired_bootstrap(a, b)


# ------------------------------------------------------------- probabilities
@pytest.mark.parametrize("bad", [(0.5, 0.5, 0.5), (1.2, -0.1, -0.1), (float("nan"), 0.5, 0.5),
                                 (0.5, 0.5)])
def test_validate_probs_rejects_invalid(bad):
    with pytest.raises(ProbabilityError):
        validate_probs(bad)


def test_forecast_needs_probs_xor_abstention():
    with pytest.raises(ValueError):
        Forecast(1, None)
    with pytest.raises(ValueError):
        Forecast(1, (0.4, 0.3, 0.3), abstain_reason="x")


def test_every_forecast_is_a_valid_distribution(result):
    for fc in result.forecasts.values():
        for f in fc.values():
            if f.probs:
                assert sum(f.probs) == pytest.approx(1, abs=1e-9)
                assert all(0 <= x <= 1 for x in f.probs)
            if "over_2_5" in f.markets:
                assert 0 <= f.markets["over_2_5"] <= 1 and 0 <= f.markets["btts"] <= 1


def test_elo_ordered_logit_is_monotonic():
    theta = np.array([0.006, -1.2, 0.2])
    homes = [_ordered_probs(theta, dr)[0] for dr in (-300, 0, 300)]
    aways = [_ordered_probs(theta, dr)[2] for dr in (-300, 0, 300)]
    assert homes == sorted(homes) and aways == sorted(aways, reverse=True)


def test_stronger_team_is_favoured(df):
    cutoff = df.known_after.max()
    totals = pd.concat([
        df.groupby("home").apply(lambda g: (g.hg - g.ag).sum(), include_groups=False),
        df.groupby("away").apply(lambda g: (g.ag - g.hg).sum(), include_groups=False),
    ], axis=1).sum(axis=1).sort_values()
    weak, strong = totals.index[0], totals.index[-1]
    fx = pd.DataFrame([{"fixture_id": 1, "season": "2020-21", "home": weak, "away": strong}])
    for m in (Elo(min_mapping_matches=150), DixonColes()):
        m.fit(df, cutoff)
        p = m.predict(fx)[0].probs
        assert p[2] > p[0], m.family


# ----------------------------------------------------------------- abstention
def test_dixon_coles_abstains_for_unknown_team(df):
    m = DixonColes()
    m.fit(df, df.known_after.max())
    fx = pd.DataFrame([{"fixture_id": 9, "season": "2021-22", "home": "newcomer",
                        "away": "team-a"}])
    f = m.predict(fx)[0]
    assert f.probs is None and "newcomer" in f.abstain_reason


def test_models_abstain_without_training_data(df):
    empty = df.iloc[0:0]
    fx = df.head(2)
    for m in models():
        m.fit(empty, pd.Timestamp("2015-01-01", tz="UTC"))
        assert all(f.probs is None for f in m.predict(fx))


# ------------------------------------------------- determinism and leakage
def test_backtest_is_deterministic(df, result):
    again = run_backtest(df, models(), ["2020-21"], "test")
    assert again.forecasts == result.forecasts


def test_blocks_start_on_tuesday():
    assert block_start(pd.Timestamp("2026-12-12 15:00", tz="UTC")) == \
        pd.Timestamp("2026-12-08", tz="UTC")
    assert block_start(pd.Timestamp("2026-12-08 00:00", tz="UTC")) == \
        pd.Timestamp("2026-12-08", tz="UTC")


def test_training_never_contains_the_forecast_or_later_results(df, result):
    for fid, cutoff in result.cutoffs.items():
        ko = df.set_index("fixture_id").loc[fid, "kickoff_utc"]
        assert cutoff < ko


def test_changing_future_results_does_not_change_earlier_forecasts(df, result):
    season = df[df.season == "2020-21"]
    first_changed = season.kickoff_utc.sort_values().iloc[len(season) // 2]
    tampered = df.copy()
    future = tampered.kickoff_utc >= first_changed
    tampered.loc[future, ["hg", "ag"]] = tampered.loc[future, ["ag", "hg"]].to_numpy() + [3, 0]
    from soren.evaluation.data import prepare
    tampered = prepare(tampered)
    res2 = run_backtest(tampered, models(), ["2020-21"], "test")
    before = season[season.kickoff_utc <= first_changed].fixture_id
    after = season[season.kickoff_utc > first_changed + pd.Timedelta(days=7)].fixture_id
    for vid in result.forecasts:
        for f in before:
            assert res2.forecasts[vid][f] == result.forecasts[vid][f]
    # sanity: the tampering is visible to later forecasts, so the test has teeth
    changed = sum(res2.forecasts[v][f] != result.forecasts[v][f]
                  for v in result.forecasts if not v.startswith("league") for f in after)
    assert changed > 0


def test_common_subset_excludes_abstentions(result):
    common = set(common_subset(result))
    for fc in result.forecasts.values():
        assert all(fc[f].probs for f in common)
    assert len(common) <= len(result.test)
