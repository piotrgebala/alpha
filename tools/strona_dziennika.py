"""Stan dziennika CLAS-5 → JSON dla strony „Dziennik CLAS-5” (artefakt claude.ai, podgląd na tablecie).

Uruchamia go codzienna rutyna Cowork (04:35 UTC (05:35 w Polsce zimą), po nocnym przebiegu
dziennika). Rutyna nie ma tego kodu w swojej treści: pobiera ten plik z przypiętego commitu
(`git cat-file blob <commit>:tools/strona_dziennika.py`) i uruchamia go dopiero wtedy, gdy jego suma
SHA-256 zgadza się z sumą zapisaną w treści zadania (instrukcja: tools/rutyna_dziennika.md, składa ją
tools/pulpit_clas5.py). Repo rutyna klonuje tylko jako dane, a wynik zapisuje w bazie strony
(ArtifactData, kolekcja „dziennik”, dokument „stan”). Zmiana tego pliku dociera do rutyny dopiero
z nową treścią zadania (nowy commit i nowa suma). Tylko biblioteka standardowa — rutyna nie instaluje
zależności.

Do UKRYTE_DO (trzeci odczyt; decyzja użytkownika z 2026-12-05) strona pokazuje SAMĄ MECHANIKĘ zapisu:
czy zapis powstał i o której, czy w serii nie ma dziury, czy wpisy nie zmieniły się wstecz. Stan strony
(`stan_strony`, format v = 2) składa się wyłącznie z pól stałej DOZWOLONE (każdy tekst po swojej
formie, funkcja `forma`) i z kluczy stałej UKRYTE, które zostają z wartością null. `main` używa tylko
tej drogi: nie prosi gita o pliki wyniku (wyniki.csv, x1_wyniki.csv, x1_sygnaly.csv, stan_rynku.csv),
z sygnaly.csv bierze same daty `as_of`, z carry_wyniki.csv kolumny `date`, `komplet`, `rozliczenia`,
a z linii logu daty, liczniki i pola o stałej formie. Po UKRYTE_DO nic nie odsłania się samo.
`build_state` (stary format v = 1, z wynikiem) i stare `checks` zostają bez zmian dla skryptu odczytu
(backtest/odczyt_dziennika.py) i testów nocnego przebiegu; `main` ich nie woła.

Czyta wyłącznie origin/master:dziennik/* i commity „Dziennik: przebieg …”; niczego nie zapisuje
w repo. Ostatnia linia wydruku to gotowe zdanie do powiadomienia: „Dziennik odświeżony: dane za
<data>.” albo „UWAGA: …” (kontrole a, b, d–h; c = próg obsunięcia, wyłączona razem z danymi;
f–g = noga carry z poprawki 12; h = „BŁĄD” w polu ostatniego przebiegu, sama nazwa pola i wyjątku).
Kody wyjścia: 0 = stan zapisany; 1 = każdy błąd (pusty stan, błąd gita, zły plik) — na stderr jest
wtedy tylko „BŁĄD: <nazwa typu wyjątku>”, bez komunikatu, i strona zostaje bez zmian; 2 = złe argumenty.

    python3 -I tools/strona_dziennika.py <klon repo alpha> <plik wyjściowy .json>

Format linii `dziennik/przebiegi.log` pilnuje tests/test_strona_dziennika.py (każda linia z repo
musi się czytać). Nowe pole dopisane w logu przed „historia zmieniona” czyta się samo; zmiana pól
podstawowych wymaga zmiany LOG_RE.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

REF = "origin/master"
R1_START, X1_START, READING = "2026-09-24", "2026-09-25", "2026-12-25"
TH = {"r1": {"warn": 0.184, "stop": 0.276}, "x1": {"warn": 0.55, "stop": 0.825}}
LEV = {"trend": 2.0, "coinbase": 3.0}
# Noga carry COIN-M (poprawka 12, tylko zapis): start wyniku i dzień, od którego kryterium (a) liczy przebiegi.
CARRY_CSV, CARRY_START, CARRY_CHECK_FROM = "carry_wyniki.csv", "2026-09-29", "2026-09-30"

TS_START = re.compile(r"^\d{4}-\d{2}-\d{2}T")
COMMIT_RE = re.compile(r"Dziennik: przebieg (\d{4}-\d{2}-\d{2})(?: \((.+)\))?$")
LOG_RE = re.compile(
    r"^(?P<ts>\S+) \| as_of (?P<as_of>\S+) \| binance (?P<binance>\S+) \| premia (?P<premia>\S+) \| "
    r"sygnały \+(?P<sig>\d+) \| wyniki \+(?P<res>\d+) \| kapitał (?P<eq>\S+) \| "
    r"obsunięcie (?P<dd>\S+)% \| (?P<status>[^|]+?)(?: \| X1 (?P<x1>[^|]+?))?"
    r"(?: \| stan rynku (?P<stan>[^|]+?))?(?: \| (?!historia zmieniona)[^|]+?)*"
    r" \| historia zmieniona: (?P<ch>\d+)\s*$"
)
# Pola carry (LOG_RE czyta je jako dodatkowe): kłopot „carry spóźnione | brak pliku | BŁĄD <typ>” i osobno
# „carry zmiany N” (dni, w których przeliczenie różni się od zapisu) — oba tylko wtedy, gdy są.
CARRY_TROUBLE_RE = re.compile(r" \| carry (?!zmiany \d)([^|]+?)(?= \|)")
CARRY_CHANGED_RE = re.compile(r" \| carry zmiany (\d+)(?= \|)")
# Kontrola (h): pole linii z „BŁĄD” = źródło poboczne padło, a przebieg poszedł dalej
# (live_journal.run pisze wtedy „<pole> BŁĄD <typ>”, X1 z komunikatem, rozbicie/fazy
# „+N (x1 BŁĄD <typ>)”). Nazwy pól pobocznych w kolejności linii; pole spoza listy (nowa poprawka)
# nazywają słowa przed „BŁĄD”, liczbą, „+” albo „(”. Pola „carry …” (h) pomija — kłopot ma (f),
# zmiany (g).
ERROR_MARK = "BŁĄD"
SIDE_FIELDS = (
    "X1",
    "stan rynku",
    "F&G",
    "transakcje",
    "opisy strategii",
    "rozbicie",
    "fazy",
    "koszyk",
)
FIELD_NAME_RE = re.compile(rf"(.+?) (?={re.escape(ERROR_MARK)}|[+(\d])")


def git(repo: str, *args: str, check: bool = False) -> str:
    """Wyjście `git -C repo …` (UTF-8). check=True: błąd gita przerywa (zły klon, brak refu)."""
    proc = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {proc.stderr.strip()[:200]}")
    return proc.stdout


def rows(repo: str, name: str) -> list[dict]:
    """Wiersze `origin/master:dziennik/<name>`; brak pliku = pusta lista."""
    txt = git(repo, "show", f"{REF}:dziennik/{name}")
    return list(csv.DictReader(io.StringIO(txt))) if txt.strip() else []


def num(x, n: int = 6) -> float | None:
    """Liczba zaokrąglona do n miejsc; brak, tekst, NaN i nieskończoność → None."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return round(v, n) if v == v and abs(v) != float("inf") else None


