"""
Testy danych wejściowych dziennika (`backtest/journal_inputs.py`): ślad przebiegu (poprawka 14).

Plan: suma kontrolna (na co jest czuła, na co nie), porównanie z zakresem poprzedniego wpisu (nowy
dzień / ubytek dnia / inna wartość), lista różnic bez wartości, zapis tylko przez dopisanie (własność
w `hypothesis`), osłona błędów i pełny przebieg dziennika na danych syntetycznych.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backtest import journal_inputs as ji
from backtest import live_journal as lj
from tests.test_live_journal import _write_live
from tools import strona_dziennika as sd

DAY = pd.Timedelta(days=1)
NOW = pd.Timestamp("2026-11-20 02:30", tz="UTC")
AS_OF = pd.Timestamp("2026-11-19", tz="UTC")


def _candles(n: int = 30, seed: int = 0, end: pd.Timestamp = AS_OF) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    t = pd.date_range(end=end, periods=n, freq="D")
    return pd.DataFrame(
        {"open_time": t, "close": rng.uniform(1, 9, n), "quote_volume": rng.uniform(1e6, 1e8, n)}
    )


def _trace(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


# ------------------------------------------------------------------ suma kontrolna
def test_checksum_ignores_order_types_and_parquet_round_trip(tmp_path):
    df = _candles()
    want = ji.checksum(df)
    assert len(want) == ji.SUM_LEN and int(want, 16) >= 0
    assert ji.checksum(df.sample(frac=1, random_state=1)) == want
    assert ji.checksum(df[df.columns[::-1]]) == want
    df.to_parquet(tmp_path / "x.parquet", index=False)
    assert ji.checksum(pd.read_parquet(tmp_path / "x.parquet")) == want
    ints = df.assign(close=np.arange(len(df)))
    assert ji.checksum(ints) == ji.checksum(ints.assign(close=ints["close"].astype(float)))
    two = pd.concat([df.assign(symbol="A"), df.assign(symbol="B")])
    assert ji.checksum(two) == ji.checksum(two.iloc[::-1])


@settings(max_examples=60, deadline=None)
@given(
    row=st.integers(0, 29),
    col=st.sampled_from(["close", "quote_volume", "open_time"]),
    rel=st.floats(1e-12, 0.5),
)
def test_checksum_sees_any_single_change(row, col, rel):
    df = _candles()
    other = df.copy()
    if col == "open_time":
        other.loc[row, col] += pd.Timedelta(milliseconds=1)
    else:
        other.loc[row, col] = np.nextafter(other.loc[row, col] * (1 + rel), np.inf)
    assert ji.checksum(other) != ji.checksum(df)
    assert ji.checksum(df.drop(index=row)) != ji.checksum(df)


# ------------------------------------------------------------------ odcisk serii i porównanie z poprzednim
def test_series_row_new_day_missing_day_and_changed_value():
    old = _candles(30)
    prev = ji.series_row(old)
    assert (prev["wierszy"], prev["od"], prev["do"]) == (30, "2026-10-21", "2026-11-19")
    assert prev["historia"] == ji.NEW and prev["wierszy_poprz_zakres"] == ""

    extra = pd.DataFrame({"open_time": [AS_OF + DAY], "close": [5.0], "quote_volume": [1e6]})
    grown = pd.concat([old, extra], ignore_index=True)
    row = ji.series_row(grown, prev)
    assert row["suma"] != prev["suma"], "suma całej serii zmienia się co noc — sama nie wystarcza"
    assert (row["historia"], row["wierszy_poprz_zakres"], row["wierszy"]) == (ji.SAME, 30, 31)

    row = ji.series_row(grown.drop(index=12), prev)  # ubył dzień w środku
    assert (row["historia"], row["wierszy_poprz_zakres"], row["wierszy"]) == (ji.CHANGED, 29, 30)

    revised = grown.copy()
    revised.loc[12, "close"] *= 1.001  # te same dni, inna wartość
    row = ji.series_row(revised, prev)
    assert (row["historia"], row["wierszy_poprz_zakres"]) == (ji.CHANGED, 30)

    row = ji.series_row(grown.iloc[3:], prev)  # późniejszy początek serii
    assert (row["historia"], row["wierszy_poprz_zakres"]) == (ji.CHANGED, 27)


def test_series_row_intraday_times_empty_file_and_no_time_axis():
    t = pd.date_range("2026-11-18", periods=6, freq="8h", tz="UTC") + pd.Timedelta(milliseconds=3)
    fu = pd.DataFrame({"timestamp": t, "funding_rate": 1e-4})
    prev = ji.series_row(fu.iloc[:5])
    assert prev["do"] == t[4].isoformat(), "godzina rozliczenia z milisekundami w zapisie"
    assert ji.series_row(fu, prev)["historia"] == ji.SAME

    empty = ji.series_row(fu.iloc[:0])
    assert (empty["wierszy"], empty["od"], empty["do"]) == (0, "", "")
    assert ji.series_row(fu, empty)["historia"] == ji.NEW

    status = pd.DataFrame({"symbol": ["A", "B"], "status": ["TRADING", "TRADING"]})
    prev = ji.series_row(status)
    assert (prev["od"], prev["do"]) == ("", "")
    assert ji.series_row(status.iloc[::-1], prev)["historia"] == ji.SAME
    assert ji.series_row(status.assign(status="SETTLING"), prev)["historia"] == ji.CHANGED


def test_unfinished_coinbase_candle_is_not_in_trace():
    cb = _candles(30, end=AS_OF + DAY)  # ostatnia świeca = dziś, jeszcze trwa
    kept = ji.closed_rows(cb, ji.COINBASE_FILE, NOW)
    assert len(kept) == 29 and kept["open_time"].max() == AS_OF
    assert len(ji.closed_rows(cb, "BTCUSDT_1d.parquet", NOW)) == 30


# ------------------------------------------------------------------ lista różnic
def test_difference_rows_have_keys_only():
    rows = ji.difference_rows(
        {"wyniki.csv": ["2026-11-02:r_port"], "fng.csv": [], "sygnaly.csv": ["2026-11-02|x|3|A:k"]}
    )
    assert rows == [
        {
            "rodzaj": "roznica",
            "plik": "wyniki.csv",
            "klucz": "2026-11-02",
            "kolumna": "r_port",
        },
        {
            "rodzaj": "roznica",
            "plik": "sygnaly.csv",
            "klucz": "2026-11-02|x|3|A",
            "kolumna": "k",
        },
    ]


# ------------------------------------------------------------------ zapis: tylko dopisywanie
@settings(max_examples=25, deadline=None)
@given(
    nights=st.lists(
        st.tuples(st.integers(0, 40), st.integers(0, 3), st.integers(0, 5)), min_size=1, max_size=5
    ),
    foreign=st.sampled_from([b"", ",".join(ji.TRACE_COLS).encode() + b"\n", b"cos,innego\n1,2\n"]),
)
def test_trace_is_append_only(tmp_path_factory, nights, foreign):
    """Własność: po każdym przebiegu stara treść pliku jest dokładnym początkiem nowej."""
    root = tmp_path_factory.mktemp("slad")
    path, live = root / "dziennik" / ji.TRACE_CSV, root / "live"
    live.mkdir()
    if foreign:
        path.parent.mkdir()
        path.write_bytes(foreign)
    before = foreign
    for i, (n, seed, k) in enumerate(nights):
        _candles(n, seed).to_parquet(live / "BTCUSDT_1d.parquet", index=False)
        changes = {"wyniki.csv": [f"2026-11-{d + 1:02d}:r_port" for d in range(k)]}
        ji.append_trace(path, live, NOW + i * DAY, AS_OF + i * DAY, changes)
        after = path.read_bytes()
        assert after.startswith(before) and len(after) > len(before)
        added = after[len(before) :].decode("utf-8").splitlines()
        assert len(added) == 1 + k + (0 if before else 1)
        before = after
    assert before.count(b"przebieg,as_of,") <= 1


def test_unreadable_file_and_damaged_trace_are_not_fatal(tmp_path):
    live, path = tmp_path / "live", tmp_path / ji.TRACE_CSV
    live.mkdir()
    _candles(30).to_parquet(live / "BTCUSDT_1d.parquet", index=False)
    _candles(30, 1).to_parquet(live / "ETHUSDT_1d.parquet", index=False)
    assert ji.trace_error(path, live, NOW, AS_OF, {}) is None
    good = (live / "ETHUSDT_1d.parquet").read_bytes()
    (live / "ETHUSDT_1d.parquet").write_bytes(b"to nie jest parquet")
    assert ji.trace_error(path, live, NOW + DAY, AS_OF, {}) is None  # opis zostaje w śladzie
    t = _trace(path)
    assert list(t.columns) == ji.TRACE_COLS and len(t) == 4
    assert t["suma"].iloc[3].startswith("BŁĄD ") and t["historia"].iloc[2] == ji.SAME
    # po naprawie porównanie z ostatnim CZYTELNYM wpisem
    (live / "ETHUSDT_1d.parquet").write_bytes(good)
    assert ji.trace_error(path, live, NOW + 2 * DAY, AS_OF, {}) is None
    assert list(_trace(path)["historia"].iloc[4:]) == [ji.SAME, ji.SAME]
    # ślad bez znanych kolumn: dopisanie działa dalej, a błąd jest zgłoszony
    path.write_text("cos,innego\n1,2\n", encoding="utf-8")
    assert ji.trace_error(path, live, NOW, AS_OF, {}) == "BŁĄD odczytu KeyError"
    assert path.read_text(encoding="utf-8").startswith("cos,innego\n1,2\n")
    # nie da się zapisać (katalog zamiast pliku) → opis błędu zamiast wyjątku
    (tmp_path / "katalog").mkdir()
    assert ji.trace_error(tmp_path / "katalog", live, NOW, AS_OF, {}).startswith("BŁĄD ")


# ------------------------------------------------------------------ pełny przebieg dziennika
@pytest.fixture
def env(tmp_path, monkeypatch):
    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    for name in ("JOURNAL_START", "X1_START"):
        monkeypatch.setattr(lj, name, pd.Timestamp("2026-08-01", tz="UTC"))
    return src, tmp_path / "dziennik"


def _run(src: Path, jdir: Path) -> tuple[str, str]:
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    return text, (jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()[-1]


def _records(jdir: Path) -> dict[str, bytes]:
    views = {ji.TRACE_CSV, "transakcje_otwarte.csv", "strategie.csv"}
    return {p.name: p.read_bytes() for p in jdir.glob("*.csv") if p.name not in views}


def test_run_trace_explains_changed_input(env):
    """Zmiana jednej ceny Coinbase wstecz: ślad wskazuje tę serię i podaje tyle pól, ile licznik."""
    src, jdir = env
    _, line = _run(src, jdir)
    t = _trace(jdir / ji.TRACE_CSV)
    files = sorted(p.name for p in src.glob("*.parquet"))
    assert list(t["plik"]) == files and set(t["rodzaj"]) == {ji.SERIES}
    assert set(t["historia"]) == {ji.NEW} and set(t["przebieg"]) == {line[:19] + "Z"}
    assert "ślad" not in line and line.endswith("historia zmieniona: 0")
    records = _records(jdir)

    cb = pd.read_parquet(src / ji.COINBASE_FILE)
    revised = cb.copy()
    revised.loc[len(cb) - 40, "close"] *= 1.05
    revised.to_parquet(src / ji.COINBASE_FILE, index=False)
    _, line = _run(src, jdir)
    n = int(line.rsplit(": ", 1)[1])
    assert n > 0 and "ślad" not in line and _records(jdir) == records
    t = _trace(jdir / ji.TRACE_CSV).iloc[len(files) :]
    series, diff = t[t["rodzaj"] == ji.SERIES], t[t["rodzaj"] == ji.DIFFERENCE]
    assert list(series.loc[series["historia"] == ji.CHANGED, "plik"]) == [ji.COINBASE_FILE]
    assert len(diff) == n and not diff.duplicated(["plik", "klucz", "kolumna"]).any()
    assert set(diff["plik"]) <= set(records) and "wyniki.csv" in set(diff["plik"])
    # każdy klucz istnieje w swoim pliku, a wiersz różnicy nie niesie żadnej wartości
    assert (diff[ji.TRACE_COLS[6:]] == "").all().all()
    dates = set(pd.read_csv(jdir / "wyniki.csv", dtype=str)["date"])
    assert set(diff.loc[diff["plik"] == "wyniki.csv", "klucz"]) <= dates

    # ubytek jednego dnia: ta sama seria, o jeden wiersz mniej w zakresie poprzedniego wpisu
    revised.drop(index=len(cb) - 40).to_parquet(src / ji.COINBASE_FILE, index=False)
    _run(src, jdir)
    last = _trace(jdir / ji.TRACE_CSV)
    last = last[(last["rodzaj"] == ji.SERIES) & (last["plik"] == ji.COINBASE_FILE)].iloc[-2:]
    assert last["historia"].iloc[1] == ji.CHANGED
    assert int(last["wierszy_poprz_zakres"].iloc[1]) == int(last["wierszy"].iloc[0]) - 1


def test_run_trace_splits_x1_differences_by_file(env):
    src, jdir = env
    _run(src, jdir)
    path = src / "C05USDT_1d.parquet"
    df = pd.read_parquet(path)
    df.loc[len(df) - 30, ["open", "high", "low", "close"]] *= 1.2
    df.to_parquet(path, index=False)
    _, line = _run(src, jdir)
    t = _trace(jdir / ji.TRACE_CSV)
    diff = t[t["rodzaj"] == ji.DIFFERENCE]
    assert len(diff) == int(line.rsplit(": ", 1)[1]) > 0
    assert "x1_wyniki.csv" in set(diff["plik"]) and "x1" not in set(diff["plik"])


def test_run_survives_trace_failure(env, tmp_path):
    """Ślad nie do zapisania: pole „ślad BŁĄD <typ>” w logu, reszta plików jak bez błędu."""
    src, jdir = env
    _run(src, tmp_path / "ok")
    jdir.mkdir()
    (jdir / ji.TRACE_CSV).mkdir()
    text, line = _run(src, jdir)
    assert " | ślad BŁĄD " in line and line.endswith(" | historia zmieniona: 0")
    assert sd.LOG_RE.match(line) and [n for n, _ in sd.error_fields(line)] == ["ślad"]
    assert sd.bledy_pol(line)[0][0] == "ślad" and "ślad danych wejściowych" in text
    got = {p.name: p.read_bytes() for p in jdir.glob("*.csv") if p.is_file()}
    want = {p.name: p.read_bytes() for p in (tmp_path / "ok").glob("*.csv")}
    want.pop(ji.TRACE_CSV)
    assert got == want


# ------------------------------------------------------------------ poprawka 15: kompletność serii premii
def _prem(days: pd.DatetimeIndex) -> pd.Series:
    return pd.Series(np.linspace(-1e-3, 1e-3, len(days)), index=days)


@settings(max_examples=60, deadline=None)
@given(st.integers(3, 200), st.sets(st.integers(1, 198), max_size=25))
def test_missing_days_are_exactly_the_removed_ones(n, holes):
    """Zgłoszone dni = dni usunięte ze środka serii; dzień z NaN to też brak."""
    full = pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC")
    holes = sorted(h for h in holes if h < n - 1)
    prem = _prem(full)
    assert list(ji.missing_days(prem.drop(full[holes]), full[-1])) == list(full[holes])
    prem.iloc[holes] = np.nan
    assert list(ji.missing_days(prem, full[-1])) == list(full[holes])


def test_missing_days_up_to_as_of_only():
    full = pd.date_range("2026-01-01", periods=30, freq="D", tz="UTC")
    prem = _prem(full).drop(full[[20, 28]])
    assert list(ji.missing_days(prem, full[25])) == [
        full[20]
    ]  # dziura po as_of nie dotyczy przebiegu
    assert list(ji.missing_days(prem.iloc[:15], full[16])) == list(full[15:17])  # brak na końcu
    assert not len(ji.missing_days(prem.iloc[:0], full[5]))


def test_premium_gap_text():
    full = pd.date_range("2026-01-01", periods=60, freq="D", tz="UTC")
    assert ji.premium_gap(_prem(full), full[-1]) == (None, "")
    log, text = ji.premium_gap(_prem(full).drop(full[[5, 40]]), full[-1])
    assert log == "BŁĄD brak dni 2: 2026-01-06, 2026-02-10" and text == log.removeprefix("BŁĄD ")
    log, text = ji.premium_gap(_prem(full).drop(full[10:25]), full[-1])  # długa lista: log skrócony
    assert log.startswith("BŁĄD brak dni 15: …, 2026-01-16, ") and log.count("2026-") == 10
    assert text.startswith("brak dni 15: 2026-01-11, ") and text.count("2026-") == 15
    log, text = ji.premium_gap(pd.Series([1.0], index=["x"]), full[-1])  # błąd kontroli ≠ wyjątek
    assert log == "BŁĄD AttributeError" and "nie działa" in text


@pytest.mark.parametrize("name", [ji.COINBASE_FILE, "spot_BTC-USDT_8h.parquet"])
def test_run_reports_missing_premium_day(env, tmp_path, monkeypatch, name):
    """Brak dnia w Coinbase albo w spot: data w logu i na wydruku; pliki dziennika jak bez kontroli."""
    src, jdir = env
    text, line = _run(src, tmp_path / "komplet")
    assert "seria premii" not in line and "seria premii" not in text
    df = pd.read_parquet(src / name)
    times = pd.to_datetime(df["open_time" if "open_time" in df else "timestamp"], utc=True)
    day = times.max().normalize() - 20 * DAY
    df[times.dt.normalize() != day].to_parquet(src / name, index=False)
    text, line = _run(src, jdir)
    want = f"BŁĄD brak dni 1: {day.date()}"
    assert line.endswith(f" | seria premii {want} | historia zmieniona: 0")
    assert f"UWAGA: seria premii Coinbase: brak dni 1: {day.date()}" in text
    assert sd.LOG_RE.match(line) and sd.error_fields(line) == [("seria premii", want)]
    assert sd.bledy_pol(line) == [("seria premii", "BŁĄD")]
    # bez kontroli: te same pliki dziennika bajt w bajt i ta sama linia poza polem premii
    monkeypatch.setattr(lj, "premium_gap", lambda prem, as_of: (None, ""))
    _, plain = _run(src, tmp_path / "bez")
    assert _records(tmp_path / "bez") == _records(jdir)
    assert (
        plain[19:].split(" | ", 1)[1]
        == line[19:].replace(f" | seria premii {want}", "").split(" | ", 1)[1]
    )
