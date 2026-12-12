import tomllib
from datetime import date
from pathlib import Path

import pytest

from soren.cli import current_season
from soren.config import CONFIG_DIR, Competition, load_competitions
from soren.errors import ConfigError, UnknownTeamError
from soren.identity import Team, TeamRegistry


def test_resolves_every_known_alias_to_one_canonical_id(registry):
    assert registry.resolve("openfootball", "Manchester United") == "manchester-united"
    assert registry.resolve("openfootball", "Manchester United FC") == "manchester-united"
    assert registry.resolve("openfootball", "Brighton & Hove Albion FC") == "brighton-hove-albion"


def test_unknown_name_is_an_error_not_a_guess(registry):
    with pytest.raises(UnknownTeamError, match="Man Utd"):
        registry.resolve("openfootball", "Man Utd")
    # near-miss spelling must not resolve either
    with pytest.raises(UnknownTeamError):
        registry.resolve("openfootball", "Manchester Utd FC")
    # an alias for one provider does not leak to another
    with pytest.raises(UnknownTeamError):
        registry.resolve("api_football", "Arsenal FC")


def test_conflicting_alias_is_rejected():
    teams = {
        "a-fc": Team("a-fc", "A", {"openfootball": ("Same",)}),
        "b-fc": Team("b-fc", "B", {"openfootball": ("Same",)}),
    }
    with pytest.raises(ConfigError, match="maps to both"):
        TeamRegistry("x", teams)


def test_invalid_team_id_rejected():
    with pytest.raises(ConfigError):
        TeamRegistry("x", {"Bad Id": Team("Bad Id", "Bad")})


def test_registry_file_has_unique_ids_and_aliases():
    raw = tomllib.loads((CONFIG_DIR / "teams" / "en.1.toml").read_text())
    aliases = [a for t in raw["teams"].values() for a in t["providers"]["openfootball"]]
    assert len(aliases) == len(set(aliases))


def test_competitions_config_loads_and_validates(tmp_path: Path):
    comps = load_competitions()
    assert comps["en.1"].enabled and comps["en.1"].timezone == "Europe/London"
    with pytest.raises(ValueError):
        Competition(code="x", name="x", country="x", kind="league", timezone="UTC",
                    history_from="2010-12")
    with pytest.raises(ValueError):
        Competition(code="x", name="x", country="x", kind="cup", timezone="UTC",
                    history_from="2010-11")


def test_adding_a_league_is_config_only(tmp_path: Path):
    (tmp_path / "teams").mkdir()
    (tmp_path / "competitions.toml").write_text(
        '[competitions."de.1"]\nname="Bundesliga"\ncountry="Germany"\nkind="league"\n'
        'timezone="Europe/Berlin"\nenabled=true\nhistory_from="2015-16"\n'
        '[competitions."de.1".providers]\nopenfootball="de.1"\n')
    (tmp_path / "teams" / "de.1.toml").write_text(
        '[teams."fc-bayern"]\nname="Bayern"\n[teams."fc-bayern".providers]\n'
        'openfootball=["FC Bayern München"]\n')
    assert load_competitions(tmp_path)["de.1"].timezone == "Europe/Berlin"
    reg = TeamRegistry.load("de.1", tmp_path)
    assert reg.resolve("openfootball", "FC Bayern München") == "fc-bayern"


def test_current_season_boundary():
    assert current_season(date(2026, 12, 12)) == "2026-27"
    assert current_season(date(2027, 6, 30)) == "2026-27"
    assert current_season(date(2027, 7, 1)) == "2027-28"
