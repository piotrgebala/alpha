"""Testy dziennika na żywo (`backtest/live_journal.py`, `data/fetch_live.py`) — bez sieci, na danych
syntetycznych z `backtest/negative_control.py`."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backtest import live_journal as lj
from backtest.negative_control import synthetic_ohlc, synthetic_returns
from backtest.sizing import apply_rules
from backtest.ts_momentum import (
    PHASES,
    formation_dates,
    phase_returns_liq,
    portfolio,
    signal_sign,
)
from data.fetch_live import active_usdt_perpetuals, parse_klines_1d
from tools import strona_dziennika as sd

FEE = 0.0007


def _write_live(tmp_path, n_days=480, n_coins=22, seed=3):
    r = synthetic_returns(n_days, n_coins, seed=seed, start="2025-06-01")
    r.columns = ["BTCUSDT"] + [f"C{i:02d}USDT" for i in range(1, n_coins)]
    o = synthetic_ohlc(r, seed=seed)
    rng = np.random.default_rng(seed)
    for c in r.columns:
        pd.DataFrame(
            {
                "open_time": r.index,
                "open": o["open"][c].to_numpy(),
                "high": o["high"][c].to_numpy(),
                "low": o["low"][c].to_numpy(),
                "close": o["close"][c].to_numpy(),
                "quote_volume": rng.uniform(1e6, 1e8, n_days),
            }
        ).to_parquet(tmp_path / f"{c}_1d.parquet", index=False)
        ts = pd.date_range(r.index[0], periods=3 * n_days, freq="8h")
        pd.DataFrame({"timestamp": ts, "funding_rate": 1e-4}).to_parquet(
            tmp_path / f"{c}_funding.parquet", index=False
        )
    btc = o["close"]["BTCUSDT"]
    prem = 1.0 + 0.001 * np.sin(np.arange(n_days) / 9.0)
    pd.DataFrame({"open_time": r.index, "close": btc.to_numpy() * prem}).to_parquet(
        tmp_path / "coinbase_BTC-USD_1d.parquet", index=False
    )
    ts8 = pd.date_range(r.index[0], periods=3 * n_days, freq="8h")
    pd.DataFrame({"timestamp": ts8, "close": np.repeat(btc.to_numpy(), 3)}).to_parquet(
        tmp_path / "spot_BTC-USDT_8h.parquet", index=False
    )
    # poprawka 8: Fear & Greed jak z `fetch_external.fetch_fng` (date, value, label)
    v = rng.integers(5, 96, n_days).astype(float)
    pd.DataFrame(
        {"date": r.index, "value": v, "label": np.where(v < 45, "Fear", "Greed")}
    ).to_parquet(tmp_path / lj.FNG_FILE, index=False)
    # poprawka 12: funding COIN-M jak z `fetch_live.fetch_coinm_funding_safe` (plik jest po każdym pobraniu);
    # rozliczenia do 24.09 00:00, czyli ostatni zamknięty dzień = ostatnia świeca (23.09)
    ts_cm = pd.date_range("2026-09-01", "2026-09-24", freq="8h", tz="UTC")
    pd.DataFrame({"timestamp": ts_cm, "funding_rate": 1e-4}).to_parquet(
        tmp_path / lj.CARRY_FILE, index=False
    )
    return lj.load_live(tmp_path)


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    return _write_live(tmp_path_factory.mktemp("live"))


def _formation_day(data, phase=0):
    close = data["close"]
    end = close.index[-1] + pd.Timedelta(days=1)
    return formation_dates(close.index, lj.ENGINE_START, end, phase)[-3]


def test_today_phase_matches_engine_notional(live):
    """Σ|wag| fazy formowanej w t (×7) = nominał tej fazy w silniku na początku dnia t+1."""
    t = _formation_day(live)
    pos, _, _, _ = lj.positions(live, t, FEE)
    tr = pos[(pos["component"] == "trend") & pos["today"]]
    assert len(tr) and tr["phase"].nunique() == 1
    ph = int(tr["phase"].iloc[0])
    d = lj.truncate(live, t + pd.Timedelta(days=1))
    members = lj.monthly_members(d["volume"], lj._months(t))
    _, per_phase = portfolio(
        d["close"],
        d["funding"],
        members,
        lj.ENGINE_START,
        t + pd.Timedelta(days=2),
        FEE,
        liq={"high": d["high"], "low": d["low"], "lev": lj.LEV_TREND, "mmr": lj.MMR},
    )
    engine = per_phase[ph].loc[t + pd.Timedelta(days=1), "gross_notional"]
    assert PHASES * tr["weight"].abs().sum() == pytest.approx(engine, rel=1e-9)
    # znak = znak zwrotu 28 dni w dniu formowania
    s = signal_sign(d["close"]).loc[t]
    for row in tr.itertuples():
        assert row.sign == s[row.symbol]


def test_no_lookahead_positions(live):
    """Dopisanie dni po t nie zmienia pozycji ogłoszonych na podstawie danych do t."""
    t = _formation_day(live)
    a, ka, _, _ = lj.positions(lj.truncate(live, t), t, FEE)
    b, kb, _, _ = lj.positions(live, t, FEE)
    pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))
    assert ka == pytest.approx(kb)


def test_next_multipliers_equal_rule_on_next_day(live):
    t = _formation_day(live)
    rets, _ = lj.components(live, t + pd.Timedelta(days=1), FEE)
    _, k_next = lj.next_multipliers(rets.iloc[:-1])
    full = apply_rules(rets, "R1").set_index("date")
    assert k_next["trend"] == pytest.approx(full["k_trend"].iloc[-1])
    assert k_next["coinbase"] == pytest.approx(full["k_coinbase"].iloc[-1])


def test_journal_rows_equity_and_drawdown():
    idx = pd.date_range("2026-09-25", periods=4, freq="D", tz="UTC")
    hist = pd.DataFrame(
        {"ret": [0.10, -0.20, 0.05, 0.0], "k_trend": 1.0, "k_coinbase": 0.5}, index=idx
    )
    rets = pd.DataFrame({"trend": 0.0, "coinbase": 0.0}, index=idx)
    out = lj.journal_rows(hist, rets, start=idx[0])
    assert out["equity"].to_numpy() == pytest.approx([1.10, 0.88, 0.924, 0.924])
    assert out["drawdown"].to_numpy() == pytest.approx(
        [0.0, 0.20, 1 - 0.924 / 1.1, 1 - 0.924 / 1.1]
    )


def test_append_is_idempotent_and_flags_changed_history(tmp_path):
    path = tmp_path / "wyniki.csv"
    a = pd.DataFrame({"date": ["2026-09-25", "2026-09-26"], "r_port": [0.01, -0.02]})
    assert lj.append_rows(path, a, ["date"], ["r_port"]) == (2, [])
    assert lj.append_rows(path, a, ["date"], ["r_port"]) == (0, [])
    b = pd.DataFrame({"date": ["2026-09-26", "2026-09-27"], "r_port": [-0.03, 0.04]})
    n, changed = lj.append_rows(path, b, ["date"], ["r_port"])
    assert n == 1 and changed == ["2026-09-26:r_port"]
    saved = pd.read_csv(path)
    assert saved["r_port"].tolist() == [0.01, -0.02, 0.04]  # stary zapis NIE nadpisany


def test_stop_status_thresholds():
    assert lj.stop_status(0.0) == "OK"
    assert lj.stop_status(lj.WARN_DD - 1e-6) == "OK"
    assert lj.stop_status(lj.WARN_DD) == "OSTRZEŻENIE"
    assert lj.stop_status(lj.STOP_DD) == "STOP"
    assert lj.WARN_DD < lj.STOP_DD


def test_run_writes_journal_and_log(tmp_path, live, monkeypatch):
    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    jdir = tmp_path / "dziennik"
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert "DZIENNIK" in text and "mnożniki R1" in text
    first = pd.read_csv(jdir / "wyniki.csv")
    text2 = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert "HISTORIA ZMIENIONA" not in text2
    assert len(pd.read_csv(jdir / "wyniki.csv")) == len(first)
    assert len((jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()) == 2
    # poprawka 7: etykieta stanu rynku dopisywana raz na dzień, bez zmian przy powtórce
    st = pd.read_csv(jdir / "stan_rynku.csv")
    assert list(st.columns) == ["date", "btc_vol30", "vol_stan", "btc_r90", "trend90"]
    assert len(st) > 0 and st["date"].is_unique
    assert "stan rynku +" in (jdir / "przebiegi.log").read_text(encoding="utf-8")
    # poprawka 8: etykieta Fear & Greed w osobnym pliku od JOURNAL_START, bez zmian przy powtórce
    fg = pd.read_csv(jdir / "fng.csv")
    assert list(fg.columns) == ["date", "fng", "fng_etykieta"]
    assert fg["date"].is_unique and fg["date"].min() == "2026-08-01"
    assert fg["fng"].between(0, 100).all() and set(fg["fng_etykieta"]) <= {"Fear", "Greed"}
    log_lines = (jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()
    assert f"F&G +{len(fg)} |" in log_lines[0] and "F&G +0 |" in log_lines[1]
    assert "Fear & Greed (poprawka 8, tylko zapis): 2026-09-" in text2 and "dopisane +0" in text2


def test_fng_rows_filters_start_future_and_duplicates():
    days = pd.date_range("2026-09-20", periods=8, freq="D", tz="UTC")
    fng = pd.DataFrame(
        {
            "date": list(days) + [days[3]],
            "value": [10.0, 30.4, 50.6, 70, 80, 90, 95, 99, 30.4],
            "label": ["Extreme Fear", "Fear", "Greed", "Greed"] + ["Extreme Greed"] * 4 + ["Fear"],
        }
    )
    out = lj.fng_rows(fng, start=days[2], now=days[5])
    assert list(out.columns) == ["date", "fng", "fng_etykieta"]
    assert out["date"].tolist() == [d.strftime("%Y-%m-%d") for d in days[2:6]]
    assert out["fng"].tolist() == [51, 70, 80, 90]  # do całości; dni po `now` odrzucone
    assert out["fng_etykieta"].tolist() == ["Greed", "Greed", "Extreme Greed", "Extreme Greed"]


def test_fng_rows_rejects_unknown_label():
    days = pd.date_range("2026-09-24", periods=2, freq="D", tz="UTC")
    bad = pd.DataFrame({"date": days, "value": [50.0, 51.0], "label": ["Neutral", "=1+1"]})
    with pytest.raises(ValueError, match="nieznana klasa"):
        lj.fng_rows(bad, start=days[0], now=days[-1])
    ok = bad.assign(label=["Neutral", "Extreme Greed"])
    assert lj.fng_rows(ok, start=days[0], now=days[-1])["fng_etykieta"].tolist() == [
        "Neutral",
        "Extreme Greed",
    ]


def test_fng_append_backfills_missing_days_and_flags_revision(tmp_path):
    days = pd.date_range("2026-09-24", periods=6, freq="D", tz="UTC")
    full = pd.DataFrame({"date": days, "value": [20.0, 25, 30, 35, 40, 45], "label": "Fear"})
    path, start, now = tmp_path / "fng.csv", days[0], days[-1]
    cols = ["fng", "fng_etykieta"]
    assert lj.append_rows(path, lj.fng_rows(full.iloc[:3], start, now), ["date"], cols) == (3, [])
    # przerwa 3 dni (awaria źródła) → następny udany przebieg dopisuje brakujące dni z historii
    assert lj.append_rows(path, lj.fng_rows(full, start, now), ["date"], cols) == (3, [])
    revised = full.copy()
    revised.loc[1, "value"] = 99.0  # rewizja opublikowanej wartości → „historia zmieniona”
    n, changed = lj.append_rows(path, lj.fng_rows(revised, start, now), ["date"], cols)
    assert n == 0 and changed == ["2026-09-25:fng"]
    assert pd.read_csv(path)["fng"].tolist() == [20, 25, 30, 35, 40, 45]  # stary zapis zostaje


def test_run_without_fng_file_keeps_journal(tmp_path, monkeypatch):
    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    (src / lj.FNG_FILE).unlink()
    jdir = tmp_path / "dziennik"
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert (jdir / "wyniki.csv").exists() and not (jdir / "fng.csv").exists()
    assert "| F&G brak pliku |" in (jdir / "przebiegi.log").read_text(encoding="utf-8")
    assert "Fear & Greed (poprawka 8, tylko zapis): brak pliku" in text


def test_fetch_fng_safe_swallows_errors(tmp_path, monkeypatch):
    import data.fetch_external as fe
    from data.fetch_live import fetch_fng_safe

    def boom(out_dir, force=False):
        raise ConnectionError("sieć")

    monkeypatch.setattr(fe, "fetch_fng", boom)
    assert fetch_fng_safe(tmp_path) is None
    monkeypatch.setattr(fe, "fetch_fng", lambda out_dir, force=False: tmp_path / "x.parquet")
    assert fetch_fng_safe(tmp_path) == tmp_path / "x.parquet"


def test_parse_klines_keeps_high_low_and_drops_open_candle():
    day = 86_400_000
    rows = [
        [0, "1", "2", "0.5", "1.5", "0", 0, "100"],
        [day, "1.5", "3", "1", "2", "0", 0, "200"],
    ]
    df = parse_klines_1d(rows, end_ms=day + day // 2)  # druga świeca jeszcze otwarta
    assert len(df) == 1
    assert df.iloc[0][["open", "high", "low", "close", "quote_volume"]].tolist() == [
        1,
        2,
        0.5,
        1.5,
        100,
    ]
    assert parse_klines_1d([], end_ms=day).empty


def test_active_usdt_perpetuals_filters():
    info = {
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "contractType": "PERPETUAL",
                "status": "TRADING",
                "quoteAsset": "USDT",
            },
            {
                "symbol": "USDCUSDT",
                "contractType": "PERPETUAL",
                "status": "TRADING",
                "quoteAsset": "USDT",
            },
            {
                "symbol": "ETHUSDT",
                "contractType": "PERPETUAL",
                "status": "SETTLING",
                "quoteAsset": "USDT",
            },
            {
                "symbol": "TSLAUSDT",
                "contractType": "TRADIFI_PERPETUAL",
                "status": "TRADING",
                "quoteAsset": "USDT",
            },
            {
                "symbol": "BTCUSDT_261225",
                "contractType": "CURRENT_QUARTER",
                "status": "TRADING",
                "quoteAsset": "USDT",
            },
            {
                "symbol": "SOLUSDC",
                "contractType": "PERPETUAL",
                "status": "TRADING",
                "quoteAsset": "USDC",
            },
        ]
    }
    assert active_usdt_perpetuals(info) == ["BTCUSDT"]


def test_symbol_names_are_safe_for_file_paths():
    """Przegląd bezpieczeństwa: nazwa symbolu z odpowiedzi giełdy trafia do nazwy pliku."""
    base = {"contractType": "PERPETUAL", "status": "TRADING", "quoteAsset": "USDT"}
    info = {
        "symbols": [
            {**base, "symbol": s}
            for s in (
                "1000PEPEUSDT",
                "币安人生USDT",
                "../universe/BTCUSDT",
                "C:/x/aUSDT",
                "btcUSDT",
                "A-BUSDT",
                "币/安USDT",
                "币.USDT",
                "币\u202eUSDT",
                "\uff21\uff0fBUSDT",
                "A_BUSDT",
            )
        ]
    }
    assert active_usdt_perpetuals(info) == ["1000PEPEUSDT", "币安人生USDT"]


def test_engine_start_is_shared():
    from data import fetch_live

    assert fetch_live.ENGINE_START == lj.ENGINE_START


def test_coinbase_file_is_not_a_symbol(live, tmp_path):
    """`coinbase_BTC-USD_1d.parquet` leży obok świec perpetuali — nie może stać się „monetą”."""
    from data.fetch_live import funding_symbols, symbol_files

    assert "coinbase_BTC-USD" not in live["close"].columns
    src = tmp_path / "live2"
    src.mkdir()
    _write_live(src)
    assert "coinbase_BTC-USD" not in symbol_files(src)
    need = funding_symbols(src, pd.Timestamp("2026-09-20", tz="UTC"))
    assert "BTCUSDT" in need and len(need) >= 20


# ------------------------------------------------------------------ X1 (poprawka 3)
def _x1(data, as_of):
    d = lj.truncate(data, as_of)
    members = lj.monthly_members(d["volume"], lj._months(as_of))
    r, pos = lj.x1_component(
        d["close"], d["funding"], members, as_of, as_of + pd.Timedelta(days=1), FEE
    )
    return r, pos, d, members


def test_x1_series_is_mean_of_seven_phase_engines(live):
    """Zwrot X1 = średnia 7 przebiegów `long_short_returns` (fazy od ENGINE_START + 0…6 dni)."""
    from backtest.xs_momentum import long_short_returns

    as_of = live["close"].index[-1]
    r, _, d, members = _x1(live, as_of)
    end = as_of + pd.Timedelta(days=1)
    per = [
        long_short_returns(
            d["close"],
            d["funding"],
            members,
            formation_dates(d["close"].index, lj.ENGINE_START, end, ph),
            FEE,
        ).set_index("date")["r_net"]
        for ph in range(PHASES)
    ]
    first = max(s.first_valid_index() for s in per)
    manual = pd.concat(per, axis=1).loc[first:].mean(axis=1)
    pd.testing.assert_series_equal(r, manual, check_names=False)
    assert r.index[0] == lj.ENGINE_START + pd.Timedelta(days=PHASES)


def test_x1_positions_legs_weights_and_signal(live):
    """Każda faza: 5 long + 5 short po ±0,5/5/7; long mają wyższy zwrot 28 dni niż short; faza dnia oznaczona."""
    from backtest.xs_momentum import signal_panel

    t = _formation_day(live, phase=2)
    _, pos, d, _ = _x1(live, t)
    assert sorted(pos["phase"].unique()) == list(range(PHASES))
    for _ph, g in pos.groupby("phase"):
        assert (g["sign"] > 0).sum() == 5 and (g["sign"] < 0).sum() == 5
        assert g["weight"].to_numpy() == pytest.approx(g["sign"].to_numpy() * 0.5 / 5 / PHASES)
        sig = signal_panel(d["close"]).loc[pd.Timestamp(g["formed"].iloc[0], tz="UTC")]
        assert sig[g[g["sign"] > 0]["symbol"]].min() >= sig[g[g["sign"] < 0]["symbol"]].max()
    today = pos[pos["today"]]
    assert today["phase"].unique().tolist() == [2]
    assert pos["weight"].abs().sum() == pytest.approx(1.0)


def test_x1_no_lookahead(live):
    """Dopisanie dni po `as_of` nie zmienia ani zwrotów X1 do `as_of`, ani ogłoszonych nóg."""
    t = _formation_day(live)
    r_a, pos_a, _, _ = _x1(lj.truncate(live, t), t)
    r_b, pos_b, _, _ = _x1(live, t)
    pd.testing.assert_series_equal(r_a, r_b)
    pd.testing.assert_frame_equal(pos_a, pos_b)


def test_x1_rows_and_thresholds():
    idx = pd.date_range("2026-09-24", periods=4, freq="D", tz="UTC")
    r = pd.Series([0.5, 0.10, -0.20, 0.05], index=idx)
    out = lj.x1_rows(r)  # domyślny start = X1_START (25.09) — 24.09 pominięty
    assert out["date"].tolist() == ["2026-09-25", "2026-09-26", "2026-09-27"]
    assert out["equity"].to_numpy() == pytest.approx([1.10, 0.88, 0.924])
    assert lj.x1_rows(r.iloc[:1]).empty
    assert lj.X1_STOP_DD == pytest.approx(1.5 * lj.X1_WARN_DD)
    assert lj.stop_status(0.60, lj.X1_WARN_DD, lj.X1_STOP_DD) == "OSTRZEŻENIE"
    assert lj.stop_status(0.60) == "STOP"  # progi R1 bez zmian


def test_run_writes_x1_journal_separately(tmp_path, monkeypatch):
    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    jdir = tmp_path / "dziennik"
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))
    monkeypatch.setattr(lj, "X1_START", pd.Timestamp("2026-08-01", tz="UTC"))
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert "X1 (papierowo" in text
    main = pd.read_csv(jdir / "wyniki.csv")
    x1 = pd.read_csv(jdir / "x1_wyniki.csv")
    assert len(x1) == len(main) and "r_x1" in x1.columns and "r_x1" not in main.columns
    sig = pd.read_csv(jdir / "x1_sygnaly.csv")
    assert set(sig.columns) == {"as_of", "phase", "formed", "today", "symbol", "sign", "weight"}
    text2 = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert "HISTORIA ZMIENIONA" not in text2
    assert len(pd.read_csv(jdir / "x1_wyniki.csv")) == len(x1)
    assert "X1 sygnały +0 wyniki +0" in (jdir / "przebiegi.log").read_text(encoding="utf-8")


def test_x1_error_does_not_stop_main_journal(tmp_path, monkeypatch):
    """Błąd w X1 → wpis w logu i wydruku; dziennik główny zapisany normalnie."""
    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    jdir = tmp_path / "dziennik"
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))

    def boom(*a, **k):
        raise ValueError("test")

    monkeypatch.setattr(lj, "x1_component", boom)
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert "X1: BŁĄD ValueError: test" in text and "mnożniki R1" in text
    assert len(pd.read_csv(jdir / "wyniki.csv")) > 0
    assert not (jdir / "x1_wyniki.csv").exists()
    log = (jdir / "przebiegi.log").read_text(encoding="utf-8")
    assert "BŁĄD ValueError" in log
    # strona dziennika, kontrola (h): błąd X1 z pola ostatniego przebiegu (format z run())
    x1 = ("X1", "sygnały +0 wyniki +0 kapitał nan obsunięcie nan% BŁĄD ValueError: test")
    assert x1 in sd.error_fields(sd.last_record(log))
    # poprawka 11: rozbicie i fazy zapisane dla trendu i premii, bez X1 (jego wynik nie powstał)
    assert set(pd.read_csv(jdir / "rozbicie.csv")["skladowa"]) == {"trend", "coinbase"}
    assert set(pd.read_csv(jdir / "fazy.csv")["skladowa"]) == {"trend", "coinbase"}


def _btc(n=260, seed=7):
    rng = np.random.default_rng(seed)
    days = pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC")
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.03, n))), index=days)


@pytest.mark.parametrize("cut", [150, 230])
def test_market_state_no_lookahead(cut):
    """Poprawka 7: etykieta dnia d nie zmienia się po obcięciu zamknięć po d."""
    c = _btc()
    start = c.index[100]
    full = lj.market_state(c, start).set_index("date")
    d = c.index[cut]
    part = lj.market_state(c[c.index <= d], start).set_index("date")
    pd.testing.assert_frame_equal(full.loc[: d.strftime("%Y-%m-%d")], part)


def test_market_state_thresholds_and_start():
    c = _btc()
    st = lj.market_state(c, c.index[120])
    assert st["date"].min() == c.index[120].strftime("%Y-%m-%d")
    lo, hi = lj.VOL_TERCILES
    expect = np.where(
        st["btc_vol30"] < lo, "niska", np.where(st["btc_vol30"] < hi, "srednia", "wysoka")
    )
    assert (st["vol_stan"] == expect).all()
    assert set(st["trend90"]) <= {-1, 0, 1}
    assert (np.sign(st["btc_r90"]) == st["trend90"]).all()


# ------------------------------------------------------------------ poprawka 9: lista transakcji


def test_phase_lots_liquidation_and_engine_identity():
    """Ręczny przykład: long z krachem (likwidacja 2×), short z rotacją; Σ |w|·zwrot = P&L fazy silnika."""
    idx = pd.date_range("2026-01-01", periods=20, freq="D", tz="UTC")
    close = pd.DataFrame({"A": 100.0, "B": 100.0}, index=idx)
    close.loc[idx[3:], "B"] = [
        101,
        103,
        104,
        106,
        108,
        110,
        111,
        112,
        113,
        112,
        111,
        110,
        109,
        108,
        107,
        106,
        105,
    ]
    close.loc[idx[4:], "A"] = 80.0
    low, high = close * 0.99, close * 1.01
    low.loc[idx[5], "A"] = 45.0  # minimum 45 % ceny wejścia → likwidacja przy 2× (próg 51 %)
    w1 = np.array([0.1, -0.2])
    forms = [(2, w1), (9, np.array([0.0, -0.1])), (16, np.array([0.05, 0.0]))]
    lots = lj.phase_lots(close, low, high, forms, idx[19], lj.LEV_TREND)
    a, b = lots[0], lots[1]
    assert a["status"] == "likwidacja" and a["exit_pos"] == 5
    assert a["exit_price"] == pytest.approx(100.0 * (1 - (0.5 - 0.01))) and a["ret"] == -0.5
    assert b["status"] == "rotacja" and b["exit_pos"] == 9
    assert b["ret"] == pytest.approx(-(close["B"].iat[9] / 100.0 - 1.0))
    assert lots[-1]["status"] == "otwarta" and lots[-1]["t_pos"] == 16  # formowanie z 16 trwa
    rets = close.pct_change().to_numpy()
    lo_rel = (low / close.shift(1)).to_numpy()
    hi_rel = (high / close.shift(1)).to_numpy()
    eng = phase_returns_liq(
        rets, np.zeros_like(rets), idx, forms, 0.0, lo_rel, hi_rel, lj.LEV_TREND, lj.MMR
    ).set_index("date")
    week = eng.loc[(eng.index > idx[2]) & (eng.index <= idx[9]), "gross"]
    assert np.prod(1 + week) - 1 == pytest.approx(0.1 * a["ret"] + 0.2 * b["ret"], abs=1e-12)
    assert eng.loc[idx[5], "liquidations"] == 1


def _ledger(live, as_of, monkeypatch, start="2026-06-01"):
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp(start, tz="UTC"))
    monkeypatch.setattr(lj, "X1_START", pd.Timestamp(start, tz="UTC"))
    pos, k, hist, _ = lj.positions(live, as_of, FEE)
    closed, opened = lj.trade_ledger(live, as_of, hist, k)
    return pos, k, closed, opened


def test_ledger_trend_matches_engine_phase_pnl(live, monkeypatch):
    """Każde zamknięte formowanie fazy trendu: Π(1 + gross silnika) − 1 = Σ |waga·7| · zwrot pozycji."""
    as_of = live["close"].index[-2]
    _, _, closed, _ = _ledger(live, as_of, monkeypatch)
    d = lj.truncate(live, as_of)
    members = lj.monthly_members(d["volume"], lj._months(as_of))
    liq = {"high": d["high"], "low": d["low"], "lev": lj.LEV_TREND, "mmr": lj.MMR}
    end = as_of + pd.Timedelta(days=1)
    _, per_phase = portfolio(d["close"], d["funding"], members, lj.ENGINE_START, end, FEE, liq=liq)
    tr = closed[closed["skladowa"] == "trend"]
    assert len(tr) > 100 and set(tr["powod_wyjscia"]) <= {"rotacja", "likwidacja"}
    checked = 0
    for (ph, formed), g in tr.groupby(["faza", "data_wejscia"]):
        f0 = pd.Timestamp(formed, tz="UTC")
        eng = per_phase[ph]
        gross = eng.loc[(eng.index > f0) & (eng.index <= f0 + pd.Timedelta(days=7)), "gross"]
        lots = (g["waga"].abs() * PHASES * g["zwrot_pozycji_proc"] / 100).sum()
        assert np.prod(1 + gross) - 1 == pytest.approx(lots, abs=1e-9)
        checked += 1
    assert checked >= 10


def test_ledger_open_lots_match_published_positions(live, monkeypatch):
    """Otwarte pozycje trendu/premii/X1 = pozycje ogłaszane w sygnaly.csv / x1_sygnaly.csv (poza likwidacjami)."""
    as_of = live["close"].index[-2]
    pos, _, closed, opened = _ledger(live, as_of, monkeypatch)
    comp = {"trend": "trend", "coinbase": "premia_coinbase"}
    want = {
        (comp[r.component], r.phase, r.formed, r.symbol, r.sign, round(r.weight, 12))
        for r in pos.itertuples()
    }
    liq_now = {
        (r.skladowa, r.faza, r.data_wejscia, r.symbol)
        for r in closed.itertuples()
        if r.powod_wyjscia == "likwidacja" and r.data_wejscia >= min(p[2] for p in want)
    }
    got = {
        (
            r.skladowa,
            r.faza,
            r.data_wejscia,
            r.symbol,
            1 if r.kierunek == "long" else -1,
            round(r.waga, 12),
        )
        for r in opened.itertuples()
        if r.skladowa != "x1"
    }
    assert got == {w for w in want if w[:4] not in liq_now}
    d = lj.truncate(live, as_of)
    _, pos_x1 = lj.x1_component(
        d["close"],
        d["funding"],
        lj.monthly_members(d["volume"], lj._months(as_of)),
        as_of,
        as_of + pd.Timedelta(days=1),
        FEE,
    )
    want_x1 = {
        (r.phase, r.formed, r.symbol, r.sign, round(r.weight, 12)) for r in pos_x1.itertuples()
    }
    got_x1 = {
        (r.faza, r.data_wejscia, r.symbol, 1 if r.kierunek == "long" else -1, round(r.waga, 12))
        for r in opened.itertuples()
        if r.skladowa == "x1"
    }
    assert got_x1 == want_x1 and len(got_x1) == 70  # 7 faz × (5 long + 5 short)


def test_ledger_closed_history_is_stable(live, monkeypatch):
    """Transakcje zamknięte do dnia t mają te same liczby, gdy liczyć je dzień później (append-only)."""
    idx = live["close"].index
    _, _, c1, _ = _ledger(live, idx[-9], monkeypatch)
    _, _, c2, _ = _ledger(live, idx[-2], monkeypatch)
    m = c1.merge(c2, on=lj.TRADE_KEY, suffixes=("_a", "_b"), validate="one_to_one")
    assert len(m) == len(c1) > 0
    for c in ("cena_wejscia", "cena_wyjscia", "wielkosc_proc_kapitalu", "zwrot_pozycji_proc"):
        assert np.allclose(m[f"{c}_a"], m[f"{c}_b"], rtol=0, atol=1e-12)
    assert (m["data_wyjscia_a"] == m["data_wyjscia_b"]).all()


def test_run_writes_trade_files(tmp_path, monkeypatch):
    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    jdir = tmp_path / "dziennik"
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))
    monkeypatch.setattr(lj, "X1_START", pd.Timestamp("2026-08-01", tz="UTC"))
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    closed = pd.read_csv(jdir / "transakcje.csv")
    opened = pd.read_csv(jdir / "transakcje_otwarte.csv")
    assert list(closed.columns) == lj.TRADE_CLOSED_COLS and len(closed) > 0
    assert list(opened.columns) == lj.TRADE_OPEN_COLS and opened["as_of"].nunique() == 1
    assert set(closed["skladowa"]) == {"trend", "premia_coinbase", "x1"}
    assert (closed["data_wyjscia"] >= "2026-08-01").all()
    assert "Transakcje (poprawka 9): zamknięte dopisane +" in text
    text2 = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    assert len(pd.read_csv(jdir / "transakcje.csv")) == len(closed)
    assert "HISTORIA ZMIENIONA" not in text2
    log = (jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()
    assert f"transakcje +{len(closed)} |" in log[0] and "transakcje +0 |" in log[1]


# ------------------------------------------------------------------ poprawka 10: opisy strategii
def test_every_journal_component_has_description(live, monkeypatch):
    from backtest import journal_strategies as js

    book = {s["id"]: s for s in lj.strategy_book()}
    assert set(book) == {"trend", "coinbase", "portfel_r1", "x1", "carry"}  # carry: poprawka 12
    for s in book.values():
        assert s["nazwa"] and s["opis"] and s["status"] and len(s["zalozenia"]) >= 4
    as_of = live["close"].index[-2]
    pos, _, closed, opened = _ledger(live, as_of, monkeypatch)
    assert set(pos["component"]) <= set(book)  # składowe z sygnaly.csv
    names = set(closed["skladowa"]) | set(opened["skladowa"])
    assert names == set(js.LEDGER_TO_ID) and {js.LEDGER_TO_ID[n] for n in names} <= set(book)


def test_descriptions_follow_engine_constants(monkeypatch):
    import backtest.run_coinbase_cp1 as cp
    import backtest.ts_momentum as tsm

    monkeypatch.setattr(tsm, "LOOKBACK_DAYS", 99)
    monkeypatch.setattr(cp, "SHORT", 5)
    book = {s["id"]: s for s in lj.strategy_book()}
    assert "ostatnich 99 dni" in book["trend"]["opis"]
    assert any("średnia premii z 5 dni" in z for z in book["coinbase"]["zalozenia"])


def test_strategie_md_is_current():
    from pathlib import Path

    from backtest.journal_strategies import render_markdown

    doc = Path(__file__).resolve().parents[1] / "dziennik" / "STRATEGIE.md"
    assert doc.read_text(encoding="utf-8") == render_markdown(
        lj.strategy_book()
    ), "dziennik/STRATEGIE.md nieaktualny — uruchom: py -m backtest.journal_strategies > dziennik/STRATEGIE.md"


def test_run_writes_strategy_descriptions(tmp_path, monkeypatch):
    from backtest.journal_strategies import CSV_COLS

    src = tmp_path / "live"
    src.mkdir()
    _write_live(src)
    jdir = tmp_path / "dziennik"
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))
    text = lj.run(fetch=False, live_dir=src, journal_dir=jdir)
    st = pd.read_csv(jdir / "strategie.csv")
    assert list(st.columns) == CSV_COLS and set(st["id"]) == {
        "trend",
        "coinbase",
        "portfel_r1",
        "x1",
        "carry",
    }
    assert "STRATEGIE AKTYWNE" in text and all(
        f"{k} — " in text for k in ("TS1", "CP1", "R1", "X1", "D1")
    )
    # poprawka 12: piąty opis (carry) — jedyna zmiana linii logu na ścieżce bez błędów (4 → 5)
    assert "| opisy strategii 5 |" in (jdir / "przebiegi.log").read_text(encoding="utf-8")


# ------------------------------------------------------------------ poprawka 11: rozbicie, fazy, koszyk
def _p11(live, as_of, tmp_path, monkeypatch, start="2026-06-01"):
    """Ramki silnika jednego przebiegu (jak w `run`) + wiersze wyniku R1 i X1."""
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp(start, tz="UTC"))
    monkeypatch.setattr(lj, "X1_START", pd.Timestamp(start, tz="UTC"))
    eng: dict = {}
    _, _, hist, rets = lj.positions(live, as_of, FEE, eng)
    lj.run_x1(live, as_of, FEE, tmp_path, eng)
    return eng, lj.journal_rows(hist, rets), eng["x1_res"]


def _engine_phases(live, as_of):
    """Trend policzony NIEZALEŻNIE od dziennika (druga droga): `portfolio` z likwidacją 2×."""
    d = lj.truncate(live, as_of)
    members = lj.monthly_members(d["volume"], lj._months(as_of))
    liq = {"high": d["high"], "low": d["low"], "lev": lj.LEV_TREND, "mmr": lj.MMR}
    end = as_of + pd.Timedelta(days=1)
    return portfolio(d["close"], d["funding"], members, lj.ENGINE_START, end, FEE, liq=liq)


def test_breakdown_sums_to_net_and_equals_journal_results(live, tmp_path, monkeypatch):
    """cena + funding + koszt = netto = r_trend / r_coinbase / r_x1 dziennika (1e-9), dni jak wynik."""
    as_of = live["close"].index[-2]
    eng, res, res_x1 = _p11(live, as_of, tmp_path, monkeypatch)
    rb, _ = lj.breakdown_and_phases(eng, res, res_x1)
    assert list(rb.columns) == lj.BREAKDOWN_COLS and len(res) > 30
    assert set(rb["skladowa"]) == {"trend", "coinbase", "x1"}
    assert (rb["cena"] + rb["funding"] + rb["koszt"] - rb["netto"]).abs().max() <= 1e-9
    for name, e in lj.expected_results(res, res_x1).items():
        g = rb[rb["skladowa"] == name]
        assert g["date"].tolist() == list(e.index)
        assert np.abs(g["netto"].to_numpy() - e.to_numpy()).max() <= 1e-9
    x1 = rb[rb["skladowa"] == "x1"]
    assert np.allclose(x1["cena"], 0.5 * (x1["r_long"] - x1["r_short"]), rtol=0, atol=1e-12)
    assert (x1["likwidacje"] == 0).all()
    assert rb.loc[rb["skladowa"] != "x1", ["r_long", "r_short"]].isna().all().all()
    assert (rb["koszt"] <= 0).all() and (rb["obrot"] >= 0).all() and (rb["likwidacje"] >= 0).all()
    assert np.allclose(
        -rb["koszt"], FEE * rb["obrot"], rtol=0, atol=1e-15
    )  # koszt = opłata × obrót
    # druga droga: trend z niezależnego wywołania silnika
    avg, _ = _engine_phases(live, as_of)
    a = avg.set_index("date").loc[pd.to_datetime(res["date"], utc=True)]
    tr = rb[rb["skladowa"] == "trend"]
    for col, eng_col, sign in (
        ("cena", "gross", 1),
        ("funding", "funding", 1),
        ("koszt", "cost", -1),
    ):
        assert np.allclose(tr[col], sign * a[eng_col].to_numpy(), rtol=0, atol=1e-15)
    assert tr["likwidacje"].tolist() == (a["liquidations"] * PHASES).round().astype(int).tolist()


def test_phase_rows_mean_equals_component_and_engine_phases(live, tmp_path, monkeypatch):
    """fazy.csv: 7 faz na dzień, średnia faz = wynik składowej (1e-9), faza trendu = faza silnika."""
    as_of = live["close"].index[-2]
    eng, res, res_x1 = _p11(live, as_of, tmp_path, monkeypatch)
    _, fz = lj.breakdown_and_phases(eng, res, res_x1)
    assert list(fz.columns) == lj.PHASE_COLS
    g = fz.groupby(["skladowa", "date"])["netto"]
    assert (g.size() == PHASES).all()
    mean = g.mean()
    for name, e in lj.expected_results(res, res_x1).items():
        assert np.abs(mean.loc[name].reindex(e.index).to_numpy() - e.to_numpy()).max() <= 1e-9
    _, per_phase = _engine_phases(live, as_of)
    days = pd.to_datetime(res["date"], utc=True)
    for ph in range(PHASES):
        f = fz[(fz["skladowa"] == "trend") & (fz["faza"] == ph)]
        assert np.array_equal(f["netto"].to_numpy(), per_phase[ph].loc[days, "net"].to_numpy())


def _rows(n, vals, days=None):
    days = days or [f"2026-10-{i + 1:02d}" for i in range(n)]
    c, f, k = (np.array([v[i] for v in vals]) for i in range(3))
    rows = pd.DataFrame(
        {
            "date": days,
            "skladowa": "trend",
            "cena": c,
            "funding": f,
            "koszt": -k,
            "netto": c + f - k,
            "obrot": k / FEE,
            "likwidacje": 0,
            "r_long": np.nan,
            "r_short": np.nan,
        }
    )
    return rows, {"trend": pd.Series(rows["netto"].to_numpy(), index=days)}


@settings(max_examples=60, deadline=None)
@given(
    vals=st.lists(
        st.tuples(st.floats(-0.3, 0.3), st.floats(-0.01, 0.01), st.floats(0.0, 0.01)),
        min_size=1,
        max_size=12,
    ),
    bump=st.floats(1e-7, 0.05),
    which=st.integers(0, 1_000),
    col=st.sampled_from(["cena", "funding", "koszt", "netto"]),
)
def test_check_breakdown_accepts_consistent_rejects_perturbed(vals, bump, which, col):
    rows, expected = _rows(len(vals), vals)
    lj.check_breakdown(rows, expected)  # spójne — bez błędu
    bad = rows.copy()
    bad.loc[which % len(vals), col] += bump
    with pytest.raises(ValueError):
        lj.check_breakdown(bad, expected)


def test_check_breakdown_and_phases_reject_gaps():
    rows, expected = _rows(3, [(0.01, 0.0, 0.001)] * 3)
    with pytest.raises(ValueError, match="brak dni"):
        lj.check_breakdown(rows.iloc[:2], expected)  # dzień wyniku bez rozbicia
    wrong = {"trend": expected["trend"] + 1e-6}
    with pytest.raises(ValueError, match="netto ≠ wynik"):
        lj.check_breakdown(rows, wrong)
    nan = rows.assign(netto=np.nan)
    with pytest.raises(ValueError, match="suma składników"):
        lj.check_breakdown(nan, expected)
    per = {ph: pd.Series(0.01, index=pd.to_datetime(rows["date"], utc=True)) for ph in range(7)}
    fz = lj.phase_rows(per, "trend", rows["date"])
    exp_fz = {"trend": pd.Series(0.01, index=rows["date"].to_numpy())}
    lj.check_phases(fz, exp_fz)
    with pytest.raises(ValueError, match="kompletu 7 faz"):
        lj.check_phases(fz[fz["faza"] != 3], exp_fz)
    with pytest.raises(ValueError, match="średnia faz"):
        lj.check_phases(fz, {"trend": exp_fz["trend"] + 1e-6})
    with pytest.raises(ValueError, match="fazy"):
        lj.phase_rows({ph: per[ph] for ph in range(6)}, "trend", rows["date"])
    with pytest.raises(ValueError, match="faza 0 bez wyniku"):
        lj.phase_rows({**per, 0: per[0].iloc[1:]}, "trend", rows["date"])
    assert list(lj.phase_rows(per, "trend", []).columns) == lj.PHASE_COLS


def test_basket_rows_top20_is_engine_basket_and_ranks(live):
    """koszyk.csv: pozycje 1–N, top-20 = monthly_members, obrót = średnia 30 dni, flaga fundingu."""
    months = [pd.Timestamp("2026-08-01", tz="UTC"), pd.Timestamp("2026-09-01", tz="UTC")]
    members = lj.monthly_members(live["volume"], months)
    ks = lj.basket_rows(live["volume"], live["funding"], members, months)
    assert list(ks.columns) == lj.BASKET_COLS
    for m in months:
        g = ks[ks["miesiac"] == m.strftime("%Y-%m")]
        assert g["pozycja"].tolist() == list(range(1, len(g) + 1)) and len(g) == 22
        assert sorted(g.loc[g["czlonek_top20"], "symbol"]) == members[m]
        assert g["czlonek_top20"].tolist() == [True] * 20 + [False] * 2
        win = live["volume"][(live["volume"].index >= m - pd.Timedelta(days=30))]
        win = win[win.index < m]
        assert g["sredni_obrot_30d"].tolist() == [int(round(win[s].mean())) for s in g["symbol"]]
        assert g["funding_pobrany"].all()
    no_f = live["funding"].drop(columns=["C05USDT"])
    ks2 = lj.basket_rows(live["volume"], no_f, members, months)
    assert not ks2.loc[ks2["symbol"] == "C05USDT", "funding_pobrany"].any()
    bad = {m: sorted([*members[m][1:], "C99USDT"]) for m in months}
    with pytest.raises(ValueError, match="top-20"):
        lj.basket_rows(live["volume"], live["funding"], bad, months)
    # funding_pobrany patrzy TYLKO na okno [m − 30 dni, m): funding usunięty wyłącznie w oknie września
    # (przed i po oknie zostaje) → wrzesień False, sierpień True (okno sierpnia nietknięte)
    sep = months[1]
    f = live["funding"].copy()
    in_win = (f.index >= sep - pd.Timedelta(days=30)) & (f.index < sep)
    f.loc[in_win, "C05USDT"] = np.nan
    assert f.loc[f.index < sep - pd.Timedelta(days=30), "C05USDT"].notna().any()
    assert f.loc[f.index >= sep, "C05USDT"].notna().any()
    ks3 = lj.basket_rows(live["volume"], f, members, months)
    c05 = ks3[ks3["symbol"] == "C05USDT"].set_index("miesiac")["funding_pobrany"]
    assert c05.to_dict() == {"2026-08": True, "2026-09": False}
    # jedno rozliczenie na granicy: dzień przed m liczy się, dzień m już nie
    f2 = f.copy()
    f2.loc[sep, "C05USDT"] = 1e-4
    ks4 = lj.basket_rows(live["volume"], f2, members, months)
    assert not ks4.loc[
        (ks4["symbol"] == "C05USDT") & (ks4["miesiac"] == "2026-09"), "funding_pobrany"
    ].any()
    last = f.index[in_win][-1]
    f2.loc[last, "C05USDT"] = 1e-4
    ks5 = lj.basket_rows(live["volume"], f2, members, months)
    assert ks5.loc[
        (ks5["symbol"] == "C05USDT") & (ks5["miesiac"] == "2026-09"), "funding_pobrany"
    ].all()


def test_basket_months_from_journal_start_month():
    start = pd.Timestamp("2026-09-24", tz="UTC")
    got = lj.basket_months(pd.Timestamp("2026-11-03", tz="UTC"), start)
    assert [m.strftime("%Y-%m-%d") for m in got] == ["2026-09-01", "2026-10-01", "2026-11-01"]
    assert lj.basket_months(pd.Timestamp("2026-09-30", tz="UTC"), start) == [
        pd.Timestamp("2026-09-01", tz="UTC")
    ]


def test_append_safe_reports_errors_without_raising(tmp_path):
    rows = pd.DataFrame({"date": ["2026-09-25"], "x": [1.0]})
    assert lj.append_safe(tmp_path / "a.csv", rows, ["date"], ["x"]) == ("+1", [])
    assert lj.append_safe(tmp_path / "a.csv", rows, ["date"], ["x"]) == ("+0", [])
    assert lj.append_safe(tmp_path / "a.csv", None, ["date"], ["x"], "BŁĄD KeyError") == (
        "BŁĄD KeyError",
        [],
    )
    (tmp_path / "katalog.csv").mkdir()
    txt, ch = lj.append_safe(tmp_path / "katalog.csv", rows, ["date"], ["x"])
    assert txt.startswith("BŁĄD ") and ch == []


def _p11_run(tmp_path, monkeypatch, name="dziennik"):
    src = tmp_path / "live"
    if not src.exists():
        src.mkdir()
        _write_live(src)
        (src / "C21USDT_funding.parquet").unlink()  # moneta bez fundingu → funding_pobrany False
    monkeypatch.setattr(lj, "JOURNAL_START", pd.Timestamp("2026-08-01", tz="UTC"))
    monkeypatch.setattr(lj, "X1_START", pd.Timestamp("2026-08-01", tz="UTC"))
    jdir = tmp_path / name
    return lj.run(fetch=False, live_dir=src, journal_dir=jdir), jdir


def test_run_writes_p11_files_consistent_and_idempotent(tmp_path, monkeypatch):
    text, jdir = _p11_run(tmp_path, monkeypatch)
    rb, fz = pd.read_csv(jdir / "rozbicie.csv"), pd.read_csv(jdir / "fazy.csv")
    ks = pd.read_csv(jdir / "koszyk.csv")
    wy, x1 = pd.read_csv(jdir / "wyniki.csv"), pd.read_csv(jdir / "x1_wyniki.csv")
    assert list(rb.columns) == lj.BREAKDOWN_COLS and list(fz.columns) == lj.PHASE_COLS
    assert list(ks.columns) == lj.BASKET_COLS
    # z plików (tak jak odczyt po 3 mies.): suma = netto = wynik; średnia faz = wynik
    assert (rb["cena"] + rb["funding"] + rb["koszt"] - rb["netto"]).abs().max() <= 1e-9
    exp = {
        "trend": wy.set_index("date")["r_trend"],
        "coinbase": wy.set_index("date")["r_coinbase"],
        "x1": x1.set_index("date")["r_x1"],
    }
    for name, e in exp.items():
        g = rb[rb["skladowa"] == name].set_index("date")["netto"]
        assert g.index.tolist() == e.index.tolist() and e.index[0] == "2026-08-01"
        assert (g - e).abs().max() <= 1e-9
        m = fz[fz["skladowa"] == name].groupby("date")["netto"].agg(["size", "mean"])
        assert (m["size"] == PHASES).all() and (m["mean"] - e).abs().max() <= 1e-9
    assert sorted(ks["miesiac"].unique()) == ["2026-08", "2026-09"]
    d = lj.load_live(tmp_path / "live")
    months = [pd.Timestamp(f"{m}-01", tz="UTC") for m in ("2026-08", "2026-09")]
    members = lj.monthly_members(d["volume"], months)
    for m in months:
        g = ks[ks["miesiac"] == m.strftime("%Y-%m")]
        assert sorted(g.loc[g["czlonek_top20"], "symbol"]) == members[m]
    assert ks.loc[ks["symbol"] == "C21USDT", "funding_pobrany"].eq(False).all()
    assert "poprawka 11, tylko zapis): rozbicie +" in text
    # powtórka: 0 nowych wierszy, 0 zmian historii
    text2, _ = _p11_run(tmp_path, monkeypatch)
    assert "HISTORIA ZMIENIONA" not in text2
    log = (jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()
    assert log[0].endswith(
        f"| rozbicie +{len(rb)} | fazy +{len(fz)} | koszyk +{len(ks)} | historia zmieniona: 0"
    )
    assert log[1].endswith("| rozbicie +0 | fazy +0 | koszyk +0 | historia zmieniona: 0")
    for f, n in (("rozbicie.csv", len(rb)), ("fazy.csv", len(fz)), ("koszyk.csv", len(ks))):
        assert len(pd.read_csv(jdir / f)) == n
    # zmieniony zapis → „historia zmieniona”, stary wiersz zostaje (jak wyniki.csv / transakcje.csv)
    rb.loc[0, "netto"] += 0.01
    rb.to_csv(jdir / "rozbicie.csv", index=False)
    text3, _ = _p11_run(tmp_path, monkeypatch)
    key = f"{rb['date'][0]}|{rb['skladowa'][0]}:netto"
    assert "HISTORIA ZMIENIONA w 1 polach" in text3 and key in text3
    assert pd.read_csv(jdir / "rozbicie.csv")["netto"].iloc[0] == pytest.approx(rb["netto"][0])
    assert (
        (jdir / "przebiegi.log")
        .read_text(encoding="utf-8")
        .splitlines()[2]
        .endswith("historia zmieniona: 1")
    )


def test_p11_errors_do_not_stop_journal_nor_touch_other_files(tmp_path, monkeypatch):
    """Błąd rozbicia i koszyka → „BŁĄD <typ>” w logu; wszystkie pozostałe pliki bajt w bajt jak bez błędu."""
    _, ok = _p11_run(tmp_path, monkeypatch, "ok")

    def boom(*a, **k):
        raise RuntimeError("test")

    monkeypatch.setattr(lj, "breakdown_and_phases", boom)
    monkeypatch.setattr(lj, "basket_rows", boom)
    text, bad = _p11_run(tmp_path, monkeypatch, "blad")
    assert "mnożniki R1" in text and "rozbicie BŁĄD RuntimeError" in text
    # komunikat błędu w wydruku (jak X1 i opisy strategii), log zostaje krótki
    assert "BŁĄD rozbicie/fazy: RuntimeError: test" in text
    assert "BŁĄD koszyk: RuntimeError: test" in text
    log = (bad / "przebiegi.log").read_text(encoding="utf-8")
    assert "RuntimeError: test" not in log
    assert log.rstrip().endswith(
        "| rozbicie BŁĄD RuntimeError | fazy BŁĄD RuntimeError | koszyk BŁĄD RuntimeError"
        " | historia zmieniona: 0"
    )
    # strona dziennika, kontrola (h): trzy pola z błędem, każde osobno
    assert sd.error_fields(sd.last_record(log)) == [
        ("rozbicie", "BŁĄD RuntimeError"),
        ("fazy", "BŁĄD RuntimeError"),
        ("koszyk", "BŁĄD RuntimeError"),
    ]
    p11 = {"rozbicie.csv", "fazy.csv", "koszyk.csv"}
    assert not any((bad / f).exists() for f in p11)
    p11.add(lj.TRACE_CSV)  # poprawka 14: ślad ma w wierszach czas przebiegu — porównanie bez niego
    others = sorted(p.name for p in ok.glob("*.csv") if p.name not in p11)
    assert len(others) >= 9
    for f in others:
        assert (ok / f).read_bytes() == (bad / f).read_bytes(), f


def test_x1_breakdown_error_keeps_trend_and_coinbase_then_backfills(tmp_path, monkeypatch):
    """
    Błąd tylko w rozbiciu X1 → trend i premia zapisane w tym przebiegu, w logu „(x1 BŁĄD <typ>)”,
    komunikat w wydruku; następny udany przebieg dopisuje X1 — zbiór wierszy jak w przebiegu bez błędu.
    """
    _, ok = _p11_run(tmp_path, monkeypatch, "ok")
    real = lj.x1_panels

    def boom(*a, **k):
        raise ValueError("x1: 6 faz z wynikiem < 7")

    monkeypatch.setattr(lj, "x1_panels", boom)
    text, jdir = _p11_run(tmp_path, monkeypatch, "x1blad")
    rb = pd.read_csv(jdir / "rozbicie.csv")
    assert set(rb["skladowa"]) == {"trend", "coinbase"}
    assert set(pd.read_csv(jdir / "fazy.csv")["skladowa"]) == {"trend", "coinbase"}
    assert "BŁĄD rozbicie/fazy x1: ValueError: x1: 6 faz z wynikiem < 7" in text
    line = (jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()[-1]
    n_rb, n_fz = len(rb), len(pd.read_csv(jdir / "fazy.csv"))
    assert f"| rozbicie +{n_rb} (x1 BŁĄD ValueError) | fazy +{n_fz} (x1 BŁĄD ValueError) |" in line
    assert line.endswith("historia zmieniona: 0")
    assert sd.error_fields(line) == [  # strona dziennika, kontrola (h)
        ("rozbicie", f"+{n_rb} (x1 BŁĄD ValueError)"),
        ("fazy", f"+{n_fz} (x1 BŁĄD ValueError)"),
    ]
    # x1_wyniki i pozostałe pliki bez wpływu
    assert (ok / "x1_wyniki.csv").read_bytes() == (jdir / "x1_wyniki.csv").read_bytes()
    # następny przebieg bez błędu: X1 dopisany, zbiór wierszy = przebieg bez błędu
    monkeypatch.setattr(lj, "x1_panels", real)
    _, jdir = _p11_run(tmp_path, monkeypatch, "x1blad")
    for f, key in (("rozbicie.csv", lj.BREAKDOWN_KEY), ("fazy.csv", lj.PHASE_KEY)):
        a = pd.read_csv(ok / f).sort_values(key).reset_index(drop=True)
        b = pd.read_csv(jdir / f).sort_values(key).reset_index(drop=True)
        pd.testing.assert_frame_equal(a, b)
    last = (jdir / "przebiegi.log").read_text(encoding="utf-8").splitlines()[-1]
    assert "BŁĄD" not in last and last.endswith("historia zmieniona: 0")
    assert sd.error_fields(last) == []  # następny przebieg bez błędu: (h) milczy


def test_breakdown_and_phases_isolates_components_only_on_request(live, tmp_path, monkeypatch):
    """Bez `errors` błąd składowej przerywa; z `errors` pomija tylko ją (reszta = wynik bez błędu)."""
    as_of = live["close"].index[-2]
    eng, res, res_x1 = _p11(live, as_of, tmp_path, monkeypatch)
    rb_ok, fz_ok = lj.breakdown_and_phases(eng, res, res_x1)
    broken = {**eng, "coinbase": eng["coinbase"].iloc[:-1]}  # brak ostatniego dnia premii
    with pytest.raises(ValueError, match="coinbase: brak dni silnika"):
        lj.breakdown_and_phases(broken, res, res_x1)
    errors: dict = {}
    rb, fz = lj.breakdown_and_phases(broken, res, res_x1, errors)
    assert list(errors) == ["coinbase"] and isinstance(errors["coinbase"], ValueError)
    pd.testing.assert_frame_equal(rb, rb_ok[rb_ok["skladowa"] != "coinbase"].reset_index(drop=True))
    pd.testing.assert_frame_equal(fz, fz_ok[fz_ok["skladowa"] != "coinbase"].reset_index(drop=True))
    # wszystkie składowe z błędem → puste ramki z kolumnami (zapis +0, nie wyjątek)
    errors = {}
    none = {k: v for k, v in eng.items() if k not in ("trend", "coinbase", "x1_phases")}
    rb0, fz0 = lj.breakdown_and_phases(none, res, res_x1, errors)
    assert sorted(errors) == ["coinbase", "trend", "x1"]
    assert rb0.empty and list(rb0.columns) == lj.BREAKDOWN_COLS
    assert fz0.empty and list(fz0.columns) == lj.PHASE_COLS


def test_p11_texts_errors_and_details():
    assert lj.with_errors("+8", {}) == "+8"
    assert lj.with_errors("+5", {"x1": ValueError("a")}) == "+5 (x1 BŁĄD ValueError)"
    assert lj.with_errors("BŁĄD KeyError", {"x1": ValueError("a")}) == "BŁĄD KeyError"
    assert lj.error_text(ValueError("x" * 300)) == "ValueError: " + "x" * 120
    one = lj.summarize_p11("+8", "+56", "+50")
    assert "\n" not in one and one.endswith("rozbicie +8, fazy +56, koszyk +50")
    two = lj.summarize_p11("BŁĄD ValueError", "+0", "+50", ["koszyk: ValueError: top-20"])
    assert two.splitlines()[1] == "    BŁĄD koszyk: ValueError: top-20"


def test_append_safe_write_error_message_goes_to_details(tmp_path):
    rows = pd.DataFrame({"date": ["2026-09-25"], "x": [1.0]})
    (tmp_path / "katalog.csv").mkdir()
    details: list = []
    txt, ch = lj.append_safe(tmp_path / "katalog.csv", rows, ["date"], ["x"], None, details)
    assert txt.startswith("BŁĄD ") and ch == [] and len(details) == 1
    assert details[0].startswith("zapis katalog.csv: ") and txt.split()[1] in details[0]