def parse_commits(text: str) -> list[dict]:
    """Linie `%cI|%s` z git log → commity „Dziennik: przebieg <data> (<maszyna>)”."""
    out = []
    for line in text.splitlines():
        ts, _, subj = line.partition("|")
        m = COMMIT_RE.match(subj.strip())
        if m:
            utc = datetime.fromisoformat(ts).astimezone(timezone.utc)
            out.append({"ts": utc.isoformat(timespec="minutes"), "date": m[1], "host": m[2] or ""})
    return out


def log_records(text: str) -> list[str]:
    """Linie logu → rekordy. Linia bez znacznika czasu na początku to ciąg poprzedniej
    (np. wieloliniowy komunikat błędu w polu X1) — dokleja się ją, zamiast liczyć jako nieczytelną.
    """
    recs: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if recs and not TS_START.match(s):
            recs[-1] += " " + s
        else:
            recs.append(s)
    return recs


def parse_log(text: str) -> tuple[list[dict], int]:
    """`przebiegi.log` → (przebiegi posortowane po czasie, liczba rekordów nieczytelnych)."""
    runs, bad = [], 0
    for rec in log_records(text):
        m = LOG_RE.match(rec)
        if not m:
            bad += 1
            continue
        d = m.groupdict()
        try:
            t = datetime.fromisoformat(d["ts"]).astimezone(timezone.utc)
        except ValueError:
            bad += 1
            continue
        cm = CARRY_CHANGED_RE.search(rec)
        runs.append(
            {
                "ts": t.isoformat(timespec="minutes"),
                "day": t.date().isoformat(),
                "as_of": d["as_of"],
                "binance": d["binance"],
                "premia": d["premia"],
                "sig": int(d["sig"]),
                "res": int(d["res"]),
                "eq": num(d["eq"]),
                "dd": num(d["dd"], 2),
                "status": d["status"].strip(),
                "x1": (d["x1"] or "").strip(),
                "stan": (d["stan"] or "").strip(),
                "changed": int(d["ch"]),
                "carry": ", ".join(s.strip() for s in CARRY_TROUBLE_RE.findall(rec)),
                "carry_changed": int(cm[1]) if cm else 0,
            }
        )
    runs.sort(key=lambda r: r["ts"])
    return runs, bad


def last_record(text: str) -> str:
    """Rekord ostatniego przebiegu z `przebiegi.log` — ten sam, który stan ma jako `last_run`:
    najpóźniejszy CZYTELNY rekord w kolejności `parse_log` (sortowanie stabilne po czasie, więc
    przy tej samej minucie wygrywa późniejszy w pliku). Brak przebiegów = pusty tekst.
    """
    pairs = [(run["ts"], rec) for rec in log_records(text) for run in parse_log(rec)[0]]
    pairs.sort(key=lambda p: p[0])
    return pairs[-1][1] if pairs else ""


def error_fields(record: str) -> list[tuple[str, str]]:
    """Pola rekordu logu z „BŁĄD” → [(nazwa pola, treść)] dla kontroli (h), w kolejności linii.
    Pola „carry …” pomija (kłopot ma (f), zmiany (g)); pole bez nazwy → („pole”, całe pole).
    """
    out = []
    for field in (f.strip() for f in record.split(" | ")):
        if ERROR_MARK not in field or field.startswith("carry "):
            continue
        name = next((n for n in SIDE_FIELDS if field.startswith(n + " ")), None)
        if name is None:
            m = FIELD_NAME_RE.match(field)
            name = m[1] if m else ""
        out.append((name or "pole", field[len(name) :].strip()))
    return out


def _net(rs: list[dict]) -> dict[str, float]:
    """Ekspozycja netto per symbol (suma po fazach)."""
    net: dict[str, float] = {}
    for r in rs:
        net[r["symbol"]] = net.get(r["symbol"], 0.0) + float(r["exposure"])
    return net


def _split(rs: list[dict]) -> tuple[list[dict], list[dict]]:
    tr = [r for r in rs if r["component"] == "trend"]
    cb = [r for r in rs if r["component"] == "coinbase"]
    return tr, cb


def _positions(repo: str, sig: list[dict], d: str) -> dict:
    """Pozycje na dzień d (ostatni as_of): trend, premia Coinbase, zlecenia dnia, X1."""
    rs = [r for r in sig if r["as_of"] == d]
    tr, cb = _split(rs)
    nt = sorted(_net(tr).items(), key=lambda kv: -kv[1])
    nc = _net(cb)
    k = {
        c: num(next((r["k"] for r in rs if r["component"] == c), None), 4)
        for c in ("trend", "coinbase")
    }
    x1rows = [r for r in rows(repo, "x1_sygnaly.csv") if r["as_of"] == d]
    xnet: dict[str, float] = {}
    for r in x1rows:
        xnet[r["symbol"]] = xnet.get(r["symbol"], 0.0) + float(r["weight"])
    x1 = None
    if x1rows:
        x1 = {
            "long": sorted(
                [[s, num(v, 5)] for s, v in xnet.items() if v > 1e-12], key=lambda z: -z[1]
            ),
            "short": sorted(
                [[s, num(v, 5)] for s, v in xnet.items() if v < -1e-12], key=lambda z: z[1]
            ),
        }
    return {
        "as_of": d,
        "for_day": (date.fromisoformat(d) + timedelta(days=1)).isoformat(),
        "k": k,
        "cb": {
            "exposure": num(sum(nc.values()), 5),
            "margin": num(sum(float(r["margin"]) for r in cb), 5),
            "symbol": next(iter(nc), "BTCUSDT"),
        },
        "trend": {
            "long": sum(v > 0 for _, v in nt),
            "short": sum(v < 0 for _, v in nt),
            "net": num(sum(v for _, v in nt), 5),
            "gross": num(sum(abs(v) for _, v in nt), 5),
            "margin_phases": num(sum(float(r["margin"]) for r in tr), 5),
            "margin_net": num(sum(abs(v) for _, v in nt) / LEV["trend"], 5),
            "top_long": [[s, num(v, 5)] for s, v in nt if v > 0][:10],
            "top_short": [[s, num(v, 5)] for s, v in reversed(nt) if v < 0][:6],
        },
        "orders": [
            {"comp": r["component"], "sym": r["symbol"], "exp": num(r["exposure"], 5)}
            for r in rs
            if r["today"] == "True"
        ],
        "x1": x1,
    }


