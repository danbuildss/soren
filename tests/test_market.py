"""D-016: bookmaker odds as an evaluation yardstick. HTTP is mocked."""

import csv
import io
import itertools
from datetime import UTC, date, datetime, timedelta

import httpx
import numpy as np
import psycopg
import pytest

from soren.config import get_competition
from soren.errors import UnknownTeamError
from soren.evaluation.market import compare, load, render, value_check
from soren.jobs.ingest_odds import implied, ingest_odds
from soren.providers import football_data_uk as fduk
from tests.conftest import mock_client

TEAMS = ["arsenal", "chelsea", "everton", "fulham", "liverpool", "brentford", "burnley",
         "watford"]
NAME = {t: t.title() for t in TEAMS}          # the "football-data.co.uk" spelling
SEASON = "2021-22"


class Registry:
    def __init__(self, extra=None):
        self.names = {v: k for k, v in NAME.items()} | (extra or {})

    def resolve(self, provider, name):
        if name not in self.names:
            raise UnknownTeamError(provider, "en.1", name)
        return self.names[name]


# ------------------------------------------------------------------ pure
def test_row_odds_uses_complete_sources_and_the_old_average_columns():
    row = {"PSCH": "2.10", "PSCD": "3.50", "PSCA": "3.60", "PSH": "2.0", "PSD": "", "PSA": "4",
           "BbAvH": "2.05", "BbAvD": "3.4", "BbAvA": "3.7", "AvgCH": "x"}
    got = fduk.row_odds(row)
    assert set(got) == {"pinnacle_closing", "average_pre"}
    assert got["pinnacle_closing"] == ("closing", (2.10, 3.50, 3.60))
    assert got["average_pre"] == ("pre", (2.05, 3.4, 3.7))
    assert fduk.row_odds({"PSCH": "1.0", "PSCD": "3", "PSCA": "3"}) == {}   # 1.0 is no price


def test_margin_is_removed():
    margin, p = implied((2.0, 3.4, 4.0))
    assert margin == pytest.approx(1 / 2 + 1 / 3.4 + 1 / 4 - 1)
    assert sum(p) == pytest.approx(1) and p[0] > p[1] > p[2]


# ------------------------------------------------------------------ database
def world(c):
    rng = np.random.default_rng(1)
    c.execute("insert into soren.competitions values ('en.1','EPL','England','league',"
              "'Europe/London',true)")
    sid = c.execute("insert into soren.seasons (competition_code,label) values ('en.1',%s) "
                    "returning id", (SEASON,)).fetchone()["id"]
    for t in TEAMS:
        c.execute("insert into soren.teams (id,name) values (%s,%s)", (t, NAME[t]))
    for fam in ("elo", "dixon-coles"):
        c.execute("insert into soren.model_versions (id,family,version,params) values "
                  "(%s,%s,'t','{}')", (f"{fam}-t", fam))
    rows = []
    day = date(2021, 8, 14)
    for i, (h, a) in enumerate(itertools.permutations(TEAMS, 2)):
        ko = datetime.combine(day + timedelta(days=i), datetime.min.time(), UTC)
        true = rng.dirichlet([4, 2.5, 3])
        y = rng.choice(3, p=true)
        hg, ag = [(2, 0), (1, 1), (0, 1)][y]
        fid = c.execute(
            "insert into soren.fixtures (competition_code,season_id,home_team_id,"
            "away_team_id,kickoff_date,kickoff_utc,status,home_goals,away_goals) values "
            "('en.1',%s,%s,%s,%s,%s,'finished',%s,%s) returning id",
            (sid, h, a, ko.date(), ko, hg, ag)).fetchone()["id"]
        for fam, noise in (("elo", 0.6), ("dixon-coles", 0.3)):
            p = (true + rng.dirichlet([1, 1, 1]) * noise)
            p = p / p.sum()
            c.execute(
                "insert into soren.forecasts (fixture_id,model_version_id,kind,"
                "training_cutoff,abstained,p_home,p_draw,p_away,markets,data_snapshot_refs,"
                "feature_availability) values (%s,%s,'backtest',%s,false,%s,%s,%s,'{}','[]',"
                "'{}')", (fid, f"{fam}-t", ko - timedelta(days=1), *map(float, p)))
        close = 1 / (true * 1.05)
        pre = 1 / (np.roll(true, i % 3) * 0.5 + true * 0.5) / 1.05
        rows.append({"Div": "E0", "Date": ko.strftime("%d/%m/%Y"), "HomeTeam": NAME[h],
                     "AwayTeam": NAME[a], "FTHG": str(hg), "FTAG": str(ag),
                     **dict(zip(("PSCH", "PSCD", "PSCA"), (f"{x:.2f}" for x in close),
                                strict=True)),
                     **dict(zip(("PSH", "PSD", "PSA"), (f"{x:.2f}" for x in pre),
                                strict=True))})
    return rows


