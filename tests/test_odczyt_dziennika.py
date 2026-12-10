"""Testy backtest/odczyt_dziennika.py (odczyt dziennika, szczebel 3 ADR-09) i czystej części
backtest/odczyt_dziennika_stale.py (μ, σ nóg). Repo git syntetyczne — wzorzec z test_strona_dziennika.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import shutil
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backtest import odczyt_dziennika as od
from backtest.odczyt_dziennika_stale import mu_sigma
from tests.test_strona_dziennika import FILES, _git, _repo
from tools import strona_dziennika as sd

ROOT = Path(__file__).resolve().parents[1]
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="brak gita")
LEG = od.Leg("T", "test", "wyniki.csv", "r_port", 0.10, 0.20, "ręcznie")
D = date.fromisoformat
BIND1 = od.reading_status(D("2026-12-24"), "2026-12-24")  # odczyt wiążący 1
EARLY = od.reading_status(None, "2026-10-01")  # za wcześnie


# ------------------------------------------------------------------ próg obalenia


def test_refutation_matches_hand_computation():
    # n = 146 dni = 0,4 roku → SE = 0,20/√0,4 = 0,316228; próg = 0,10 − 2,31·0,316228 = −0,630486
    r = od.refutation(0.10, 0.20, 146, z=2.31)
    assert r["se"] == pytest.approx(0.316228, abs=1e-6)
    assert r["threshold"] == pytest.approx(-0.630486, abs=1e-6)
    assert r["years_to_detect"] == pytest.approx(16.0)  # (2·0,2/0,1)²
    assert od.refutation(0.10, 0.20, 365)["threshold"] == pytest.approx(0.10 - od.Z_READ * 0.20)
    assert od.refutation(-0.01, 0.2, 365)["years_to_detect"] == math.inf
    with pytest.raises(ValueError):
        od.refutation(0.1, 0.2, 0)


def test_leg_reading_crosses_only_below_threshold_at_binding_reading():
    # n = 92: SE = 0,2/√(92/365) = 0,398366; próg = 0,1 − 2,31·0,398366 = −0,820226 /rok
    thr_daily = -0.820226 / 365
    below = od.leg_reading(LEG, [-0.003] * 92, BIND1)  # −1,095/rok < próg
    above = od.leg_reading(LEG, [-0.002] * 92, BIND1)  # −0,730/rok > próg
    assert -0.003 < thr_daily < -0.002
    assert below["threshold"] == pytest.approx(-0.820226, abs=1e-6)
    assert below["binding"] and below["reading"] == 1
    assert below["crossed"] and below["verdict"] == "próg obalenia PRZEKROCZONY (obalona)"
    assert not above["crossed"]
    assert above["verdict"] == "próg obalenia nieprzekroczony (brak obalenia)"
    assert below["mean"] == pytest.approx(-1.095) and below["total"] == pytest.approx(-0.276)
    assert below["threshold_period"] == pytest.approx(-0.820226 * 92 / 365, abs=1e-6)
    assert below["ci95"] == [pytest.approx(-1.095), pytest.approx(-1.095)]  # sd = 0


def test_leg_ci95_hand_computed():
    # ±0,01 na przemian przez 4 dni: średnia 0, sd (ddof=1) = 0,01·√(4/3) dziennie
    g = od.leg_reading(LEG, [0.01, -0.01, 0.01, -0.01])
    sd_ann = 0.01 * math.sqrt(4 / 3) * math.sqrt(365)
    half = 1.96 * sd_ann / math.sqrt(4 / 365)
    assert g["sd"] == pytest.approx(sd_ann)
    assert g["ci95"] == [pytest.approx(-half), pytest.approx(half)]
    assert od.leg_reading(LEG, [0.01])["ci95"] is None


def test_too_early_is_only_a_preview():
    g = od.leg_reading(LEG, [-0.05] * 89, EARLY)
    assert not g["binding"] and g["label"] == "ZA WCZEŚNIE — tylko podgląd"
    assert g["crossed"] and g["verdict"] == "podgląd: średnia poniżej progu (nie wiąże)"
    assert "obalona" not in g["verdict"]


@pytest.mark.parametrize(
    "as_of, last, bound_at, binding, reading, label",
    [
        (None, "2026-10-01", None, False, 0, "ZA WCZEŚNIE"),
        (None, "2026-12-24", None, False, 0, "podgląd bez --as-of"),  # bez --as-of nie wiąże
        ("2026-12-23", "2026-12-23", None, False, 0, "ZA WCZEŚNIE"),  # dzień przed planem
        ("2026-12-24", "2026-12-24", None, True, 1, "odczyt wiążący 1 z 3"),
        ("2026-12-24", "2026-12-23", None, False, 0, "NIE WIĄŻE — migawka kończy się"),
        ("2026-12-25", "2026-12-25", None, True, 1, "odczyt wiążący 1 z 3 — zapas"),
        ("2026-12-25", "2026-12-25", "2026-12-24", False, 0, "NIE WIĄŻE — odczyt 1 odbył"),
        ("2026-12-31", "2026-12-31", None, True, 1, "odczyt wiążący 1 z 3 — zapas"),  # plan + 7
        ("2027-01-01", "2027-01-01", None, False, 0, "podgląd między odczytami"),
        ("2027-03-23", "2027-03-23", None, False, 0, "podgląd między odczytami"),
        ("2027-03-24", "2027-03-24", None, True, 2, "odczyt wiążący 2 z 3"),
        ("2027-09-23", "2027-09-23", None, True, 3, "odczyt wiążący 3 z 3"),
        ("2027-09-30", "2027-09-30", None, True, 3, "odczyt wiążący 3 z 3 — zapas"),
        ("2027-10-01", "2027-10-01", None, False, 0, "po planie 3 odczytów"),
    ],
)
def test_reading_status_is_calendar_based(as_of, last, bound_at, binding, reading, label):
    s = od.reading_status(as_of and D(as_of), last, bound_at)
    assert (s["binding"], s["reading"]) == (binding, reading)
    assert s["label"].startswith(label), s["label"]
    assert s["days"] == (D(as_of or last) - D("2026-09-24")).days + 1


def test_status_is_shared_by_legs_with_missing_values_and_late_start():
    """Uwaga z przeglądu: X1 (start dzień później) i noga z brakami wiążą razem z R1."""
    ts1 = od.leg_reading(LEG, [0.0003] * 87 + [""] * 5, BIND1)  # 92 dni, 5 braków
    x1 = od.leg_reading(LEG, [0.0003] * 89, BIND1)  # X1 z 2 brakami ponad start
    for g in (ts1, x1):
        assert g["binding"] and g["reading"] == 1 and g["label"] == "odczyt wiążący 1 z 3"
        assert g["verdict"].startswith("próg obalenia")
    assert (ts1["n"], ts1["missing"]) == (87, 5)
    assert ts1["se"] == pytest.approx(0.20 / math.sqrt(87 / 365))  # SE z n ważnych wartości


def test_first_reading_date_is_christmas_eve_result():
    assert [d.isoformat() for d in od.PLAN_DATES] == ["2026-12-24", "2027-03-24", "2027-09-23"]
    assert sd.READING == "2026-12-25"


def test_leg_with_missing_values_counts_them_and_ignores_them():
    vals = ["0.01", "", None, "nan", "inf", "abc", "-0.01", 0.02]
    g = od.leg_reading(LEG, vals)
    assert (g["n"], g["missing"]) == (3, 5)
    assert g["mean"] == pytest.approx(0.02 / 3 * 365)
    empty = od.leg_reading(LEG, ["", "nan"])
    assert (empty["n"], empty["missing"], empty["verdict"]) == (0, 2, "brak danych")


@settings(max_examples=100, deadline=None)
@given(
    mu=st.floats(-0.5, 1.0),
    sigma=st.floats(0.01, 1.0),
    n=st.integers(1, 2000),
    daily=st.floats(-0.05, 0.05),
)
def test_threshold_properties(mu, sigma, n, daily):
    """Próg rośnie z n ku μ; przekroczenie ⇔ średnia < próg."""
    a, b = od.refutation(mu, sigma, n), od.refutation(mu, sigma, n + 1)
    assert a["threshold"] < b["threshold"] < mu
    g = od.leg_reading(od.Leg("T", "t", "f", "c", mu, sigma, "s"), [daily] * n)
    assert g["crossed"] == (daily * 365 < g["threshold"])


# ------------------------------------------------------------------ kryterium 4b


def _alternating(vol: float, n: int = 92) -> list[float]:
    """±a na przemian, sd (ddof=1) dobrane tak, by zmienność roczna = vol."""
    a = vol / math.sqrt(365) / math.sqrt(n / (n - 1))
    return [a if i % 2 == 0 else -a for i in range(n)]


@pytest.mark.parametrize(
    "vol, ok",
    [(0.13, True), (0.31, True), (0.1299, False), (0.3101, False), (0.20, True)],
)
def test_vol_band_edges_inclusive(vol, ok):
    r = od.vol_band(_alternating(vol))
    assert r["vol"] == pytest.approx(vol, rel=1e-9)
    assert r["ok"] is ok and r["n"] == 92


def test_vol_band_too_few_days():
    assert od.vol_band(["0.01"])["ok"] is None and od.vol_band([])["vol"] is None


@settings(max_examples=60, deadline=None)
@given(
    xs=st.lists(st.floats(-0.2, 0.2), min_size=2, max_size=60),
    c=st.floats(0.1, 10.0),
)
def test_vol_band_scales_with_returns(xs, c):
    a, b = od.vol_band(xs), od.vol_band([c * x for x in xs])
    assert b["vol"] == pytest.approx(c * a["vol"], rel=1e-9, abs=1e-12)


# ------------------------------------------------------------------ symulacja z


def test_simulate_z_matches_exact_value_and_is_reproducible():
    z = od.simulate_z(n_sim=400_000, seed=7)
    # dokładna całka normalna 3-wymiarowa (scipy) = 2,3113; błąd kwantyla przy 4e5 ≈ 0,011
    assert z == pytest.approx(2.3113, abs=0.03)
    assert od.simulate_z(n_sim=50_000, seed=7) == od.simulate_z(n_sim=50_000, seed=7, batch=7_000)
    assert round(z, 2) == pytest.approx(od.Z_READ, abs=0.03)


def test_simulate_z_single_reading_is_normal_quantile_and_z_between_bounds():
    assert od.simulate_z(days=(92,), n_sim=400_000, seed=1) == pytest.approx(1.96, abs=0.02)
    # z między jednym odczytem (1,96) a Bonferronim bez korelacji (2,394)
    assert 1.96 < od.Z_READ < 2.394
    with pytest.raises(ValueError):
        od.simulate_z(days=(182, 92))


def test_simulate_z_exact_second_way():
    stats = pytest.importorskip("scipy.stats")
    d = od.READ_DAYS
    cov = [[math.sqrt(min(a, b) / max(a, b)) for b in d] for a in d]
    mvn = stats.multivariate_normal(mean=[0.0] * 3, cov=cov)
    # łączna szansa fałszywego obalenia przy Z_READ ≈ 2,5 %; przy 1,96 ≈ 5,7 % (docs/rag/11)
    assert 1 - mvn.cdf([od.Z_READ] * 3) == pytest.approx(od.ALPHA, abs=0.0005)
    assert 1 - mvn.cdf([1.96] * 3) == pytest.approx(0.0567, abs=0.001)


# ------------------------------------------------------------------ kryteria 1–4


def _crit(**kw) -> dict:
    c = {
        "completeness": {"days": 100, "covered": 95, "missing": []},
        "timeliness": {"days": 100, "late": ["x"] * 5},
        "consistency": {"events": 2, "after_first_result": 0},
        "margin": {"median": 0.23, "min": 0.1, "max": 0.4, "n": 100},
        "k_max": {"trend": 2.0, "coinbase": 1.2, "cap": 2.0},
    }
    for path, v in kw.items():
        a, b = path.split("__")
        c[a][b] = v
    return {"criteria": c}


def test_mechanics_thresholds_at_edges():
    m = od.mechanics(_crit())
    assert all(m[k]["ok"] for k in m)
    assert m["1_kompletnosc"]["share"] == 0.95 and m["3_terminowosc"]["share"] == 0.95


@pytest.mark.parametrize(
    "kw, key",
    [
        ({"completeness__covered": 94}, "1_kompletnosc"),
        ({"consistency__after_first_result": 1}, "2_spojnosc"),
        ({"timeliness__late": ["x"] * 6}, "3_terminowosc"),
        ({"margin__median": 0.351}, "4_zgodnosc_sz1"),
        ({"margin__median": 0.149}, "4_zgodnosc_sz1"),
        ({"margin__median": None}, "4_zgodnosc_sz1"),
        ({"k_max__trend": 2.01}, "4_zgodnosc_sz1"),
        ({"k_max__coinbase": None}, "4_zgodnosc_sz1"),
        ({"completeness__days": 0}, "1_kompletnosc"),
    ],
)
def test_mechanics_names_failing_criterion(kw, key):
    m = od.mechanics(_crit(**kw))
    assert [k for k in m if not m[k]["ok"]] == [key]


# ------------------------------------------------------------------ odczyt z repo git


START = date(2026, 9, 24)


def _rt(i: int) -> float:  # trend: +0,004 co trzeci dzień, inaczej −0,001
    return 0.004 if i % 3 == 0 else -0.001


def _rc(i: int) -> float:  # premia: −0,002 w dni parzyste, +0,003 w nieparzyste
    return -0.002 if i % 2 == 0 else 0.003


def _rp(i: int) -> float:  # portfel: +0,0005 / −0,00025 na przemian
    return 0.0005 if i % 2 == 0 else -0.00025


def _rx(i: int) -> float:  # X1: +0,002 co czwarty dzień, inaczej −0,0005
    return 0.002 if i % 4 == 0 else -0.0005


def _journal(n_days: int, x1: bool = True, blanks: tuple[int, ...] = ()) -> dict[str, str]:
    """Dziennik n dni wyniku od 24.09: sygnały od 23.09, log przebiegu każdego dnia.

    Kolumny nóg są od siebie niezależne (różne wzory), żeby test widział pomyloną kolumnę;
    `blanks` — dni (indeksy) z pustym r_trend.
    """
    days = [START + timedelta(days=i) for i in range(n_days)]
    asofs = [START - timedelta(days=1)] + days[:-1] + [days[-1]]
    res = ["date,r_trend,r_coinbase,k_trend,k_coinbase,r_port,equity,drawdown"]
    xr = ["date,r_x1,equity,drawdown"]
    for i, d in enumerate(days):
        rt = "" if i in blanks else _rt(i)
        res.append(f"{d},{rt},{_rc(i)},1.5,0.5,{_rp(i)},1.0,0.0")
        if d > START:
            xr.append(f"{d},{_rx(i)},1.0,0.0")
    sig = ["as_of,component,symbol,exposure,margin,k,today"]
    log = []
    for a in sorted(set(asofs)):
        sig.append(f"{a},trend,BTCUSDT,0.2,0.1,1.5,True")
        sig.append(f"{a},coinbase,BTCUSDT,0.3,0.12,0.5,True")
        ts = f"{a + timedelta(days=1)}T02:30:00+00:00"
        res_n = 0 if a < START else 1
        log.append(
            f"{ts} | as_of {a} | binance {a} | premia {a} | sygnały +2 | wyniki +{res_n} | "
            f"kapitał 1.0 | obsunięcie 0.0% | OK | historia zmieniona: 0"
        )
    files = {
        "wyniki.csv": "\n".join(res) + "\n",
        "sygnaly.csv": "\n".join(sig) + "\n",
        "przebiegi.log": "\n".join(log) + "\n",
    }
    if x1:
        files["x1_wyniki.csv"] = "\n".join(xr) + "\n"
    return files


def _now(n_days: int) -> datetime:
    last = START + timedelta(days=n_days - 1)
    return datetime.combine(last + timedelta(days=1), datetime.min.time(), timezone.utc).replace(
        hour=6, minute=30
    )


def _repo_at(tmp_path: Path, commits: list[tuple[str, int]], **kw) -> Path:
    """Repo z commitami „Dziennik: przebieg <data>” — każdy z dziennikiem `_journal(n)`."""
    (day0, n0), *rest = commits
    repo = _repo(tmp_path, _journal(n0, **kw))
    _git(repo, "commit", "-q", "--amend", "-m", f"Dziennik: przebieg {day0} (host1)")
    for day, n in rest:
        for name, body in _journal(n, **kw).items():
            (repo / "dziennik" / name).write_text(body, encoding="utf-8")
        _git(repo, "commit", "-q", "-am", f"Dziennik: przebieg {day} (host1)")
    _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
    return repo


@needs_git
def test_reading_on_first_planned_day_is_binding(tmp_path):
    blanks = (10, 20, 30, 40, 50)  # 5 braków r_trend (30 — dzień „+0,004”, reszta „−0,001”)
    repo = _repo_at(tmp_path, [("2026-12-25", 92)], blanks=blanks)
    rep = od.reading(str(repo), as_of=date(2026, 12, 24))
    assert rep["window"] == {"first": "2026-09-24", "last": "2026-12-24", "n": 92, "days": 92}
    assert rep["status"]["binding"] and rep["status"]["reading"] == 1 and rep["warnings"] == []
    assert all(v["ok"] for v in rep["mechanics"].values()), rep["mechanics"]
    assert rep["mechanics"]["1_kompletnosc"]["days"] == 93  # as_of 23.09 → 24.12
    assert rep["mechanics"]["4_zgodnosc_sz1"]["margin"]["median"] == pytest.approx(0.22)
    legs = {g["key"]: g for g in rep["legs"]}
    assert list(legs) == ["TS1", "CP1", "R1", "X1"]
    # ręcznie, dni i = 0…91: trend 31 dni „+0,004” i 61 „−0,001” minus braki (1 „+”, 4 „−”)
    exp = {
        "TS1": (87, 30 * 0.004 - 57 * 0.001),
        "CP1": (92, 46 * -0.002 + 46 * 0.003),
        "R1": (92, 46 * 0.0005 - 46 * 0.00025),
        "X1": (91, 22 * 0.002 - 69 * 0.0005),  # i = 1…91: 22 dni podzielnych przez 4
    }
    for key, (n, total) in exp.items():
        g = legs[key]
        assert g["n"] == n and g["binding"] and g["reading"] == 1, key
        assert g["total"] == pytest.approx(total), key
        assert g["mean"] == pytest.approx(total / n * 365), key
    assert legs["TS1"]["missing"] == 5 and legs["TS1"]["column"] == "r_trend"
    assert legs["R1"]["verdict"] == "próg obalenia nieprzekroczony (brak obalenia)"
    r_port = [_rp(i) for i in range(92)]
    assert rep["vol_band"]["vol"] == pytest.approx(statistics.stdev(r_port) * math.sqrt(365))
    assert rep["vol_band"]["binding"] and rep["vol_band"]["ok"] is False  # ~0,7 %/rok < 13 %
    txt = od.render(rep)
    assert "STATUS: odczyt wiążący 1 z 3" in txt and "Brak obalenia ≠ potwierdzenie" in txt
    assert "ZA WCZEŚNIE" not in txt and "UWAGA" not in txt and "przedział 95 %" in txt


@needs_git
def test_preview_without_as_of_never_binds_and_warns_when_stale(tmp_path):
    repo = _repo_at(tmp_path, [("2026-12-25", 92)])
    fresh = od.reading(str(repo), now=datetime(2026, 12, 27, 6, 30, tzinfo=timezone.utc))
    assert not fresh["status"]["binding"] and fresh["warnings"] == []
    assert fresh["status"]["label"].startswith("podgląd bez --as-of")
    assert not any(g["binding"] for g in fresh["legs"]) and not fresh["vol_band"]["binding"]
    stale = od.reading(str(repo), now=datetime(2026, 12, 28, 6, 30, tzinfo=timezone.utc))
    assert stale["warnings"] == [
        "dziennik starszy niż 2 dni (ostatni przebieg 2026-12-25) — zrób git fetch"
    ]
    assert "UWAGA: dziennik starszy niż 2 dni" in od.render(stale)


@needs_git
def test_vol_band_binds_only_at_first_reading(tmp_path):
    repo = _repo_at(tmp_path, [("2027-03-25", 182)])
    rep = od.reading(str(repo), as_of=date(2027, 3, 24))
    assert rep["status"]["binding"] and rep["status"]["reading"] == 2
    assert rep["window"]["days"] == 182 and rep["vol_band"]["n"] == 182
    assert not rep["vol_band"]["binding"]
    assert "[tylko opis: pasmo zapisane dla odczytu 1" in od.render(rep)


@needs_git
def test_reading_short_journal_says_too_early_and_skips_absent_x1(tmp_path):
    repo = _repo(tmp_path, _journal(10, x1=False))
    rep = od.reading(str(repo), now=_now(10))
    assert [g["key"] for g in rep["legs"]] == ["TS1", "CP1", "R1"]
    assert not rep["status"]["binding"] and not rep["vol_band"]["binding"]
    txt = od.render(rep)
    assert "STATUS: ZA WCZEŚNIE — tylko podgląd" in txt and "X1" not in txt.split("Kryterium 5")[1]
    assert "obalona" not in txt


@needs_git
def test_as_of_reads_journal_snapshot(tmp_path):
    # commit „12-25” ma już wynik za 12-25 (obcinany), „12-26” leży za granicą as_of + 1
    repo = _repo_at(tmp_path, [("2026-12-25", 93), ("2026-12-26", 94), ("2026-12-28", 96)])
    shas = sd.git(str(repo), "log", "--format=%H", "origin/master").split()[::-1]
    rep = od.reading(str(repo), as_of=date(2026, 12, 24))
    assert rep["ref"] == shas[0] and rep["as_of"] == "2026-12-24"
    assert rep["window"]["n"] == 92 and rep["window"]["last"] == "2026-12-24"  # obcięte
    # zegar odczytu = as_of + 1 dzień (nie bieżąca data): as_of 23.09 → 24.12 = 93 dni
    assert rep["mechanics"]["1_kompletnosc"]["days"] == 93
    assert rep["mechanics"]["1_kompletnosc"]["share"] == 1.0
    assert rep["status"]["binding"] and rep["warnings"] == []
    assert sd.REF == "origin/master"  # ref przywrócony
    assert od.reading(str(repo))["window"]["n"] == 96
    # 12-25: odczyt 1 już się odbył przy 12-24 → ten wydruk nie wiąże
    later = od.reading(str(repo), as_of=date(2026, 12, 25))
    assert later["ref"] == shas[1] and not later["status"]["binding"]
    assert later["status"]["label"].startswith("NIE WIĄŻE — odczyt 1 odbył się przy --as-of 2026")
    with pytest.raises(ValueError, match="brak commita dziennika"):
        od.snapshot_ref(str(repo), date(2026, 12, 20))


@needs_git
def test_as_of_fallback_when_plan_snapshot_is_incomplete(tmp_path):
    # przebieg 25.12 nie dopisał wyniku za 24.12; pierwsza pełna migawka — 26.12 (wynik za 25.12)
    repo = _repo_at(tmp_path, [("2026-12-25", 91), ("2026-12-26", 93)])
    plan = od.reading(str(repo), as_of=date(2026, 12, 24))
    assert not plan["status"]["binding"] and plan["window"]["last"] == "2026-12-23"
    assert plan["status"]["label"].startswith("NIE WIĄŻE — migawka kończy się na 2026-12-23")
    assert plan["warnings"] == ["migawka kończy się na dniu 2026-12-23, a nie na 2026-12-24"]
    fb = od.reading(str(repo), as_of=date(2026, 12, 25))
    assert fb["status"]["binding"] and fb["status"]["reading"] == 1
    assert fb["status"]["planned_as_of"] == "2026-12-24" and fb["window"]["days"] == 93
    assert all(g["binding"] for g in fb["legs"])
    assert od.first_full_snapshot(str(repo), date(2026, 12, 24), date(2026, 12, 26)) == (
        "2026-12-25"
    )
    # migawka starsza niż as_of + 1 (brak commita „12-28”) → ostrzeżenie
    old = od.reading(str(repo), as_of=date(2026, 12, 27))
    assert "migawka z przebiegu 2026-12-26, a nie 2026-12-28" in old["warnings"][0]


@needs_git
def test_as_of_before_r1_start_has_no_false_warning(tmp_path):
    repo = _repo_at(tmp_path, [("2026-09-24", 1)])  # wynik za 24.09 obcięty przez --as-of 23.09
    rep = od.reading(str(repo), as_of=date(2026, 9, 23))
    assert rep["window"]["last"] is None and rep["window"]["days"] == 0
    assert rep["status"]["label"] == "ZA WCZEŚNIE — tylko podgląd" and rep["warnings"] == []


@needs_git
def test_main_text_json_and_errors(tmp_path, capsys):
    repo = str(_repo(tmp_path, FILES))
    assert od.main(["--repo", repo]) == 0
    out = capsys.readouterr().out
    assert "STATUS: ZA WCZEŚNIE — tylko podgląd" in out and "UWAGA: ZA WCZEŚNIE" in out
    assert od.main(["--repo", repo, "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["status"]["binding"] is False and rep["plan"]["z"] == od.Z_READ
    assert od.main(["--repo", repo, "--as-of", "2026-01-01"]) == 1
    assert "BŁĄD: ValueError" in capsys.readouterr().err
    norepo = _repo(tmp_path / "b", FILES, ref=False)
    assert od.main(["--repo", str(norepo)]) == 1


# ------------------------------------------------------------------ dodatki opisowe (2026-12-10)
# (A) dzień startu pokazany osobno; (B) k ogłoszone na jutro a k użyte w wyniku. Dane sztuczne.

SIG_HEAD = "as_of,component,phase,formed,today,symbol,sign,weight,k,exposure,margin"
TREND_ROWS = 3  # wiersze trendu jednego dnia ogłoszenia (fazy) — wszystkie niosą to samo k
K_ZERO = {"equal": 0, "different": 0, "no_announcement": 0, "inconsistent": 0, "unreadable": 0}
# klucze odczytu sprzed dodatków — żaden nie może zależeć od dodatków
CORE = (
    "v",
    "as_of",
    "window",
    "status",
    "warnings",
    "plan",
    "runs",
    "log_unparsed",
    "mechanics",
    "vol_band",
    "legs",
    "carry",
)
ADDED = ("start_day", "k_announced_vs_used")


def _kt(i: int) -> float:  # k trendu dnia wyniku i; 1/9 nie ma skończonego zapisu dziesiętnego
    return 1.0 + (i % 7) / 9


def _kc(i: int) -> float:  # k premii dnia wyniku i
    return 0.3 + (i % 5) / 11


K_OF = {"trend": _kt, "coinbase": _kc}


def _day(i: int) -> str:
    return (START + timedelta(days=i)).isoformat()


def _journal_k(
    n_days: int, used: dict | None = None, announced: dict | None = None, skip=(), first_row=None
) -> dict[str, str]:
    """Dziennik jak `_journal` (te same zwroty, log i X1), ale k jest inne każdego dnia i zapisane
    pełną liczbą (`repr`, tak jak `to_csv` bez `float_format`), a ogłoszenia mają układ kolumn
    nocnego przebiegu: TREND_ROWS wierszy trendu i 1 wiersz premii na dzień.

    Ogłoszenie z dnia D niesie k dnia wyniku D + 1; i = indeks dnia wyniku (0 = 24.09).
    `used` {(i, kolumna): tekst} — podmienia k zapisane w wyniku dnia i;
    `announced` {(i, składowa, nr wiersza): tekst} — podmienia k w jednym wierszu ogłoszenia
    NA dzień i;
    `skip` {(i, składowa)} — ogłoszenia tej składowej na dzień i nie ma;
    `first_row` (r_trend, r_coinbase, r_port) — inne zwroty dnia startu.
    """
    used, announced = used or {}, announced or {}
    res = ["date,r_trend,r_coinbase,k_trend,k_coinbase,r_port,equity,drawdown"]
    for i in range(n_days):
        rt, rc, rp = first_row if (i == 0 and first_row) else (_rt(i), _rc(i), _rp(i))
        kt = used.get((i, "k_trend"), repr(_kt(i)))
        kc = used.get((i, "k_coinbase"), repr(_kc(i)))
        res.append(f"{_day(i)},{rt},{rc},{kt},{kc},{rp},1.0,0.0")
    sig = [SIG_HEAD]
    for i in range(n_days + 1):  # ogłoszenia z dni 23.09 … ostatni dzień wyniku
        a = _day(i - 1)
        rows = [
            ("trend", j, f"SYN{j}USDT", 0.2 / TREND_ROWS, 0.1 / TREND_ROWS)
            for j in range(TREND_ROWS)
        ]
        rows.append(("coinbase", 0, "SYNBUSDT", 0.3, 0.12))
        for comp, j, sym, exposure, margin in rows:
            if (i, comp) in skip:
                continue
            k = announced.get((i, comp, j), repr(K_OF[comp](i)))
            sig.append(f"{a},{comp},{j},{a},True,{sym},1,0.1,{k},{exposure},{margin}")
    return {
        **_journal(n_days),
        "wyniki.csv": "\n".join(res) + "\n",
        "sygnaly.csv": "\n".join(sig) + "\n",
    }


def _repo_k(tmp_path: Path, n_days: int, **kw) -> str:
    """Repo z dziennikiem `_journal_k` i commitem „Dziennik: przebieg <dzień po ostatnim wyniku>”."""
    repo = _repo(tmp_path, _journal_k(n_days, **kw))
    _git(repo, "commit", "-q", "--amend", "-m", f"Dziennik: przebieg {_day(n_days)} (host1)")
    _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
    return str(repo)


def _csv(text: str) -> list[dict]:
    """Wiersze pliku CSV tak, jak czyta je skrypt odczytu (teksty, bez zamiany na liczby)."""
    return list(csv.DictReader(io.StringIO(text)))


def _sig(day: str, comp: str, k, rows: int = 1) -> list[dict]:
    return [{"as_of": day, "component": comp, "k": k} for _ in range(rows)]


def _res(day: str, kt, kc) -> dict:
    return {"date": day, "k_trend": kt, "k_coinbase": kc}


def _where(i: int, comp: str) -> dict:
    """Wskazanie pary w raporcie: dzień wyniku i, dzień ogłoszenia i − 1, składowa i jej kolumna."""
    column = {"trend": "k_trend", "coinbase": "k_coinbase"}[comp]
    return {"date": _day(i), "as_of": _day(i - 1), "component": comp, "column": column}


@needs_git
def test_k_check_agrees_on_consistent_journal(tmp_path):
    rep = od.reading(_repo_k(tmp_path, 30), now=_now(30))
    chk = rep["k_announced_vs_used"]
    assert chk["pairs"] == 60 and chk["counts"] == {**K_ZERO, "equal": 60}
    assert chk["columns"] == {"trend": "k_trend", "coinbase": "k_coinbase"}
    assert chk["different"] == [] and chk["no_announcement"] == [] and chk["unreadable"] == []
    assert chk["inconsistent_announcements"] == [] and chk["max_abs_diff"] is None
    # opis, nie kryterium: blok nie ma pola werdyktu ani statusu
    assert not {"ok", "status", "verdict", "crossed", "binding"} & set(chk)
    txt = od.render(rep)
    assert "Mnożnik k — wynik opisowo, bez werdyktu i bez progu" in txt
    assert "porównań 60 (wiersz wyniku × składowa): zgodne 60, różnica 0, brak ogłoszenia 0" in txt
    assert "różnica — " not in txt and "brak ogłoszenia — " not in txt
    # dziennik ze stałym k (układ kolumn starszych testów) — też pełna zgodność
    const = od.reading(str(_repo(tmp_path / "b", _journal(10))), now=_now(10))
    assert const["k_announced_vs_used"]["counts"] == {**K_ZERO, "equal": 20}


@needs_git
def test_k_gap_names_day_and_component(tmp_path):
    """Luka: k w wyniku dnia inne niż ogłoszone dzień wcześniej → raport wskazuje dzień i składową."""
    ulp = math.nextafter(_kt(5), 2.0)  # najmniejsza możliwa zmiana liczby
    used = {
        (17, "k_coinbase"): repr(_kc(17) + 0.125),
        (5, "k_trend"): repr(ulp),
        (3, "k_trend"): "1.50",  # inny tekst, ta sama liczba co „1.5” i „1.500” w ogłoszeniu
    }
    announced = {(3, "trend", 0): "1.5", (3, "trend", 1): "1.5", (3, "trend", 2): "1.500"}
    rep = od.reading(_repo_k(tmp_path, 30, used=used, announced=announced), now=_now(30))
    chk = rep["k_announced_vs_used"]
    assert chk["counts"] == {**K_ZERO, "equal": 58, "different": 2}
    tiny, gap = chk["different"]  # w kolejności dni wyniku
    assert tiny == {**_where(5, "trend"), "announced": _kt(5), "used": ulp, "diff": ulp - _kt(5)}
    assert 0 < tiny["diff"] < 1e-15
    assert (gap["date"], gap["as_of"]) == ("2026-10-11", "2026-10-10")
    assert (gap["component"], gap["column"]) == ("coinbase", "k_coinbase")
    assert gap["announced"] == _kc(17) and gap["used"] == _kc(17) + 0.125
    assert gap["diff"] == pytest.approx(0.125) and chk["max_abs_diff"] == pytest.approx(0.125)
    txt = od.render(rep)
    assert "zgodne 58, różnica 2, brak ogłoszenia 0" in txt
    assert (
        f"różnica — 2026-10-11 coinbase (k_coinbase): ogłoszone {_kc(17)!r} (dnia 2026-10-10)"
        in txt
    )
    assert f"różnica — {_day(5)} trend (k_trend)" in txt
    assert "Raport wskazuje dzień i składową; przyczyny nie ocenia." in txt
    # różnica w k nie jest kryterium: mechanika (w tym 2 — spójność) zostaje spełniona
    assert rep["mechanics"]["2_spojnosc"]["ok"]
    assert not any("UWAGA" in ln or "obalona" in ln for ln in od._render_k(chk))


@needs_git
def test_k_manually_changed_old_announcement_is_reported(tmp_path):
    # 01.10: jeden z trzech wierszy trendu → ogłoszenie niespójne; 13.10: jedyny wiersz premii →
    # zwykła różnica; 23.10: ostatni dzień ogłoszeń, wyniku następnego dnia jeszcze nie ma
    announced = {(8, "trend", 1): "1.0625", (20, "coinbase", 0): "0.75", (30, "trend", 0): "1.9"}
    rep = od.reading(_repo_k(tmp_path, 30, announced=announced), now=_now(30))
    chk = rep["k_announced_vs_used"]
    assert chk["counts"] == {**K_ZERO, "equal": 58, "different": 1, "inconsistent": 1}
    assert _where(20, "coinbase")["date"] == "2026-10-14"
    assert chk["different"] == [
        {**_where(20, "coinbase"), "announced": 0.75, "used": _kc(20), "diff": _kc(20) - 0.75}
    ]
    assert chk["inconsistent_announcements"] == [
        {
            "as_of": "2026-10-01",
            "component": "trend",
            "column": "k_trend",
            "values": [{"k": 1.0625, "rows": 1}, {"k": _kt(8), "rows": 2}],
            "result_day": "2026-10-02",
            "has_result": True,
        },
        {
            "as_of": "2026-10-23",
            "component": "trend",
            "column": "k_trend",
            "values": [{"k": _kt(30), "rows": 2}, {"k": 1.9, "rows": 1}],
            "result_day": "2026-10-24",
            "has_result": False,
        },
    ]
    txt = od.render(rep)
    assert "różnica 1, brak ogłoszenia 0, ogłoszenie niespójne 1, nieczytelne 0" in txt
    assert (
        f"ogłoszenie niespójne — 2026-10-01 trend: k 1.0625 w 1 wierszu, k {_kt(8)!r} w 2 wierszach"
        in txt
    )
    assert "k wyniku dnia 2026-10-02 bez porównania" in txt
    assert "ogłoszenie niespójne — 2026-10-23 trend" in txt and "nie ma w migawce" in txt
    assert "różnica — 2026-10-14 coinbase (k_coinbase): ogłoszone 0.75 (dnia 2026-10-13)" in txt


@needs_git
def test_k_day_without_announcement_is_not_a_difference(tmp_path):
    skip = {(0, "coinbase"), (12, "trend"), (12, "coinbase")}
    rep = od.reading(_repo_k(tmp_path, 30, skip=skip), now=_now(30))
    chk = rep["k_announced_vs_used"]
    assert chk["counts"] == {**K_ZERO, "equal": 57, "no_announcement": 3}
    assert chk["different"] == [] and chk["max_abs_diff"] is None
    assert _where(0, "coinbase") == {
        "date": "2026-09-24",
        "as_of": "2026-09-23",
        "component": "coinbase",
        "column": "k_coinbase",
    }
    assert chk["no_announcement"] == [
        _where(0, "coinbase"),
        _where(12, "trend"),
        _where(12, "coinbase"),
    ]
    txt = od.render(rep)
    assert "różnica 0, brak ogłoszenia 3" in txt and "różnica — " not in txt
    assert (
        "brak ogłoszenia — 2026-10-06 trend (k_trend): brak wierszy tej składowej z dnia 2026-10-05"
        in txt
    )
    assert not any("niezgodn" in ln for ln in od._render_k(chk))


def test_k_check_pure_edge_cases():
    """Czysta funkcja: wartości nieczytelne, obcięcie `as_of`, składowe spoza R1, długie listy."""
    signals = (
        _sig("2026-09-23", "trend", "1.25", rows=2)
        + _sig("2026-09-23", "coinbase", "nan")  # ogłoszone k nie jest liczbą
        + _sig("2026-09-23", "x1", "9.0")  # składowa spoza R1 — pomijana
        + _sig("2026-09-24", "trend", "1.25")
        + _sig("2026-09-24", "coinbase", "0.5")
        + _sig("2026-09-25", "trend", "1.0")
        + _sig("2026-09-25", "trend", "inf")  # nieczytelne k w jednym wierszu → niespójne
    )
    results = [
        _res("2026-09-24", "1.25", "0.5"),
        _res("2026-09-25", "", "0.5"),  # użyte k puste
        _res("nie-data", "1.0", "0.5"),
    ]
    chk = od.k_announced_vs_used(signals, results)
    assert chk["pairs"] == 6 and sum(chk["counts"].values()) == 6
    assert chk["counts"] == {**K_ZERO, "equal": 2, "unreadable": 4}
    assert [(d["date"], d["component"], d["what"]) for d in chk["unreadable"]] == [
        ("2026-09-24", "coinbase", "k ogłoszone nie jest liczbą"),
        ("2026-09-25", "trend", "k użyte nie jest liczbą"),
        ("nie-data", "trend", "data wyniku nie jest datą"),
        ("nie-data", "coinbase", "data wyniku nie jest datą"),
    ]
    assert [
        (d["as_of"], d["values"], d["has_result"]) for d in chk["inconsistent_announcements"]
    ] == [("2026-09-25", [{"k": 1.0, "rows": 1}, {"k": None, "rows": 1}], False)]
    # `as_of` obcina ogłoszenia tak jak wyniki: dzień 25.09 znika z opisu
    cut = od.k_announced_vs_used(signals, results[:1], as_of=date(2026, 9, 24))
    assert cut["inconsistent_announcements"] == [] and cut["pairs"] == 2
    # pusty dziennik i brak pliku ogłoszeń — bez błędu
    assert od.k_announced_vs_used([], [])["counts"] == K_ZERO
    none = od.k_announced_vs_used([], results[:1])
    assert none["counts"] == {**K_ZERO, "no_announcement": 2} and none["different"] == []
    lines = od._render_k(chk)
    assert "  nieczytelne — nie-data trend (k_trend): data wyniku nie jest datą" in lines
    assert (
        "  ogłoszenie niespójne — 2026-09-25 trend: k 1.0 w 1 wierszu, k nieczytelne w 1 wierszu"
        " — wyniku następnego dnia nie ma w migawce"
    ) in lines
    # długa lista: wydruk pokazuje pierwsze K_SHOWN pozycji, resztę zostawia w --json
    many = od.k_announced_vs_used([], [_res(_day(i), "1.0", "0.5") for i in range(od.K_SHOWN)])
    assert f"    … jeszcze {od.K_SHOWN} (pełna lista: --json)" in od._render_k(many)


@settings(max_examples=100, deadline=None)
@given(
    ks=st.lists(
        st.tuples(
            st.floats(0.0, 2.0, allow_nan=False),
            st.floats(0.0, 2.0, allow_nan=False),
            st.integers(1, 4),
        ),
        min_size=1,
        max_size=25,
    ),
    data=st.data(),
)
def test_k_check_properties(ks, data):
    """Zgodne ogłoszenia → same „zgodne”; jedna zmieniona liczba → dokładnie jedna „różnica”
    z tym dniem i tą składową; brak ogłoszenia nigdy nie jest „różnicą”; grupy sumują się do par."""
    signals, results = [], []
    for i, (kt, kc, rows) in enumerate(ks):  # tekst = pełna liczba, jak w plikach dziennika
        signals += _sig(_day(i - 1), "trend", repr(kt), rows) + _sig(
            _day(i - 1), "coinbase", repr(kc)
        )
        results.append(_res(_day(i), repr(kt), repr(kc)))
    pairs = 2 * len(ks)
    ok = od.k_announced_vs_used(signals, results)
    assert ok["counts"] == {**K_ZERO, "equal": pairs} and ok["pairs"] == pairs
    # jedna zmieniona liczba w wyniku
    i = data.draw(st.integers(0, len(ks) - 1))
    comp = data.draw(st.sampled_from(sorted(od.K_COLUMNS)))
    old = ks[i][0] if comp == "trend" else ks[i][1]
    new = data.draw(st.floats(0.0, 2.0, allow_nan=False).filter(lambda x: x != old))
    broken = [dict(r) for r in results]
    broken[i][od.K_COLUMNS[comp]] = repr(new)
    bad = od.k_announced_vs_used(signals, broken)
    assert bad["counts"] == {**K_ZERO, "equal": pairs - 1, "different": 1}
    (d,) = bad["different"]
    assert (d["date"], d["as_of"], d["component"]) == (_day(i), _day(i - 1), comp)
    assert d["announced"] == old and d["used"] == new and bad["max_abs_diff"] == abs(new - old)
    # usunięte ogłoszenia jednego dnia → „brak ogłoszenia”, nigdy „różnica”
    gone = [r for r in signals if r["as_of"] != _day(i - 1)]
    miss = od.k_announced_vs_used(gone, results)
    assert miss["counts"] == {**K_ZERO, "equal": pairs - 2, "no_announcement": 2}
    assert {d["date"] for d in miss["no_announcement"]} == {_day(i)}
    assert sum(miss["counts"].values()) == sum(bad["counts"].values()) == pairs


def test_k_write_format_keeps_full_number(tmp_path):
    """Porównanie k jest dokładne, bo dziennik zapisuje pełną liczbę. Test przepuszcza liczby przez
    TEN SAM zapis co nocny przebieg (`live_journal.append_rows`, katalog tymczasowy) i czyta je tak
    jak skrypt odczytu (`csv.DictReader`): gdyby zapis zaczął zaokrąglać, ten test padnie."""
    from backtest import live_journal as lj

    ks = [0.1 + 0.2, 1 / 3, 1.5000000000000002, 2.0, 5e-324, 1.2345678901234567]
    days = [_day(i) for i in range(len(ks))]
    sig = pd.DataFrame(
        {
            "as_of": [_day(i - 1) for i in range(len(ks))] * 2,
            "component": ["trend"] * len(ks) + ["coinbase"] * len(ks),
            "phase": 0,
            "symbol": "SYN0USDT",
            "sign": 1,
            "weight": 0.1,
            "k": ks + ks[::-1],
        }
    )
    res = pd.DataFrame({"date": days, "k_trend": ks, "k_coinbase": ks[::-1]})
    key = ["as_of", "component", "phase", "symbol"]
    assert lj.append_rows(tmp_path / "sygnaly.csv", sig, key, ["sign", "weight", "k"])[0] == len(
        sig
    )
    assert lj.append_rows(tmp_path / "wyniki.csv", res, ["date"], ["k_trend", "k_coinbase"])[0] == 6
    signals = _csv((tmp_path / "sygnaly.csv").read_text(encoding="utf-8"))
    results = _csv((tmp_path / "wyniki.csv").read_text(encoding="utf-8"))
    assert [float(r["k_trend"]) for r in results] == ks  # liczba wraca bit w bit
    chk = od.k_announced_vs_used(signals, results)
    assert chk["counts"] == {**K_ZERO, "equal": 12}


@needs_git
def test_start_day_block_present_only_with_start_row(tmp_path, capsys):
    repo = str(_repo_at(tmp_path, [("2026-12-25", 92)], blanks=(0,)))  # r_trend dnia startu pusty
    rep = od.reading(repo, as_of=date(2026, 12, 24))
    assert rep["start_day"] == {
        "date": "2026-09-24",
        "values": {
            "r_trend": None,
            "r_coinbase": _rc(0),
            "k_trend": 1.5,
            "k_coinbase": 0.5,
            "r_port": _rp(0),
            "equity": 1.0,
            "drawdown": 0.0,
        },
        "included_in_legs": True,
        "note": od.START_DAY_NOTE,
    }
    txt = od.render(rep)
    assert "Dzień startu 2026-09-24 pokazany osobno — tylko opis; dzień ZOSTAJE w średniej" in txt
    assert "zwroty dnia: trend —, premia Coinbase -0.200 %, portfel R1 +0.050 %" in txt
    assert "mnożniki k: trend 1.5, premia Coinbase 0.5; kapitał 1.000000, obsunięcie 0.000 %" in txt
    assert f"zastrzeżenie (dziennik/README.md, Poprawka 1): {od.START_DAY_NOTE}" in txt
    assert "ZA WCZEŚNIE" not in txt and "UWAGA" not in txt  # blok niczego nie ocenia
    # ten sam blok w --json i w wydruku tekstowym komendy
    assert od.main(["--repo", repo, "--as-of", "2026-12-24", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["start_day"] == rep["start_day"]
    assert od.main(["--repo", repo, "--as-of", "2026-12-24"]) == 0
    assert "Dzień startu 2026-09-24 pokazany osobno" in capsys.readouterr().out
    # bez wiersza dnia startu (wyniki od 25.09): brak bloku, bez błędu; w --json klucz z null
    late = str(_repo(tmp_path / "b", FILES))
    assert od.main(["--repo", late, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "start_day" in out and out["start_day"] is None
    assert od.main(["--repo", late]) == 0
    text = capsys.readouterr().out
    assert "Dzień startu" not in text and od.START_DAY_NOTE not in text
    # pierwszy dzień wyniku bez ogłoszenia z dnia poprzedniego: „brak ogłoszenia”, bez błędu
    assert out["k_announced_vs_used"]["counts"] == {**K_ZERO, "different": 1, "no_announcement": 3}
    assert "brak ogłoszenia — 2026-09-25 trend (k_trend)" in text
    # wiersz dnia startu obcięty przez --as-of sprzed startu: też brak bloku
    one = _repo_at(tmp_path / "c", [("2026-09-24", 1)])
    cut = od.reading(str(one), as_of=date(2026, 9, 23))
    assert cut["start_day"] is None and cut["k_announced_vs_used"]["pairs"] == 0
    assert od.start_day([]) is None and od.start_day([{"date": "2026-09-25"}]) is None


@needs_git
def test_start_day_stays_in_mean_se_and_day_count(tmp_path):
    """Dzień startu jest pokazany osobno, ale NIE wyłączony: liczba dni, średnia i próg każdej nogi
    liczą się ze wszystkich dni (92, nie 91)."""
    first = (0.03, -0.04, 0.05)  # zwroty dnia startu, których nie da się pomylić z resztą
    rep = od.reading(_repo_k(tmp_path, 92, first_row=first), as_of=date(2026, 12, 24))
    assert rep["status"]["binding"] and rep["status"]["reading"] == 1
    assert rep["window"] == {"first": "2026-09-24", "last": "2026-12-24", "n": 92, "days": 92}
    v = rep["start_day"]["values"]
    assert (v["r_trend"], v["r_coinbase"], v["r_port"]) == first
    assert (v["k_trend"], v["k_coinbase"]) == (_kt(0), _kc(0))
    legs = {g["key"]: g for g in rep["legs"]}
    rest = {"TS1": _rt, "CP1": _rc, "R1": _rp}
    for key, x0 in zip(rest, first, strict=True):
        g, leg = legs[key], next(leg for leg in od.LEGS if leg.key == key)
        total = x0 + sum(rest[key](i) for i in range(1, 92))
        assert g["n"] == 92 and g["total"] == pytest.approx(total), key
        assert g["mean"] == pytest.approx(total / 92 * 365), key
        with_start = od.refutation(leg.mu, leg.sigma, 92)
        assert g["threshold"] == pytest.approx(with_start["threshold"]), key
        assert g["se"] == pytest.approx(with_start["se"]), key
        assert g["threshold"] != pytest.approx(od.refutation(leg.mu, leg.sigma, 91)["threshold"])
        assert g["mean"] != pytest.approx(
            (total - x0) / 91 * 365
        ), key  # bez dnia startu byłoby inaczej
    r_port = [first[2]] + [_rp(i) for i in range(1, 92)]
    assert rep["vol_band"]["n"] == 92
    assert rep["vol_band"]["vol"] == pytest.approx(statistics.stdev(r_port) * math.sqrt(365))


@needs_git
def test_descriptive_additions_do_not_touch_legs_window_band_or_status(tmp_path):
    """Regresja: liczba dni, średnia, próg, werdykt i status wiążący każdej nogi, okno, pasmo
    zmienności, kryteria 1–4 i carry nie zależą od k w ogłoszeniach ani od bloku dnia startu."""
    as_of = date(2026, 12, 24)
    base = od.reading(_repo_k(tmp_path / "a", 92), as_of=as_of)
    announced = {
        (8, "trend", 1): "1.0625",  # ogłoszenie niespójne
        (20, "coinbase", 0): "0.75",  # różnica
        (40, "trend", 0): "",  # k puste w jednym wierszu
        (41, "coinbase", 0): "abc",  # k nieczytelne
        **{(60, "trend", j): "1.875" for j in range(TREND_ROWS)},  # różnica w całym dniu
    }
    var = od.reading(_repo_k(tmp_path / "b", 92, announced=announced), as_of=as_of)
    assert base["k_announced_vs_used"]["counts"] == {**K_ZERO, "equal": 184}
    assert var["k_announced_vs_used"]["counts"] == {
        "equal": 179,
        "different": 2,
        "no_announcement": 0,
        "inconsistent": 2,
        "unreadable": 1,
    }
    for key in CORE:
        assert var[key] == base[key], key
    assert base["status"]["binding"] and all(g["binding"] for g in base["legs"])
    assert all(v["ok"] for v in var["mechanics"].values())  # kryterium 2 nie widzi różnic k
    # każda noga = leg_reading ze WSZYSTKICH wierszy pliku (z dniem startu), status wspólny
    files = _journal_k(92)
    for g in var["legs"]:
        leg = next(leg for leg in od.LEGS if leg.key == g["key"])
        values = [r[leg.column] for r in _csv(files[leg.file])]
        assert g == od.leg_reading(leg, values, var["status"]), g["key"]
    # wydruk: stary raport + dwa dopisane bloki, nic poza tym
    for rep in (base, var):
        old = od.render({k: v for k, v in rep.items() if k not in ADDED})
        extra = od._render_start_day(rep["start_day"]) + od._render_k(rep["k_announced_vs_used"])
        assert "Dzień startu" not in old and "Mnożnik k" not in old
        assert od.render(rep).replace("\n" + "\n".join(extra), "", 1) == old


def test_start_day_note_is_readme_wording():
    """Zastrzeżenie w bloku dnia startu = dosłowne brzmienie dziennik/README.md (Poprawka 1)."""
    text = " ".join((ROOT / "dziennik" / "README.md").read_text(encoding="utf-8").split())
    assert od.START_DAY_NOTE in text
    assert f"{od.START_DAY_NOTE} — w odczycie dzień 24.09 pokazywany osobno" in text
    assert od.R1_START == date(2026, 9, 24) == START


def test_readme_records_descriptive_additions():
    """Wpis o dodatkach opisowych w dziennik/README.md nazywa te same klucze i kolumny co skrypt."""
    text = (ROOT / "dziennik" / "README.md").read_text(encoding="utf-8")
    head = "### Dodatki opisowe w skrypcie odczytu (2026-12-10"
    flat = " ".join(text.split(head, 1)[1].split("\n## ", 1)[0].split())
    for key in ADDED:
        assert f"`{key}`" in flat, key
    for comp, col in od.K_COLUMNS.items():
        assert f"składowa `{comp}` ↔ kolumna `{col}`" in flat, comp
    assert od.START_DAY_NOTE in flat and "To nie jest Poprawka N" in flat
    assert "dzień **zostaje** w średniej" in flat and "bez tolerancji" in flat


# ------------------------------------------------------------------ stałe i dokumentacja


def test_mu_sigma_hand_computed():
    idx = pd.date_range("2021-01-01", periods=4, freq="D", tz="UTC")
    s = mu_sigma(pd.Series([0.01, -0.01, 0.02, float("nan")], index=idx))
    assert s["n"] == 3 and s["mu"] == pytest.approx(0.02 / 3 * 365)
    assert s["sigma"] == pytest.approx(pd.Series([0.01, -0.01, 0.02]).std() * math.sqrt(365))
    assert s["cagr"] == pytest.approx((1.01 * 0.99 * 1.02) ** (365 / 3) - 1)
    with pytest.raises(ValueError):
        mu_sigma(pd.Series([0.01]))


def test_readme_records_the_same_constants():
    """Umowa odczytu w dziennik/README.md i stałe skryptu nie mogą się rozjechać."""
    text = (ROOT / "dziennik" / "README.md").read_text(encoding="utf-8")
    sec = text.split("### Zmiana kryteriów odczytu", 1)[1].split("\n## ", 1)[0]
    fmt = lambda x: f"{100 * x:.2f}".replace(".", ",")  # noqa: E731
    for g in od.LEGS:
        row = next(line for line in sec.splitlines() if line.startswith(f"| {g.key} "))
        assert fmt(g.mu) in row and fmt(g.sigma) in row, row
    assert f"z = {od.Z_READ:.2f}".replace(".", ",") in sec
    assert re.search(r"\[13; 31\]", sec) and "python -m backtest.odczyt_dziennika" in sec.replace(
        "py -m", "python -m"
    )
    # umowa: wiąże tylko --as-of = data planu; każda komenda odczytu i podglądu odświeża origin
    assert "WYŁĄCZNIE wydruk z `--as-of` równym dacie planu" in " ".join(sec.split())
    cmds = [line for line in sec.splitlines() if "-m backtest.odczyt_dziennika " in line]
    assert len(cmds) == 4 and all(line.startswith("git fetch && ") for line in cmds), cmds
    for d in od.PLAN_DATES:
        assert f"--as-of {d.isoformat()}" in sec