def carry_state(cr: list[dict], runs: list[dict]) -> dict:
    """Noga carry z `carry_wyniki.csv` + kryteria odczytu z README dziennika (poprawka 12):
    (a) przebiegi z kłopotem od CARRY_CHECK_FROM, (b) dni z kompletem 3 rozliczeń, (c) pola „carry zmiany”.
    `consistency.last > prev` = nowa różnica w ostatnim przebiegu (trwała różnica nie alarmuje co dzień).
    """
    cr = sorted(cr, key=lambda r: r["date"])
    dates = [r["date"] for r in cr]
    complete = [r["komplet"] == "True" for r in cr]
    span = []
    if dates:
        d0, d1 = date.fromisoformat(CARRY_START), date.fromisoformat(dates[-1])
        span = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    checked = [r for r in runs if r["day"] >= CARRY_CHECK_FROM]
    trouble = [r for r in checked if r["carry"]]
    changed = [r["carry_changed"] for r in runs]
    return {
        "start": CARRY_START,
        "check_from": CARRY_CHECK_FROM,
        "dates": dates,
        "settlements": [int(float(r["rozliczenia"])) for r in cr],
        "complete": complete,
        "funding": [num(r["suma_stawek"], 8) for r in cr],
        "cost": [num(r["koszt"], 8) for r in cr],
        "net": [num(r["netto"], 8) for r in cr],
        "cum": [num(r["netto_skum"], 8) for r in cr],
        "criteria": {
            "timeliness": {
                "runs": len(checked),
                "trouble": len(trouble),
                "last_trouble": (
                    {"ts": trouble[-1]["ts"], "what": trouble[-1]["carry"]} if trouble else None
                ),
            },
            "completeness": {
                "days": len(dates),
                "complete": sum(complete),
                "incomplete": [r["date"] for r in cr if r["komplet"] != "True"],
                "missing": sorted(set(span) - set(dates)),
            },
            "consistency": {
                "runs": sum(n > 0 for n in changed),
                "max": max(changed, default=0),
                "last": changed[-1] if changed else 0,
                "prev": changed[-2] if len(changed) > 1 else 0,
            },
        },
    }


def build_state(repo: str, now: datetime) -> tuple[dict, int]:
    """Stan strony z origin/master klonu `repo` na chwilę `now` (UTC) → (stan, liczba przebiegów)."""
    expected = (now.date() - timedelta(days=1)).isoformat()

    # --- commity zapisu dziennika
    log_fmt = ("log", REF, "--grep=^Dziennik: przebieg", "--format=%cI|%s")
    commits = parse_commits(git(repo, *log_fmt, check=True))
    by_day: dict[str, set] = {}
    for c in commits:
        if c["host"]:
            by_day.setdefault(c["date"], set()).add(c["host"])
    last_day = max((c["date"] for c in commits), default=None)

    # --- przebiegi.log
    runs, bad_lines = parse_log(git(repo, "show", f"{REF}:dziennik/przebiegi.log"))
    first_result_ts = next((r["ts"] for r in runs if r["res"] > 0), None)

    # --- wyniki
    res = rows(repo, "wyniki.csv")
    keys = ("dates", "equity", "drawdown", "r", "r_trend", "r_cb", "k_trend", "k_cb")
    r1: dict[str, list] = {k: [] for k in keys}
    for r in res:
        r1["dates"].append(r["date"])
        r1["equity"].append(num(r["equity"]))
        r1["drawdown"].append(num(r["drawdown"]))
        r1["r"].append(num(r["r_port"]))
        r1["r_trend"].append(num(r["r_trend"]))
        r1["r_cb"].append(num(r["r_coinbase"]))
        r1["k_trend"].append(num(r["k_trend"], 4))
        r1["k_cb"].append(num(r["k_coinbase"], 4))
    xr = rows(repo, "x1_wyniki.csv")
    x1 = None
    if xr:
        x1 = {
            "dates": [r["date"] for r in xr],
            "equity": [num(r["equity"]) for r in xr],
            "drawdown": [num(r["drawdown"]) for r in xr],
            "r": [num(r.get("r_x1")) for r in xr],
        }

    # --- sygnały: dzienne agregaty i pozycje na ostatni as_of
    sig = rows(repo, "sygnaly.csv")
    days = sorted({r["as_of"] for r in sig})
    daily: dict[str, list] = {
        "as_of": [],
        "margin_phases": [],
        "margin_net": [],
        "trend_net": [],
        "cb_exposure": [],
    }
    for d in days:
        rs = [r for r in sig if r["as_of"] == d]
        tr, cb = _split(rs)
        mnet = (
            sum(abs(v) for v in _net(tr).values()) / LEV["trend"]
            + sum(abs(v) for v in _net(cb).values()) / LEV["coinbase"]
        )
        daily["as_of"].append(d)
        daily["margin_phases"].append(num(sum(float(r["margin"]) for r in rs), 5))
        daily["margin_net"].append(num(mnet, 5))
        daily["trend_net"].append(num(sum(_net(tr).values()), 5))
        daily["cb_exposure"].append(num(sum(_net(cb).values()), 5))
    pos = _positions(repo, sig, days[-1]) if days else None

    # --- stan rynku
    st = rows(repo, "stan_rynku.csv")
    market = None
    if st:
        market = {
            "dates": [r["date"] for r in st],
            "vol30": [num(r["btc_vol30"], 4) for r in st],
            "stan": [r["vol_stan"] for r in st],
            "r90": [num(r["btc_r90"], 4) for r in st],
            "trend90": [int(float(r["trend90"] or 0)) for r in st],
        }

    # --- noga carry: zły plik nie może zablokować reszty strony (np. „inf” → OverflowError, csv.Error)
    try:
        carry = carry_state(rows(repo, CARRY_CSV), runs)
    except Exception as exc:  # noqa: BLE001 — noga tylko do zapisu; błąd widać na stronie i w (f)
        carry = {"start": CARRY_START, "error": f"{type(exc).__name__}: {exc}"[:200]}

    # --- kryteria mechaniki (README dziennika, odczyt ok. 25.12)
    start_asof = date.fromisoformat(R1_START) - timedelta(days=1)
    exp_days = []
    if expected >= start_asof.isoformat():
        span = (date.fromisoformat(expected) - start_asof).days + 1
        exp_days = [(start_asof + timedelta(days=i)).isoformat() for i in range(span)]
    missing = [d for d in exp_days if d not in days]
    first_run_of_day: dict[str, dict] = {}
    for r in runs:
        first_run_of_day.setdefault(r["day"], r)
    late = [
        dd
        for dd, r in first_run_of_day.items()
        if (date.fromisoformat(dd) - date.fromisoformat(r["as_of"])).days > 1
    ]
    events = [
        {
            "ts": r["ts"],
            "as_of": r["as_of"],
            "n": r["changed"],
            # bez żadnego wyniku każde zdarzenie jest sprzed pierwszego wyniku
            "before_first_result": first_result_ts is None or r["ts"] < first_result_ts,
        }
        for r in runs
        if r["changed"] > 0
    ]
    mp = [m for m in daily["margin_phases"] if m is not None]
    k_trend = max((k for k in r1["k_trend"] if k is not None), default=None)
    k_cb = max((k for k in r1["k_cb"] if k is not None), default=None)

    state = {
        "v": 1,
        "generated_at": now.isoformat(timespec="minutes"),
        "expected_as_of": expected,
        "repo": {
            "head": git(repo, "rev-parse", "--short", REF, check=True).strip(),
            "head_ts": git(repo, "log", "-1", "--format=%cI", REF).strip(),
        },
        "start": {"r1": R1_START, "x1": X1_START, "reading": READING},
        "thresholds": TH,
        "last_run": runs[-1] if runs else None,
        "log_tail": runs[-14:],
        "log_unparsed": bad_lines,
        "commits": commits[:40],
        "health": {
            "last_journal_date": last_day,
            "hosts_last_day": sorted(by_day.get(last_day, [])),
            "double_days": sorted(d for d, h in by_day.items() if len(h) > 1),
            "latest_as_of": days[-1] if days else None,
            "history_events": events,
        },
        "criteria": {
            "completeness": {
                "days": len(exp_days),
                "covered": len(exp_days) - len(missing),
                "missing": missing,
            },
            "timeliness": {"days": len(first_run_of_day), "late": sorted(late)},
            "consistency": {
                "events": len(events),
                "after_first_result": sum(not e["before_first_result"] for e in events),
            },
            "margin": {
                "median": num(statistics.median(mp), 5) if mp else None,
                "min": num(min(mp), 5) if mp else None,
                "max": num(max(mp), 5) if mp else None,
                "n": len(mp),
            },
            "k_max": {"trend": k_trend, "coinbase": k_cb, "cap": 2.0},
        },
        "r1": r1,
        "x1": x1,
        "daily": daily,
        "positions": pos,
        "market": market,
        "carry": carry,
    }
    return state, len(runs)