def csv_text(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def client_for(text):
    def serve(request):
        return httpx.Response(200, content=text.encode())
    return mock_client({"/mmz4281/2122/E0.csv": serve}, provider=fduk.PROVIDER,
                       base_url=fduk.BASE_URL)


@pytest.mark.db
def test_odds_are_stored_matched_and_checked(aconn):
    rows = world(aconn)
    rows[0] = rows[0] | {"FTHG": "9"}                       # disagrees with our score
    comp = get_competition("en.1")
    client = client_for(csv_text(rows))
    out = ingest_odds(aconn, client, comp, Registry(), [SEASON], "2026-27", log=lambda s: None)
    (s,) = out["seasons"]
    assert s["score_mismatch"] == 1 and s["no_fixture"] == 0
    assert s["by_source"] == {"pinnacle_closing": len(rows) - 1, "pinnacle_pre": len(rows) - 1}
    m = aconn.execute("select * from soren.market_odds order by id").fetchone()
    assert m["timing"] == "closing" and m["method"] == "shin"
    assert float(m["p_home"] + m["p_draw"] + m["p_away"]) == pytest.approx(1, abs=1e-5)
    # a past season is downloaded once only
    again = ingest_odds(aconn, client, comp, Registry(), [SEASON], "2026-27",
                        log=lambda s: None)
    assert again["seasons"][0]["skipped"] == "already loaded" and len(client.calls) == 1
    # append-only
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        aconn.execute("update soren.market_odds set p_home=0.5")


@pytest.mark.db
def test_unknown_team_name_skips_the_season_and_is_reported(aconn):
    rows = world(aconn)
    rows[3] = rows[3] | {"HomeTeam": "Arsenal FC"}
    out = ingest_odds(aconn, client_for(csv_text(rows)), get_competition("en.1"), Registry(),
                      [SEASON], "2026-27", log=lambda s: None)
    assert out["seasons"][0]["unmapped"] == ["Arsenal FC"]
    assert out["failed"].startswith("unknown team names")
    assert aconn.execute("select count(*) as n from soren.market_odds").fetchone()["n"] == 0


@pytest.mark.db
def test_report_compares_models_with_the_market(aconn):
    rows = world(aconn)
    ingest_odds(aconn, client_for(csv_text(rows)), get_competition("en.1"), Registry(),
                [SEASON], "2026-27", log=lambda s: None)
    fc, mk = load(aconn, "en.1")
    md = render(fc, mk, "en.1")
    assert "## Against Pinnacle closing" in md and "56 matches" in md
    assert "| Market |" in md and "| Elo |" in md and "| Dixon-Coles |" in md
    # the closing price here is the true probability plus a margin, so it must score best
    c = compare(fc, mk, "pinnacle_closing")
    scores = {r["name"]: r["log_loss"] for r in c["rows"]}
    assert scores["market"] < scores["elo"] and scores["market"] < scores["dixon-coles"]
    assert all(d["log_loss"][0] > 0 for d in c["diff"])     # model minus market
    assert "## Value check" in md
    v = value_check(fc, mk, "elo")
    assert v["matches"] == 56 and v["bets"] >= 10
    assert set(v["by_outcome"]) == {"home", "draw", "away"}


@pytest.mark.db
def test_report_explains_when_nothing_is_stored(aconn):
    world(aconn)
    assert "No market odds stored yet" in render(*load(aconn, "en.1"), "en.1")


def test_odds_loading_has_its_own_request_budget():
    """Run 49175909548: odds loads used up the results check's football-data budget."""
    from soren.config import get_settings
    from soren.http import Budget
    from soren.providers import football_data_uk as fduk

    budgets = get_settings().budgets
    assert fduk.ODDS_PROVIDER != fduk.PROVIDER and fduk.ODDS_PROVIDER in budgets
    c = fduk.make_client(Budget(fduk.ODDS_PROVIDER, 1), provider=fduk.ODDS_PROVIDER)
    assert c.provider == fduk.ODDS_PROVIDER
