"""
journal_inputs.py — dane WEJŚCIOWE dziennika papierowego: ślad każdego przebiegu (poprawka 14)
i kontrola kompletności serii premii Coinbase (poprawka 15).

Po co: gdy przeliczenie różni się od zapisu („historia zmieniona”), dziennik ma stare i nowe wyniki,
ale nie ma starych danych wejściowych — nocne pobranie nadpisuje pliki w `data/raw/live/`. Ślad
zostawia po każdym przebiegu odcisk każdego pliku wejściowego i listę pól, które się różnią, więc
przyczynę da się wskazać z samego śladu.

`dziennik/slad_wejscia.csv` — plik TYLKO DO DOPISYWANIA (otwierany wyłącznie w trybie „a”), dwa rodzaje
wierszy (`rodzaj`):
- `seria` — jeden wiersz na plik `*.parquet` z katalogu danych: liczba wierszy (`wierszy`), pierwsza
  i ostatnia data (`od`, `do`), suma kontrolna (`suma`), a do tego `historia` — czy zakres dat z POPRZEDNIEGO
  wpisu tej serii ma dziś tę samą sumę („bez zmian” / „zmieniona” / „nowa seria”) — oraz
  `wierszy_poprz_zakres`, czyli ile wierszy ma dziś tamten zakres (mniej niż poprzednie `wierszy` = ubył
  dzień; tyle samo przy „zmieniona” = inna wartość). Bez tych dwóch kolumn sumy z kolejnych nocy byłyby
  nieporównywalne, bo każdej nocy dochodzi nowy dzień;
- `roznica` — tylko gdy licznik „historia zmieniona” > 0: jedno pole na wiersz (`plik` dziennika, `klucz`
  wiersza, `kolumna`), BEZ wartości starej i nowej.

Kontrola premii (`missing_days`, `premium_gap`): średnie premii liczą się po WIERSZACH, więc brak
jednego dnia po cichu przesuwa okno. Kontrola tylko zgłasza brakujące dni w logu — rachunek średnich
(`run_coinbase_cp1.premium_signal`) zostaje bez zmian, bo jego zmiana byłaby zmianą reguły.

Ani ślad, ani kontrola nie są wejściem żadnego rachunku: nie wpływają na pozycje, wyniki ani licznik,
a ich błąd nie zatrzymuje dziennika.

Testy: `tests/test_journal_inputs.py`.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

TRACE_CSV = "slad_wejscia.csv"
TRACE_COLS = [
    "przebieg",
    "as_of",
    "rodzaj",
    "plik",
    "klucz",
    "kolumna",
    "wierszy",
    "od",
    "do",
    "suma",
    "historia",
    "wierszy_poprz_zakres",
]
SERIES, DIFFERENCE = "seria", "roznica"
NEW, SAME, CHANGED = "nowa seria", "bez zmian", "zmieniona"
ERROR = "BŁĄD"
TIME_COLS = ("open_time", "timestamp", "date")  # kolumna czasu: świece / rozliczenia i spot / F&G
SUM_LEN = 16  # pierwsze 16 znaków szesnastkowych sha256 (64 bity) — dość do porównań, mniejszy plik
COINBASE_FILE = "coinbase_BTC-USD_1d.parquet"
GAP_DAYS_IN_LOG = 10  # tyle najnowszych brakujących dni wypisuje linia logu (liczba jest pełna)


# ------------------------------------------------------------------ poprawka 14: ślad danych wejściowych
def _times(df: pd.DataFrame) -> pd.Series | None:
    """Czas wierszy (UTC) z pierwszej znanej kolumny czasu; plik bez osi czasu (statusy) → None."""
    col = next((c for c in TIME_COLS if c in df.columns), None)
    return None if col is None else pd.to_datetime(df[col], utc=True)


def checksum(df: pd.DataFrame) -> str:
    """
    Suma kontrolna treści tabeli: kolumny po nazwie, wiersze po czasie (i symbolu), liczby jako
    float64, czas w ns UTC, reszta jako tekst. Nie zależy od kolejności wierszy i kolumn, od wersji
    zapisu parquet ani od typu liczby (1 = 1.0); zależy od każdej wartości i od liczby wierszy.
    """
    times = _times(df)
    order = pd.DataFrame(index=df.index)
    if times is not None:
        order["t"] = times
    if "symbol" in df.columns:
        order["s"] = df["symbol"].astype(str)
    if order.shape[1]:
        pos = order.reset_index(drop=True).sort_values(list(order.columns), kind="stable").index
        df = df.iloc[pos.to_numpy()]
    h = hashlib.sha256(f"{len(df)}\n".encode())
    for name in sorted(df.columns):
        col = df[name]
        if name in TIME_COLS:
            t = pd.to_datetime(col, utc=True).astype("datetime64[ns, UTC]").astype("int64")
            kind, raw = "t", t.to_numpy().astype("<i8").tobytes()
        elif pd.api.types.is_numeric_dtype(col):
            v = col.to_numpy(dtype="<f8", na_value=np.nan) + 0.0  # −0,0 → 0,0
            v[np.isnan(v)] = np.nan  # jedna postać NaN
            kind, raw = "n", v.tobytes()
        else:
            kind, raw = "s", "\x1f".join(col.astype(str)).encode("utf-8")
        h.update(f"\n{name}\x1f{kind}\x1f{len(raw)}\n".encode())
        h.update(raw)
    return h.hexdigest()[:SUM_LEN]


def _stamp(t: pd.Timestamp) -> str:
    """Północ → sama data; inna godzina (rozliczenia, świece 8h) → pełny zapis ISO w UTC."""
    return t.date().isoformat() if t == t.normalize() else t.isoformat()


def closed_rows(df: pd.DataFrame, name: str, now: pd.Timestamp) -> pd.DataFrame:
    """Wiersze, które widzi dziennik: Coinbase bez świecy jeszcze niezamkniętej (jak `load_live`)."""
    if name != COINBASE_FILE:
        return df
    return df[_times(df) + pd.Timedelta(days=1) <= now]


def series_row(df: pd.DataFrame, previous: dict | None = None) -> dict:
    """Odcisk jednej serii + porównanie z zakresem jej poprzedniego wpisu (`previous`, wiersz śladu)."""
    times = _times(df)
    row = {
        "wierszy": len(df),
        "od": _stamp(times.min()) if times is not None and len(df) else "",
        "do": _stamp(times.max()) if times is not None and len(df) else "",
        "suma": checksum(df),
        "historia": NEW,
        "wierszy_poprz_zakres": "",
    }
    if previous is None:
        return row
    part = df
    if times is not None:
        if not (previous["od"] and previous["do"]):
            return row  # poprzednio plik był pusty — nie ma zakresu do porównania
        lo, hi = (pd.to_datetime(previous[c], utc=True) for c in ("od", "do"))
        part = df[((times >= lo) & (times <= hi)).to_numpy()]
    row["historia"] = SAME if checksum(part) == previous["suma"] else CHANGED
    row["wierszy_poprz_zakres"] = len(part)
    return row


def last_series(path: Path) -> dict[str, dict]:
    """Ostatni czytelny wpis `seria` każdego pliku ze śladu ({} bez śladu)."""
    if not path.exists() or path.stat().st_size == 0:
        return {}
    old = pd.read_csv(path, dtype=str, keep_default_na=False)
    old = old[(old["rodzaj"] == SERIES) & ~old["suma"].str.startswith(ERROR)]
    return old.drop_duplicates("plik", keep="last").set_index("plik").to_dict("index")


def difference_rows(changes: dict[str, list[str]]) -> list[dict]:
    """
    Pola, które różnią się od zapisu, z list `append_rows` („k1|k2:kolumna”) per plik dziennika —
    tyle wierszy, ile wynosi licznik „historia zmieniona”; bez wartości.
    """
    rows = []
    for name, fields in changes.items():
        for field in fields:
            key, column = field.rsplit(":", 1)
            rows.append({"rodzaj": DIFFERENCE, "plik": name, "klucz": key, "kolumna": column})
    return rows


def append_trace(
    path: Path,
    live_dir: Path,
    started: pd.Timestamp,
    as_of: pd.Timestamp,
    changes: dict[str, list[str]],
) -> str | None:
    """
    Dopisuje do śladu wpis przebiegu: odcisk każdego pliku `*.parquet` z `live_dir` i — gdy są —
    pola różne od zapisu. Jedyny zapis to dopisanie na końcu (tryb „a”). Nieczytelny plik danych ma
    w śladzie „BŁĄD <typ>” zamiast sumy (alarm w logu należy do pola tego pliku, np. „cena mark
    BŁĄD …”). Zwraca opis błędu, gdy nieczytelny jest sam ślad: wpis powstaje bez porównania.
    """
    try:
        previous, error = last_series(path), None
    except Exception as exc:  # noqa: BLE001 — uszkodzony ślad: dopisz dalej i zgłoś
        previous, error = {}, f"{ERROR} odczytu {type(exc).__name__}"
    rows = []
    for file in sorted(Path(live_dir).glob("*.parquet")):
        try:
            df = closed_rows(pd.read_parquet(file), file.name, started)
            row = series_row(df, previous.get(file.name))
        except Exception as exc:  # noqa: BLE001 — jeden zepsuty plik nie zabiera śladu pozostałych
            row = {"suma": f"{ERROR} {type(exc).__name__}"}
        rows.append({"rodzaj": SERIES, "plik": file.name, **row})
    rows += difference_rows(changes)
    out = pd.DataFrame(rows, columns=TRACE_COLS, dtype=object)  # liczniki zostają całkowite
    out["przebieg"] = started.strftime("%Y-%m-%dT%H:%M:%SZ")  # do sekundy: początek linii logu
    out["as_of"] = as_of.date().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    header = not path.exists() or path.stat().st_size == 0
    text = out.to_csv(index=False, header=header, lineterminator="\n")
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(text)
    return error


def trace_error(
    path: Path,
    live_dir: Path,
    started: pd.Timestamp,
    as_of: pd.Timestamp,
    changes: dict[str, list[str]],
) -> str | None:
    """`append_trace` w osłonie: None albo „BŁĄD …” do logu; błąd śladu nie zatrzymuje dziennika."""
    try:
        return append_trace(path, live_dir, started, as_of, changes)
    except Exception as exc:  # noqa: BLE001 — ślad jest dodatkiem, dziennik jest już zapisany
        return f"{ERROR} {type(exc).__name__}"


# ------------------------------------------------------------------ poprawka 15: kompletność serii premii
def missing_days(prem: pd.Series, as_of: pd.Timestamp) -> pd.DatetimeIndex:
    """
    Dni kalendarza bez wartości premii: od pierwszego dnia serii do `as_of` włącznie, rosnąco. Dzień
    z pustą wartością (NaN) też jest brakiem. Pusta seria nie ma początku, więc nie ma też braków.
    """
    days = prem.dropna().index.normalize().unique()
    days = days[days <= as_of]
    if not len(days):
        return days
    return pd.date_range(days.min(), as_of, freq="D").difference(days)


def premium_gap(prem: pd.Series, as_of: pd.Timestamp) -> tuple[str | None, str]:
    """
    (pole logu, linia wydruku) dla brakujących dni premii; komplet dni → (None, ""). Pole: „BŁĄD brak
    dni N: ” i najnowsze dni (do `GAP_DAYS_IN_LOG`); wydruk podaje wszystkie. Błąd samej kontroli też
    trafia do pola i nie zatrzymuje dziennika.
    """
    try:
        days = [d.date().isoformat() for d in missing_days(prem, as_of)]
    except Exception as exc:  # noqa: BLE001 — kontrola jest dodatkiem do przebiegu
        return f"{ERROR} {type(exc).__name__}", f"kontrola nie działa ({type(exc).__name__})"
    if not days:
        return None, ""
    shown = ", ".join(days[-GAP_DAYS_IN_LOG:])
    if len(days) > GAP_DAYS_IN_LOG:
        shown = f"…, {shown}"
    return f"{ERROR} brak dni {len(days)}: {shown}", f"brak dni {len(days)}: {', '.join(days)}"
