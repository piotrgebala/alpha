"""Testy tools/strona_dziennika.py — dane strony „Dziennik CLAS-5” (rutyna Cowork, 04:35 UTC).

Strażnik: każdy rekord prawdziwego dziennik/przebiegi.log musi się czytać. Zmiana formatu logu
w live_journal bez zmiany LOG_RE daje czerwony test zamiast cichego „nieczytelne N” na stronie
(tak zepsuło się 2026-09-26 po polu „F&G” i 2026-09-27 po polach „transakcje” i „opisy strategii”).

Dwa formaty stanu. Stary (`build_state`, `checks`; v = 1, z wynikiem) zostaje dla skryptu odczytu —
jego testy są w górnej części pliku. Strona dostaje stan v = 2 (`stan_strony`, `kontrole_strony`,
`main`): sama mechanika zapisu. Testy tej drogi (lista pól, kanarek, wrogie napisy, kody wyjścia)
są w dolnej części i działają wyłącznie na danych sztucznych.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backtest import journal_carry as jc
from tools import strona_dziennika as sd

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "dziennik" / "przebiegi.log"
NOW = datetime(2026, 9, 27, 6, 30, tzinfo=timezone.utc)

HEAD = (
    "2026-09-27T02:30:05.328711+00:00 | as_of 2026-09-26 | binance 2026-09-26 | "
    "premia 2026-09-26 | sygnały +147 | wyniki +1 | kapitał 1.0069 | obsunięcie 0.1% | OK"
)
X1 = " | X1 sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK"
TAIL = " | historia zmieniona: 0"
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="brak gita")


# ------------------------------------------------------------------ parser logu


def test_every_record_of_repo_log_parses():
    if not LOG.exists():
        pytest.skip("brak dziennik/przebiegi.log w tym klonie")
    text = LOG.read_text(encoding="utf-8")
    runs, bad = sd.parse_log(text)
    unread = [r for r in sd.log_records(text) if not sd.LOG_RE.match(r)]
    assert bad == 0, f"LOG_RE nie czyta rekordów przebiegi.log (popraw LOG_RE): {unread[:2]}"
    assert len(runs) == len(sd.log_records(text)) > 0


@pytest.mark.parametrize(
    "line, x1, stan",
    [
        (HEAD + TAIL, "", ""),  # najstarszy format (przed X1)
        (HEAD + X1 + TAIL, "sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK", ""),
        (
            HEAD + X1 + " | stan rynku +1" + TAIL,
            "sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK",
            "+1",
        ),  # poprawka 7
        (HEAD + X1 + " | stan rynku +1 | F&G +1" + TAIL, None, "+1"),  # poprawka 8
        (
            HEAD + X1 + " | stan rynku +1 | F&G +1 | transakcje +31 | opisy strategii 4" + TAIL,
            None,
            "+1",
        ),  # poprawki 9 i 10
        (
            HEAD
            + X1
            + " | stan rynku +1 | F&G +1 | transakcje +31 | opisy strategii 4"
            + " | rozbicie +8 | fazy +56 | koszyk +50"
            + TAIL,
            "sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK",
            "+1",
        ),  # poprawka 11
        (
            HEAD
            + X1
            + " | stan rynku +0 | F&G +0 | transakcje +0 | opisy strategii 4"
            + " | rozbicie BŁĄD ValueError | fazy BŁĄD ValueError | koszyk BŁĄD KeyError"
            + TAIL,
            None,
            "+0",
        ),  # poprawka 11: błąd liczenia nowych plików
        (
            HEAD
            + X1
            + " | stan rynku +0 | F&G +0 | transakcje +0 | opisy strategii 4"
            + " | rozbicie +2 (x1 BŁĄD ValueError) | fazy +14 (x1 BŁĄD ValueError) | koszyk +0"
            + TAIL,
            "sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK",
            "+0",
        ),  # poprawka 11: błąd jednej składowej (X1), trend i premia zapisane
        (
            HEAD
            + X1
            + " | stan rynku +1 | F&G +1 | transakcje +0 | opisy strategii 5"
            + " | rozbicie +3 | fazy +21 | koszyk +0 | carry spóźnione"
            + TAIL,
            "sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK",
            "+1",
        ),  # poprawka 12: pole carry TYLKO przy kłopocie (bez kłopotu linia jak w poprawce 11)
        (
            HEAD
            + X1
            + " | stan rynku +1 | F&G +1 | transakcje +0 | opisy strategii 5"
            + " | rozbicie +3 | fazy +21 | koszyk +0 | carry BŁĄD RuntimeError"
            + TAIL,
            None,
            "+1",
        ),  # poprawka 12: błąd nogi carry
        (
            HEAD
            + X1
            + " | stan rynku +0 | F&G +0 | transakcje +0 | opisy strategii 5"
            + " | rozbicie +0 | fazy +0 | koszyk +0 | carry zmiany 1"
            + TAIL,
            "sygnały +70 wyniki +1 kapitał 1.0221 obsunięcie 3.7% OK",
            "+0",
        ),  # poprawka 12: zmiana zapisu carry — własne pole, „ch” = licznik główny (0)
        (
            HEAD
            + X1
            + " | stan rynku +0 | F&G +0 | transakcje +0 | opisy strategii 5"
            + " | rozbicie +0 | fazy +0 | koszyk +0 | carry spóźnione | carry zmiany 2"
            + TAIL,
            None,
            "+0",
        ),  # poprawka 12: kłopot i zmiany carry naraz (najpierw kłopot)
        (
            HEAD + X1 + " | stan rynku BŁĄD ValueError | F&G BŁĄD KeyError | nowe pole 7" + TAIL,
            None,
            "BŁĄD ValueError",
        ),  # błędy pól i pole z przyszłości
    ],
    ids=[
        "bez-X1",
        "X1",
        "stan-rynku",
        "F&G",
        "transakcje-opisy",
        "rozbicie-fazy-koszyk",
        "rozbicie-bledy",
        "rozbicie-blad-x1",
        "carry-spoznione",
        "carry-blad",
        "carry-zmiany",
        "carry-spoznione-zmiany",
        "bledy-nowe-pole",
    ],
)
def test_parse_log_reads_every_journal_format(line, x1, stan):
    runs, bad = sd.parse_log(line + "\n")
    assert bad == 0 and len(runs) == 1
    r = runs[0]
    assert (r["as_of"], r["binance"], r["premia"]) == ("2026-09-26",) * 3
    assert (r["sig"], r["res"], r["eq"], r["dd"], r["status"]) == (147, 1, 1.0069, 0.1, "OK")
    assert r["ts"] == "2026-09-27T02:30+00:00" and r["day"] == "2026-09-27"
    assert r["stan"] == stan and r["changed"] == 0
    if x1 is not None:
        assert r["x1"] == x1


def test_parse_log_joins_multiline_error_and_counts_garbage():
    broken = HEAD + " | X1 sygnały +0 wyniki +0 kapitał 1.0000 obsunięcie 0.0% BŁĄD ValueError: a"
    text = "\n".join(
        [
            broken,
            "druga linia komunikatu | stan rynku +0" + TAIL,  # ciąg poprzedniego rekordu
            "",
            "2026-09-28T02:30:00+00:00 | śmieci bez formatu",
            HEAD.replace("2026-09-27T02:30", "2026-09-29T02:30") + TAIL.replace("0", "3"),
        ]
    )
    runs, bad = sd.parse_log(text)
    assert bad == 1  # tylko śmieci; pusta linia się nie liczy
    assert [r["changed"] for r in runs] == [0, 3]
    assert runs[0]["x1"].endswith("BŁĄD ValueError: a druga linia komunikatu")
    assert runs[0]["stan"] == "+0"


def test_parse_log_sorts_by_time_and_rejects_bad_timestamp():
    later = HEAD.replace("2026-09-27T02:30", "2026-09-28T02:30") + TAIL
    bad_ts = "2026-99-99Tzz | as_of" + HEAD.split("| as_of", 1)[1] + TAIL
    runs, bad = sd.parse_log("\n".join([later, HEAD + TAIL, bad_ts]))
    assert [r["day"] for r in runs] == ["2026-09-27", "2026-09-28"]
    assert bad == 1


_FIELD = (
    st.text(
        alphabet=st.sampled_from("abcdefghijklmnoprstuwyzęółśąźżćń0123456789+-&.%: "),
        min_size=1,
        max_size=24,
    )
    .map(str.strip)
    .filter(lambda s: s and not s.startswith("historia zmieniona"))
)


@settings(max_examples=150, deadline=None)
@given(
    as_of=st.dates(min_value=date(2021, 1, 1), max_value=date(2035, 12, 31)),
    n_sig=st.integers(0, 10_000),
    n_res=st.integers(0, 10_000),
    eq=st.floats(0.01, 50.0, allow_nan=False),
    dd=st.floats(0.0, 1.0, allow_nan=False),
    status=st.sampled_from(["OK", "OSTRZEŻENIE", "STOP"]),
    with_x1=st.booleans(),
    stan=st.one_of(st.none(), _FIELD),
    extra=st.lists(_FIELD, max_size=4),
    changed=st.integers(0, 50),
)
def test_parse_log_round_trip_of_journal_line(
    as_of, n_sig, n_res, eq, dd, status, with_x1, stan, extra, changed
):
    """Linia złożona jak w live_journal.run() (pola w tej samej kolejności) czyta się z powrotem."""
    x1 = f"sygnały +{n_sig} wyniki +{n_res} kapitał {eq:.4f} obsunięcie {100 * dd:.1f}% {status}"
    parts = [
        "2026-09-27T02:30:05.100000+00:00",
        f"as_of {as_of}",
        f"binance {as_of}",
        f"premia {as_of}",
        f"sygnały +{n_sig}",
        f"wyniki +{n_res}",
        f"kapitał {eq:.4f}",
        f"obsunięcie {100 * dd:.1f}%",
        status,
    ]
    parts += [f"X1 {x1}"] if with_x1 else []
    parts += [f"stan rynku {stan}"] if stan is not None else []
    parts += extra + [f"historia zmieniona: {changed}"]
    runs, bad = sd.parse_log(" | ".join(parts))
    assert bad == 0 and len(runs) == 1
    r = runs[0]
    assert r["as_of"] == as_of.isoformat() and (r["sig"], r["res"]) == (n_sig, n_res)
    assert r["eq"] == round(float(f"{eq:.4f}"), 6) and r["dd"] == round(float(f"{100 * dd:.1f}"), 2)
    assert r["status"] == status and r["changed"] == changed
    assert r["x1"] == (x1 if with_x1 else "")
    assert r["stan"] == (stan or "")


def test_parse_commits_reads_journal_commits_only():
    text = "\n".join(
        [
            "2026-09-27T04:30:12+02:00|Dziennik: przebieg 2026-09-27 (dantey1)",
            "2026-09-24T09:50:00+00:00|Dziennik: przebieg 2026-09-24",
            "2026-09-24T10:00:00+00:00|Merge: coś innego",
        ]
    )
    assert sd.parse_commits(text) == [
        {"ts": "2026-09-27T02:30+00:00", "date": "2026-09-27", "host": "dantey1"},
        {"ts": "2026-09-24T09:50+00:00", "date": "2026-09-24", "host": ""},
    ]


def test_num_rounds_and_rejects_non_numbers():
    assert sd.num("1.23456789") == 1.234568 and sd.num("0.123456", 2) == 0.12
    assert [sd.num(x) for x in (None, "", "abc", "nan", "inf", "-inf")] == [None] * 6


# ------------------------------------------------------------------ kontrole a–e


def _state(**kw) -> dict:
    s = {
        "expected_as_of": "2026-09-26",
        "log_unparsed": 0,
        "health": {"latest_as_of": "2026-09-26", "hosts_last_day": ["dantey1"]},
        "criteria": {"consistency": {"after_first_result": 0}},
        "r1": {"equity": [1.0, 1.0069], "drawdown": [0.0, 0.00137]},
        "x1": {"drawdown": [0.0, 0.036673]},
    }
    for path, value in kw.items():
        node = s
        *head, last = path.split("__")
        for key in head:
            node = node[key]
        node[last] = value
    return s


def test_checks_pass_on_healthy_state():
    s = _state()
    assert sd.checks(s) == []
    # powiadomienie nie podaje kapitału, choć stan starego formatu go niesie
    assert sd.verdict_line(s, []) == "Dziennik odświeżony: dane za 2026-09-26."


@pytest.mark.parametrize(
    "kw, prefix",
    [
        (
            {"health__latest_as_of": "2026-09-25"},
            "(a) dane za 2026-09-25, oczekiwane za 2026-09-26",
        ),
        ({"criteria__consistency__after_first_result": 2}, "(b)"),
        ({"r1__drawdown": [0.0, 0.19]}, "(c) obsunięcie R1 19.0 %"),
        ({"r1__drawdown": []}, "(c) brak obsunięcia R1"),
        ({"x1__drawdown": [0.6]}, "(c) obsunięcie X1 60.0 %"),
        ({"health__hosts_last_day": ["a", "b"]}, "(d)"),
        ({"log_unparsed": 3}, "(e) nieczytelne linie przebiegi.log: 3"),
    ],
)
def test_checks_name_the_failing_point(kw, prefix):
    s = _state(**kw)
    probs = sd.checks(s)
    assert len(probs) == 1 and probs[0].startswith(prefix)
    assert sd.verdict_line(s, probs).startswith("UWAGA: " + prefix)


def test_verdict_line_without_date_does_not_crash():
    assert (
        sd.verdict_line(_state(r1__equity=[None]), []) == "Dziennik odświeżony: dane za 2026-09-26."
    )
    assert (
        sd.verdict_line(_state(health__latest_as_of=None), [])
        == "Dziennik odświeżony: dane za brak."
    )


def test_checks_skip_x1_when_absent_and_warn_exactly_at_threshold():
    assert sd.checks(_state(x1=None)) == []
    probs = sd.checks(_state(r1__drawdown=[sd.TH["r1"]["warn"]]))
    assert len(probs) == 1 and probs[0].startswith("(c) obsunięcie R1")


# ------------------------------------------------------------------ stan z repo git


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def _repo(tmp_path: Path, files: dict[str, str], ref: bool = True) -> Path:
    repo = tmp_path / "alpha"
    (repo / "dziennik").mkdir(parents=True)
    for name, body in files.items():
        (repo / "dziennik" / name).write_text(body, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Dziennik: przebieg 2026-09-26 (host1)")
    if ref:
        _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
    return repo


FILES = {
    "wyniki.csv": "date,equity,drawdown,r_port,r_trend,r_coinbase,k_trend,k_coinbase\n"
    "2026-09-25,1.0010,0.0,0.001,0.002,0.0,1.5,0.5\n"
    "2026-09-26,1.0025,0.0,0.0015,0.001,0.0005,1.6,0.4\n",
    "x1_wyniki.csv": "date,equity,drawdown,r_x1\n2026-09-26,0.98,0.02,-0.02\n",
    "sygnaly.csv": "as_of,component,symbol,exposure,margin,k,today\n"
    "2026-09-25,trend,BTCUSDT,0.2,0.1,1.5,True\n"
    "2026-09-26,trend,BTCUSDT,0.2,0.1,1.6,False\n"
    "2026-09-26,trend,BTCUSDT,0.1,0.05,1.6,True\n"
    "2026-09-26,trend,ETHUSDT,-0.3,0.15,1.6,True\n"
    "2026-09-26,coinbase,BTCUSDT,0.6,0.2,0.4,True\n",
    "x1_sygnaly.csv": "as_of,symbol,weight\n2026-09-26,SOLUSDT,0.1\n2026-09-26,XRPUSDT,-0.1\n",
    "stan_rynku.csv": "date,btc_vol30,vol_stan,btc_r90,trend90\n2026-09-26,0.35,średnia,0.1,1\n",
    "przebiegi.log": HEAD.replace("2026-09-27T02:30", "2026-09-26T02:30").replace("+1 |", "+0 |", 1)
    + TAIL
    + "\n"
    + HEAD
    + X1
    + " | stan rynku +1 | F&G +1"
    + TAIL
    + "\n",
}


@needs_git
def test_build_state_from_git_repo(tmp_path):
    state, n_runs = sd.build_state(str(_repo(tmp_path, FILES)), NOW)
    assert n_runs == 2 and state["log_unparsed"] == 0
    assert (
        state["expected_as_of"] == "2026-09-26"
        and state["generated_at"] == "2026-09-27T06:30+00:00"
    )
    assert state["health"]["latest_as_of"] == "2026-09-26"
    assert state["health"]["hosts_last_day"] == ["host1"]
    assert state["health"]["last_journal_date"] == "2026-09-26"
    assert state["r1"]["equity"] == [1.001, 1.0025] and state["r1"]["k_cb"] == [0.5, 0.4]
    assert state["x1"]["r"] == [-0.02]
    assert state["daily"]["as_of"] == ["2026-09-25", "2026-09-26"]
    # 26.09: trend netto BTC 0,3, ETH −0,3 → depozyt (0,3 + 0,3)/2 + premia 0,6/3 = 0,5
    assert state["daily"]["margin_net"][-1] == 0.5 and state["daily"]["trend_net"][-1] == 0.0
    pos = state["positions"]
    assert pos["for_day"] == "2026-09-27" and pos["k"] == {"trend": 1.6, "coinbase": 0.4}
    assert (pos["trend"]["long"], pos["trend"]["short"]) == (1, 1)
    assert pos["cb"] == {"exposure": 0.6, "margin": 0.2, "symbol": "BTCUSDT"}
    assert [o["sym"] for o in pos["orders"]] == ["BTCUSDT", "ETHUSDT", "BTCUSDT"]
    assert pos["x1"] == {"long": [["SOLUSDT", 0.1]], "short": [["XRPUSDT", -0.1]]}
    assert state["market"]["stan"] == ["średnia"]
    # oczekiwane as_of od 23.09 (dzień przed startem R1) do 26.09; brak 23 i 24
    assert state["criteria"]["completeness"] == {
        "days": 4,
        "covered": 2,
        "missing": ["2026-09-23", "2026-09-24"],
    }
    assert state["criteria"]["consistency"] == {"events": 0, "after_first_result": 0}
    assert sd.checks(state) == []
    assert sd.build_state(str(_repo(tmp_path / "b", FILES)), NOW)[0]["r1"] == state["r1"]


@needs_git
def test_history_change_after_first_result_is_flagged(tmp_path):
    files = dict(FILES)
    files["przebiegi.log"] = FILES["przebiegi.log"] + (
        HEAD.replace("2026-09-27T02:30", "2026-09-27T03:00") + " | historia zmieniona: 2\n"
    )
    state, _ = sd.build_state(str(_repo(tmp_path, files)), NOW)
    assert state["criteria"]["consistency"] == {"events": 1, "after_first_result": 1}
    assert sd.checks(state)[0].startswith("(b) historia zmieniona po pierwszym wyniku: 1")


@needs_git
def test_history_change_before_any_result_is_not_counted(tmp_path):
    """Bez żadnego wyniku (same „wyniki +0”) zdarzenie jest sprzed pierwszego wyniku."""
    files = dict(FILES)
    files["przebiegi.log"] = HEAD.replace("wyniki +1", "wyniki +0") + " | historia zmieniona: 3\n"
    state, _ = sd.build_state(str(_repo(tmp_path, files)), NOW)
    assert state["criteria"]["consistency"] == {"events": 1, "after_first_result": 0}
    assert state["health"]["history_events"][0]["before_first_result"] is True


@needs_git
def test_main_writes_json_and_verdict(tmp_path, capsys):
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, FILES)), str(out)]) == 0
    captured = capsys.readouterr()
    lines = captured.out.strip().splitlines()
    assert len(lines) == 2 and captured.err == ""
    assert re.fullmatch(
        re.escape(f"OK {out}: {out.stat().st_size} B, as_of 2026-09-26, ")
        + r"przebiegi 2 \(nieprzeczytane 0\), head [0-9a-f]{7,40}",
        lines[0],
    )
    assert lines[-1].startswith(("Dziennik odświeżony:", "UWAGA:"))
    assert json.loads(out.read_text(encoding="utf-8"))["v"] == 2


@needs_git
@pytest.mark.parametrize("drop", ["sygnaly.csv", "przebiegi.log"])
def test_main_refuses_empty_state(tmp_path, capsys, drop):
    files = {k: v for k, v in FILES.items() if k != drop}
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, files)), str(out)]) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "BŁĄD: ValueError\n")
    assert not out.exists()


@needs_git
def test_main_fails_without_origin_master(tmp_path, capsys):
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, FILES, ref=False)), str(out)]) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "BŁĄD: RuntimeError\n") and not out.exists()


def test_main_usage_error():
    assert sd.main([]) == 2


# ------------------------------------------------------------------ noga carry (poprawka 12)

BASE12 = (
    HEAD
    + X1
    + " | stan rynku +1 | F&G +1 | transakcje +0 | opisy strategii 5 | rozbicie +3 | fazy +21 | koszyk +0"
)


@pytest.mark.parametrize(
    "fields, trouble, n",
    [
        ("", "", 0),
        (" | carry spóźnione", "spóźnione", 0),
        (" | carry brak pliku", "brak pliku", 0),
        (" | carry BŁĄD RuntimeError", "BŁĄD RuntimeError", 0),
        (" | carry zmiany 1", "", 1),
        (" | carry spóźnione | carry zmiany 12", "spóźnione", 12),
    ],
    ids=["bez-carry", "spoznione", "brak-pliku", "blad", "zmiany", "spoznione-zmiany"],
)
def test_parse_log_reads_carry_fields(fields, trouble, n):
    runs, bad = sd.parse_log(BASE12 + fields + TAIL)
    assert bad == 0 and len(runs) == 1
    r = runs[0]
    assert (r["carry"], r["carry_changed"], r["changed"], r["stan"]) == (trouble, n, 0, "+1")


@settings(max_examples=150, deadline=None)
@given(
    trouble=st.one_of(st.none(), _FIELD.filter(lambda s: not s.startswith("zmiany"))),
    n=st.one_of(st.none(), st.integers(1, 10_000)),
    changed=st.integers(0, 50),
)
def test_carry_fields_round_trip(trouble, n, changed):
    """Pola carry w kolejności z live_journal (kłopot, potem zmiany) czytają się z powrotem,
    a licznik główny „historia zmieniona” zostaje osobno."""
    parts = [BASE12]
    parts += [f"carry {trouble}"] if trouble is not None else []
    parts += [f"carry zmiany {n}"] if n else []
    runs, bad = sd.parse_log(" | ".join(parts + [f"historia zmieniona: {changed}"]))
    assert bad == 0
    r = runs[0]
    assert (r["carry"], r["carry_changed"], r["changed"]) == (trouble or "", n or 0, changed)


def _run(day: str, carry: str = "", n: int = 0) -> dict:
    return {"ts": f"{day}T02:30+00:00", "day": day, "carry": carry, "carry_changed": n}


def _crow(d: str, komplet="True", rozl="3", koszt="0.0", netto="0.0002", skum="0.0002") -> dict:
    return {
        "date": d,
        "rozliczenia": rozl,
        "komplet": komplet,
        "suma_stawek": "0.0002",
        "koszt": koszt,
        "netto": netto,
        "netto_skum": skum,
    }


def test_carry_state_rows_and_criteria():
    rows = [
        _crow("2026-10-01", komplet="False", rozl="2"),
        _crow("2026-09-29", koszt="0.0019", netto="-0.0017", skum="-0.0017"),
    ]
    runs = [
        _run("2026-09-29", "brak pliku"),
        _run("2026-09-30"),
        _run("2026-10-01", "spóźnione", 1),
        _run("2026-10-02", n=1),
    ]
    c = sd.carry_state(rows, runs)
    assert c["dates"] == ["2026-09-29", "2026-10-01"]  # plik czyta się po dacie, nie po kolei
    assert c["complete"] == [True, False] and c["settlements"] == [3, 2]
    assert c["cost"] == [0.0019, 0.0] and c["cum"] == [-0.0017, 0.0002]
    cr = c["criteria"]
    # (a) liczy od 30.09 — „brak pliku” z 29.09 to wczesne ostrzeżenie, nie kłopot w kryterium
    assert cr["timeliness"] == {
        "runs": 3,
        "trouble": 1,
        "last_trouble": {"ts": "2026-10-01T02:30+00:00", "what": "spóźnione"},
    }
    assert cr["completeness"] == {
        "days": 2,
        "complete": 1,
        "incomplete": ["2026-10-01"],
        "missing": ["2026-09-30"],
    }
    assert cr["consistency"] == {"runs": 2, "max": 1, "last": 1, "prev": 1}


def test_carry_state_before_first_row():
    c = sd.carry_state([], [_run("2026-09-29")])
    assert c["dates"] == [] and c["start"] == "2026-09-29"
    assert c["criteria"]["completeness"]["missing"] == []
    assert c["criteria"]["timeliness"] == {"runs": 0, "trouble": 0, "last_trouble": None}
    assert c["criteria"]["consistency"] == {"runs": 0, "max": 0, "last": 0, "prev": 0}


@pytest.mark.parametrize(
    "carry, last_run, expected",
    [
        (None, None, []),  # stan ze starego generatora
        ({"criteria": {"consistency": {"last": 0, "prev": 0}}}, {"carry": ""}, []),
        ({}, {"carry": "spóźnione"}, ["(f) carry: spóźnione"]),
        (
            {"error": "KeyError: 'komplet'"},
            {},
            ["(f) carry: nie da się odczytać carry_wyniki.csv (KeyError: 'komplet')"],
        ),
        (
            {"criteria": {"consistency": {"last": 1, "prev": 0}}},
            {},
            ["(g) carry: przeliczenie różni się od zapisu w 1 dniu (poprzednio 0)"],
        ),
        (
            {"criteria": {"consistency": {"last": 3, "prev": 1}}},
            {},
            ["(g) carry: przeliczenie różni się od zapisu w 3 dniach (poprzednio 1)"],
        ),
        ({"criteria": {"consistency": {"last": 2, "prev": 2}}}, {}, []),  # trwała różnica
    ],
    ids=["stary-stan", "w-porzadku", "klopot", "blad-odczytu", "nowa-1", "nowa-3", "trwala"],
)
def test_checks_carry(carry, last_run, expected):
    assert sd.checks(_state(carry=carry, last_run=last_run)) == expected


def test_verdict_line_never_shows_carry_result():
    s = _state(carry={"cum": [-0.0017, -0.0015]})
    assert sd.verdict_line(s, []) == "Dziennik odświeżony: dane za 2026-09-26."


def test_carry_constants_and_file_format_match_journal():
    """Strona czyta plik w formacie, który zapisuje dziennik (carry_rows → to_csv, bez indeksu)."""
    assert (sd.CARRY_CSV, sd.CARRY_START) == (jc.CARRY_CSV, jc.CARRY_START.date().isoformat())
    ts = pd.date_range("2026-09-29", periods=7, freq="8h", tz="UTC")  # 29.09, 30.09 i 01.10 00:00
    funding = pd.DataFrame({"timestamp": ts, "funding_rate": [1e-4, 2e-4, -5e-5] + [1e-4] * 4})
    df = jc.carry_rows(funding, jc.CARRY_START, 0.0019)
    assert list(df.columns) == jc.CARRY_COLS
    c = sd.carry_state(list(csv.DictReader(io.StringIO(df.to_csv(index=False)))), [])
    assert c["dates"] == ["2026-09-29", "2026-09-30"] and c["complete"] == [True, True]
    assert c["net"] == pytest.approx(df["netto"].tolist(), abs=1e-8)
    assert c["cum"] == pytest.approx(df["netto_skum"].tolist(), abs=1e-8)
    assert c["cost"] == pytest.approx([0.0019, 0.0], abs=1e-12)


CARRY_CSV_TXT = (
    "date,rozliczenia,komplet,suma_stawek,koszt,netto,netto_skum\n"
    "2026-09-29,3,True,0.0002,0.0019,-0.0017,-0.0017\n"
)


@needs_git
def test_build_state_reads_carry_file_and_log_fields(tmp_path):
    files = dict(FILES)
    files["carry_wyniki.csv"] = CARRY_CSV_TXT
    files["przebiegi.log"] = FILES["przebiegi.log"] + (
        HEAD.replace("2026-09-27T02:30", "2026-09-30T02:30")
        + " | carry spóźnione | carry zmiany 1"
        + TAIL
        + "\n"
    )
    state, _ = sd.build_state(str(_repo(tmp_path, files)), NOW)
    c = state["carry"]
    assert c["dates"] == ["2026-09-29"] and c["net"] == [-0.0017] and c["complete"] == [True]
    assert (state["last_run"]["carry"], state["last_run"]["carry_changed"]) == ("spóźnione", 1)
    assert c["criteria"]["timeliness"]["runs"] == 1
    assert sd.checks(state) == [
        "(f) carry: spóźnione",
        "(g) carry: przeliczenie różni się od zapisu w 1 dniu (poprzednio 0)",
    ]


@needs_git
@pytest.mark.parametrize(
    "txt, err",
    [
        ("date,netto\n2026-09-29,0.1\n", "KeyError"),
        (CARRY_CSV_TXT.replace(",3,True,", ",inf,True,"), "OverflowError"),  # int(float("inf"))
    ],
    ids=["brak-kolumn", "nieskonczonosc"],
)
def test_bad_carry_file_does_not_block_the_page(tmp_path, capsys, txt, err):
    files = dict(FILES)
    files["carry_wyniki.csv"] = txt
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, files)), str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    # w stanie strony sama nazwa typu wyjątku (komunikat mógłby nieść wartość z pliku), bez wyniku
    assert state["carry"]["error"] == err and state["r1"] is None
    assert state["carry"]["dates"] == [] and state["log_tail"]
    assert f"(f) carry: nie da się odczytać carry_wyniki.csv ({err})" in capsys.readouterr().out


# ------------------------------------------------------------------ kontrola (h): „BŁĄD” w polu przebiegu

# Pola z błędem w formacie live_journal.run: X1 z komunikatem, reszta „<pole> BŁĄD <typ>”.
X1_ERR = " | X1 sygnały +0 wyniki +0 kapitał nan obsunięcie nan% BŁĄD ValueError: test"
X1_ERR_BODY = "sygnały +0 wyniki +0 kapitał nan obsunięcie nan% BŁĄD ValueError: test"
REST12 = (
    " | stan rynku +1 | F&G +1 | transakcje +0 | opisy strategii 5 | rozbicie +3 | fazy +21"
    " | koszyk +0"
)
FG_ERR = BASE12.replace("F&G +1", "F&G BŁĄD KeyError") + TAIL


@pytest.mark.parametrize(
    "line, expected",
    [
        (HEAD + TAIL, []),
        (HEAD + X1 + " | stan rynku +1 | F&G brak pliku" + TAIL, []),  # brak pliku to nie błąd
        (BASE12 + TAIL, []),
        (BASE12 + " | carry spóźnione | carry zmiany 2" + TAIL, []),
        (BASE12 + " | carry BŁĄD RuntimeError | carry zmiany 1" + TAIL, []),  # carry ma (f)
        (HEAD + X1_ERR + REST12 + TAIL, [("X1", X1_ERR_BODY)]),
        (FG_ERR, [("F&G", "BŁĄD KeyError")]),
        (
            HEAD
            + X1
            + " | stan rynku BŁĄD ValueError | F&G +0 | transakcje BŁĄD KeyError"
            + " | opisy strategii BŁĄD TypeError | rozbicie +2 (x1 BŁĄD ValueError)"
            + " | fazy +14 (x1 BŁĄD ValueError) | koszyk BŁĄD KeyError | carry BŁĄD OSError"
            + TAIL,
            [
                ("stan rynku", "BŁĄD ValueError"),
                ("transakcje", "BŁĄD KeyError"),
                ("opisy strategii", "BŁĄD TypeError"),
                ("rozbicie", "+2 (x1 BŁĄD ValueError)"),
                ("fazy", "+14 (x1 BŁĄD ValueError)"),
                ("koszyk", "BŁĄD KeyError"),
            ],
        ),
        (BASE12 + " | nowe pole BŁĄD KeyError" + TAIL, [("nowe pole", "BŁĄD KeyError")]),
        (BASE12 + " | BŁĄD KeyError" + TAIL, [("pole", "BŁĄD KeyError")]),  # pole bez nazwy
        ("", []),
    ],
    ids=[
        "bez-X1",
        "F&G-brak-pliku",
        "poprawka-12",
        "carry-klopot-zmiany",
        "carry-blad",
        "X1",
        "F&G",
        "wiele-pol",
        "pole-z-przyszlosci",
        "pole-bez-nazwy",
        "pusty",
    ],
)
def test_error_fields_names_failed_fields_and_skips_carry(line, expected):
    assert sd.error_fields(line) == expected


def test_checks_h_reports_failed_field_of_last_run():
    runs, _ = sd.parse_log(FG_ERR)
    s = _state(last_run=runs[-1])
    probs = sd.checks(s, FG_ERR)
    assert probs == ["(h) F&G: BŁĄD KeyError"]
    assert sd.verdict_line(s, probs) == "UWAGA: (h) F&G: BŁĄD KeyError."
    assert sd.checks(s) == []  # bez rekordu (h) milczy — dotychczasowe wywołanie bez zmian


def test_checks_h_x1_error_from_line():
    line = HEAD + X1_ERR + REST12 + TAIL
    runs, bad = sd.parse_log(line)
    assert bad == 0 and runs[-1]["x1"] == X1_ERR_BODY
    assert sd.checks(_state(last_run=runs[-1]), line) == [f"(h) X1: {X1_ERR_BODY}"]


def test_checks_h_multiline_error_is_one_record():
    """Komunikat X1 w dwóch liniach: `log_records` skleja je w jeden rekord i (h) cytuje całość."""
    text = "\n".join(
        [
            HEAD.replace("2026-09-27T02:30", "2026-09-26T02:30") + X1 + TAIL,
            HEAD + " | X1 sygnały +0 wyniki +0 kapitał nan obsunięcie nan% BŁĄD ValueError: a",
            "druga linia komunikatu | stan rynku +0 | F&G +0" + TAIL,
        ]
    )
    runs, bad = sd.parse_log(text)
    rec = sd.last_record(text)
    assert bad == 0 and len(runs) == 2
    assert rec == (
        HEAD + " | X1 sygnały +0 wyniki +0 kapitał nan obsunięcie nan% BŁĄD ValueError: a"
        " druga linia komunikatu | stan rynku +0 | F&G +0" + TAIL
    )
    assert sd.checks(_state(last_run=runs[-1]), rec) == [
        "(h) X1: sygnały +0 wyniki +0 kapitał nan obsunięcie nan% "
        "BŁĄD ValueError: a druga linia komunikatu"
    ]


def test_checks_carry_error_gives_f_without_h():
    line = BASE12 + " | carry BŁĄD RuntimeError" + TAIL
    runs, _ = sd.parse_log(line)
    assert sd.checks(_state(last_run=runs[-1]), line) == ["(f) carry: BŁĄD RuntimeError"]


def test_checks_h_comes_last_after_a_to_g():
    line = BASE12.replace("F&G +1", "F&G BŁĄD KeyError") + " | carry spóźnione" + TAIL
    runs, _ = sd.parse_log(line)
    s = _state(health__latest_as_of="2026-09-25", last_run=runs[-1])
    assert sd.checks(s, line) == [
        "(a) dane za 2026-09-25, oczekiwane za 2026-09-26",
        "(f) carry: spóźnione",
        "(h) F&G: BŁĄD KeyError",
    ]


def test_last_record_is_latest_readable_run_not_last_line():
    newest = HEAD + X1 + TAIL  # 27.09, bez błędu
    older = HEAD.replace("2026-09-27T02:30", "2026-09-26T02:30") + X1_ERR + REST12 + TAIL
    garbage = "2026-09-28T02:30:00+00:00 | śmieci bez formatu"  # późniejszy czas, nieczytelny
    text = "\n".join([newest, older, garbage])
    runs, bad = sd.parse_log(text)
    assert bad == 1 and sd.last_record(text) == newest
    assert sd.parse_log(sd.last_record(text))[0] == [runs[-1]]
    assert sd.checks(_state(last_run=runs[-1]), sd.last_record(text)) == []
    assert sd.last_record("") == "" and sd.last_record(garbage) == ""


@settings(max_examples=150, deadline=None)
@given(
    minutes=st.lists(st.integers(0, 3), min_size=1, max_size=6),
    garbage=st.booleans(),
    data=st.data(),
)
def test_last_record_is_the_record_of_state_last_run(minutes, garbage, data):
    """Dowolna kolejność linii (także kilka przebiegów w tej samej minucie): rekord dla (h) to ten,
    z którego parser strony zrobił `last_run` (sygnały +i odróżniają rekordy)."""
    recs = [
        HEAD.replace("02:30:05", f"02:3{m}:{i:02d}").replace("sygnały +147", f"sygnały +{i}") + TAIL
        for i, m in enumerate(minutes)
    ]
    lines = data.draw(st.permutations(recs))
    lines += ["2026-09-28T00:00:00+00:00 | śmieci"] if garbage else []
    runs, _ = sd.parse_log("\n".join(lines))
    assert sd.parse_log(sd.last_record("\n".join(lines)))[0] == [runs[-1]]


_SIDE_OK = {
    "stan rynku": "+1",
    "F&G": "+1",
    "transakcje": "+30",
    "opisy strategii": "5",
    "rozbicie": "+3",
    "fazy": "+21",
    "koszyk": "+0",
}
_ERR_TYPE = st.sampled_from(["ValueError", "KeyError", "RuntimeError", "OSError"])


@settings(max_examples=200, deadline=None)
@given(
    x1_msg=st.one_of(
        st.none(), st.text(st.sampled_from("abcdefgłąś0123456789:.,()+- "), max_size=30)
    ),
    side=st.lists(st.one_of(st.none(), _ERR_TYPE), min_size=7, max_size=7),
    comp_x1=st.booleans(),
    carry=st.one_of(
        st.none(), st.sampled_from(["spóźnione", "brak pliku"]), _ERR_TYPE.map("BŁĄD {}".format)
    ),
    carry_n=st.integers(0, 3),
    new=st.one_of(st.none(), _ERR_TYPE),
)
def test_error_fields_round_trip_of_journal_line(x1_msg, side, comp_x1, carry, carry_n, new):
    """Linia jak z live_journal.run z losowymi błędami źródeł pobocznych: (h) zgłasza DOKŁADNIE
    pola z błędem (nazwa, treść, kolejność linii), nigdy pól carry; linia nadal się czyta."""
    fields, expected = [], []
    if x1_msg is None:
        fields.append(X1[3:])
    else:
        body = f"sygnały +0 wyniki +0 kapitał nan obsunięcie nan% BŁĄD ValueError: {x1_msg}"
        fields.append(f"X1 {body}")
        expected.append(("X1", body.strip()))
    for (name, ok), err in zip(_SIDE_OK.items(), side, strict=True):
        if err is not None:
            val = f"BŁĄD {err}"
        elif comp_x1 and name in ("rozbicie", "fazy"):
            val = f"{ok} (x1 BŁĄD ValueError)"  # błąd jednej składowej (poprawka 11)
        else:
            val = ok
        fields.append(f"{name} {val}")
        if "BŁĄD" in val:
            expected.append((name, val))
    fields += [f"carry {carry}"] if carry else []
    fields += [f"carry zmiany {carry_n}"] if carry_n else []
    if new is not None:
        fields.append(f"nowe pole BŁĄD {new}")
        expected.append(("nowe pole", f"BŁĄD {new}"))
    line = HEAD + "".join(f" | {f}" for f in fields) + TAIL
    assert sd.error_fields(line) == expected
    runs, bad = sd.parse_log(line)
    assert bad == 0 and len(runs) == 1
    h = [p for p in sd.checks(_state(last_run=runs[0]), line) if p.startswith("(h)")]
    assert h == [f"(h) {n}: {b}" for n, b in expected]


def test_h_quiet_on_every_healthy_record_of_repo_log():
    """Prawdziwy dziennik/przebiegi.log: rekord bez „BŁĄD” = zero alarmów (h); alarm (gdyby rekord
    miał błąd) zawsze cytuje treść z „BŁĄD”. Przy odbiorze zadania 020 (2026-09-29): 16 rekordów,
    żaden z „BŁĄD”, więc zero alarmów."""
    if not LOG.exists():
        pytest.skip("brak dziennik/przebiegi.log w tym klonie")
    recs = sd.log_records(LOG.read_text(encoding="utf-8"))
    assert recs
    for rec in recs:
        errs = sd.error_fields(rec)
        assert all(sd.ERROR_MARK in body for _, body in errs), rec
        if sd.ERROR_MARK not in rec:
            assert errs == [], rec


@needs_git
@pytest.mark.parametrize("fg_last", ["+1", "BŁĄD KeyError"], ids=["bez-bledu", "blad-F&G"])
def test_main_h_reads_only_last_run_and_trims_the_record(tmp_path, capsys, fg_last):
    """(h) w powiadomieniu z ostatniego przebiegu (błąd starszego nie alarmuje); `last_run` w stanie
    strony to pola mechaniki ze słownika parsera, liczniki X1 i ukryte pola z None."""
    older = HEAD.replace("2026-09-27T02:30", "2026-09-26T02:30") + X1 + " | F&G BŁĄD ValueError"
    last = HEAD + X1 + f" | stan rynku +1 | F&G {fg_last}"
    files = dict(FILES)
    files["przebiegi.log"] = f"{older}{TAIL}\n{last}{TAIL}\n"
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, files)), str(out)]) == 0
    verdict = capsys.readouterr().out.strip().splitlines()[-1]
    assert ("(h)" in verdict) == (fg_last != "+1")
    assert verdict.endswith("(h) F&G: BŁĄD KeyError.") == (fg_last != "+1")
    assert "ValueError" not in verdict  # błąd F&G starszego przebiegu
    state = json.loads(out.read_text(encoding="utf-8"))
    run = sd.parse_log(files["przebiegi.log"])[0][-1]
    jawne = ("ts", "day", "as_of", "binance", "premia", "sig", "res", "changed", "carry")
    assert state["last_run"] == {
        **{k: run[k] for k in (*jawne, "carry_changed", "stan")},
        "x1_sig": 70,
        "x1_res": 1,
        **dict.fromkeys(("eq", "dd", "x1", "status")),
    }


# ====================================================================== strona v = 2: sama mechanika
# Wszystko niżej działa na danych sztucznych. Tablice LISTA_DOZWOLONYCH, LISTA_UKRYTYCH i FORMY_TESTU
# są zapisane tu drugi raz, niezależnie od kodu: zmiana listy pól w skrypcie bez zmiany testu = czerwony.

_NAZWA = r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*"
_DATA = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_KLOPOT = rf"(?:spóźnione|brak pliku|BŁĄD(?: {_NAZWA})?|inne)"
FORMY_TESTU = {
    "data": rf"{_DATA}|inne",
    "czas": rf"{_DATA}T[0-9]{{2}}:[0-9]{{2}}:[0-9]{{2}}(?:[+-][0-9]{{2}}:[0-9]{{2}})?",
    "czas_min": rf"{_DATA}T[0-9]{{2}}:[0-9]{{2}}(?:[+-][0-9]{{2}}:[0-9]{{2}})?",
    "skrot": r"[0-9a-f]{7,40}",
    "host": r"[A-Za-z0-9._-]{0,40}",  # „inne” też pasuje; pusty = temat commitu bez maszyny
    "stan": rf"|{_DATA}|\+[0-9]{{1,6}}|BŁĄD(?: {_NAZWA})?|inne",
    "carry": rf"(?:{_KLOPOT}(?:, {_KLOPOT})*)?",
    "nazwa": rf"{_NAZWA}|inne",
}
_REKORD = {
    "ts": "czas_min",
    "day": "data",
    "as_of": "data",
    "binance": "data",
    "premia": "data",
    "sig": "liczba",
    "res": "liczba",
    "changed": "liczba",
    "carry": "carry",
    "carry_changed": "liczba",
    "stan": "stan",
    "x1_sig": "liczba",
    "x1_res": "liczba",
}
LISTA_DOZWOLONYCH = {  # liście stanu → forma (decyzja z 2026-12-05); pojemniki dopisuje _pojemniki
    "v": "liczba",
    "generated_at": "czas_min",
    "expected_as_of": "data",
    "repo.head": "skrot",
    "repo.head_ts": "czas",
    "start.r1": "data",
    "start.x1": "data",
    "start.reading": "data",
    "ukryte_do": "data",
    "ukrycie_decyzja": "data",
    "log_unparsed": "liczba",
    "commits[].ts": "czas_min",
    "commits[].date": "data",
    "commits[].host": "host",
    "health.last_journal_date": "data",
    "health.hosts_last_day[]": "host",
    "health.double_days[]": "data",
    "health.latest_as_of": "data",
    "health.history_events[].ts": "czas_min",
    "health.history_events[].as_of": "data",
    "health.history_events[].n": "liczba",
    "health.history_events[].before_first_result": "prawda",
    "criteria.completeness.days": "liczba",
    "criteria.completeness.covered": "liczba",
    "criteria.completeness.missing[]": "data",
    "criteria.timeliness.days": "liczba",
    "criteria.timeliness.late[]": "data",
    "criteria.consistency.events": "liczba",
    "criteria.consistency.after_first_result": "liczba",
    "carry.start": "data",
    "carry.check_from": "data",
    "carry.dates[]": "data",
    "carry.settlements[]": "liczba",
    "carry.complete[]": "prawda",
    "carry.error": "nazwa",
    "carry.criteria.timeliness.runs": "liczba",
    "carry.criteria.timeliness.trouble": "liczba",
    "carry.criteria.timeliness.last_trouble.ts": "czas_min",
    "carry.criteria.timeliness.last_trouble.what": "carry",
    "carry.criteria.completeness.days": "liczba",
    "carry.criteria.completeness.complete": "liczba",
    "carry.criteria.completeness.incomplete[]": "data",
    "carry.criteria.completeness.missing[]": "data",
    "carry.criteria.consistency.runs": "liczba",
    "carry.criteria.consistency.max": "liczba",
    "carry.criteria.consistency.last": "liczba",
    "carry.criteria.consistency.prev": "liczba",
    **{f"{p}.{k}": f for p in ("last_run", "log_tail[]") for k, f in _REKORD.items()},
}
LISTA_UKRYTYCH = {
    "r1",
    "x1",
    "positions",
    "market",
    "thresholds",
    "daily",
    "criteria.margin",
    "criteria.k_max",
    "carry.funding",
    "carry.cost",
    "carry.net",
    "carry.cum",
    *(f"{p}.{k}" for p in ("last_run", "log_tail[]") for k in ("eq", "dd", "x1", "status")),
}


def _pojemniki(lista: dict) -> dict:
    """Ścieżki pojemników (słowniki i listy) wynikające z listy liści: „a.b[].c” → a, a.b, a.b[]."""
    out = {}
    for sciezka in lista:
        czesci = sciezka.split(".")
        for i in range(1, len(czesci) + 1):
            p = ".".join(czesci[:i])
            if p.endswith("[]"):
                out[p[:-2]] = "lista"
            if p != sciezka:
                out[p] = "obiekt"
    return out


def test_lista_pol_strony_jest_ta_z_decyzji():
    """DOZWOLONE i UKRYTE w skrypcie = lista z decyzji 2026-12-05, co do ścieżki i formy."""
    assert sd.DOZWOLONE == {**_pojemniki(LISTA_DOZWOLONYCH), **LISTA_DOZWOLONYCH}
    assert set(sd.UKRYTE) == LISTA_UKRYTYCH and len(sd.UKRYTE) == len(LISTA_UKRYTYCH)
    assert not set(sd.DOZWOLONE) & set(sd.UKRYTE)
    assert (sd.UKRYTE_DO, sd.UKRYCIE_DECYZJA) == ("2027-09-23", "2026-12-05")


def _wezly(wezel, sciezka=""):
    """Wszystkie (ścieżka, wartość) stanu, razem z pojemnikami; elementy list mają w ścieżce „[]”."""
    if isinstance(wezel, dict):
        for k, v in wezel.items():
            p = f"{sciezka}.{k}" if sciezka else k
            yield p, v
            yield from _wezly(v, p)
    elif isinstance(wezel, list):
        for v in wezel:
            yield sciezka + "[]", v
            yield from _wezly(v, sciezka + "[]")


def _sprawdz_liste_pol(stan: dict) -> set:
    """Trzy sprawdzenia D1, własnym kodem testu (bez `sd.sprawdz_stan` i bez `sd.forma`):
    każda ścieżka jest na liście dozwolonych albo ukrytych; każda ukryta jest obecna i ma None;
    każda wartość ma swoją formę (tekst w całości, liczba całkowita, prawda/fałsz). Zwraca ścieżki.
    """
    pojemniki = _pojemniki(LISTA_DOZWOLONYCH)
    widziane = set()
    for sciezka, wartosc in _wezly(stan):
        widziane.add(sciezka)
        if sciezka in LISTA_UKRYTYCH:
            assert wartosc is None, sciezka
            continue
        rodzaj = LISTA_DOZWOLONYCH.get(sciezka) or pojemniki.get(sciezka)
        assert rodzaj is not None, f"pole spoza listy: {sciezka}"
        if wartosc is None:
            continue
        if rodzaj == "obiekt":
            assert isinstance(wartosc, dict), sciezka
            for u in LISTA_UKRYTYCH:  # ukryty klucz jest obecny w każdym swoim rodzicu
                rodzic, _, klucz = u.rpartition(".")
                assert rodzic != sciezka or klucz in wartosc, u
        elif rodzaj == "lista":
            assert isinstance(wartosc, list), sciezka
        elif rodzaj == "liczba":
            assert type(wartosc) is int, sciezka
        elif rodzaj == "prawda":
            assert type(wartosc) is bool, sciezka
        else:
            assert isinstance(wartosc, str) and re.fullmatch(FORMY_TESTU[rodzaj], wartosc), sciezka
    for u in LISTA_UKRYTYCH:
        assert "." in u or u in stan, u
    return widziane


def _repo2(
    tmp_path: Path, files: dict[str, str], tematy=("Dziennik: przebieg 2026-09-26 (host1)",)
):
    """Jak `_repo`, ale z dowolnymi tematami commitów (pierwszy niesie pliki, kolejne są puste)."""
    repo = tmp_path / "alpha"
    (repo / "dziennik").mkdir(parents=True)
    for name, body in files.items():
        (repo / "dziennik" / name).write_text(body, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    for temat in tematy:
        _git(repo, "commit", "-q", "--allow-empty", "-m", temat)
    _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
    return repo


@pytest.fixture
def zegar(monkeypatch):
    """`main` bierze czas z zegara; test ustawia go na NOW (albo na podaną chwilę)."""

    def ustaw(chwila: datetime = NOW) -> None:
        class Zegar(datetime):
            @classmethod
            def now(cls, tz=None):
                return chwila

        monkeypatch.setattr(sd, "datetime", Zegar)

    ustaw()
    return ustaw


# Repo „pełne”: każda ścieżka z listy dozwolonych ma wartość (spóźniony przebieg, zmiana historii po
# pierwszym wyniku, kłopot carry, dzień bez kompletu, dziura w carry, dwie maszyny jednego dnia).
LOG_PELNY = (
    FILES["przebiegi.log"]
    + HEAD.replace("2026-09-27T02:30", "2026-09-30T02:30").replace(
        "as_of 2026-09-26", "as_of 2026-09-27"
    )
    + X1
    + " | stan rynku BŁĄD KeyError | F&G +1 | carry spóźnione | carry zmiany 1"
    + " | historia zmieniona: 2\n"
)
PELNE = {
    **FILES,
    "przebiegi.log": LOG_PELNY,
    "carry_wyniki.csv": CARRY_CSV_TXT + "2026-10-01,2,False,0.0001,0.0,0.0001,-0.0016\n",
}
TEMATY_PELNE = ("Dziennik: przebieg 2026-09-26 (host1)", "Dziennik: przebieg 2026-09-26 (host2)")
# Repo z dziurami: brak dnia sygnałów w środku, dwa przebiegi jednego dnia, nieczytelna linia logu.
DZIURAWE = {
    **FILES,
    "sygnaly.csv": "as_of,component,symbol,exposure,margin,k,today\n"
    "2026-09-23,trend,BTCUSDT,0.2,0.1,1.5,True\n"
    "2026-09-26,trend,BTCUSDT,0.2,0.1,1.6,True\n",
    "przebiegi.log": FILES["przebiegi.log"]
    + "2026-09-27T05:00:00+00:00 | śmieci bez formatu\n"
    + HEAD.replace("2026-09-27T02:30", "2026-09-27T03:10").replace("wyniki +1", "wyniki +0")
    + " | historia zmieniona: 4\n",
}
WARIANTY = {
    "zdrowe": (FILES, ("Dziennik: przebieg 2026-09-26 (host1)",)),
    "pelne": (PELNE, TEMATY_PELNE),
    "dziurawe": (
        DZIURAWE,
        ("Dziennik: przebieg 2026-09-25", "Dziennik: przebieg 2026-09-26 (host1)"),
    ),
    "blad-carry": ({**FILES, "carry_wyniki.csv": "date,netto\n2026-09-29,0.1\n"}, TEMATY_PELNE[:1]),
    "bez-przebiegow": ({**FILES, "przebiegi.log": ""}, TEMATY_PELNE[:1]),
    "bez-plikow": ({"inny.txt": "x\n"}, ("inny temat",)),
}


# ------------------------------------------------------------------ D1: lista pól


@needs_git
@pytest.mark.parametrize("wariant", list(WARIANTY), ids=list(WARIANTY))
def test_d1_stan_strony_ma_tylko_pola_z_listy(tmp_path, wariant):
    files, tematy = WARIANTY[wariant]
    stan, n = sd.stan_strony(str(_repo2(tmp_path, files, tematy)), NOW)
    widziane = _sprawdz_liste_pol(stan)
    assert stan["v"] == 2 and n == len(sd.parse_log(files.get("przebiegi.log", ""))[0])
    assert (stan["ukryte_do"], stan["ukrycie_decyzja"]) == ("2027-09-23", "2026-12-05")
    assert json.loads(json.dumps(stan)) == stan  # sam JSON: bez dat i zbiorów jako obiektów
    if (
        wariant == "pelne"
    ):  # każda dozwolona ścieżka naprawdę wystąpiła, więc każda forma była sprawdzona
        assert widziane == set(sd.DOZWOLONE) | set(sd.UKRYTE)
        assert stan["carry"]["criteria"]["timeliness"]["last_trouble"] == {
            "ts": "2026-09-30T02:30+00:00",
            "what": "spóźnione",
        }
        assert stan["last_run"]["stan"] == "BŁĄD KeyError"
        assert stan["health"]["double_days"] == ["2026-09-26"]
    if wariant == "blad-carry":
        puste = sd.carry_strony(str(tmp_path / "brak-repo"), [])  # brak pliku = noga bez wierszy
        assert stan["carry"] == {**puste, "error": "KeyError"}
        assert (
            stan["carry"]["dates"] == [] and stan["carry"]["criteria"]["completeness"]["days"] == 0
        )
        assert all(stan["carry"][k] is None for k in ("funding", "cost", "net", "cum"))
    if wariant in ("bez-przebiegow", "bez-plikow"):
        assert stan["last_run"] is None and stan["log_tail"] == []


def test_d1_rekord_strony_liczniki_x1_i_ukryte_pola():
    runs, _ = sd.parse_log(FILES["przebiegi.log"])
    bez_x1, z_x1 = (sd.rekord_strony(r) for r in runs)
    assert (bez_x1["x1_sig"], bez_x1["x1_res"]) == (None, None)
    assert (z_x1["x1_sig"], z_x1["x1_res"]) == (70, 1)
    for rekord, run in ((bez_x1, runs[0]), (z_x1, runs[1])):
        assert set(rekord) == set(_REKORD) | {"eq", "dd", "x1", "status"}
        assert all(rekord[k] is None for k in ("eq", "dd", "x1", "status"))
        assert all(rekord[k] == run[k] for k in _REKORD if k not in ("x1_sig", "x1_res"))
    blad = sd.parse_log(HEAD + X1_ERR + REST12 + TAIL)[0][0]
    assert (sd.rekord_strony(blad)["x1_sig"], sd.rekord_strony(blad)["x1_res"]) == (0, 0)
    for pole in (
        "kapitał 1.0221 sygnały +70 wyniki +1",
        "sygnały +70.5 wyniki +1",
        "sygnały +7 wyniki +1x",
    ):
        inny = sd.rekord_strony({**runs[1], "x1": pole})
        assert (inny["x1_sig"], inny["x1_res"]) == (None, None), pole


@pytest.mark.parametrize(
    "zmiana",
    [
        lambda s: s.update(r1={"equity": [1.0]}),
        lambda s: s.update(nowe_pole=1),
        lambda s: s.pop("daily"),
        lambda s: s["last_run"].update(eq=1.0),
        lambda s: s["last_run"].pop("status"),
        lambda s: s["log_tail"][0].update(dd=0.1),
        lambda s: s["criteria"].update(margin={"n": 1}),
        lambda s: s["carry"].update(net=[0.1]),
        lambda s: s["carry"].pop("cum"),
        lambda s: s["carry"]["settlements"].append(2.5),
        lambda s: s["carry"]["settlements"].append(True),
        lambda s: s["health"].update(latest_as_of="2026-09-26 1.0"),
        lambda s: s["health"]["hosts_last_day"].append("host 2"),
        lambda s: s["repo"].update(head="HEAD"),
        lambda s: s["last_run"].update(carry="spóźnione 0.1"),
        lambda s: s["last_run"].update(sig="147"),
        lambda s: s["carry"].update(error="KeyError: 'komplet'"),
        lambda s: s.update(log_tail={}),
    ],
    ids=[
        "wynik-r1",
        "klucz-spoza-listy",
        "brak-ukrytego",
        "kapital-w-rekordzie",
        "brak-ukrytego-w-rekordzie",
        "obsuniecie-w-ogonie",
        "depozyt",
        "carry-netto",
        "brak-ukrytego-carry",
        "ulamek",
        "prawda-zamiast-liczby",
        "data-z-dopiskiem",
        "maszyna-ze-spacja",
        "skrot-nie-szesnastkowy",
        "carry-z-dopiskiem",
        "liczba-tekstem",
        "komunikat-wyjatku",
        "zly-pojemnik",
    ],
)
def test_sprawdz_stan_odrzuca_wszystko_spoza_listy(zmiana):
    """Zapora przed zapisem: stan z polem spoza listy, z odkrytym ukrytym kluczem albo z tekstem
    w złej formie nie wychodzi z `stan_strony` (ValueError → `main` kończy kodem 1)."""
    runs, _ = sd.parse_log(FILES["przebiegi.log"])
    rekordy = [sd.rekord_strony(r) for r in runs]
    stan = {
        "v": 2,
        "generated_at": "2026-09-27T06:30+00:00",
        "expected_as_of": "2026-09-26",
        "repo": {"head": "0123abc", "head_ts": "2026-09-27T02:31:00+00:00"},
        "start": {"r1": sd.R1_START, "x1": sd.X1_START, "reading": sd.READING},
        "ukryte_do": sd.UKRYTE_DO,
        "ukrycie_decyzja": sd.UKRYCIE_DECYZJA,
        "thresholds": None,
        "last_run": rekordy[-1],
        "log_tail": rekordy,
        "log_unparsed": 0,
        "commits": [{"ts": "2026-09-27T02:31+00:00", "date": "2026-09-26", "host": "host1"}],
        "health": {
            "last_journal_date": "2026-09-26",
            "hosts_last_day": ["host1"],
            "double_days": [],
            "latest_as_of": "2026-09-26",
            "history_events": [],
        },
        "criteria": {
            "completeness": {"days": 4, "covered": 2, "missing": ["2026-09-23", "2026-09-24"]},
            "timeliness": {"days": 2, "late": []},
            "consistency": {"events": 0, "after_first_result": 0},
            "margin": None,
            "k_max": None,
        },
        "r1": None,
        "x1": None,
        "daily": None,
        "positions": None,
        "market": None,
        "carry": {
            "start": sd.CARRY_START,
            "check_from": sd.CARRY_CHECK_FROM,
            "dates": ["2026-09-29"],
            "settlements": [3],
            "complete": [True],
            "funding": None,
            "cost": None,
            "net": None,
            "cum": None,
            "error": None,
            "criteria": {
                "timeliness": {"runs": 0, "trouble": 0, "last_trouble": None},
                "completeness": {"days": 1, "complete": 1, "incomplete": [], "missing": []},
                "consistency": {"runs": 0, "max": 0, "last": 0, "prev": 0},
            },
        },
    }
    sd.sprawdz_stan(stan)  # stan wyjściowy jest dobry
    _sprawdz_liste_pol(stan)
    zmiana(stan)
    with pytest.raises(ValueError, match="^stan strony: "):
        sd.sprawdz_stan(stan)


@needs_git
def test_stan_strony_przechodzi_przez_zapore(tmp_path, capsys, monkeypatch):
    """Każdy stan strony przechodzi przez `sprawdz_stan`; gdy zapora odmawia, `main` nic nie zapisuje."""

    def zapora(stan):
        raise ValueError("stan strony: zapora testu")

    monkeypatch.setattr(sd, "sprawdz_stan", zapora)
    repo = str(_repo(tmp_path, FILES))
    with pytest.raises(ValueError, match="zapora testu"):
        sd.stan_strony(repo, NOW)
    assert sd.main([repo, str(tmp_path / "stan.json")]) == 1
    assert capsys.readouterr().err == "BŁĄD: ValueError\n" and not (tmp_path / "stan.json").exists()


# ------------------------------------------------------------------ D2: kanarek

KANARKI = {
    "kapitał": "1.234567",
    "obsunięcie": "0.087654",
    "ekspozycja": "0.314159",
    "depozyt": "0.271828",
    "k": "1.4142",
    "funding": "0.000777",
    "zmienność": "0.5772",
    "r90": "0.161803",
    "zwrot dnia": "0.0123457",
    "carry netto": "0.0456789",
    "waga X1": "0.367879",
}
OBS_PROC = "8.7654"  # obsunięcie w linii logu stoi w procentach


def _zapisy(nazwa: str, tekst: str) -> set:
    """Zapisy wartości wyniku, których nie wolno zobaczyć: pełny; 2, 3 i 4 miejsca; procent (×100)
    z 1 i 2 miejscami; dla kapitału także zwrot od startu. Bez zapisów krótszych niż 3 cyfry znaczące.
    """
    x = float(tekst)
    out = {tekst} | {f"{x:.{n}f}" for n in (2, 3, 4)} | {f"{100 * x:.{n}f}" for n in (1, 2)}
    if nazwa == "kapitał":
        out |= {f"{100 * (x - 1):.{n}f}" for n in (1, 2)}
    return {z for z in out if len(z.replace(".", "").lstrip("0")) >= 3}


ZAKAZANE = sorted({z for n, t in KANARKI.items() for z in _zapisy(n, t)} | {OBS_PROC})
_K = KANARKI
PLIKI_KANARKA = {
    "wyniki.csv": "date,equity,drawdown,r_port,r_trend,r_coinbase,k_trend,k_coinbase\n"
    + "".join(
        f"{d},{_K['kapitał']},{_K['obsunięcie']},{_K['zwrot dnia']},{_K['zwrot dnia']},"
        f"{_K['zwrot dnia']},{_K['k']},{_K['k']}\n"
        for d in ("2026-09-25", "2026-09-26")
    ),
    "x1_wyniki.csv": "date,equity,drawdown,r_x1\n"
    f"2026-09-26,{_K['kapitał']},{_K['obsunięcie']},{_K['zwrot dnia']}\n",
    "sygnaly.csv": "as_of,component,symbol,exposure,margin,k,today\n"
    + "".join(
        f"{d},{c},BTCUSDT,{_K['ekspozycja']},{_K['depozyt']},{_K['k']},True\n"
        for d in ("2026-09-25", "2026-09-26")
        for c in ("trend", "coinbase")
    ),
    "x1_sygnaly.csv": "as_of,symbol,weight\n"
    f"2026-09-26,SOLUSDT,{_K['waga X1']}\n2026-09-26,XRPUSDT,-{_K['waga X1']}\n",
    "stan_rynku.csv": "date,btc_vol30,vol_stan,btc_r90,trend90\n"
    f"2026-09-26,{_K['zmienność']},średnia,{_K['r90']},1\n",
    "carry_wyniki.csv": "date,rozliczenia,komplet,suma_stawek,koszt,netto,netto_skum\n"
    f"2026-09-29,3,True,{_K['funding']},{_K['funding']},{_K['carry netto']},{_K['carry netto']}\n",
    # Linie logu: kanarek w polach kapitał i obsunięcie, w każdym polu tekstowym, w polu X1
    # z komunikatem błędu (także w linii ciągu komunikatu) i w nowym, nieznanym polu.
    "przebiegi.log": (
        "2026-09-26T02:30:05+00:00"
        f" | as_of 2026-09-26;{_K['kapitał']} | binance 2026-09-26x{_K['ekspozycja']}"
        f" | premia {_K['depozyt']} | sygnały +147 | wyniki +0 | kapitał {_K['kapitał']}"
        f" | obsunięcie {OBS_PROC}% | OK {_K['kapitał']}"
        f" | X1 sygnały +70 wyniki +0 kapitał {_K['kapitał']} obsunięcie {OBS_PROC}% OK"
        f" | stan rynku +1 kapitał {_K['kapitał']} | F&G +1"
        f" | carry BŁĄD ValueError: could not convert '{_K['carry netto']}'"
        f" | nowe pole {_K['r90']} | historia zmieniona: 0\n"
        "2026-09-27T02:30:05+00:00"
        " | as_of 2026-09-26 | binance 2026-09-26 | premia 2026-09-26"
        f" | sygnały +147 | wyniki +1 | kapitał {_K['kapitał']} | obsunięcie {OBS_PROC}%"
        f" | STOP {_K['obsunięcie']}"
        f" | X1 sygnały +0 wyniki +0 kapitał {_K['kapitał']} obsunięcie {OBS_PROC}%"
        f" BŁĄD ValueError: could not convert string to float: '{_K['waga X1']}'\n"
        f"druga linia komunikatu {_K['zwrot dnia']}"
        f" | stan rynku {_K['zmienność']} | F&G BŁĄD Value Error {_K['kapitał']}"
        f" | carry spóźnione {_K['carry netto']}, brak pliku | carry zmiany 1"
        f" | nowe pole BŁĄD KeyError: {_K['funding']} | pole {_K['r90']} BŁĄD KeyError"
        f" | kapitał {_K['kapitał']} BŁĄD x{_K['kapitał']} | historia zmieniona: 0\n"
    ),
}
TEMATY_KANARKA = (
    "Dziennik: przebieg 2026-09-26 (host1)",
    f"Dziennik: przebieg 2026-09-26 (laptop {_K['kapitał']})",
)


def _bez_kanarka(tekst: str) -> None:
    widac = [z for z in ZAKAZANE if z in tekst]
    assert not widac, f"zapis wartości wyniku w wyjściu: {widac}"


def test_d2_zapisy_kanarka_nie_zbiegaja_sie_z_danymi_mechaniki():
    """Zakazane zapisy są charakterystyczne: jest ich dużo, każdy ma kropkę między cyframi, a wyjścia
    zdrowego repo bez kanarka (daty, liczniki, czasy, skrót) nie zawierają żadnego."""
    assert len(ZAKAZANE) > 40 and all(re.search(r"[0-9]\.[0-9]", z) for z in ZAKAZANE)
    assert _zapisy("funding", KANARKI["funding"]) == {"0.000777"}
    assert {"1.23", "1.235", "1.2346", "123.5", "123.46", "23.5", "23.46"} <= set(ZAKAZANE)
    runs, _ = sd.parse_log(FILES["przebiegi.log"])
    _bez_kanarka(json.dumps([sd.rekord_strony(r) for r in runs], ensure_ascii=False))
    with pytest.raises(AssertionError):
        _bez_kanarka(json.dumps(runs, ensure_ascii=False).replace("1.0069", KANARKI["kapitał"]))


@needs_git
def test_d2_kanarek_nie_wychodzi_ze_stanu_kontroli_ani_wydruku(tmp_path, capsys, zegar):
    repo = str(_repo2(tmp_path, PLIKI_KANARKA, TEMATY_KANARKA))
    # dane sztuczne naprawdę niosą kanarka tam, gdzie stary format go pokazywał
    runs, bad = sd.parse_log(PLIKI_KANARKA["przebiegi.log"])
    assert bad == 0 and len(runs) == 2 and runs[-1]["eq"] == float(KANARKI["kapitał"])
    assert KANARKI["zwrot dnia"] in runs[-1]["x1"] and KANARKI["zmienność"] in runs[-1]["stan"]

    stan, n = sd.stan_strony(repo, NOW)
    assert n == 2
    _sprawdz_liste_pol(stan)
    _bez_kanarka(json.dumps(stan))
    _bez_kanarka(json.dumps(stan, ensure_ascii=False))
    assert stan["log_tail"][0]["as_of"] == stan["log_tail"][0]["binance"] == "inne"
    assert stan["log_tail"][0]["premia"] == stan["log_tail"][0]["stan"] == "inne"
    assert stan["log_tail"][0]["carry"] == "BŁĄD ValueError"
    assert (stan["last_run"]["stan"], stan["last_run"]["carry"]) == ("inne", "inne, brak pliku")
    assert stan["health"]["hosts_last_day"] == ["host1", "inne"]

    rekord = sd.last_record(PLIKI_KANARKA["przebiegi.log"])
    assert KANARKI["kapitał"] in rekord and KANARKI["zwrot dnia"] in rekord
    kontrole = sd.kontrole_strony(stan, rekord)
    for element in kontrole:
        _bez_kanarka(element)
    assert kontrole == [
        "(d) ostatni dzień zapisało 2 maszyn: host1, inne",
        "(f) carry: inne, brak pliku",
        "(g) carry: przeliczenie różni się od zapisu w 1 dniu (poprzednio 0)",
        "(h) X1: BŁĄD ValueError",
        "(h) F&G: BŁĄD",
        "(h) nowe pole: BŁĄD KeyError",
        "(h) pole: BŁĄD KeyError",
        "(h) kapitał: BŁĄD",
    ]
    _bez_kanarka(sd.verdict_line(stan, kontrole))
    _bez_kanarka(sd.verdict_line(stan, []))

    out = tmp_path / "stan.json"
    assert sd.main([repo, str(out)]) == 0
    captured = capsys.readouterr()
    _bez_kanarka(captured.out + captured.err)
    _bez_kanarka(out.read_text(encoding="utf-8"))
    assert captured.err == "" and captured.out.splitlines()[-1] == sd.verdict_line(stan, kontrole)
    assert json.loads(out.read_text(encoding="utf-8")) == stan


@needs_git
@pytest.mark.parametrize(
    "miejsce", ["stan_strony", "require_nonempty", "last_record", "kontrole_strony"]
)
@pytest.mark.parametrize(
    "typ", [ValueError, KeyError, RuntimeError, OSError], ids=lambda t: t.__name__
)
def test_d2_wyjatek_z_kanarkiem_daje_sama_nazwe_typu(tmp_path, capsys, monkeypatch, miejsce, typ):
    def wybuch(*args, **kw):
        raise typ(f"could not convert string to float: '{KANARKI['kapitał']}'")

    monkeypatch.setattr(sd, miejsce, wybuch)
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo2(tmp_path, PLIKI_KANARKA, TEMATY_KANARKA)), str(out)]) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", f"BŁĄD: {typ.__name__}\n")
    assert not out.exists()


@needs_git
@pytest.mark.parametrize(
    "plik, tresc, kod, err, f",
    [
        (  # brak kolumny as_of: stanu nie ma, na stderr sama nazwa typu
            "sygnaly.csv",
            f"data,exposure\n2026-09-26,{_K['ekspozycja']}\n",
            1,
            "BŁĄD: KeyError\n",
            None,
        ),
        (  # zła liczba rozliczeń: komunikat wyjątku niósłby wartość z pliku
            "carry_wyniki.csv",
            f"date,rozliczenia,komplet,netto\n2026-09-29,{_K['kapitał']}x,True,{_K['carry netto']}\n",
            0,
            "",
            "(f) carry: nie da się odczytać carry_wyniki.csv (ValueError)",
        ),
        (  # ułamek w liczbie rozliczeń: zostaje część całkowita, plik się czyta
            "carry_wyniki.csv",
            f"date,rozliczenia,komplet,netto\n2026-09-29,{_K['kapitał']},True,{_K['carry netto']}\n",
            0,
            "",
            None,
        ),
        (  # data z dopiskiem: wiersz pominięty (dziura w mechanice), dopisek nie przechodzi
            "carry_wyniki.csv",
            f"date,rozliczenia,komplet,netto\n2026-09-29 {_K['kapitał']},3,True,{_K['carry netto']}\n",
            0,
            "",
            None,
        ),
        ("przebiegi.log", f"kapitał {_K['kapitał']} bez formatu\n", 1, "BŁĄD: ValueError\n", None),
    ],
    ids=["sygnaly-bez-kolumny", "carry-zla-liczba", "carry-ulamek", "carry-zla-data", "log-smieci"],
)
def test_d2_popsuty_plik_nie_wypuszcza_kanarka(tmp_path, capsys, zegar, plik, tresc, kod, err, f):
    files = {**PLIKI_KANARKA, plik: tresc}
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo2(tmp_path, files, TEMATY_KANARKA)), str(out)]) == kod
    captured = capsys.readouterr()
    _bez_kanarka(captured.out + captured.err)
    assert captured.err == err and out.exists() == (kod == 0)
    if kod == 0:
        _bez_kanarka(out.read_text(encoding="utf-8"))
        stan = json.loads(out.read_text(encoding="utf-8"))
        _sprawdz_liste_pol(stan)
        assert (f in captured.out) if f else ("carry_wyniki.csv" not in captured.out)
        assert stan["carry"]["settlements"] in ([], [1])


WYNIKOWE = ("wyniki.csv", "x1_wyniki.csv", "x1_sygnaly.csv", "stan_rynku.csv")


@needs_git
def test_d2_strona_nie_prosi_gita_o_pliki_wyniku(tmp_path, capsys, monkeypatch):
    """Nowa droga (`stan_strony` i całe `main`) w ogóle nie czyta plików wyniku; stara (`build_state`)
    czyta — tym test dowodzi, że podsłuch na `git` widzi takie prośby."""
    repo = str(_repo2(tmp_path, PELNE, TEMATY_PELNE))
    prosby, prawdziwy = [], sd.git

    def podsluch(repo, *args, **kw):
        prosby.append(args)
        return prawdziwy(repo, *args, **kw)

    monkeypatch.setattr(sd, "git", podsluch)
    sd.stan_strony(repo, NOW)
    assert sd.main([repo, str(tmp_path / "stan.json")]) == 0
    capsys.readouterr()
    pokazane = {a[1] for a in prosby if a[0] == "show"}
    assert pokazane == {
        f"{sd.REF}:dziennik/{n}" for n in ("przebiegi.log", "sygnaly.csv", sd.CARRY_CSV)
    }
    assert not [a for a in prosby for czesc in a for n in WYNIKOWE if czesc.endswith("/" + n)]
    assert {a[0] for a in prosby} == {"log", "show", "rev-parse"}

    prosby.clear()
    sd.build_state(repo, NOW)
    assert {f"{sd.REF}:dziennik/{n}" for n in WYNIKOWE} <= {a[1] for a in prosby if a[0] == "show"}


@needs_git
def test_kolumny_oddaja_tylko_wskazane_kolumny(tmp_path):
    repo = str(_repo2(tmp_path, PLIKI_KANARKA))
    assert sd.kolumny(repo, "sygnaly.csv", "as_of") == [("2026-09-25",)] * 2 + [("2026-09-26",)] * 2
    assert sd.kolumny(repo, sd.CARRY_CSV, "date", "komplet", "rozliczenia") == [
        ("2026-09-29", "True", "3")
    ]
    assert sd.kolumny(repo, "nie_ma.csv", "as_of") == []
    with pytest.raises(KeyError):
        sd.kolumny(repo, "sygnaly.csv", "nie_ma")


# ------------------------------------------------------------------ D3: wrogie napisy


WROGIE_NAPISY = [
    ("log_tail[].binance", "2026-09-26x", "inne"),
    ("log_tail[].as_of", "2026-09-26;1.234567", "inne"),
    ("log_tail[].premia", "2026-13-45", "inne"),  # forma daty, ale nie dzień kalendarza
    ("log_tail[].day", "2026-09-26\n", "inne"),
    ("log_tail[].binance", "٢٠٢٦-٠٩-٢٦", "inne"),  # cyfry spoza ASCII
    ("health.latest_as_of", "1.234567", "inne"),
    ("log_tail[].stan", "+1 kapitał 1.234567", "inne"),
    ("log_tail[].stan", "+1234567", "inne"),
    ("log_tail[].stan", "+1.234567", "inne"),
    ("log_tail[].stan", "1.234567", "inne"),
    ("log_tail[].stan", "BŁĄD ValueError: could not convert '1.234567'", "BŁĄD ValueError"),
    ("log_tail[].stan", "BŁĄD Value Error 1.234567", "BŁĄD"),
    ("log_tail[].stan", "x BŁĄD KeyError", "inne"),
    ("log_tail[].carry", "BŁĄD ValueError: could not convert '1.234567'", "BŁĄD ValueError"),
    ("log_tail[].carry", "BŁĄD Value Error 1.234567", "BŁĄD"),
    ("log_tail[].carry", "BŁĄD x1.234567", "BŁĄD"),
    ("log_tail[].carry", "BŁĄD 1.234567", "BŁĄD"),
    ("log_tail[].carry", "BŁĄD KeyError 1.234567", "BŁĄD"),
    ("log_tail[].carry", "BŁĄD: 1.234567", "BŁĄD"),
    (
        "log_tail[].carry",
        "spóźnione, brak pliku, BŁĄD OSError, spóźnione 1.234567, 0.087654",
        "spóźnione, brak pliku, BŁĄD OSError, inne, inne",
    ),
    ("carry.criteria.timeliness.last_trouble.what", "spóźnione (1.234567)", "inne"),
    ("commits[].host", "laptop (kapitał 1.234567)", "inne"),
    ("commits[].host", "laptop 1.234567", "inne"),
    ("commits[].host", "laptop\n", "inne"),
    ("commits[].host", "a" * 41, "inne"),
    ("health.hosts_last_day[]", "łaptop", "inne"),
    ("repo.head", "abc1234 1.234567", None),
    ("repo.head", "ABC1234", None),
    ("repo.head", "abc123", None),
    ("repo.head_ts", "1.234567", None),
    ("repo.head_ts", "2026-09-26T02:30:05+00:00 1.234567", None),
    ("commits[].ts", "kapitał 1.234567", None),
    ("carry.error", "Value Error 1.234567", "inne"),
    ("carry.error", "ValueError: 1.234567", "inne"),
    ("carry.error", "x1.234567", "inne"),
]


@pytest.mark.parametrize(
    "sciezka, tekst, wynik", WROGIE_NAPISY, ids=[f"n{i:02d}" for i in range(len(WROGIE_NAPISY))]
)
def test_d3_wrogi_napis_dostaje_forme_dozwolona(sciezka, tekst, wynik):
    assert sd.forma(sciezka, tekst) == wynik
    _bez_kanarka(str(sd.forma(sciezka, tekst)))


DOBRE_NAPISY = [
    ("log_tail[].as_of", "2026-09-26"),
    ("log_tail[].stan", ""),
    ("log_tail[].stan", "+0"),
    ("log_tail[].stan", "+123456"),
    ("log_tail[].stan", "2026-09-26"),
    ("log_tail[].stan", "BŁĄD KeyError"),
    ("log_tail[].stan", "BŁĄD"),
    ("log_tail[].carry", ""),
    ("log_tail[].carry", "spóźnione"),
    ("log_tail[].carry", "brak pliku, BŁĄD requests.exceptions.ConnectionError"),
    ("commits[].host", ""),
    ("commits[].host", "host-1.lan_2"),
    ("repo.head", "0123abc"),
    ("repo.head_ts", "2026-09-27T02:31:00+02:00"),
    ("generated_at", "2026-09-27T06:30+00:00"),
    ("carry.error", "OverflowError"),
]


@pytest.mark.parametrize(
    "sciezka, tekst", DOBRE_NAPISY, ids=[f"n{i:02d}" for i in range(len(DOBRE_NAPISY))]
)
def test_d3_dobra_forma_przechodzi_bez_zmiany(sciezka, tekst):
    assert sd.forma(sciezka, tekst) == tekst


def test_d3_forma_czasu_ucina_ulamki_sekund_i_odrzuca_nie_teksty():
    assert (
        sd.forma("repo.head_ts", "2026-09-27T02:31:05.328711+00:00") == "2026-09-27T02:31:05+00:00"
    )
    assert sd.forma("commits[].ts", "2026-09-27T02:31:05.328711+00:00") == "2026-09-27T02:31+00:00"
    for sciezka in (
        "log_tail[].as_of",
        "commits[].host",
        "repo.head",
        "carry.error",
        "log_tail[].stan",
    ):
        assert sd.forma(sciezka, 1.234567) is None and sd.forma(sciezka, None) is None
    for sciezka in ("v", "log_tail[].sig", "carry.complete[]", "health", "commits"):
        with pytest.raises(ValueError):
            sd.forma(sciezka, "1.234567")
    with pytest.raises(KeyError):
        sd.forma("r1.equity", "1.234567")


def test_d3_commity_strony_maszyna_po_formie():
    text = "\n".join(
        [
            "2026-09-27T04:31:05+02:00|Dziennik: przebieg 2026-09-26 (laptop (kapitał 1.234567))",
            "2026-09-27T02:30:00+00:00|Dziennik: przebieg 2026-09-26 (host1)",
            "kapitał 1.234567|Dziennik: przebieg 2026-09-25",
            "2026-09-26T02:30:00+00:00|Dziennik: przebieg 2026-13-45 (host1)",
            "2026-09-26T02:30:00+00:00|inny commit 1.234567",
        ]
    )
    assert sd.commity_strony(text) == [
        {"ts": "2026-09-27T02:31+00:00", "date": "2026-09-26", "host": "inne"},
        {"ts": "2026-09-27T02:30+00:00", "date": "2026-09-26", "host": "host1"},
        {"ts": None, "date": "2026-09-25", "host": ""},
    ]
    _bez_kanarka(json.dumps(sd.commity_strony(text)))


X1_WROGIE = (
    " | X1 sygnały +0 wyniki +0 kapitał 1.234567 obsunięcie 8.7654%"
    " BŁĄD ValueError: could not convert string to float: '1.234567'"
)


WROGIE_POLA = [
    (X1_WROGIE, [("X1", "BŁĄD ValueError")]),
    (X1 + " | F&G BŁĄD Value Error 1.234567", [("F&G", "BŁĄD")]),
    (X1 + " | F&G BŁĄD 1.234567", [("F&G", "BŁĄD")]),
    (X1 + " | F&G BŁĄD x1.234567", [("F&G", "BŁĄD")]),
    (X1 + " | F&G BŁĄD", [("F&G", "BŁĄD")]),
    (X1 + " | F&G +1 BŁĄD KeyError: '1.234567'", [("F&G", "BŁĄD KeyError")]),
    (X1 + " | rozbicie +2 (x1 BŁĄD ValueError)", [("rozbicie", "BŁĄD ValueError")]),
    (X1 + " | rozbicie +2 (x1 BŁĄD ValueError) 1.234567", [("rozbicie", "BŁĄD ValueError")]),
    (X1 + " | nowe pole BŁĄD KeyError: 1.234567", [("nowe pole", "BŁĄD KeyError")]),
    (X1 + " | pole1 x BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | pole 1.234567 BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | kapitał 1.234567 BŁĄD KeyError", [("kapitał", "BŁĄD KeyError")]),
    (X1 + " | a b c d e BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | a b c d BŁĄD KeyError", [("a b c d", "BŁĄD KeyError")]),
    (X1 + " | a_b BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | a  b BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | k=1.4142; BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | BŁĄD KeyError: 1.234567", [("pole", "BŁĄD")]),
    (X1 + " | BŁĄD KeyError", [("pole", "BŁĄD KeyError")]),
    (X1 + " | pliki świec BŁĄD brak AAAUSDT, BBBUSDT", [("pliki świec", "BŁĄD")]),
    (X1 + " | rozliczenie BŁĄD bez ceny mark AAAUSDT", [("rozliczenie", "BŁĄD")]),
    (X1 + " | rejestr rozliczeń BŁĄD KeyError", [("rejestr rozliczeń", "BŁĄD KeyError")]),
    (X1 + " | carry BŁĄD ValueError: 1.234567", []),
    (X1, []),
]


@pytest.mark.parametrize(
    "pola, wynik", WROGIE_POLA, ids=[f"n{i:02d}" for i in range(len(WROGIE_POLA))]
)
def test_d3_bledy_pol_sama_nazwa_pola_i_wyjatku(pola, wynik):
    rekord = HEAD + pola + TAIL
    assert sd.parse_log(rekord)[1] == 0
    assert sd.bledy_pol(rekord) == wynik
    assert [n for n, _ in sd.error_fields(rekord)] != [] or wynik == []  # te same pola co stara (h)
    assert len(sd.error_fields(rekord)) == len(wynik)
    _bez_kanarka(json.dumps(sd.bledy_pol(rekord), ensure_ascii=False))
    _bez_kanarka(" ".join(sd.kontrole_strony(_stan2(), rekord)))


_ZNAKI = "abxKVEeor01234567.:;,()+-_ 'ŁĄBDłąśćż\n|"
_WROGIE = st.one_of(
    st.text(st.sampled_from(_ZNAKI), max_size=40),
    st.sampled_from(
        ["BŁĄD ", "spóźnione", "brak pliku", ", ", "2026-09-26", "+1", "1.234567", "inne"]
    ),
)
_TEKSTOWE = [p for p, f in LISTA_DOZWOLONYCH.items() if f in FORMY_TESTU]


@settings(max_examples=300, deadline=None)
@given(czesci=st.lists(_WROGIE, min_size=1, max_size=5), sciezka=st.sampled_from(_TEKSTOWE))
def test_d3_forma_dowolnego_tekstu_jest_dozwolona(czesci, sciezka):
    """Dowolny tekst: wynik `forma` to None albo tekst w formie swojej ścieżki (własna tablica testu),
    forma jest stała (drugie przejście nic nie zmienia) i — poza nazwą maszyny, której forma dopuszcza
    cyfry i kropki — nie zawiera zapisu liczby z ułamkiem."""
    wynik = sd.forma(sciezka, "".join(czesci))
    if wynik is None:
        assert LISTA_DOZWOLONYCH[sciezka] in ("czas", "czas_min", "skrot")
        return
    assert re.fullmatch(FORMY_TESTU[LISTA_DOZWOLONYCH[sciezka]], wynik)
    assert sd.forma(sciezka, wynik) == wynik
    if LISTA_DOZWOLONYCH[sciezka] != "host":
        assert not re.search(r"[0-9][.,][0-9]", wynik)


@settings(max_examples=300, deadline=None)
@given(pola=st.lists(st.text(st.sampled_from(_ZNAKI.replace("|", "")), max_size=30), max_size=5))
def test_d3_bledy_pol_dowolnego_rekordu(pola):
    """Dowolne pola rekordu: (h) strony podaje nazwę pola (znane pole, do czterech słów z samych liter
    albo „pole”) i „BŁĄD” z samą nazwą typu — te same pola co `error_fields`, bez ich treści."""
    rekord = (
        HEAD + "".join(f" | {p} BŁĄD {q}" for p, q in zip(pola, reversed(pola), strict=True)) + TAIL
    )
    wynik = sd.bledy_pol(rekord)
    assert len(wynik) == len(sd.error_fields(rekord))
    for nazwa, blad in wynik:
        assert nazwa in sd.SIDE_FIELDS or re.fullmatch(r"[^\W\d_]+(?: [^\W\d_]+){0,3}", nazwa)
        assert not re.search(r"[0-9]", nazwa) or nazwa in sd.SIDE_FIELDS
        assert re.fullmatch(rf"BŁĄD(?: {_NAZWA})?", blad)
    for linia in sd.kontrole_strony(_stan2(), rekord):
        assert re.fullmatch(rf"\(h\) [^:]+: BŁĄD(?: {_NAZWA})?", linia)


# ------------------------------------------------------------------ D4, D5: powiadomienie i kontrole strony


def _stan2(**kw) -> dict:
    """Wycinek stanu strony (v = 2), z którego korzystają kontrole i powiadomienie."""
    s = {
        "generated_at": "2026-09-27T06:30+00:00",
        "expected_as_of": "2026-09-26",
        "log_unparsed": 0,
        "health": {"latest_as_of": "2026-09-26", "hosts_last_day": ["host1"]},
        "criteria": {"consistency": {"after_first_result": 0}},
        "last_run": {"carry": ""},
        "carry": {"error": None, "criteria": {"consistency": {"last": 0, "prev": 0}}},
        "r1": None,
        "x1": None,
        "thresholds": None,
    }
    for path, value in kw.items():
        node = s
        *head, last = path.split("__")
        for key in head:
            node = node[key]
        node[last] = value
    return s


@pytest.mark.parametrize(
    "kw, expected",
    [
        ({}, []),
        (
            {"health__latest_as_of": "2026-09-25"},
            ["(a) dane za 2026-09-25, oczekiwane za 2026-09-26"],
        ),
        ({"health__latest_as_of": None}, ["(a) dane za brak, oczekiwane za 2026-09-26"]),
        (
            {"health__latest_as_of": "2026-09-25 kapitał 1.234567"},
            ["(a) dane za inne, oczekiwane za 2026-09-26"],
        ),
        (
            {"criteria__consistency__after_first_result": 2},
            [
                "(b) dane policzone od nowa różnią się od zapisu (zapis nietknięty), "
                "zdarzeń po pierwszym wyniku: 2"
            ],
        ),
        (
            {"health__hosts_last_day": ["host1", "host2"]},
            ["(d) ostatni dzień zapisało 2 maszyn: host1, host2"],
        ),
        (
            {"health__hosts_last_day": ["host1", "laptop (kapitał 1.234567)"]},
            ["(d) ostatni dzień zapisało 2 maszyn: host1, inne"],
        ),
        ({"log_unparsed": 3}, ["(e) nieczytelne linie przebiegi.log: 3"]),
        ({"carry": None, "last_run": None}, []),
        ({"last_run__carry": "spóźnione"}, ["(f) carry: spóźnione"]),
        (
            {"last_run__carry": "brak pliku, BŁĄD ValueError: could not convert '1.234567'"},
            ["(f) carry: brak pliku, BŁĄD ValueError"],
        ),
        ({"last_run__carry": "spóźnione 1.234567"}, ["(f) carry: inne"]),
        (
            {"carry__error": "KeyError"},
            ["(f) carry: nie da się odczytać carry_wyniki.csv (KeyError)"],
        ),
        (
            {"carry__error": "KeyError: '1.234567'"},
            ["(f) carry: nie da się odczytać carry_wyniki.csv (inne)"],
        ),
        (
            {"carry__criteria__consistency": {"last": 1, "prev": 0}},
            ["(g) carry: przeliczenie różni się od zapisu w 1 dniu (poprzednio 0)"],
        ),
        (
            {"carry__criteria__consistency": {"last": 3, "prev": 1}},
            ["(g) carry: przeliczenie różni się od zapisu w 3 dniach (poprzednio 1)"],
        ),
        ({"carry__criteria__consistency": {"last": 2, "prev": 2}}, []),
    ],
    ids=[
        "zdrowy",
        "a",
        "a-brak-daty",
        "a-data-z-dopiskiem",
        "b",
        "d",
        "d-maszyna-z-dopiskiem",
        "e",
        "bez-carry-i-przebiegu",
        "f-klopot",
        "f-blad-z-komunikatem",
        "f-dopisek",
        "f-blad-odczytu",
        "f-blad-odczytu-z-komunikatem",
        "g-1",
        "g-3",
        "g-trwala",
    ],
)
def test_kontrole_strony_podaja_tylko_daty_liczniki_i_maszyny(kw, expected):
    s = _stan2(**kw)
    probs = sd.kontrole_strony(s)
    assert probs == expected
    _bez_kanarka(" ".join(probs))
    oczekiwane = (
        ("UWAGA: " + "; ".join(expected) + ".")
        if expected
        else ("Dziennik odświeżony: dane za 2026-09-26.")
    )
    assert sd.verdict_line(s, probs) == oczekiwane


def test_d4_blad_x1_daje_h_z_sama_nazwa_wyjatku():
    line = HEAD + X1_ERR + REST12 + TAIL
    assert sd.kontrole_strony(_stan2(), line) == ["(h) X1: BŁĄD ValueError"]
    assert (
        sd.verdict_line(_stan2(), ["(h) X1: BŁĄD ValueError"]) == "UWAGA: (h) X1: BŁĄD ValueError."
    )
    wiele = (
        HEAD
        + X1
        + " | stan rynku BŁĄD ValueError | F&G +0 | transakcje BŁĄD KeyError"
        + " | opisy strategii BŁĄD TypeError | rozbicie +2 (x1 BŁĄD ValueError)"
        + " | fazy +14 (x1 BŁĄD ValueError) | koszyk BŁĄD KeyError | carry BŁĄD OSError"
        + TAIL
    )
    s = _stan2(health__latest_as_of="2026-09-25", last_run__carry="BŁĄD OSError")
    assert sd.kontrole_strony(s, wiele) == [
        "(a) dane za 2026-09-25, oczekiwane za 2026-09-26",
        "(f) carry: BŁĄD OSError",
        "(h) stan rynku: BŁĄD ValueError",
        "(h) transakcje: BŁĄD KeyError",
        "(h) opisy strategii: BŁĄD TypeError",
        "(h) rozbicie: BŁĄD ValueError",
        "(h) fazy: BŁĄD ValueError",
        "(h) koszyk: BŁĄD KeyError",
    ]
    assert sd.kontrole_strony(_stan2(), "") == [] and sd.bledy_pol("") == []


@needs_git
def test_d4_zdrowe_repo_daje_dokladnie_zdanie_o_odswiezeniu(tmp_path, capsys, zegar):
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, FILES)), str(out)]) == 0
    captured = capsys.readouterr()
    linie = captured.out.splitlines()
    assert captured.err == "" and len(linie) == 2
    assert linie[1] == "Dziennik odświeżony: dane za 2026-09-26."
    assert re.fullmatch(
        re.escape(
            f"OK {out}: {out.stat().st_size} B, as_of 2026-09-26, przebiegi 2 (nieprzeczytane 0), "
        )
        + r"head [0-9a-f]{7,40}",
        linie[0],
    )
    assert (
        "wyniki" not in linie[0] and "kapitał" not in captured.out and "carry" not in captured.out
    )
    stan = json.loads(out.read_text(encoding="utf-8"))
    _sprawdz_liste_pol(stan)
    assert stan["generated_at"] == "2026-09-27T06:30+00:00"


@needs_git
def test_d4_blad_x1_w_ostatnim_przebiegu_main(tmp_path, capsys, zegar):
    files = {
        **FILES,
        "przebiegi.log": FILES["przebiegi.log"].splitlines()[0]
        + "\n"
        + HEAD
        + X1_WROGIE
        + TAIL
        + "\n",
    }
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, files)), str(out)]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "UWAGA: (h) X1: BŁĄD ValueError."
    _bez_kanarka(captured.out + captured.err + out.read_text(encoding="utf-8"))


# Obsunięcie nad dawnym progiem ostrzeżenia R1 (18,4 %) i X1 (55 %) w plikach wyniku i w linii logu.
PLIKI_OBSUNIECIA = {
    **FILES,
    "wyniki.csv": FILES["wyniki.csv"].replace("1.0025,0.0,", "0.6,0.4,"),
    "x1_wyniki.csv": "date,equity,drawdown,r_x1\n2026-09-26,0.3,0.7,-0.02\n",
    "przebiegi.log": FILES["przebiegi.log"]
    .replace("obsunięcie 0.1% | OK", "obsunięcie 40.0% | STOP")
    .replace("obsunięcie 3.7% OK", "obsunięcie 70.0% STOP"),
}
PO_TERMINIE = "Termin ukrycia wyniku minął; pełna strona wraca tylko decyzją użytkownika."


@needs_git
def test_d5_obsuniecie_nad_dawnym_progiem_nie_daje_c(tmp_path, capsys, zegar):
    repo = str(_repo(tmp_path, PLIKI_OBSUNIECIA))
    stary, _ = sd.build_state(repo, NOW)
    assert [p[:3] for p in sd.checks(stary)] == [
        "(c)",
        "(c)",
    ]  # dane naprawdę są nad dawnym progiem
    stan, _ = sd.stan_strony(repo, NOW)
    assert sd.kontrole_strony(stan, sd.last_record(PLIKI_OBSUNIECIA["przebiegi.log"])) == []
    # nawet gdyby ktoś dołożył do stanu stare pola wyniku, kontrole strony ich nie czytają
    assert (
        sd.kontrole_strony({**stan, "r1": stary["r1"], "x1": stary["x1"], "thresholds": sd.TH})
        == []
    )
    out = tmp_path / "stan.json"
    assert sd.main([repo, str(out)]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "Dziennik odświeżony: dane za 2026-09-26."
    assert "(c)" not in captured.out and "obsunięci" not in captured.out + captured.err


@needs_git
@pytest.mark.parametrize(
    "dzien, zdanie",
    [("2027-09-23", False), ("2027-09-24", True), ("2031-01-02", True)],
    ids=["w-dniu-terminu", "dzien-po", "lata-po"],
)
def test_d5_po_terminie_nic_nie_wraca_samo(tmp_path, capsys, zegar, dzien, zdanie):
    """Po UKRYTE_DO stan dalej nie ma wyniku i nie ma kontroli (c); do zdrowej linii dochodzi zdanie
    o decyzji użytkownika."""
    chwila = datetime.fromisoformat(f"{dzien}T04:35:00+00:00")
    zegar(chwila)
    wczoraj = date.fromordinal(chwila.date().toordinal() - 1).isoformat()
    files = {
        **PLIKI_OBSUNIECIA,
        "sygnaly.csv": PLIKI_OBSUNIECIA["sygnaly.csv"]
        + f"{wczoraj},trend,BTCUSDT,0.2,0.1,1.6,True\n",
    }
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, files)), str(out)]) == 0
    captured = capsys.readouterr()
    linia = f"Dziennik odświeżony: dane za {wczoraj}."
    assert captured.out.splitlines()[-1] == (linia + " " + PO_TERMINIE if zdanie else linia)
    assert "(c)" not in captured.out
    stan = json.loads(out.read_text(encoding="utf-8"))
    _sprawdz_liste_pol(stan)
    assert stan["v"] == 2 and stan["r1"] is None and stan["last_run"]["eq"] is None
    assert stan["generated_at"][:10] == dzien and stan["ukryte_do"] == "2027-09-23"


def test_d5_zdanie_o_terminie_tylko_po_dacie_i_tylko_w_zdrowej_linii():
    przed = _stan2(generated_at="2027-09-23T23:59+00:00")
    po = _stan2(generated_at="2027-09-24T00:00+00:00")
    assert sd.PO_TERMINIE == PO_TERMINIE
    assert sd.verdict_line(przed, []) == "Dziennik odświeżony: dane za 2026-09-26."
    assert sd.verdict_line(po, []) == "Dziennik odświeżony: dane za 2026-09-26. " + PO_TERMINIE
    assert sd.verdict_line(po, ["(e) nieczytelne linie przebiegi.log: 1"]) == (
        "UWAGA: (e) nieczytelne linie przebiegi.log: 1."
    )
    assert (
        sd.verdict_line(_stan2(generated_at=None), []) == "Dziennik odświeżony: dane za 2026-09-26."
    )
    assert sd.kontrole_strony(po) == []


# ------------------------------------------------------------------ D6: kody wyjścia i stderr


@pytest.mark.parametrize("argv", [[], ["a"], ["a", "b", "c"]], ids=["0", "1", "3"])
def test_d6_zle_argumenty_daja_kod_2(capsys, argv):
    assert sd.main(argv) == 2
    captured = capsys.readouterr()
    assert captured.err == "" and captured.out.startswith(
        "Użycie: python3 -I tools/strona_dziennika.py "
    )


@needs_git
@pytest.mark.parametrize(
    "wariant, kod, err",
    [
        ("zdrowe", 0, ""),
        ("pelne", 0, ""),
        ("dziurawe", 0, ""),
        ("blad-carry", 0, ""),
        ("bez-przebiegow", 1, "BŁĄD: ValueError\n"),
        ("bez-plikow", 1, "BŁĄD: ValueError\n"),
    ],
    ids=["zdrowe", "pelne", "dziurawe", "blad-carry", "bez-przebiegow", "bez-plikow"],
)
def test_d6_main_zwraca_tylko_0_1_2(tmp_path, capsys, wariant, kod, err):
    files, tematy = WARIANTY[wariant]
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo2(tmp_path, files, tematy)), str(out)]) == kod
    captured = capsys.readouterr()
    assert captured.err == err and out.exists() == (kod == 0)
    assert (captured.out == "") == (kod == 1)


@needs_git
def test_d6_brak_commitow_zapisu_i_zly_plik_wyjsciowy(tmp_path, capsys):
    repo = str(_repo2(tmp_path, FILES, ("inny temat",)))
    assert sd.main([repo, str(tmp_path / "stan.json")]) == 1
    assert capsys.readouterr().err == "BŁĄD: ValueError\n"
    dobre = str(_repo(tmp_path / "b", FILES))
    assert sd.main([dobre, str(tmp_path / "nie-ma-katalogu" / "stan.json")]) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "BŁĄD: FileNotFoundError\n")
    assert sd.main([str(tmp_path / "nie-ma-repo"), str(tmp_path / "stan.json")]) == 1
    assert capsys.readouterr().err == "BŁĄD: RuntimeError\n"
    assert not (tmp_path / "stan.json").exists()


def test_require_nonempty_sprawdza_sama_mechanike():
    pelny = {"log_tail": [{}], "health": {"latest_as_of": "2026-09-26"}, "commits": [{}]}
    sd.require_nonempty(pelny)  # bez r1, x1, daily: wynik nie jest potrzebny
    for zmiana, nazwa in (
        ({"log_tail": []}, "przebiegi"),
        ({"health": {"latest_as_of": None}}, "sygnały"),
        ({"commits": []}, "commity zapisu"),
    ):
        with pytest.raises(ValueError, match=rf"pusty stan dziennika \({nazwa}\)"):
            sd.require_nonempty({**pelny, **zmiana})


@needs_git
def test_d6_skrypt_w_trybie_izolowanym(tmp_path):
    """`python -I` w środowisku bez UTF-8 (tak uruchamia go rutyna): wydruk jest w UTF-8, kod 0;
    przy błędzie kod 1 i na stderr sama nazwa typu wyjątku."""
    skrypt = str(ROOT / "tools" / "strona_dziennika.py")
    env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C", "LANG": "C"}
    out = tmp_path / "stan.json"
    repo = str(_repo2(tmp_path, PLIKI_KANARKA, TEMATY_KANARKA))
    ok = subprocess.run(
        [sys.executable, "-I", skrypt, repo, str(out)], capture_output=True, env=env
    )
    assert ok.returncode == 0 and ok.stderr == b""
    linie = ok.stdout.decode("utf-8").splitlines()
    assert len(linie) == 2 and linie[0].startswith(
        f"OK {out}: {out.stat().st_size} B, as_of 2026-09-26, "
    )
    assert linie[1].startswith("UWAGA: (a) dane za 2026-09-26, oczekiwane za ")
    _bez_kanarka(ok.stdout.decode("utf-8") + out.read_text(encoding="utf-8"))
    _sprawdz_liste_pol(json.loads(out.read_text(encoding="utf-8")))
    zle = subprocess.run(
        [sys.executable, "-I", skrypt, str(tmp_path / "nie-ma-repo"), str(tmp_path / "x.json")],
        capture_output=True,
        env=env,
    )
    assert (zle.returncode, zle.stdout, zle.stderr) == (1, b"", "BŁĄD: RuntimeError\n".encode())
    brak = subprocess.run([sys.executable, "-I", skrypt], capture_output=True, env=env)
    assert brak.returncode == 2 and brak.stderr == b""


# ------------------------------------------------------------------ mechanika strony = mechanika odczytu


@needs_git
@pytest.mark.parametrize("wariant", ["zdrowe", "pelne", "dziurawe"])
def test_mechanika_strony_rowna_build_state(tmp_path, wariant):
    """Na czystych danych nowa droga daje te same liczby mechaniki co `build_state` (skrypt odczytu):
    kryteria, zdrowie zapisu, commity, noga carry bez wyniku i pola mechaniki rekordów logu. Spójność
    też, bo w tych wariantach jedna linia z różnicą to jedno zdarzenie (poprawka 16)."""
    files, tematy = WARIANTY[wariant]
    repo = str(_repo2(tmp_path, files, tematy))
    stary, n_stary = sd.build_state(repo, NOW)
    nowy, n_nowy = sd.stan_strony(repo, NOW)
    assert n_nowy == n_stary
    for k in ("completeness", "timeliness", "consistency"):
        assert nowy["criteria"][k] == stary["criteria"][k], k
    for k in (
        "generated_at",
        "expected_as_of",
        "repo",
        "start",
        "log_unparsed",
        "commits",
        "health",
    ):
        assert nowy[k] == stary[k], k
    jawne = [k for k in _REKORD if k not in ("x1_sig", "x1_res")]
    assert [{k: r[k] for k in jawne} for r in nowy["log_tail"]] == [
        {k: r[k] for k in jawne} for r in stary["log_tail"]
    ]
    assert {k: nowy["last_run"][k] for k in jawne} == {k: stary["last_run"][k] for k in jawne}
    for k in ("start", "check_from", "dates", "settlements", "complete", "criteria"):
        assert nowy["carry"][k] == stary["carry"][k], k
    if wariant == "pelne":
        assert nowy["criteria"]["timeliness"]["late"] == ["2026-09-30"]
        assert nowy["criteria"]["consistency"] == {"events": 1, "after_first_result": 1}
        assert nowy["carry"]["criteria"]["completeness"] == {
            "days": 2,
            "complete": 1,
            "incomplete": ["2026-10-01"],
            "missing": ["2026-09-30"],
        }
    if wariant == "dziurawe":
        assert nowy["criteria"]["completeness"]["missing"] == ["2026-09-24", "2026-09-25"]
        assert nowy["log_unparsed"] == 1 and nowy["health"]["history_events"][0]["n"] == 4


# ------------------------------------------------------------------ poprawka 16: zdarzenia, nie noce
def _przebiegi(pary) -> tuple[list[dict], list[dict]]:
    """[(licznik zmian, liczba nowych wyników)] noc po nocy → (rekordy parsera, rekordy strony)."""
    log = "".join(
        HEAD.replace("2026-09-27T02:30", f"2026-{10 + i // 28}-{1 + i % 28:02d}T02:30").replace(
            "wyniki +1", f"wyniki +{res}"
        )
        + f" | historia zmieniona: {n}\n"
        for i, (n, res) in enumerate(pary)
    )
    runs, bad = sd.parse_log(log)
    assert len(runs) == len(pary) and not bad
    return runs, [sd.rekord_strony(r) for r in runs]


@pytest.mark.parametrize(
    "pary, zdarzenia",
    [
        ([(0, 1), (0, 1)], []),
        ([(0, 1), (5, 1), (5, 1), (5, 1)], [(1, 5, False)]),  # ta sama różnica co noc = 1
        ([(0, 1), (5, 1), (7, 1), (7, 1), (2, 1)], [(1, 5, False), (2, 7, False), (4, 2, False)]),
        ([(0, 1), (5, 1), (0, 1), (5, 1)], [(1, 5, False), (3, 5, False)]),  # wróciła po przerwie
        ([(4, 0), (4, 0), (0, 0), (0, 1)], [(0, 4, True)]),  # przed pierwszym wynikiem
        ([(4, 0), (4, 1), (4, 1)], [(0, 4, True), (1, 4, False)]),  # trwa przez pierwszy wynik
    ],
    ids=["bez-roznic", "jedna-noc-w-noc", "inny-licznik", "po-przerwie", "przed", "przez-granice"],
)
def test_zdarzenia_historii(pary, zdarzenia):
    runs, rekordy = _przebiegi(pary)
    got = sd.zdarzenia_historii(runs, rekordy)
    assert [(e["ts"], e["n"], e["before_first_result"]) for e in got] == [
        (rekordy[i]["ts"], n, przed) for i, n, przed in zdarzenia
    ]


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.integers(0, 3), st.integers(0, 1)), min_size=1, max_size=40))
def test_zdarzenia_nie_gasza_kontroli(pary):
    """Zdarzeń jest najwyżej tyle, ile nocy z różnicą, a zero tylko wtedy, gdy zero jest takich nocy —
    osobno przed i po pierwszym wyniku. Kontrola (b) świeci więc wtedy, kiedy świeciła dotąd."""
    runs, rekordy = _przebiegi(pary)
    got = sd.zdarzenia_historii(runs, rekordy)
    pierwszy = next((i for i, (_, res) in enumerate(pary) if res > 0), len(pary))
    for przed, noce in ((True, pary[:pierwszy]), (False, pary[pierwszy:])):
        ile = sum(e["before_first_result"] is przed for e in got)
        z_roznica = sum(n > 0 for n, _ in noce)
        assert ile <= z_roznica and (ile == 0) == (z_roznica == 0)


@needs_git
def test_strona_liczy_zdarzenia_a_skrypt_odczytu_linie(tmp_path):
    """Trzy noce tej samej różnicy: strona 1 zdarzenie, `build_state` (skrypt odczytu) 3 linie."""
    files = dict(FILES)
    for godz in ("03:00", "03:10", "03:20"):
        files["przebiegi.log"] += (
            HEAD.replace("2026-09-27T02:30", f"2026-09-27T{godz}") + " | historia zmieniona: 2\n"
        )
    repo = str(_repo(tmp_path, files))
    strona, _ = sd.stan_strony(repo, NOW)
    odczyt, _ = sd.build_state(repo, NOW)
    assert strona["criteria"]["consistency"] == {"events": 1, "after_first_result": 1}
    assert odczyt["criteria"]["consistency"] == {"events": 3, "after_first_result": 3}
    assert [r["changed"] for r in strona["log_tail"]] == [r["changed"] for r in odczyt["log_tail"]]
    sd.sprawdz_stan(strona)


def test_napisy_strony_o_zmianach_wstecz():
    """Strona mówi, że zapis jest nietknięty, i nigdzie nie twierdzi, że dziennik zmienił zapis."""
    html = Path(sd.__file__).parents[1].joinpath("docs/strona_dziennik.html").read_text("utf-8")
    assert "Zapis dziennika jest nietknięty, różnią się dane wejściowe policzone od nowa" in html
    for stary in ("zmienił wcześniej zapisane", "dziennik zmienił coś", "zmieniono ${r.changed}"):
        assert stary not in html


@needs_git
def test_roznice_mechaniki_tylko_przy_zlej_formie(tmp_path):
    """Wiersz sygnałów z datą w złej formie jest pomijany (dziura), a przebieg z `as_of` w złej formie
    nie liczy się do spóźnień (`build_state` na takim logu w ogóle pada)."""
    files = {
        **FILES,
        "sygnaly.csv": FILES["sygnaly.csv"] + "2026-09-27x,trend,BTCUSDT,0.2,0.1,1.6,True\n",
        "przebiegi.log": FILES["przebiegi.log"]
        + HEAD.replace("2026-09-27T02:30", "2026-09-29T02:30").replace(
            "as_of 2026-09-26", "as_of 26.09"
        )
        + TAIL
        + "\n",
    }
    repo = str(_repo(tmp_path, files))
    stan, n = sd.stan_strony(repo, NOW)
    assert n == 3 and stan["health"]["latest_as_of"] == "2026-09-26"
    assert stan["last_run"]["as_of"] == "inne"
    assert stan["criteria"]["timeliness"] == {"days": 3, "late": []}
    with pytest.raises(ValueError):
        sd.build_state(repo, NOW)


@needs_git
def test_main_nie_wola_build_state_ani_starych_kontroli(tmp_path, capsys, monkeypatch, zegar):
    def zakaz(*args, **kw):
        raise AssertionError("main woła stary format")

    for nazwa in ("build_state", "checks", "carry_state", "parse_commits", "_positions"):
        monkeypatch.setattr(sd, nazwa, zakaz)
    out = tmp_path / "stan.json"
    assert sd.main([str(_repo(tmp_path, FILES)), str(out)]) == 0
    captured = capsys.readouterr()
    assert (
        captured.err == ""
        and captured.out.splitlines()[-1] == "Dziennik odświeżony: dane za 2026-09-26."
    )
    assert json.loads(out.read_text(encoding="utf-8"))["v"] == 2