# ====================================================================== STRONA (format v = 2)
# Do UKRYTE_DO strona dostaje samą mechanikę zapisu. Stan strony to WYŁĄCZNIE:
#   DOZWOLONE — ścieżka pola → forma wartości (elementy list mają w ścieżce „[]”),
#   UKRYTE    — ścieżki, które zostają w stanie zawsze z wartością None (stara strona się nie wywraca).
# Czego nie ma w żadnej z tych stałych, tego w stanie nie ma (pilnuje `sprawdz_stan`).
UKRYTE_DO = "2027-09-23"  # trzeci odczyt; po tej dacie nic nie odsłania się samo
UKRYCIE_DECYZJA = "2026-12-05"  # decyzja użytkownika o ukryciu wyniku
PO_TERMINIE = "Termin ukrycia wyniku minął; pełna strona wraca tylko decyzją użytkownika."
INNE = "inne"  # tekst w złej formie (pole rekordu logu, maszyna)

# Formy (nazwy w DOZWOLONE). Każdy tekst sprawdza `forma` — całe pole, `re.fullmatch`.
#   liczba   liczba całkowita (licznik); ułamków w stanie strony nie ma
#   prawda   True / False
#   obiekt, lista   pojemniki (None = brak, np. `last_run` bez przebiegów)
#   data     RRRR-MM-DD (prawdziwy dzień kalendarza); zła forma → „inne”
#   czas, czas_min   czas przez `datetime.fromisoformat` i `isoformat` (do sekund / do minut); inaczej None
#   skrot    skrót commitu, 7–40 znaków szesnastkowych; inaczej None
#   host     nazwa maszyny z tematu commitu ([A-Za-z0-9._-], do 40 znaków) albo pusty tekst (temat bez
#            maszyny); inaczej „inne”
#   stan     pole „stan rynku” linii logu: „+N” (licznik wierszy), „BŁĄD <Nazwa>” (obie formy pisze
#            backtest/live_journal.py), data, pusty tekst (linia bez pola); inaczej „inne”
#   carry    pole „carry” linii logu, każdy element (rozdzielony „, ”) osobno: „spóźnione”, „brak pliku”,
#            „BŁĄD <Nazwa>”; pusty tekst = bez kłopotu; inaczej „inne”
#   nazwa    nazwa typu wyjątku; inaczej „inne”
FORMA_DATY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
FORMA_HOSTA = r"[A-Za-z0-9._-]{1,40}"
FORMA_SKROTU = r"[0-9a-f]{7,40}"
FORMA_LICZNIKA = r"\+[0-9]{1,6}"
# Nazwa wyjątku: identyfikatory rozdzielone kropką. Po kropce musi stać litera albo „_”, więc nazwa
# nie pomieści zapisu liczby z przecinkiem dziesiętnym (np. „x1.25”).
FORMA_NAZWY = r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*"
# Nazwa pola spoza SIDE_FIELDS dla kontroli (h): same litery i pojedyncze spacje, do czterech słów.
FORMA_POLA = r"[^\W\d_]+(?: [^\W\d_]+){0,3}"
# Liczniki wpisów X1 z początku pola „X1” linii logu; dalsza część pola (kapitał, obsunięcie) nie wchodzi.
FORMA_X1 = r"sygnały \+([0-9]+) wyniki \+([0-9]+)(?: .*)?"
KLOPOTY_CARRY = ("spóźnione", "brak pliku")

# Pola rekordu przebiegu — `last_run` i każdy element `log_tail`.
REKORD_DOZWOLONE = {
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
REKORD_UKRYTE = ("eq", "dd", "x1", "status")  # kapitał, obsunięcie, tekst pola X1, stan progu

DOZWOLONE = {
    "v": "liczba",
    "generated_at": "czas_min",
    "expected_as_of": "data",
    "repo": "obiekt",
    "repo.head": "skrot",
    "repo.head_ts": "czas",
    "start": "obiekt",
    "start.r1": "data",
    "start.x1": "data",
    "start.reading": "data",
    "ukryte_do": "data",
    "ukrycie_decyzja": "data",
    "last_run": "obiekt",
    "log_tail": "lista",
    "log_tail[]": "obiekt",
    "log_unparsed": "liczba",
    "commits": "lista",
    "commits[]": "obiekt",
    "commits[].ts": "czas_min",
    "commits[].date": "data",
    "commits[].host": "host",
    "health": "obiekt",
    "health.last_journal_date": "data",
    "health.hosts_last_day": "lista",
    "health.hosts_last_day[]": "host",
    "health.double_days": "lista",
    "health.double_days[]": "data",
    "health.latest_as_of": "data",
    "health.history_events": "lista",
    "health.history_events[]": "obiekt",
    "health.history_events[].ts": "czas_min",
    "health.history_events[].as_of": "data",
    "health.history_events[].n": "liczba",
    "health.history_events[].before_first_result": "prawda",
    "criteria": "obiekt",
    "criteria.completeness": "obiekt",
    "criteria.completeness.days": "liczba",
    "criteria.completeness.covered": "liczba",
    "criteria.completeness.missing": "lista",
    "criteria.completeness.missing[]": "data",
    "criteria.timeliness": "obiekt",
    "criteria.timeliness.days": "liczba",
    "criteria.timeliness.late": "lista",
    "criteria.timeliness.late[]": "data",
    "criteria.consistency": "obiekt",
    "criteria.consistency.events": "liczba",
    "criteria.consistency.after_first_result": "liczba",
    "carry": "obiekt",
    "carry.start": "data",
    "carry.check_from": "data",
    "carry.dates": "lista",
    "carry.dates[]": "data",
    "carry.settlements": "lista",
    "carry.settlements[]": "liczba",
    "carry.complete": "lista",
    "carry.complete[]": "prawda",
    "carry.error": "nazwa",
    "carry.criteria": "obiekt",
    "carry.criteria.timeliness": "obiekt",
    "carry.criteria.timeliness.runs": "liczba",
    "carry.criteria.timeliness.trouble": "liczba",
    "carry.criteria.timeliness.last_trouble": "obiekt",
    "carry.criteria.timeliness.last_trouble.ts": "czas_min",
    "carry.criteria.timeliness.last_trouble.what": "carry",
    "carry.criteria.completeness": "obiekt",
    "carry.criteria.completeness.days": "liczba",
    "carry.criteria.completeness.complete": "liczba",
    "carry.criteria.completeness.incomplete": "lista",
    "carry.criteria.completeness.incomplete[]": "data",
    "carry.criteria.completeness.missing": "lista",
    "carry.criteria.completeness.missing[]": "data",
    "carry.criteria.consistency": "obiekt",
    "carry.criteria.consistency.runs": "liczba",
    "carry.criteria.consistency.max": "liczba",
    "carry.criteria.consistency.last": "liczba",
    "carry.criteria.consistency.prev": "liczba",
    **{f"{p}.{k}": f for p in ("last_run", "log_tail[]") for k, f in REKORD_DOZWOLONE.items()},
}
UKRYTE = (
    "r1",  # kapitał, obsunięcie, zwroty, mnożniki k
    "x1",
    "positions",  # pozycje, ekspozycje, depozyty, zlecenia dnia
    "market",  # stan rynku (zmienność, r90, trend90)
    "thresholds",  # progi obsunięcia
    "daily",  # depozyty i ekspozycje dzienne (strona tego klucza nie czyta)
    "criteria.margin",
    "criteria.k_max",
    "carry.funding",
    "carry.cost",
    "carry.net",
    "carry.cum",
    *(f"{p}.{k}" for p in ("last_run", "log_tail[]") for k in REKORD_UKRYTE),
)


def _jest_data(tekst: object) -> bool:
    """Tekst w formie RRRR-MM-DD i prawdziwy dzień kalendarza."""
    if not isinstance(tekst, str) or not re.fullmatch(FORMA_DATY, tekst):
        return False
    try:
        date.fromisoformat(tekst)
    except ValueError:
        return False
    return True


def _blad(tekst: str) -> str:
    """„BŁĄD <Nazwa>” albo samo „BŁĄD” — z pola linii logu zostaje tylko nazwa typu wyjątku.

    Nazwa to słowo po „BŁĄD ” bez końcowych „:” i „)”, w całości w formie FORMA_NAZWY, i tylko wtedy,
    gdy na nim pole się kończy albo słowo zamykał „:” lub „)” (formy z live_journal: „BŁĄD <Typ>”,
    „BŁĄD <Typ>: <komunikat>”, „(x1 BŁĄD <Typ>)”). Komunikat wyjątku nigdy nie przechodzi.
    """
    _, _, reszta = tekst.partition(ERROR_MARK)
    if reszta.startswith(" "):
        slowo, _, dalej = reszta[1:].partition(" ")
        nazwa = slowo.rstrip(":)")
        if re.fullmatch(FORMA_NAZWY, nazwa) and (nazwa != slowo or not dalej):
            return f"{ERROR_MARK} {nazwa}"
    return ERROR_MARK


def forma(sciezka: str, tekst: object) -> str | None:
    """Jedyna droga tekstu do stanu strony i do wydruku `main`.

    Całe pole musi pasować (`re.fullmatch`) do formy przypisanej ścieżce w DOZWOLONE; inaczej
    wychodzi „inne” (dla czasu i skrótu commitu None). Wartość, która nie jest tekstem → None.
    """
    rodzaj = DOZWOLONE[sciezka]
    if not isinstance(tekst, str):
        return None
    if rodzaj in ("czas", "czas_min"):
        try:
            czas = datetime.fromisoformat(tekst)
        except ValueError:
            return None
        return czas.isoformat(timespec="seconds" if rodzaj == "czas" else "minutes")
    if rodzaj == "skrot":
        return tekst if re.fullmatch(FORMA_SKROTU, tekst) else None
    if rodzaj == "data":
        return tekst if _jest_data(tekst) else INNE
    if rodzaj == "host":
        return tekst if tekst == "" or re.fullmatch(FORMA_HOSTA, tekst) else INNE
    if rodzaj == "nazwa":
        return tekst if re.fullmatch(FORMA_NAZWY, tekst) else INNE
    if rodzaj == "stan":
        if tekst == "" or _jest_data(tekst) or re.fullmatch(FORMA_LICZNIKA, tekst):
            return tekst
        return _blad(tekst) if tekst.startswith(ERROR_MARK) else INNE
    if rodzaj == "carry":
        return ", ".join(
            e if e in KLOPOTY_CARRY else _blad(e) if e.startswith(ERROR_MARK) else INNE
            for e in (tekst.split(", ") if tekst else [])
        )
    raise ValueError("pole bez formy tekstowej")


def kolumny(repo: str, nazwa: str, *pola: str) -> list[tuple]:
    """Wiersze `origin/master:dziennik/<nazwa>` okrojone do kolumn `pola` — reszta pliku nie wychodzi
    poza tę funkcję. Brak pliku = pusta lista; brak kolumny = KeyError.
    """
    return [tuple(w[p] for p in pola) for w in rows(repo, nazwa)]


def commity_strony(text: str) -> list[dict]:
    """Linie `%cI|%s` z git log → commity zapisu dla strony (jak `parse_commits`, ale po formach):
    czas, który się nie czyta → None; maszyna w złej formie → „inne”; commit z datą, która nie jest
    dniem kalendarza, pomija.
    """
    out = []
    for line in text.splitlines():
        ts, _, subj = line.partition("|")
        m = COMMIT_RE.match(subj.strip())
        if not m or not _jest_data(m[1]):
            continue
        try:
            utc = datetime.fromisoformat(ts).astimezone(timezone.utc).isoformat(timespec="minutes")
        except ValueError:
            utc = None
        out.append({"ts": utc, "date": m[1], "host": forma("commits[].host", m[2] or "")})
    return out


def rekord_strony(run: dict) -> dict:
    """Rekord przebiegu (`parse_log`) dla strony: pola z REKORD_DOZWOLONE (teksty po formach), a pola
    z REKORD_UKRYTE (kapitał, obsunięcie, tekst pola X1, stan progu) zawsze None. `x1_sig`, `x1_res`
    to same liczniki wpisów z początku pola X1; None, gdy pola nie ma albo zaczyna się inaczej.
    """
    p = "log_tail[]."
    x1 = re.fullmatch(FORMA_X1, run["x1"])
    rekord = {
        "ts": forma(p + "ts", run["ts"]),
        "day": forma(p + "day", run["day"]),
        "as_of": forma(p + "as_of", run["as_of"]),
        "binance": forma(p + "binance", run["binance"]),
        "premia": forma(p + "premia", run["premia"]),
        "sig": int(run["sig"]),
        "res": int(run["res"]),
        "changed": int(run["changed"]),
        "carry": forma(p + "carry", run["carry"]),
        "carry_changed": int(run["carry_changed"]),
        "stan": forma(p + "stan", run["stan"]),
        "x1_sig": int(x1[1]) if x1 else None,
        "x1_res": int(x1[2]) if x1 else None,
    }
    rekord.update(dict.fromkeys(REKORD_UKRYTE))
    return rekord


def carry_strony(repo: str, runs: list[dict]) -> dict:
    """Noga carry dla strony: z `carry_wyniki.csv` tylko kolumny `date`, `komplet`, `rozliczenia`
    oraz pola carry z logu; kryteria liczone jak w `carry_state`. Stawki, koszt i wynik (`funding`,
    `cost`, `net`, `cum`) zawsze None. Wiersz z datą w złej formie jest pomijany (widać go jako brak
    dnia). Zły plik nie blokuje strony: te same klucze, listy puste, liczniki 0, a w `error` sama
    nazwa typu wyjątku (komunikat mógłby nieść wartość z pliku).
    """
    carry = {
        "start": CARRY_START,
        "check_from": CARRY_CHECK_FROM,
        "dates": [],
        "settlements": [],
        "complete": [],
        "funding": None,
        "cost": None,
        "net": None,
        "cum": None,
        "error": None,
        "criteria": {
            "timeliness": {"runs": 0, "trouble": 0, "last_trouble": None},
            "completeness": {"days": 0, "complete": 0, "incomplete": [], "missing": []},
            "consistency": {"runs": 0, "max": 0, "last": 0, "prev": 0},
        },
    }
    try:
        wiersze = sorted(
            (
                (d, int(float(n)), k == "True")
                for d, k, n in kolumny(repo, CARRY_CSV, "date", "komplet", "rozliczenia")
                if _jest_data(d)
            ),
            key=lambda w: w[0],
        )
    except Exception as exc:  # noqa: BLE001 — noga tylko do zapisu; błąd widać na stronie i w (f)
        carry["error"] = forma("carry.error", type(exc).__name__)
        return carry
    dates = [w[0] for w in wiersze]
    span = []
    if dates:
        d0, d1 = date.fromisoformat(CARRY_START), date.fromisoformat(dates[-1])
        span = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    checked = [r for r in runs if r["day"] >= CARRY_CHECK_FROM]
    trouble = [r for r in checked if r["carry"]]
    changed = [int(r["carry_changed"]) for r in runs]
    pre = "carry.criteria.timeliness.last_trouble."
    carry["dates"] = dates
    carry["settlements"] = [w[1] for w in wiersze]
    carry["complete"] = [w[2] for w in wiersze]
    carry["criteria"] = {
        "timeliness": {
            "runs": len(checked),
            "trouble": len(trouble),
            "last_trouble": (
                {
                    "ts": forma(pre + "ts", trouble[-1]["ts"]),
                    "what": forma(pre + "what", trouble[-1]["carry"]),
                }
                if trouble
                else None
            ),
        },
        "completeness": {
            "days": len(dates),
            "complete": sum(w[2] for w in wiersze),
            "incomplete": [w[0] for w in wiersze if not w[2]],
            "missing": sorted(set(span) - set(dates)),
        },
        "consistency": {
            "runs": sum(n > 0 for n in changed),
            "max": max(changed, default=0),
            "last": changed[-1] if changed else 0,
            "prev": changed[-2] if len(changed) > 1 else 0,
        },
    }
    return carry


def sprawdz_stan(stan: dict) -> None:
    """Ostatnia zapora przed zapisem stanu strony. W stanie są WYŁĄCZNIE ścieżki z DOZWOLONE (wartość
    w swojej formie; liczby tylko całkowite; None = brak) i z UKRYTE (każda obecna, zawsze None).
    Inaczej ValueError — `main` kończy wtedy kodem 1 i strona zostaje bez zmian.
    """

    def dzieci(slownik: dict, przedrostek: str) -> None:
        for u in UKRYTE:
            klucz = u[len(przedrostek) :]
            if u.startswith(przedrostek) and "." not in klucz and klucz not in slownik:
                raise ValueError(f"stan strony: brak ukrytego klucza {u}")
        for klucz, wartosc in slownik.items():
            idz(wartosc, f"{przedrostek}{klucz}")

    def idz(wezel: object, sciezka: str) -> None:
        rodzaj = DOZWOLONE.get(sciezka)
        if sciezka in UKRYTE:
            dobre = wezel is None
        elif rodzaj is None:
            dobre = False
        elif wezel is None:
            dobre = True
        elif rodzaj == "obiekt":
            dobre = isinstance(wezel, dict)
            if dobre:
                dzieci(wezel, sciezka + ".")
        elif rodzaj == "lista":
            dobre = isinstance(wezel, list)
            if dobre:
                for element in wezel:
                    idz(element, sciezka + "[]")
        elif rodzaj == "liczba":
            dobre = type(wezel) is int
        elif rodzaj == "prawda":
            dobre = type(wezel) is bool
        else:
            dobre = isinstance(wezel, str) and forma(sciezka, wezel) == wezel
        if not dobre:
            raise ValueError(f"stan strony: pole {sciezka} spoza listy albo w złej formie")

    dzieci(stan, "")


def zdarzenia_historii(runs: list[dict], rekordy: list[dict]) -> list[dict]:
    """Zdarzenia „historia zmieniona” dla STRONY (poprawka 16): `runs` z parsera i te same przebiegi
    okrojone dla strony (`rekord_strony`), w kolejności linii logu.

    Zapis dziennika jest tylko do dopisywania, więc ta sama różnica między zapisem a danymi policzonymi
    od nowa pokazuje się co noc. Kolejne przebiegi z tym samym licznikiem > 0 to JEDNO zdarzenie (czas,
    dzień cen i licznik z pierwszego z nich); nowe zaczyna inny licznik, powrót po przebiegu bez różnic
    albo pierwszy wynik dziennika — różnica trwająca przez tę granicę liczy się po obu stronach, żeby
    kontrola (b) nie zgasła. Log niesie sam licznik, więc dwie różne zmiany pod rząd z tym samym
    licznikiem wyglądają jak jedna; które to pola, mówi `dziennik/slad_wejscia.csv` (poprawka 14).
    """
    pierwszy_wynik = next((r["ts"] for r in runs if r["res"] > 0), None)
    zdarzenia: list[dict] = []
    poprzednie = (0, True)
    for run, r in zip(runs, rekordy, strict=True):
        # bez żadnego wyniku każde zdarzenie jest sprzed pierwszego wyniku
        przed = pierwszy_wynik is None or run["ts"] < pierwszy_wynik
        if r["changed"] > 0 and (r["changed"], przed) != poprzednie:
            zdarzenia.append(
                {
                    "ts": r["ts"],
                    "as_of": r["as_of"],
                    "n": r["changed"],
                    "before_first_result": przed,
                }
            )
        poprzednie = (r["changed"], przed)
    return zdarzenia


def stan_strony(repo: str, now: datetime) -> tuple[dict, int]:
    """Stan STRONY (format v = 2) z origin/master klonu `repo` na chwilę `now` (UTC)
    → (stan, liczba przebiegów). Sama mechanika zapisu: pola z DOZWOLONE i klucze z UKRYTE (None).

    Nie woła `build_state` i nie prosi gita o pliki wyniku. Z `sygnaly.csv` bierze tylko `as_of`,
    z `carry_wyniki.csv` tylko `date`, `komplet`, `rozliczenia`, z logu pola z REKORD_DOZWOLONE.
    Ciągłość i terminowość mają te same definicje co w `build_state`, więc na czystych danych dają te
    same liczby. Różnice tylko przy złej formie: wiersz sygnałów z `as_of`, które nie jest datą, jest
    pomijany (dziura), a przebieg z `as_of` = „inne” nie liczy się do spóźnień. Spójność strona liczy
    w ZDARZENIACH (`zdarzenia_historii`, poprawka 16), a `build_state` — czyli skrypt odczytu —
    po staremu, w liniach logu.
    """
    expected = (now.date() - timedelta(days=1)).isoformat()

    # --- commity zapisu dziennika (maszyny dnia liczone dopiero po formie hosta)
    log_fmt = ("log", REF, "--grep=^Dziennik: przebieg", "--format=%cI|%s")
    commits = commity_strony(git(repo, *log_fmt, check=True))
    by_day: dict[str, set] = {}
    for c in commits:
        if c["host"]:
            by_day.setdefault(c["date"], set()).add(c["host"])
    last_day = max((c["date"] for c in commits), default=None)

    # --- przebiegi.log: mechanika z rekordów parsera, na stronę idą rekordy okrojone
    runs, bad_lines = parse_log(git(repo, "show", f"{REF}:dziennik/przebiegi.log"))
    rekordy = [rekord_strony(r) for r in runs]

    # --- sygnały: same daty as_of
    days = sorted({d for (d,) in kolumny(repo, "sygnaly.csv", "as_of") if _jest_data(d)})

    # --- kryteria mechaniki (README dziennika) — definicje jak w build_state
    start_asof = date.fromisoformat(R1_START) - timedelta(days=1)
    exp_days = []
    if expected >= start_asof.isoformat():
        span = (date.fromisoformat(expected) - start_asof).days + 1
        exp_days = [(start_asof + timedelta(days=i)).isoformat() for i in range(span)]
    missing = [d for d in exp_days if d not in days]
    first_run_of_day: dict[str, dict] = {}
    for r in rekordy:
        first_run_of_day.setdefault(r["day"], r)
    late = [
        dd
        for dd, r in first_run_of_day.items()
        if r["as_of"] != INNE and (date.fromisoformat(dd) - date.fromisoformat(r["as_of"])).days > 1
    ]
    events = zdarzenia_historii(runs, rekordy)

    state = {
        "v": 2,
        "generated_at": forma("generated_at", now.isoformat(timespec="minutes")),
        "expected_as_of": expected,
        "repo": {
            "head": forma("repo.head", git(repo, "rev-parse", "--short", REF, check=True).strip()),
            "head_ts": forma("repo.head_ts", git(repo, "log", "-1", "--format=%cI", REF).strip()),
        },
        "start": {"r1": R1_START, "x1": X1_START, "reading": READING},
        "ukryte_do": UKRYTE_DO,
        "ukrycie_decyzja": UKRYCIE_DECYZJA,
        "thresholds": None,
        "last_run": rekordy[-1] if rekordy else None,
        "log_tail": rekordy[-14:],
        "log_unparsed": bad_lines,
        "commits": commits[:40],
        "health": {
            "last_journal_date": last_day,
            "hosts_last_day": sorted(by_day.get(last_day, [])),
            "double_days": sorted(d for d, h in by_day.items() if len(h) > 1),
            "latest_as_of": days[-1] if days else None,
            "history_events": events,
        },
        "criteria": {
            "completeness": {
                "days": len(exp_days),
                "covered": len(exp_days) - len(missing),
                "missing": missing,
            },
            "timeliness": {"days": len(first_run_of_day), "late": sorted(late)},
            "consistency": {
                "events": len(events),
                "after_first_result": sum(not e["before_first_result"] for e in events),
            },
            "margin": None,
            "k_max": None,
        },
        "r1": None,
        "x1": None,
        "daily": None,
        "positions": None,
        "market": None,
        "carry": carry_strony(repo, runs),
    }
    sprawdz_stan(state)
    return state, len(runs)


def require_nonempty(state: dict) -> None:
    """Pusty stan mechaniki (zły klon, zmieniony format plików) nie może nadpisać strony:
    muszą być przebiegi, daty sygnałów i commity zapisu. Działa na stanie strony (v = 2).
    """
    empty = [
        name
        for name, part in (
            ("przebiegi", state["log_tail"]),
            ("sygnały", state["health"]["latest_as_of"]),
            ("commity zapisu", state["commits"]),
        )
        if not part
    ]
    if empty:
        raise ValueError(f"pusty stan dziennika ({', '.join(empty)}) — strona zostaje bez zmian")


# `checks` niżej to kontrole STAREGO formatu (v = 1, z kontrolą (c) i z całym polem w (h)). Zostają
# bez zmian, bo woła je test nocnego przebiegu (tests/test_live_journal_p13.py). `main` ich nie woła —
# strona używa `kontrole_strony`.
def checks(state: dict, record: str = "") -> list[str]:
    """Kontrole a–h (a–e dawniej w treści rutyny); pusta lista = wszystko w porządku.

    `record` = rekord ostatniego przebiegu z `przebiegi.log` (`last_record`) dla (h): błąd źródła
    pobocznego (X1, stan rynku, F&G, transakcje, opisy, rozbicie, fazy, koszyk) jest tylko w polu
    linii logu, a stan.json zostaje w dotychczasowym formacie. Bez rekordu (h) nic nie zgłasza.
    """
    probs = []
    latest, exp = state["health"]["latest_as_of"], state["expected_as_of"]
    if latest != exp:
        probs.append(f"(a) dane za {latest}, oczekiwane za {exp}")
    after = state["criteria"]["consistency"]["after_first_result"]
    if after:
        probs.append(f"(b) historia zmieniona po pierwszym wyniku: {after} raz(y)")
    for key, label in (("r1", "R1"), ("x1", "X1")):
        part = state.get(key)
        if part is None and key == "x1":
            continue
        dd = [v for v in (part or {}).get("drawdown", []) if v is not None]
        warn = TH[key]["warn"]
        if not dd:
            probs.append(f"(c) brak obsunięcia {label}")
        elif dd[-1] >= warn:
            probs.append(
                f"(c) obsunięcie {label} {100 * dd[-1]:.1f} % "
                f"(próg ostrzeżenia {100 * warn:.1f} %)"
            )
    hosts = state["health"]["hosts_last_day"]
    if len(hosts) > 1:
        probs.append(f"(d) ostatni dzień zapisało {len(hosts)} maszyn: {', '.join(hosts)}")
    if state["log_unparsed"]:
        probs.append(f"(e) nieczytelne linie przebiegi.log: {state['log_unparsed']}")
    car, last = state.get("carry") or {}, state.get("last_run") or {}
    if car.get("error"):
        probs.append(f"(f) carry: nie da się odczytać {CARRY_CSV} ({car['error']})")
    if last.get("carry"):
        probs.append(f"(f) carry: {last['carry']}")
    cons = car.get("criteria", {}).get("consistency", {})
    if cons.get("last", 0) > cons.get("prev", 0):
        dni = "dniu" if cons["last"] == 1 else "dniach"
        probs.append(
            f"(g) carry: przeliczenie różni się od zapisu w {cons['last']} {dni} "
            f"(poprzednio {cons['prev']})"
        )
    probs += [f"(h) {name}: {body}" for name, body in error_fields(record)]
    return probs


def bledy_pol(rekord: str) -> list[tuple[str, str]]:
    """Pola rekordu logu z „BŁĄD” dla kontroli (h) STRONY → [(nazwa pola, „BŁĄD <Nazwa>” albo „BŁĄD”)].

    Te same pola co `error_fields`, ale bez treści pola (pole X1 niesie kapitał, obsunięcie
    i komunikat wyjątku). Nazwa pola: z SIDE_FIELDS; z linii logu tylko wtedy, gdy to same litery
    i pojedyncze spacje, do czterech słów (FORMA_POLA); w każdym innym razie „pole”.
    """
    out = []
    for nazwa, tresc in error_fields(rekord):
        znana = nazwa in SIDE_FIELDS
        if not znana and not (re.fullmatch(FORMA_POLA, nazwa) and nazwa.replace(" ", "").isalpha()):
            nazwa = "pole"
        out.append((nazwa, _blad(tresc)))
    return out


def _wydruk(sciezka: str, wartosc: object) -> str:
    """Tekst stanu do linii wydruku — jeszcze raz przez formę; brak albo zła forma czasu → „brak”."""
    return forma(sciezka, wartosc) or "brak"


def kontrole_strony(stan: dict, rekord: str = "") -> list[str]:
    """Kontrole strony na stanie v = 2: (a), (b), (d)–(h); pusta lista = wszystko w porządku.

    Podają tylko daty, liczniki i nazwy maszyn, po formach. `rekord` = rekord ostatniego przebiegu
    z `przebiegi.log` (`last_record`) dla (h); bez rekordu (h) nic nie zgłasza.
    """
    probs = []
    zdrowie = stan["health"]
    latest = _wydruk("health.latest_as_of", zdrowie["latest_as_of"])
    exp = _wydruk("expected_as_of", stan["expected_as_of"])
    if latest != exp:
        probs.append(f"(a) dane za {latest}, oczekiwane za {exp}")
    after = int(stan["criteria"]["consistency"]["after_first_result"])
    if after:
        probs.append(
            "(b) dane policzone od nowa różnią się od zapisu (zapis nietknięty), "
            f"zdarzeń po pierwszym wyniku: {after}"
        )
    # (c) obsunięcie wobec progu i „brak obsunięcia”: wyłączona decyzją z 2026-12-05 do UKRYTE_DO —
    # razem z danymi, z których korzystała (r1, x1, thresholds są w UKRYTE). Po tej dacie nie wraca sama.
    hosts = [_wydruk("health.hosts_last_day[]", h) for h in zdrowie["hosts_last_day"]]
    if len(hosts) > 1:
        probs.append(f"(d) ostatni dzień zapisało {len(hosts)} maszyn: {', '.join(hosts)}")
    if stan["log_unparsed"]:
        probs.append(f"(e) nieczytelne linie przebiegi.log: {int(stan['log_unparsed'])}")
    car, last = stan.get("carry") or {}, stan.get("last_run") or {}
    if car.get("error"):
        nazwa = _wydruk("carry.error", car["error"])
        probs.append(f"(f) carry: nie da się odczytać {CARRY_CSV} ({nazwa})")
    if last.get("carry"):
        probs.append(f"(f) carry: {_wydruk('last_run.carry', last['carry'])}")
    cons = (car.get("criteria") or {}).get("consistency") or {}
    ostatnio, poprzednio = int(cons.get("last") or 0), int(cons.get("prev") or 0)
    if ostatnio > poprzednio:
        dni = "dniu" if ostatnio == 1 else "dniach"
        probs.append(
            f"(g) carry: przeliczenie różni się od zapisu w {ostatnio} {dni} "
            f"(poprzednio {poprzednio})"
        )
    probs += [f"(h) {nazwa}: {blad}" for nazwa, blad in bledy_pol(rekord)]
    return probs


def verdict_line(state: dict, probs: list[str]) -> str:
    """Jedno zdanie do powiadomienia na telefon: bez kapitału i bez carry. Po UKRYTE_DO zdrowa linia
    dostaje zdanie o decyzji użytkownika — nic nie odsłania się samo.
    """
    if probs:
        return "UWAGA: " + "; ".join(probs) + "."
    line = f"Dziennik odświeżony: dane za {_wydruk('health.latest_as_of', state['health']['latest_as_of'])}."
    if str(state.get("generated_at") or "")[:10] > UKRYTE_DO:
        line += " " + PO_TERMINIE
    return line


def main(argv: list[str] | None = None) -> int:
    """Stan strony do pliku + dwie linie wydruku. Kody: 0 = zapisane, 1 = błąd, 2 = złe argumenty.

    Każdy wyjątek daje na stderr tylko „BŁĄD: <nazwa typu>” — komunikat mógłby nieść wartość z pliku.
    """
    for strumien in (sys.stdout, sys.stderr):  # `python3 -I` pomija PYTHONIOENCODING i PYTHONUTF8
        try:
            strumien.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("Użycie: python3 -I tools/strona_dziennika.py <klon repo alpha> <plik .json>")
        return 2
    repo, out_path = args
    try:
        state, n_runs = stan_strony(repo, datetime.now(timezone.utc))
        require_nonempty(state)
        record = last_record(git(repo, "show", f"{REF}:dziennik/przebiegi.log"))
        verdict = verdict_line(state, kontrole_strony(state, record))
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, separators=(",", ":"))
        print(
            f"OK {out_path}: {os.path.getsize(out_path)} B, "
            f"as_of {_wydruk('health.latest_as_of', state['health']['latest_as_of'])}, "
            f"przebiegi {int(n_runs)} (nieprzeczytane {int(state['log_unparsed'])}), "
            f"head {_wydruk('repo.head', state['repo']['head'])}"
        )
        print(verdict)
    except Exception as exc:  # noqa: BLE001 — każdy błąd: sama nazwa typu, kod 1
        print(f"BŁĄD: {type(exc).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
