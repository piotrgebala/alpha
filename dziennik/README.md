# Dziennik na żywo (papierowo) — trend tygodniowy + premia Coinbase

> **STATUS: DZIAŁA od 2026-09-24 (poprawka 1: start przesunięty z 25.09 na 24.09).** Reguły poniżej są zamrożone —
> każda zmiana = nowy dziennik od zera (inaczej wynik przestaje być „na danych, których nie
> oglądaliśmy”).
> Osobno, poza portfelem R1: **X1** (poprawka 3, od 2026-09-25, `x1_sygnaly.csv` / `x1_wyniki.csv`) i **carry COIN-M
> do weryfikacji** (poprawka 12, od 2026-09-29, tylko zapis `carry_wyniki.csv`).

## Po co — prostym językiem

Na historii nie da się już uczciwie sprawdzić naszych dwóch kandydatów: wybraliśmy je spośród
~30 pomysłów na tych samych latach, a lata sprzed 2022 to inny rynek (decyzja użytkownika).
Dziennik liczy codziennie, jakie pozycje wziąłby portfel, i zapisuje je **zanim** poznamy wynik.
Przez pierwsze 2–3 miesiące sprawdzamy **mechanikę** (czy sygnał liczy się na czas, czy dane
przychodzą kompletne, czy nic nie zmienia się wstecz), a nie to, czy strategia zarabia — na to
2–3 miesiące to za mało (działająca strategia bywa po takim czasie na minusie w ~1 na 3 przypadki).

## Reguły (zamrożone)

| składowa | reguła | instrument | dźwignia (likwidacja izolowana) |
|---|---|---|---|
| trend tygodniowy (TS1, wnioski 70/74) | znak zwrotu 28 dni, waga ∝ 0,40/σ̂ (sufit 3), 7 faz tygodniowych | koszyk top-20 perpetuali po obrocie z ostatnich 30 dni, skład co miesiąc | 2× (LQ1, wniosek 76) |
| premia Coinbase (CP1, wniosek 72) | znak (średnia premii 7 dni − 90 dni) | BTCUSDT | 3× |
| łączenie (SZ1 R1, wniosek 77) | budżet ryzyka: wagi ∝ 1/σ, cel 20 %/rok, sufit mnożnika 2, przeliczane co 7 dni, **bez hamulca** | — | — |

- Koszt: taker 0,05 % + poślizg z `config/settings.yaml` × obrót; funding realny.
- Silnik identyczny z rundami: `backtest/live_journal.py` woła `ts_momentum.portfolio`,
  `run_coinbase_cp1.daily_premium/premium_signal`, `sizing.apply_rules` (bez kopii).
- Silnik startuje 2025-09-01 (rozbieg budżetu ryzyka ≥ 1 rok); **wynik papierowy liczy się od
  2026-09-24** (poprawka 1), kapitał początkowy = 1.
- Dane: `data/raw/live/` (poza gitem), pobierane od nowa przy każdym przebiegu z publicznych API
  Binance (perpetuale, spot BTC 8h) i Coinbase (BTC-USD 1d); tylko świece zamknięte.

## Poprawka 1 (2026-09-24, ok. 10:00 UTC — przed zamknięciem dnia, wynik nieznany)

Decyzja użytkownika: „dziennik niech działa już dzisiaj, a nie od jutra”. Start wyniku papierowego
przesunięty z 2026-09-25 na **2026-09-24**. Uczciwość zapisu: pozycje na 24.09 zostały policzone
z danych do zamknięcia 23.09 i zapisane w `sygnaly.csv` o 09:46 UTC 24.09 — przed poznaniem wyniku
dnia; sygnał nie zależy od cen z 24.09. Zastrzeżenie tylko dla pierwszego dnia: wynik liczony od
zamknięcia 23.09 (00:00 UTC), a realne wejście byłoby możliwe dopiero ok. 09:46 UTC — w odczycie
dzień 24.09 pokazywany osobno.

## Poprawka 2 (2026-09-24, ok. 11:40 UTC — przed pierwszym wynikiem)

Runda RU1 wykryła, że backtest SZ1 liczono na obciętym uniwersum (287 z 685 kontraktów). Dziennik
od początku ma pełne dane, więc **reguły się nie zmieniają**. Progi liczone tą samą, zapisaną z góry
regułą (ostrzeżenie = największe obsunięcie R1 w historii, STOP = 1,5 × to) z poprawionego backtestu:
**ostrzeżenie 18,4 % (było 17,7 %), STOP 27,6 % (było 26,5 %)**.

## Poprawka 3 (2026-09-24, ok. 17:00 UTC — X1 osobno, przed pierwszym wynikiem X1)

Decyzja użytkownika (2026-09-24, po audycie AU1): **X1 jako osobna reguła papierowa**, poza portfelem R1.
Reguły trendu i premii Coinbase oraz portfel R1 — **bez zmian**.

| reguła | sygnał i skład | kapitał | start wyniku | progi |
|---|---|---|---|---|
| X1 — momentum przekrojowe (wnioski 64, 68, 89) | koszyk top-20 jak w trendzie; zwrot 28 dni; long 5 najmocniejszych, short 5 najsłabszych; trzymanie 7 dni; **7 faz** (siedem kopii startujących w kolejne dni tygodnia, każda z 1/7 kapitału) | 1 = 0,5 long + 0,5 short, wagi równe w nodze, bez dźwigni i bez likwidacji (jak w backteście) | **2026-09-25** | ostrzeżenie **55,0 %**, STOP **82,5 %** |

- Dlaczego 7 faz: w wersji z jednym dniem wynik zależał od dnia tygodnia (poniedziałek +41,7 %/rok,
  pozostałe dni od −1 do +22 %; runda X1F). Średnia 7 faz na historii: +9,5 %/rok, t 0,61 — słaby ślad.
- Dlaczego start 25.09, a nie 24.09: reguła zapisana ok. 17:00 UTC 24.09, czyli w trakcie dnia; pierwszy
  cały dzień ogłoszony przed wynikiem to 25.09.
- Progi tą samą regułą co R1: ostrzeżenie = największe obsunięcie średniej 7 faz w historii 2021–2026
  (55,0 %, 04.2025 → 03.2026), STOP = 1,5 × (82,5 %). Decyzja przy STOP należy do użytkownika.
- Silnik: `xs_momentum.long_short_returns` (ten sam co w rundach X1/X1F), `live_journal.x1_component`.
- Zapis: `x1_sygnaly.csv` (nogi ostatniego formowania każdej fazy, wagi ±0,5/5/7), `x1_wyniki.csv`
  (zwrot, kapitał, obsunięcie) — append-only jak reszta; linia X1 w `przebiegi.log`.

## Poprawka 4 (2026-09-24, ok. 17:00 UTC — przed pierwszym wynikiem): monety z nazwą spoza ASCII

Sprawdzian X1 (dziennik vs backtest, 258 dni) wykrył, że filtr nazw symboli `[A-Z0-9]{1,40}USDT`
(przegląd bezpieczeństwa) po cichu odrzucał kontrakty z nazwą w innym alfabecie — `币安人生USDT` był
w koszyku top-20 w 2026-05. Reguła mówi „top-20 po obrocie”, więc to usterka wykonania, nie reguła.
Filtr dopuszcza teraz litery spoza ASCII (`(?:[A-Z0-9]|(?![\x00-\x7f])\w){1,40}USDT`); nadal odrzuca
kropki, ukośniki, dwukropki, spacje, znaki sterujące i małe litery ASCII (test
`test_symbol_names_are_safe_for_file_paths`). Wynik papierowy nie miał jeszcze żadnego wiersza.

## Poprawka 5 (2026-09-24, wieczór — przed pierwszym wynikiem): zapis wyników do gita

Decyzja użytkownika przy przenosinach pracy na serwer: „Tak, auto-commit i push”. Do tej pory automat
niczego nie commitował, więc wyniki leżały tylko na dysku komputera. Teraz po każdym udanym przebiegu
pliki dziennika trafiają do gita (szczegóły w „Codziennie”). Reguły handlu i liczenia — bez zmian.

## Poprawka 6 (2026-09-25 — AU3): naprawa kanonicznego N_eff, bez wpływu na dziennik

Decyzja użytkownika: „tak” (naprawa w jednym miejscu + audyt AU3). `agents/labeling.py::effective_sample_size`
przy mianowniku `1 + 2Σρ ≤ 0` zwraca teraz N_eff = n zamiast liczby ujemnej. Dziennik importuje ten moduł
tylko pośrednio (`run_coinbase_cp1` → `carry_hedged`) i **nie liczy N_eff** — sygnały, wyniki i progi
bez zmian. Wpis dla porządku (CLAUDE.md: zmiana modułu importowanego przez dziennik = decyzja + poprawka).

## Poprawka 7 (2026-09-25 — etykieta stanu rynku, tylko zapis)

Decyzja użytkownika: „Zgoda” (po KR1, wniosek 95: dywersyfikacja zamiast przełączania strategii po reżimie).
Nowy plik `stan_rynku.csv` (append-only, jeden wiersz na dzień od 2026-09-24): zamknięcia BTC ≤ d →
`btc_vol30` (zmienność 30 dni, roczna), `vol_stan` (tercyl: niska < 42,8 % ≤ srednia < 60,14 % ≤ wysoka —
progi ZAMROŻONE z historii 2021-01-01 → 2026-06-30), `btc_r90` (zwrot 90 dni), `trend90` (jego znak).
**Nie wpływa na żadną pozycję ani wynik** — służy wyłącznie do odczytu po 6–12 miesiącach, który składnik
radzi sobie w jakich warunkach (dane z przyszłości, bez zaglądania w przyszłość). Błąd liczenia etykiety
nie zatrzymuje dziennika (zapis „stan rynku BŁĄD …” w `przebiegi.log`). Próba na kopii dziennika
2026-09-25: +1 wiersz (24.09: średnia, trend +1), istniejące pliki bez zmian.

## Poprawka 8 (2026-09-25 — etykieta Fear & Greed, tylko zapis)

Decyzja użytkownika 2026-09-25: „poprawka 8 tak” (STATUS ETAP 5, propozycja 8). Kontekst: F&G zmierzony
dwukrotnie na BTC 4h (G1, SW) nie daje przewagi, a tygodniowo jest niemierzalny — zostaje WYŁĄCZNIE jako
etykieta do odczytu po 6–12 miesiącach („strach a nogi dziennika”), obok `stan_rynku.csv` z poprawki 7.
Nowy plik `fng.csv` (append-only, jeden wiersz na dzień od 2026-09-24): `fng` (0–100) i `fng_etykieta`
(Extreme Fear / Fear / Neutral / Greed / Extreme Greed) **wprost z publikacji alternative.me** — bez własnych
progów, więc nie ma czego stroić. Pobranie: `data/fetch_live.py::fetch_fng_safe` (pełna historia przez
`fetch_external.fetch_fng`, to samo publiczne źródło bez klucza, które zasiliło P3/G1; tylko https, adres
stały w kodzie) do `data/raw/live/alternative_fng_1d.parquet`; zapis: `live_journal.run` → `fng_rows`
(dni ≥ 2026-09-24 i ≤ dziś) → `append_rows`. **Nie wpływa na żadną pozycję ani wynik.** Odporność:
awaria źródła nie zatrzymuje pobierania ani dziennika (`F&G BŁĄD …` / `F&G brak pliku` w `przebiegi.log`),
brakujące dni uzupełniają się przy następnym udanym przebiegu z pełnej historii, a rewizja już zapisanej
wartości to „historia zmieniona” (stary zapis zostaje) — jak w pozostałych plikach. Testy:
`tests/test_live_journal.py` (filtr dat i zaokrąglenie, uzupełnianie po przerwie, brak pliku, błąd sieci).
Próba na kopii dziennika 2026-09-25 (prawdziwe pobranie: 3 155 dni historii, ostatni 2026-09-25 = 71 Greed):
nowe tylko `fng.csv` (+2 wiersze: 24.09 i 25.09, oba 71 Greed) i linia w `przebiegi.log` („F&G +2”);
`sygnaly.csv`, `wyniki.csv`, `x1_*.csv` bez zmian. Przegląd bezpieczeństwa (skill `security-review`, nowe
połączenie sieciowe w dzienniku): 0 podatności; jedna uwaga niska (tekst klasy z serwera wprost do CSV) →
do pliku trafia tylko pięć znanych klas, inna = głośny błąd w logu, zapis pominięty. Przegląd kodu
(`engineering:code-review`): Approve — zmiana ograniczona do etykiety, wszystkie błędy zatrzymują się w logu.

## Poprawka 9 (2026-09-26 — lista transakcji, tylko zapis)

Decyzja użytkownika 2026-09-26: „Dodaj jeszcze do dziennika listę zawieranych transakcji — data wejścia, symbol, cena wejścia
i wyjścia, wielkość pozycji, data zamknięcia — i uaktualnij bieżący stan”.

**Co jest transakcją.** Każda składowa (trend, premia Coinbase, X1) to 7 faz. Faza co 7 dni kupuje swój koszyk po zamknięciu
dnia formowania i trzyma go do zamknięcia dnia kolejnego formowania tej fazy — albo krócej, gdy pozycja trafi w likwidację
izolowaną (trend 2×, premia 3×; X1 bez dźwigni i bez likwidacji). **Jeden wiersz = jedna moneta w jednej fazie przez jeden
tydzień.** Ta sama moneta w tym samym kierunku w następnym tygodniu to nowy wiersz (w praktyce zmiana wielkości, nie nowe
zlecenie). Pozycja netto w monecie = suma jej otwartych wierszy.

**Pliki:** `transakcje.csv` — transakcje ZAMKNIĘTE, dopisywane i nigdy nie zmieniane (klucz: składowa + faza + data wejścia +
symbol; inny wynik przeliczenia = „historia zmieniona”, stary zapis zostaje); `transakcje_otwarte.csv` — pozycje otwarte na
`as_of`, **nadpisywany** przy każdym przebiegu (widok bieżący, nie historia).

**Kolumny:** `skladowa` (trend / premia_coinbase / x1), `faza` (0–6), `symbol`, `kierunek` (long/short), `data_wejscia`
(zamknięcie świecy dziennej tej daty = cena wejścia `cena_wejscia`), `data_wyjscia` + `cena_wyjscia` (zamknięcie dnia kolejnego
formowania; przy likwidacji — dzień i cena likwidacji: wejście × (1 ∓ (1/dźwignia − 0,01))), `powod_wyjscia` (rotacja /
likwidacja), `dzwignia`, `waga` (część kapitału składowej, ze znakiem), `k` (mnożnik R1 z pierwszego dnia trzymania; X1: 1),
`wielkosc_proc_kapitalu` = |waga × k| w % kapitału portfela (trend i premia: portfel R1; X1: własny kapitał X1),
`depozyt_proc_kapitalu` = wielkość / dźwignia, `zwrot_pozycji_proc` (zmiana ceny z punktu widzenia pozycji; likwidacja =
−100 % / dźwignia, cały depozyt), `wynik_cenowy_proc_kapitalu` = wielkość × zwrot, `przed_startem` (pozycja otwarta przed
pierwszym dniem dziennika — odziedziczona z rozbiegu silnika). W pliku otwartych: `cena_biezaca` (zamknięcie `as_of`),
`planowane_wyjscie` (data wejścia + 7 dni), `zwrot_biezacy_proc`.

**Zakres:** pozycje, które żyły w okresie wyniku dziennika (wyjście ≥ 2026-09-24; X1 ≥ 2026-09-25), oraz wszystkie otwarte.
**Czego lista nie liczy:** fundingu i kosztów (są w `wyniki.csv` / `x1_wyniki.csv` — tam jest wynik portfela). Mnożnik k może
zmienić się w trakcie tygodnia, a X1 w silniku codziennie wyrównuje wartość nóg — suma `wynik_cenowy_proc_kapitalu` jest więc
bliska wynikowi, ale nie co do grosza. Ceny = dzienne zamknięcia Binance (to „cena odniesienia” dziennika wykonania, skill
`zarzadzanie-pozycja` E4). `sygnaly.csv` pokazuje pozycję zlikwidowaną do końca tygodnia fazy; lista transakcji — jako zamkniętą.

**Zgodność z silnikiem (testy `tests/test_live_journal.py`):** wynik każdej fazy trendu z silnika (z likwidacjami) =
Σ |waga × 7| × zwrot pozycji co do 1e-9; ręczny przykład z krachem (likwidacja long 2×) i rotacją short; otwarte pozycje =
pozycje z `sygnaly.csv` i `x1_sygnaly.csv` (poza zlikwidowanymi); transakcje zamknięte liczone dzień później mają te same
liczby; przebieg dopisuje zamknięte raz (powtórka: +0, bez „historia zmieniona”).

**Próba na kopii dziennika 2026-09-26** (dane z przebiegu 02:30, `as_of` 2026-09-25): nowe tylko `transakcje.csv` (52
zamknięte: trend 40, premia 2, X1 10 — wszystkie odziedziczone z rozbiegu; 1 likwidacja: SUI short, faza 4, 18.09 → 25.09,
maksimum 1,495× ceny wejścia przy progu 1,49×, strata = depozyt 0,13 % kapitału, uwzględniona już w wyniku 25.09)
i `transakcje_otwarte.csv` (216 otwartych: trend 139, premia 7, X1 70); pozostałe pliki bez zmian, historia zmieniona 0.
Lista nie wpływa na pozycje ani wynik; jej błąd nie zatrzymuje dziennika („transakcje BŁĄD …” w `przebiegi.log`).

## Poprawka 10 (2026-09-26 — opis i założenia każdej aktywnej strategii, tylko zapis)

Decyzja użytkownika 2026-09-26: „podaj dokładne założenia każdej strategii, dopisz je do raportu i niech każda aktywna
strategia ma zawsze opis”. **Jedno źródło:** `backtest/journal_strategies.py` — opisy TS1, CP1, R1 i X1 z liczbami brane ze
stałych silników (`ts_momentum`, `xs_momentum`, `run_coinbase_cp1`, `rebalance_premium`, domyślne parametry
`sizing.apply_rules`, koszty z `config/settings.yaml`) i z parametrów dziennika — opis nie może rozjechać się z kodem.
Z niego powstają:
- blok **„STRATEGIE AKTYWNE”** w każdym raporcie przebiegu (`ostatni_wydruk.txt`) — nazwa i jednozdaniowy opis każdej strategii;
- **`strategie.csv`** — pełne założenia, stan dowodów, od kiedy i gdzie jest wynik; nadpisywany w każdym przebiegu
  (automat go commituje razem z resztą plików dziennika), więc opis zawsze leży obok danych;
- **`STRATEGIE.md`** — ten sam opis do czytania (`PYTHONUTF8=1 py -m backtest.journal_strategies > dziennik/STRATEGIE.md`;
  plik generowany, nie edytować ręcznie).

**Zawsze:** test `tests/test_live_journal.py` sprawdza, że każda składowa pojawiająca się w `sygnaly.csv` i liście transakcji
ma opis, że opis zmienia się razem ze stałą silnika (np. okno sygnału), że `STRATEGIE.md` jest aktualny względem kodu
i że przebieg zapisuje `strategie.csv` oraz drukuje blok opisów (log: „opisy strategii 4”). Nowa strategia bez wpisu
w `journal_strategies.py` = czerwony test. Moduł jest odtąd częścią kodu dziennika — jego zmiana wymaga poprawki.
Próba na kopii dziennika 2026-09-26: nowe tylko `strategie.csv` (4 wiersze) i linia w `przebiegi.log`; reszta bez zmian,
historia zmieniona 0. Nie wpływa na pozycje ani wynik; błąd opisu nie zatrzymuje dziennika.

## Poprawka 11 (2026-09-27, decyzja użytkownika — rozbicie zwrotu, fazy, skład koszyka)

Decyzja użytkownika 2026-09-27: „wykonaj wszystkie” propozycje z przeglądu kandydatów (`docs/rag/11_przeglad_kandydatow_2026-09-27.md`,
sekcje 2 i 6, krok 3). **Trzy nowe pliki TYLKO DO ZAPISU.** Pozycje, mnożniki, wynik i progi — bez zmian.

**Po co.** Dziennik zapisywał dotąd tylko wynik netto każdej składowej. Silnik przy każdym przebiegu ma w pamięci więcej:
ile dała sama cena, ile funding (opłata co 8 h między longami i shortami), ile koszt transakcji i jaki był obrót (ile
kapitału wymieniono). `data/raw/live` jest nadpisywany co noc, więc tego, co dziennik faktycznie policzył, nie da się
później odtworzyć. Teraz zapisujemy to od razu.

**Pliki i kolumny** (append-only jak `wyniki.csv`: istniejących wierszy przebieg nie zmienia; inna wartość przy
przeliczeniu = „historia zmieniona”, stary zapis zostaje):
- **`rozbicie.csv`** — klucz `date` + `skladowa` (`trend`, `coinbase`, `x1`); zakres dat jak w wynikach (trend i premia od
  2026-09-24, X1 od 2026-09-25). Kolumny: `cena` (zwrot cenowy brutto; przy trendzie i premii zawiera też stratę
  z likwidacji), `funding`, `koszt` (**ujemny** — to wkład kosztu do zwrotu, = opłata × obrót), `netto`, `obrot` (w kapitale
  składowej, średnia 7 faz), `likwidacje` (liczba pozycji zlikwidowanych tego dnia we wszystkich fazach; X1: 0 z konstrukcji),
  dla X1 także `r_long` i `r_short` (zwrot nogi long i short na jednostkę nogi; `cena` X1 = 0,5 · (r_long − r_short)).
  Wszystko przy k = 1, czyli w jednostkach kapitału składowej — tak jak `r_trend` / `r_coinbase` w `wyniki.csv`.
  **Zasada:** `cena + funding + koszt = netto` i `netto` = `r_trend` / `r_coinbase` (`wyniki.csv`) albo `r_x1`
  (`x1_wyniki.csv`), oba do 1e-9 — sprawdzane w przebiegu PRZED zapisem; niezgodność = błąd w logu i brak zapisu
  tej składowej. **Dokładnie:** przebieg porównuje netto z wynikiem, który sam właśnie policzył (przy nowym dniu to ta sama
  liczba, którą dopisuje do `wyniki.csv`). Równość z zapisanym plikiem jest więc pewna, gdy log mówi „historia zmieniona: 0”;
  przy odczycie po 3 miesiącach porównujemy `rozbicie.csv` z `wyniki.csv` / `x1_wyniki.csv` wprost, dzień po dniu.
- **`fazy.csv`** — klucz `date` + `skladowa` + `faza` (0–6): `netto` jednej fazy (fazy = 7 kopii strategii startujących
  w kolejne dni tygodnia, każda z 1/7 kapitału). **Zasada:** średnia 7 faz = netto składowej (1e-9), sprawdzane przed zapisem.
- **`koszyk.csv`** — klucz `miesiac` + `symbol`, od miesiąca startu dziennika (2026-09): `pozycja` w rankingu obrotu 1–50
  (ta sama miara co skład koszyka: średni obrót z 30 dni przed początkiem miesiąca, co najmniej 30 dni notowań; remis →
  alfabetycznie), `sredni_obrot_30d` (USDT, zaokrąglony do 1 USDT), `czlonek_top20` (moneta w koszyku silnika), `funding_pobrany`
  (czy dane przebiegu mają choć jedno rozliczenie fundingu tej monety w tym 30-dniowym oknie). Skład top-20 jest **ten sam
  co do bajtu** co `rebalance_premium.monthly_members` (kontrola w przebiegu + testy). `funding_pobrany` opisuje stan pobrania
  w dniu zapisu (funding pobieramy tylko dla członków koszyka), więc jego późniejsza zmiana NIE liczy się jako „historia
  zmieniona”; pozostałe kolumny tak. **`funding_pobrany` = False znaczy „fundingu tej monety nie pobraliśmy”, a nie „moneta
  nie ma fundingu”** (każdy perpetual ma funding; np. w 2026-09 miejsce 21 BLESSUSDT ma False, miejsce 22 WLDUSDT True —
  z 50 monet True ma 35).

**Kod.** Nowy ranking `rebalance_premium.monthly_ranking` (obok `monthly_members`, która zostaje bez zmian — silnik dziennika
jej nie zmienia). `live_journal`: `components` / `positions` / `x1_component` / `run_x1` dostały opcjonalny argument, który
tylko zbiera ramki silnika z tego samego przeliczenia (domyślnie nic nie robi); nowe funkcje `ts_breakdown`, `x1_breakdown`,
`phase_rows`, `check_breakdown`, `check_phases`, `basket_rows`. W `przebiegi.log` przed „historia zmieniona” doszły pola
`rozbicie +N | fazy +N | koszyk +N`; błąd liczenia albo zapisu któregokolwiek pliku to „BŁĄD <typ>” w tym polu, a dziennik
idzie dalej (jak opisy strategii w poprawce 10). Wydruk ma nową linię „Rozbicie zwrotu, fazy, koszyk (poprawka 11…)”, a pod
nią po jednej linii na każdy błąd z pełnym komunikatem („BŁĄD koszyk: ValueError: …”) — log zostaje krótki, komunikat jest
w `ostatni_wydruk.txt`. Rozbicie i fazy liczy się **osobno dla każdej składowej**: błąd samego X1 nie blokuje zapisu trendu
i premii, a pole w logu wygląda wtedy tak: „rozbicie +6 (x1 BŁĄD ValueError)”. Brakujące dni dopisuje następny udany
przebieg (liczy całą historię od startu i dopisuje brakujące klucze). Takie wiersze trafiają na koniec pliku, więc **plików
nie czyta się „po kolei” — zawsze sortuje się je po kluczu** (`date`, `skladowa` [, `faza`]).
Parser strony (`tools/strona_dziennika.py`) czyta nowe pola bez zmian (test z nowym formatem).

**Testy** (`tests/test_live_journal.py`, `tests/test_rebalance_premium.py`, `tests/test_strona_dziennika.py`): suma składników
= netto = wynik dziennika; średnia faz = wynik; trend z rozbicia = drugie, niezależne wywołanie silnika (cena, funding, koszt,
likwidacje, każda faza); kontrole odrzucają każde zaburzenie > 1e-9 (test właściwości w `hypothesis`), brak dnia i brak fazy;
top-20 rankingu = `monthly_members` (test właściwości z remisami, dziurami i stablecoinami + prawdziwe panele: `data/raw/live`
dziennika od 2025-09 i archiwum `universe_full` 2021-02 → 2026-06, 65 miesięcy, co do bajtu); powtórka dopisuje 0 wierszy;
ręcznie zmieniony wiersz → „historia zmieniona: 1”, stary zapis zostaje; błąd rozbicia i koszyka → „BŁĄD RuntimeError”
w logu, a **wszystkie pozostałe pliki bajt w bajt takie same jak w przebiegu bez błędu**; komunikat błędu w wydruku,
nie w logu; błąd X1 → rozbicie tylko dla trendu i premii; błąd samego rozbicia X1 → trend i premia zapisane, w logu
„(x1 BŁĄD ValueError)”, a następny udany przebieg dopisuje X1 (zbiór wierszy jak bez błędu); `funding_pobrany` liczone tylko
z 30 dni przed początkiem miesiąca (funding usunięty wyłącznie w tym oknie → False).

**Próba na kopii dziennika 2026-09-27** (kopia `dziennik/` z klonu dziennika, dane `data/raw/live` z przebiegu 02:30,
`as_of` 2026-09-26, bez pobierania): nowe tylko `rozbicie.csv` (+8: trend 3, premia 3, X1 2), `fazy.csv` (+56 = 8 × 7) i
`koszyk.csv` (+50, miesiąc 2026-09: 20 w koszyku, 35 z fundingiem); w `przebiegi.log` nowa linia „… | rozbicie +8 | fazy +56 |
koszyk +50 | historia zmieniona: 0”. Wszystkie dotychczasowe pliki CSV **bajt w bajt bez zmian**, stare linie logu bez zmian.
Kontrole na prawdziwych danych: |cena + funding + koszt − netto| ≤ 9·10⁻¹⁷, |netto − wyniki.csv / x1_wyniki.csv| = 0,
|średnia faz − wynik| ≤ 5·10⁻¹⁷, top-20 = `monthly_members`. Druga droga: likwidacje w rozbiciu (trend: 1 w dniu 25.09,
2 w dniu 26.09) = likwidacje w `transakcje.csv` według daty wyjścia. Czas przebiegu 5,9 s (nowe pliki: ~0,1 s). Drugi przebieg
na tej samej kopii: „rozbicie +0 | fazy +0 | koszyk +0 | historia zmieniona: 0”. Próbę powtórzono po poprawkach
z przeglądu kodu (izolacja składowych, komunikat błędu w wydruku): te same liczby, czas 5,9 s, parser strony czyta nową linię.

**Co wolno odczytać i kiedy** (zapisane przed jakimkolwiek odczytem):
- **Rozbicie po ~3 miesiącach** (odczyt 25.12): tylko mechanika — czy obrót i koszt zgadzają się z założeniami KO1
  (jednorazowy pomiar kosztów wykonania z 2026-09-25, `runs/2026-09-25_ko1-koszty-wykonania/`; oczekiwany obrót trendu (TS1)
  ≈ 11, premii Coinbase (CP1) ≈ 21 i X1 ≈ 47 kapitałów na rok, czyli koszt w kwartale ≈ 0,2 / 0,4 / 0,8 %). Odchylenie > 30 % = błąd
  mechaniki do wyjaśnienia. **Po ~12 miesiącach:** poziom fundingu (dokładność ±2–3 pp/rok). Rozbicie **nie rozstrzyga**, skąd
  bierze się wynik X1 (cena X1 ma po roku rozrzut ±32 %/rok) — żadna decyzja o regule nie zapada na podstawie nóg X1.
- **Fazy — tylko diagnostyka:** różnica faz ≳ 3–5 % kapitału w tygodniu wskazuje błąd silnika albo jedno zdarzenie w jednej
  monecie. **Nigdy nie wybieramy fazy ani nie zmieniamy wag faz po wyniku** — mierzonym obiektem zostaje średnia 7 faz.
- **Koszyk — rejestr uniwersum:** do sprawdzianu „dane na żywo vs archiwum” (porównanie świec i fundingu pobranych przez
  dziennik z archiwum za te same dni — STATUS, ETAP 5 pkt 3, termin 22.10–05.11) i do odtworzenia, co było w top-50 danego
  miesiąca. Monety wycofane widać tylko od dnia startu, nie wstecz. Miejsca 21–50 nie są strategią (cień TR1 — czyli
  ten sam trend liczony na monetach z miejsc 21–50 — odtwarza się z archiwum; `docs/rag/11_przeglad_kandydatow_2026-09-27.md`).

## Poprawka 12 (2026-09-28, decyzja użytkownika — noga carry COIN-M do weryfikacji, tylko zapis)

Decyzja użytkownika 2026-09-28: „dodajemy do dziennika strategię carry do weryfikacji”. **Nowa noga, osobno i tylko do zapisu:**
jeden nowy plik `carry_wyniki.csv`. Trend, premia Coinbase, portfel R1 i X1 — reguły, pozycje, wynik, progi i dotychczasowe
pliki — **bez zmian**.

**Co i dlaczego.** Carry to zarabianie na opłacie funding (co 8 godzin płacą ją sobie strony kontraktu wieczystego; zwykle
longi płacą shortom). Zmierzyliśmy je w rundach C1 i D1 (wnioski 54, 61–63). 2026-09-23 użytkownik je odpuścił („nie o takie
zwroty mi chodzi”) i kierunek zamknięto bez produktu. Teraz carry wraca, ale **nie jako nowa hipoteza**, tylko do weryfikacji
na żywo: czy to, co policzyliśmy na historii, zgadza się z tym, co giełda rozlicza dzień po dniu.

**Konstrukcja — wiersz COIN-M z rundy D1, bez zmian i bez nowych parametrów (zasada 9).**

| noga | pozycja | kapitał | start wyniku | progi |
|---|---|---|---|---|
| carry COIN-M (D1, wniosek 61) | 1 BTC zabezpieczenia (kupione na spot przy starcie) + short `BTCUSD_PERP` (kontrakt COIN-M rozliczany w bitcoinie, tzw. odwrotny) o nominale równym wartości zabezpieczenia; zawsze w pozycji | 1× (wartość zabezpieczenia), bez dźwigni | **2026-09-29** | brak — noga tylko do zapisu |

- Wartość tej pary w dolarach jest stała, niezależnie od ceny BTC (tożsamość P + N·(1/P − 1/P₀)·P = P₀, sprawdzona w D1 testem
  `hypothesis`). Nie ma więc czego likwidować ani dopłacać, a jedynym wynikiem jest funding.
- Zawsze w pozycji — **bez** wychodzenia, gdy funding jest ujemny (przełączanie po znaku przegrywa z kosztami: C1b, wniosek 55).
- Dzień UTC = rozliczenia o 00:00, 08:00 i 16:00 tego dnia — ta sama konwencja co funding w silniku dziennika (wejście na
  zamknięciu dnia poprzedniego, czyli o 00:00 UTC). Stawka dodatnia — short dostaje, ujemna — płaci.
- **Start 2026-09-29:** pierwszy pełny dzień UTC po zapisaniu tej poprawki (ta sama zasada co start X1 w poprawce 3).
- **Księgowanie dokładnie jak w D1:** te same funkcje z `backtest/carry_product.py` (`floor_to_grid`, `inverse_carry_pnl`) i ten
  sam koszt `CarryCosts(...).switch_cost` z `config/settings.yaml`: **0,19 % nominału** (spot 0,10 % + kontrakt taker 0,05 % +
  poślizg 2 pb na każdej nodze), naliczony **raz, pierwszego dnia**. Wynik = suma stawek, bez procentu składanego (jak w D1).
- **Jedno odstępstwo od D1 (konieczne):** D1 liczył okres zamknięty, więc w ostatnim rozliczeniu doliczał też koszt wyjścia
  (drugie 0,19 %). Noga dziennika jest otwarta: koszt wyjścia siedziałby w ostatnim wierszu i przesuwał się co dzień, a plik jest
  append-only. Dlatego go nie ma. **Wynik liczony jak w D1 za okres od startu do dnia d = `netto_skum` z dnia d − 0,19 %.**
- Kod: `backtest/journal_carry.py` (czyste funkcje), `live_journal.run_carry` (zapis), `data/fetch_live.fetch_coinm_funding_safe`
  (pobieranie), opis w `backtest/journal_strategies.py` (piąta strategia w `strategie.csv` i `STRATEGIE.md`, skrót D1).

**Dane.** Historia funding COIN-M z Binance (`dapi/v1/fundingRate`, publiczna, bez klucza) — ta sama funkcja co w D1
(`fetch_external.fetch_coinm_funding`). Pobierana w każdym przebiegu od startu nogi i nadpisywana (jedno zapytanie; plik rośnie
o 3 rozliczenia dziennie). Dzięki temu późniejsza zmiana stawki po stronie giełdy wyjdzie jako pole „carry zmiany N” w logu.
Plik: `data/raw/live/binance_cm_funding_BTCUSD_PERP.parquet` (poza gitem). Błąd pobrania (sieć, zły format) nie zatrzymuje
dziennika: stary plik zostaje, a pozostałe nogi liczą się normalnie. Inaczej przy pustej odpowiedzi giełdy (poprawna odpowiedź
bez rekordów): wtedy plik zostaje nadpisany pustym. Skutek jest łagodny: `carry_wyniki.csv` zostaje nietknięty, ten jeden
przebieg zgłasza „carry spóźnione”, a następny pobiera całą historię od nowa i dopisuje zaległe dni.

**Plik `carry_wyniki.csv`** — append-only jak `wyniki.csv` (istniejących wierszy przebieg nie zmienia; inna wartość przy
przeliczeniu = pole „carry zmiany N” w logu, stary zapis zostaje). Jeden wiersz na każdy zamknięty dzień UTC od 2026-09-29. Dzień trafia
do pliku dopiero wtedy, gdy dane mają rozliczenie z dnia następnego — wtedy brak rozliczenia to prawdziwy brak, a nie „jeszcze
nie pobrane”. Kolumny:
- `date` — dzień UTC;
- `rozliczenia` — ile rozliczeń giełda opublikowała tego dnia (oczekiwane 3);
- `komplet` — `True`, gdy są 3 i wszystkie trzy weszły do wyniku. **Dzień z brakiem nie jest pomijany**, tylko oznaczony `False`
  (także dzień bez żadnego rozliczenia: 0 rozliczeń, netto 0). Gdyby giełda zmieniła rytm (np. co 4 h), liczba to pokaże —
  przygotowanie z D1 łączy wtedy rekordy na siatce 8 h;
- `suma_stawek` — funding otrzymany przez short tego dnia, ułamek nominału (0,0001 = 0,01 %); ujemna = zapłacony;
- `koszt` — koszt wejścia, **dodatni** (jak w D1; inaczej niż `koszt` w `rozbicie.csv`), tylko w pierwszym dniu;
- `netto` = `suma_stawek` − `koszt`; `netto_skum` — suma `netto` od startu.

**Log i wydruk.** Na ścieżce bez błędów linia `przebiegi.log` ma **te same pola** co przed tą poprawką — parser strony dziennika
jest wklejony w rutynę Cowork, a nowe pola psuły go przy poprawkach 8–10. Jedyna zmiana w treści: „opisy strategii 5” zamiast 4
(piąty opis, mechanizm poprawki 10). Pole „carry …” dochodzi przed „historia zmieniona” **tylko przy kłopocie**: „carry BŁĄD <typ>”
(błąd liczenia albo zapisu; pełny komunikat w wydruku), „carry brak pliku” (brak danych COIN-M), „carry spóźnione” (ostatni
zamknięty dzień w danych jest wcześniejszy niż dzień dziennika — zwykle nieudane pobranie). Różnice w `carry_wyniki.csv` mają
**własne pole „carry zmiany N”** (N = liczba dni, w których przeliczenie różni się od zapisu), tylko gdy są. Stoi po polu
kłopotu, np. „carry spóźnione | carry zmiany 2”. Wspólny licznik „historia zmieniona: N” i kryterium 2 głównego dziennika
carry **nie obejmują**: trwała różnica w carry (np. giełda później dopisze rozliczenie zamkniętego dnia) zapalałaby alarm
codziennie i zasłaniałaby zmiany R1 i X1. Wydruk (`ostatni_wydruk.txt`) ma nową linię „Carry COIN-M (poprawka 12 …)”: ostatni
dzień, liczba rozliczeń, suma stawek, netto i netto skumulowane. Przy zmianach dochodzi linia z datami i kolumnami zmienionych
wierszy (pierwsze 5 dni). Carry **nie** trafia do `wyniki.csv`, `rozbicie.csv`, `fazy.csv`, `koszyk.csv`
ani `x1_*` — ich kontrole sumują się do wyników innych nóg; rozbicie carry niesie sam `carry_wyniki.csv`.

**Czego się spodziewać — liczby z D1, bez nowych przeliczeń** (`runs/2026-09-23_d1-produkt-carry/README.md`, Q2 i Q4). Średnia D1
**+9,07 %/rok [5,88; 12,26]** na kapitale 1× (2021 → 2026 H1) jest **zawyżona przez 2021** (+22,2 % w tym jednym roku). Od 2022
rok po roku, obok stopy bonów skarbowych USA 3M (T-bill — praktycznie bezryzykowna lokata w dolarze):

| rok | carry COIN-M 1× | T-bill 3M | nadwyżka |
|---|---|---|---|
| 2022 | +1,8 % | 2,02 % | −0,2 pp |
| 2023 | +7,5 % | 5,07 % | +2,5 pp |
| 2024 | +12,2 % | 4,97 % | +7,2 pp |
| 2025 | +5,1 % | 4,07 % | +1,0 pp |
| 2026 H1 (annualizowane) | +2,1 % | 3,61 % | −1,5 pp |
| **średnia 2022 → 2026 H1** | **+5,7 %** | **3,95 %** | **+1,8 pp** |

To pięć obserwacji rocznych — opis, nie prognoza. Dla decyzji: nawet w dobrym roku carry ledwie wyprzedza lokatę w dolarze,
a w słabym (2022, 2026 H1) jest pod nią; stawka bywa ujemna (w D1 19,6 % rozliczeń).

**Co ta noga weryfikuje — mechanikę, nie przewagę.** Carry to kontraktowy przepływ (longi płacą za dźwignię), nie przewidywanie
ceny. Przewagi się tu nie sprawdza i nie ma progu obalenia (kryterium 5 tej nogi nie dotyczy).
1. **Kompletność rozliczeń:** 3 rozliczenia każdego dnia, bez dziur w datach.
2. **Zgodność zapisu z giełdą:** stawki w pliku = stawki w historii Binance, dzień po dniu.
3. **Brak likwidacji z konstrukcji:** przy 1× z zabezpieczeniem w BTC wartość w dolarach jest stała — noga nie ma depozytu, progu
   likwidacji ani dopłat i w zapisie nie ma zdarzenia, które by ich wymagało. Papier nie ma konta, więc to warunek do sprawdzenia
   na realnym koncie dopiero na szczeblu 4 (tryb izolowany, ziarno kontraktu 100 USD — D1, „Co na minus”).

**Kryterium odczytu po ~3 miesiącach** (razem z odczytem dziennika ok. 2026-12-25; zapisane przed pierwszym wierszem carry):
- **(a) terminowość:** pole „carry …” z kłopotem (spóźnione, brak pliku, BŁĄD — nie „carry zmiany”) w ≤ 5 % przebiegów
  od 2026-09-30 (z `przebiegi.log`);
- **(b) kompletność:** `komplet = True` w ≥ 95 % dni od 2026-09-29, każdy dzień z `False` wyjaśniony (brak po stronie giełdy
  czy błąd pobierania). Dla skali: na historii D1 (2 007 dni, 2021-01-01 → 2026-06-30) niepełny był 1 dzień — 30.06.2026,
  brak rozliczenia 08:00 w historii Binance;
- **(c) zgodność z giełdą (druga droga):** przy odczycie jedno ponowne pobranie historii od 2026-09-29 i przeliczenie
  `journal_carry.carry_rows` daje te same wiersze co plik, do 1e-9, a pole „carry zmiany” nie pojawiło się w `przebiegi.log`
  ani razu; każda różnica wyjaśniona;
- **wynik opisowo, bez werdyktu:** `netto_skum` i ta sama suma przeliczona na rok, obok tabeli powyżej.
Niespełnione (a)–(c) = błąd mechaniki do wyjaśnienia, nie ocena strategii.

**Ścieżka odwrotu.** Revert commita tej poprawki: dziennik wraca do 4 strategii, linia logu do „opisy strategii 4”, pobieranie
COIN-M znika. `carry_wyniki.csv` zostaje w gicie jako historia (danych nie kasujemy).

**Testy** (`tests/test_journal_carry.py`; zmienione oczekiwania w `tests/test_live_journal.py` i nowe formaty linii — błąd i
zmiany carry — w `tests/test_strona_dziennika.py`): trzy rozliczenia dziennie sumują się do wiersza; koszt wejścia tylko
pierwszego dnia; dzień zapisany dopiero po rozliczeniu z dnia następnego, a nowy dzień nie zmienia starych wierszy; brakujące
rozliczenie i dzień bez rozliczeń oznaczone, nie pominięte; znaczniki z opóźnieniem 0–999 ms (w danych D1 do 94 ms) dają to
samo co bez niego; zmiana rytmu na 4 h pokazana w `rozliczenia`; rozliczenia przed startem nie liczą się; netto = wynik D1
(`inverse_carry_pnl` + okno z zamrożonego reportera) minus koszt wyjścia, co do 1e-15; test właściwości w `hypothesis` (dowolna
ścieżka stawek, braków i opóźnień: każdy dzień raz, ostatni zapisany dzień = dzień przed najpóźniejszym rozliczeniem, netto =
suma stawek − jeden koszt wejścia); przebieg dziennika: append-only, powtórka +0, ręcznie zmieniony wiersz → „carry zmiany 1” w
logu i data w wydruku, a wspólny licznik zostaje „historia zmieniona: 0” (parser strony czyta licznik główny), stary zapis
zostaje; pole „carry zmiany” stoi po polu kłopotu; **linia logu bez błędów pasuje dokładnie do formatu sprzed poprawki i jest
identyczna z przebiegiem, w którym carry nie ma nic do zapisania**; błąd carry → „carry BŁĄD RuntimeError” w logu, pozostałe
pliki bajt w bajt jak bez błędu, parser strony czyta linię; brak pliku i spóźnione dane → pole w logu; pobieranie łapie błąd
sieci.

**Próba na kopii dziennika 2026-09-28** (kopia `dziennik/` i `data/raw/live` z klonu dziennika po przebiegu 02:30, `as_of`
2026-09-27, bez pobierania; wszystko w katalogu tymczasowym). Ten sam przebieg starym kodem (`master` 0bfeef5) i nowym:
wszystkie dotychczasowe pliki CSV **bajt w bajt** takie same; `strategie.csv` +1 wiersz (carry); linia `przebiegi.log` identyczna
poza czasem przebiegu i „opisy strategii 4” → „5”. Z prawdziwym startem (29.09) noga nie ma jeszcze zamkniętego dnia („dopisane
+0”, bez pola w logu). Ze startem przesuniętym na próbę na 21.09 i historią pobraną z `dapi` tego dnia: 7 dni (21–27.09), każdy
3/3, netto skumulowane −0,1073 % nominału (koszt wejścia 0,19 % jeszcze nieodrobiony). **Druga droga na danych D1**
(cache `binance_cm_funding_BTCUSD_PERP`, 2021-01-01 → 2026-06-30): suma stawek 50,2403 % i netto po koszcie wyjścia 49,8603 %
= liczby D1 (9,07 %/rok), różnica 6·10⁻¹⁵. Czas przebiegu bez zmian (5,9 s).

**Przegląd bezpieczeństwa** (`security-review`, 2026-09-28 — nowe połączenie sieciowe w ścieżce dziennika): brak podatności
z realną drogą ataku. Adres (`https://dapi.binance.com`, tylko https) i symbol są stałymi w kodzie, nie pochodzą z odpowiedzi;
publiczne API bez klucza; odpowiedź czytana tylko jako JSON i zamieniana na liczby (`parse_funding_records` odrzuca rekord bez
pól); nazwa pliku ze stałej; w `carry_wyniki.csv` same liczby i daty; do `przebiegi.log` trafia najwyżej nazwa typu błędu,
a komunikat tylko do wydruku (którego automat nie commituje).

**Przegląd kodu** (`engineering:code-review`, 2026-09-28, bramka 16c): **Approve z uwagami** — księgowanie zgodne z D1
(druga droga na danych D1: różnica 1e-16), izolacja nóg i linia logu bez błędów potwierdzone; symulacja pierwszych
przebiegów: 29.09 „+0” bez pola w logu, 30.09 „+1” (wiersz 29.09, 3 z 3 rozliczeń, koszt 0,0019). Uwagi poprawione przed
scaleniem: zmiany zapisu carry mają własne pole „carry zmiany N” zamiast wspólnego „historia zmieniona” (W1); opis pustej
odpowiedzi giełdy (W2); test właściwości pilnuje reguły zamknięcia dnia — mutant „−2 dni” teraz pada (D1); opóźnienia
znaczników 0–999 ms (D3). Świadomie bez zmiany: „carry brak pliku” zgłaszane już przed startem (D2 — wczesne ostrzeżenie;
kryterium (a) liczy od 30.09).

## Poprawka 13 (2026-10-05, decyzja użytkownika — rozliczenie monety wstrzymanej lub wycofanej)

Decyzja użytkownika 2026-10-05: „Poprawka 025 + black” (Poprawka N według szkicu w `zadania/025-dowody/przeglad.md`
i samo formatowanie `black` pliku `data/fetch_ohlcv.py`, bez zmiany logiki). Zmienia się wyłącznie to, jak dziennik
rozlicza monetę, której kontrakt giełda wstrzymała albo wycofała. Sygnały, wagi, dźwignie, progi, koszyk w zwykłych
warunkach i dotychczasowe pliki — **bez zmian**. Reguły działają od **2026-10-06**.

**Co i dlaczego.** Przegląd kodu z zadania 025 (`zadania/025-dowody/przeglad.md`, bez wyników dziennika) pokazał, że gdy
Binance wycofuje kontrakt, dziennik trzymał pozycję po ostatniej znanej cenie (zwrot 0, „jak gotówka”), nie liczył
likwidacji ani ceny rozliczenia i dalej otwierał pozycje po cenie zamrożonej. LP1 (zadanie 017) pokazało, że w takiej
chwili cena ostatnia stoi, a cena **mark** (cena, po której giełda liczy depozyt i likwidację) dalej się zmienia — dla
ALPACA w maju 2025 nawet 42–95 % niżej niż cena zamrożona. Zdarzenie jest rzadkie: **6 na 1 300** par moneta-miesiąc
w koszyku top-20 (0,46 %, przedział 95 % 0,21–1,00 %), mniej więcej raz w roku. Szkoda dotyczy głównie **X1**: moneta to
tam 10 % kapitału, bez dźwigni i bez likwidacji, więc rozliczenie 90 % niżej to ok. −9 % kapitału X1, którego dziennik by
nie pokazał. W trendzie (portfel R1) wagi są małe (0,15–2 % kapitału fazy), a depozyt izolowany ogranicza stratę.

**Konstrukcja — reguły R1–R7** (kod: `backtest/live_journal.py`, sekcja „poprawka 13”, oraz `data/fetch_live.py`):

| reguła | co robi |
|---|---|
| R1 wykrycie | W każdym przebiegu, dla każdej monety koszyka (członek któregokolwiek miesiąca od startu silnika; BTC nie podlega regule, bo wyznacza dzień dziennika). Dzień wstrzymania = (a) brak świecy, gdy BTC ma świecę, albo (b) obrót 0 albo open = high = low = close, albo (c) kontrakt bez statusu TRADING w `exchangeInfo` (dni po ostatniej świecy). Seria kolejnych takich dni = jedno zdarzenie; **dzień wykrycia** = pierwszy dzień serii. |
| R2 cena rozliczenia | W dniu wykrycia: (i) oficjalna cena Binance — **BRAK DANYCH** (publiczne API jej nie podaje, sonda niżej), pominięta; (ii) zamknięcie ceny mark z dnia wykrycia; (iii) gdy mark nie ma — ostatnie normalne zamknięcie (ostatni dzień bez warunku R1), oznaczone „przybliżona”. **Cenę, źródło i ekstrema mark ustala pierwszy przebieg, który widzi zdarzenie, i zapisuje w rejestrze `dziennik/rozliczenia.csv`; potem są niezmienne** — cena mark, która przyjdzie później, ani zepsuty plik ceny mark ich nie zmienią. Gdy w tym pierwszym przebiegu ceny mark brak, „przybliżona” zostaje na stałe, a log dostaje pole „rozliczenie BŁĄD bez ceny mark SYM”. |
| R3 likwidacja trendu | W dniu wykrycia minimum i maksimum ceny mark porównane z progiem jak dotąd (1/dźwignia − 1 % = 49 % od ceny wejścia przy 2×). Dni zwykłego handlu przed wykryciem sprawdza, jak dotąd, cena ostatnia (te dni są już zapisane; przy zwykłym handlu mark ≈ cena ostatnia). Po dniu wykrycia: zwrot 0, bez likwidacji, funding 0. X1 bez likwidacji (jak dotąd). |
| R4 brak nowych pozycji | Od dnia wykrycia moneta nie dostaje wagi w trendzie ani miejsca w nogach X1 (jak brak znaku) — przez całe wstrzymanie i **co najmniej 7 dni** (pełny cykl 7 faz: dopiero wtedy żadna faza nie trzyma już rozliczonej pozycji, a moneta, która wróci do handlu, może znów dostać pozycję). Moneta rozliczona znika też z pozycji ogłaszanych na jutro (`sygnaly.csv`, `x1_sygnaly.csv`). |
| R5 koszyk | Od miesiąca zaczynającego się w dniu wejścia lub później (pierwszy: **2026-11**) dni z obrotem 0 nie liczą się do 30 notowań — zamrożona moneta nie wejdzie do koszyka (jak FTT 2022-12, ALPACA 2025-05). Filtr żyje w dzienniku (`basket_members`); funkcja wspólna z rundami (`rebalance_premium.monthly_members`) bez zmian, więc liczby zamrożonych rund też. Ten sam filtr: ranking w `koszyk.csv` i lista monet, dla których pobieramy funding (`fetch_live.funding_symbols`). |
| R6 zapis | Pozycja rozliczona ma w `transakcje.csv` `powod_wyjscia = "wycofanie"`, datę wyjścia = dzień wykrycia i cenę rozliczenia (zamiast pustego pola). W `przebiegi.log` pole „wstrzymane: SYM od RRRR-MM-DD, cena X (mark\|przybliżona)” — tylko przy zdarzeniu. |
| R7 alarm | Symbol z `koszyk.csv` (kolumna `czlonek_top20`) bez świec w danych przebiegu — bez pliku w `data/raw/live` albo z plikiem pustym (pusta odpowiedź giełdy nadpisuje plik, a panel go pomija; sprawdzane są kolumny panelu cen) → pole logu „pliki świec BŁĄD brak SYM, …”. Słowo „BŁĄD” zapala istniejącą kontrolę (h) strony dziennika. |

- **Silnik rund bez zmian.** Reguły zmieniają tylko panele wejściowe dziennika (`journal_view`): cena rozliczenia
  w cenie zamknięcia od dnia wykrycia (zwrot dnia wykrycia = rozliczenie, potem 0), ekstrema mark w dniu wykrycia,
  funding 0 po nim, znak bez monet wyłączonych. Z tego samego widoku liczą się wynik trendu, X1 i lista transakcji, więc
  tożsamość „suma pozycji = wynik fazy” zostaje.
- **Data wejścia 2026-10-06** (`POPRAWKA13_OD`) — pierwszy pełny dzień UTC po zapisaniu poprawki (ta sama zasada co
  start X1 w poprawce 3 i carry w poprawce 12). Dni wcześniejsze liczą się jak dotąd: seria wstrzymania zaczęta przed
  tą datą zostaje przy dawnych zasadach, a R5 zaczyna się od miesiąca 2026-11. Dlatego nocne przeliczenie historii od
  2025-09-01 nie zmienia żadnego zapisanego wiersza („historia zmieniona: 0”). Warunek: kod na `master` przed
  przebiegiem 2026-10-07 ok. 02:30 UTC (pierwszy przebieg z dniem 06.10). Gdyby scalenie przyszło później, a w dniach
  od 06.10 wystąpiło zdarzenie, przebieg zgłosi „historia zmieniona” (stare wiersze zostają) — wtedy przed scaleniem
  przesunąć datę na pierwszy dzień bez zapisanego wyniku.

**Dane.** Status kontraktów — z tego samego zapytania `exchangeInfo`, które dziennik już robi (bez nowego połączenia);
plik `data/raw/live/binance_status.parquet` (symbol, status, typ kontraktu, `deliveryDate`), nadpisywany w każdym
przebiegu. Cena mark — publiczne `markPriceKlines` 1d (fapi.binance.com, bez klucza, ten sam obiekt ccxt co świece),
pobierana **tylko dla zdarzeń, których rejestr rozliczeń jeszcze nie zapisał** (dziennik czyta rejestr przed pobraniem),
od daty wejścia — zwykle żadnej, czyli zwykle zero dodatkowych zapytań; plik `data/raw/live/binance_mark_daily.parquet`
(nowa świeca zastępuje starą z tego samego dnia, reszta zostaje). Plik nieczytelny (np. przerwany zapis) jest usuwany
i budowany od nowa z bieżącego pobrania, a log dostaje pole „cena mark BŁĄD <typ>”; rozliczenia już zapisane biorą cenę
z rejestru, więc się nie zmieniają. Błąd pobrania nie zatrzymuje dziennika: bez ceny mark nowe rozliczenie jest
„przybliżone” (z polem „rozliczenie BŁĄD …”).
**Sonda 2026-10-05** (`zadania/025-dowody/poprawka13_sonda_mark.py` → `poprawka13_sonda_mark.txt`, tylko odczyt):
- wycofane kontrakty zostają w `exchangeInfo` ze statusem SETTLING (133 symbole USDT) i polem `deliveryDate` = chwila
  wycofania (ALPACA 2025-04-30 09:00 UTC, FTT 2022-11-14 04:00, BNX 2025-03-17 09:00, TON 2026-06-23 09:00); EOS i LUNA
  zniknęły z listy całkiem;
- świece ceny mark API zwraca dla wszystkich sześciu przypadków z zadania 025, także dla usuniętych EOS i LUNA — **dane
  są**. Cena ostatnia stoi od chwili wycofania (np. ALPACA 1,19 z obrotem 0), a mark się rusza (ALPACA 2025-05-01:
  0,24–0,60);
- oficjalnej ceny rozliczenia API nie podaje: `/futures/data/delivery-price` zwraca 0 rekordów dla każdego z tych
  perpetuali (dla BTCUSDT tylko rozliczenia kontraktów kwartalnych) — **BRAK DANYCH**, krok (i) pominięty.

**Plik i log.** Nowy plik **`dziennik/rozliczenia.csv`** — rejestr rozliczeń, append-only jak pozostałe (automat
commituje go z `dziennik/*.csv`; powstaje dopiero przy pierwszym zdarzeniu): `symbol`, `d1` (dzień wykrycia), `cena`,
`zrodlo` (mark / przybliżona), `mark_high`, `mark_low` (ekstrema mark do R3; puste przy „przybliżona”), `zapisano_as_of`
(dzień `as_of` przebiegu, który zapisał wiersz). Zdarzenie zapisane bierze wartości wyłącznie z rejestru; inny wynik
przeliczenia pokazałby się jako „historia zmieniona”. `transakcje.csv`: nowy powód wyjścia „wycofanie” (cena wyjścia =
cena rozliczenia, zwrot policzony). `przebiegi.log`: **bez zdarzenia linia znak w znak jak przed poprawką** (pilnuje
`PRE_P12_LOG` w `tests/test_journal_carry.py`). Przy zdarzeniu albo błędzie, po polu „koszyk”, a przed polami carry,
w tej kolejności:
- „wstrzymane: SYM od RRRR-MM-DD, cena X (mark|przybliżona)” — moneta wstrzymana w dniu `as_of`, z koszyka bieżącego
  tygodnia (miesiąca `as_of` albo `as_of` − 7 dni); kilka monet rozdziela „; ”;
- „rozliczenie BŁĄD bez ceny mark SYM, …” — rozliczenie zapisane tej nocy (także w ponowionym przebiegu tej nocy) bez
  ceny mark; następne noce już bez pola, a „przybliżona” zostaje w „wstrzymane: …”;
- „rejestr rozliczeń BŁĄD <typ>” — rejestr nieczytelny (przebieg liczy dalej, ale rejestru nie dopisuje);
- „cena mark BŁĄD <typ>” — plik ceny mark nieczytelny (przebudowany);
- „pliki świec BŁĄD brak SYM, …” (R7).

Pola nie zawierają znaku „|”, znaków sterujących ani nowej linii, nie zaczynają się od „carry ” i stoją po polu „stan
rynku”, więc parser strony (`tools/strona_dziennika.LOG_RE`, bez zmian) czyta linię i licznik „historia zmieniona”;
pola z „BŁĄD” zapalają kontrolę (h). Wydruk: linia „Wstrzymania (poprawka 13 …)” z przyczyną, ceną i końcem wyłączenia
oraz linie „UWAGA” do każdego pola z błędem — tylko przy zdarzeniu albo błędzie.

**Ścieżka odwrotu.** `POPRAWKA13_OD = None` w `backtest/live_journal.py` wyłącza R1–R7 (dziennik liczy jak przed poprawką;
test `test_run_without_event_is_byte_identical_to_disabled`) albo revert commita poprawki. Jeśli od 06.10 wystąpi
zdarzenie, wyłączenie przeliczy dni po nim po staremu i przebieg zgłosi „historia zmieniona” (stare wiersze zostają).
Pliki pomocnicze w `data/raw/live` mogą zostać — dziennik bez poprawki ich nie czyta; `dziennik/rozliczenia.csv`
zostaje w gicie jako historia (danych nie kasujemy).

**Testy** (`tests/test_live_journal_p13.py`, 32 testy, w tym 3 testy właściwości `hypothesis`; scenariusze z
`zadania/025-dowody/dowod_syntetyczny.py`: baza, wycofanie, krach, zamrożenie, zanik pliku; data wejścia zawsze przez
`monkeypatch`): wykrycie (a)–(c) bez fałszywych alarmów (nowa moneta przed notowaniem, BTC, dzień bez świecy BTC);
zdarzenia — okno wyłączenia max(koniec serii, wykrycie + 6 dni), seria w oknie nie rozlicza drugi raz, seria sprzed daty
wejścia zostaje przy dawnych zasadach; panele po rozliczeniu (cena, mark, funding 0, dane wejściowe nietknięte); R5
tylko od daty wejścia, top-20 rankingu = koszyk; **bez zdarzenia składowe, pozycje i transakcje bit w bit jak z
poprawką wyłączoną**; **wycofanie z ceną mark równą świecy krachu daje w dniu D tę samą cenę i te same likwidacje
trendu co „prawda”** (krach przy trwającym handlu; dane z dowodu kroku 1: cena −2,671 % kapitału trendu i 7 likwidacji
w obu, różnica 0; dawne zasady −0,441 % i 0 likwidacji, czyli ukryte 2,23 pp); pozycje
kończą się w dniu wykrycia ze statusem „wycofanie” i ceną bez NaN, brak ich w pozycjach ogłaszanych; tożsamość listy
transakcji z wynikiem fazy przy rozliczeniach i likwidacjach na mark; zamrożenie — zero nowych wag i miejsc w X1, koszyk
bez zamrożonej monety; przebieg bez zdarzenia — pliki bajt w bajt i linia logu (poza czasem) jak z poprawką wyłączoną;
przebieg ze zdarzeniem — pole „wstrzymane: …” w miejscu opisanym wyżej, parser strony czyta linię, (h) milczy,
powtórka bez zmian historii; R7 — brak pliku i plik pusty (sprawdzane kolumny panelu) dają pole z „BŁĄD”, (h) zgłasza
„pliki świec”; nieczytelne pliki statusu i mark nie zatrzymują dziennika; pobieranie bez sieci (statusy: nazwy i teksty
spoza wzorca odrzucone; świece mark tylko zamknięte; mark tylko dla zdarzeń nierozliczonych w rejestrze, scalanie ze
starym plikiem, zepsuty plik przebudowany z błędem do logu, błąd monety nie blokuje innych, wyłączona poprawka = zero
zapytań); funding dla koszyka dziennika. **Rejestr rozliczeń (przegląd 16c):** cena mark zawodzi w dniu wykrycia →
„przybliżona” w rejestrze i „rozliczenie BŁĄD bez ceny mark” w logu (także w ponowionym przebiegu tej nocy); dzień
później cena mark jest, a historia zmieniona = 0 i cena bez zmian (kontrola: bez rejestru ten sam przebieg zmienia
historię); zepsuty plik mark → rozliczenie „mark” z rejestru bez zmian, „cena mark BŁĄD” w logu; nieczytelny rejestr →
„rejestr rozliczeń BŁĄD”, bez dopisywania; **stabilność t vs t+k**: w scenariuszach wycofanie, zamrożenie, luka,
obrót 0 i krach kolejne przebiegi (2 dni przed zdarzeniem, w dniu wykrycia, 3, 10 i 30 dni po nim) przeliczają całą
historię i dają „historia zmieniona: 0”. Własności `hypothesis`: (a) dla dowolnego zdarzenia (wycofanie, zamrożenie,
luka, obrót 0, krach bez wstrzymania) i dowolnej daty wejścia wszystko, co dziennik zapisuje dla dni sprzed niej, jest
identyczne z wersją bez poprawki; (b) na widoku `journal_view` (te same znaki, nogi i panele co silnik) w oknie
wyłączenia zero wagi i brak w nogach X1, a przed wykryciem moneta pozycję ma (test nie jest pusty); (c) cena
rozliczenia to dokładnie zamknięcie mark z dnia wykrycia, a ekstrema R3 dokładnie jego maksimum i minimum — cena mark
leży daleko od ceny ostatniej, a dni obok mają inne świece, więc pomyłka pola albo dnia wychodzi; bez poprawnej ceny
mark ostatnie normalne zamknięcie z flagą „przybliżona”; linia logu z polami poprawki zawsze czytelna dla parsera
strony, (h) tylko dla pól z „BŁĄD”. Kontrola mutacji: z wyłączonym warunkiem daty wejścia padają test zdarzeń
i własność (a); z rejestrem ignorowanym — oba testy rejestru; z ceną = maksimum mark — własność (c); z R7 bez kolumn
panelu — test R7.

**Próba na kopii** — powtórzona 2026-10-06 po przeglądzie 16c, na końcowym kodzie
(`zadania/025-dowody/poprawka13_proba_na_kopii.txt`). Kopia `~/alpha-dziennik` w katalogu tymczasowym, bez katalogu
repozytorium; kod klonu = `master` 5cba008, podmienione 3 pliki z gałęzi. Bez treści wyników — tylko kody, liczniki,
format i `cmp`:
- **A — ten sam program co `uruchom.sh`, bez kroków git, z pobraniem danych** (12,3 min; `as_of` 2026-10-05 jak
  przebieg 02:42 UTC): kod 0, „historia zmieniona: 0”; wszystkie pliki `dziennik/*` bajt w bajt jak przed próbą, poza
  jedną nową linią `przebiegi.log`; ta linia pasuje do `strona_dziennika.LOG_RE` i do formatu sprzed poprawki
  (`PRE_P12_LOG`, 17 pól jak w ostatnim przebiegu klonu), bez pól poprawki 13; rejestru rozliczeń brak (żadnego
  zdarzenia). Plik statusów: 871 kontraktów USDT (133 SETTLING); cena mark niepobrana — żadnej monety ze
  wstrzymaniem, więc zero nowych zapytań.
- **B — diagnostycznie, bez sieci: data wejścia cofnięta na 2026-09-24**: na prawdziwych danych R1 nie wykrywa żadnego
  wstrzymania w koszyku ani od 2026-09-24, ani od 2025-09-01 (brak fałszywych alarmów); R5 i R7 aktywne, a koszyk,
  log („historia zmieniona: 0”, bez pól poprawki) i pliki — bez zmian; każdy członek koszyka ma świece.
- **C — stary kod (5cba008) i nowy na tych samych danych, bez sieci:** oba kod 0; wszystkie pliki identyczne, nowa
  linia logu identyczna poza czasem przebiegu, wydruk identyczny; czas obliczeń 6,5 s / 6,6 s (bez pobierania).

**Przegląd bezpieczeństwa** (`security-review`, 2026-10-05 — nowe połączenie sieciowe w łańcuchu dziennika): **brak
podatności** z realną drogą ataku (0 wysokich, 0 średnich). Nowe zapytanie `markPriceKlines` idzie na stały host
fapi.binance.com przez ccxt, publicznie, bez klucza; symbole pochodzą z nazw lokalnych plików sprawdzonych `SYMBOL_RE`
(i jeszcze raz przed zapytaniem), parametry koduje ccxt. Ścieżki plików to stałe (`STATUS_FILE`, `MARK_FILE`) — żadna
dana z giełdy nie trafia do ścieżki. Status i typ kontraktu spoza wzorca `[A-Z_]{1,40}` zapisywane jako „NIEZNANY”,
`deliveryDate` i świece zamieniane na liczby. Pola logu: tylko symbole ze `SYMBOL_RE`, daty, liczby i stałe słowa; po
przeglądzie dodane czyszczenie wszystkich znaków niedrukowalnych (nie tylko „|” i nowej linii). Odczyt parquet/CSV
dotyczy plików pisanych przez ten sam program (`data/raw` poza gitem); do `przebiegi.log` nie trafia treść odpowiedzi
giełdy (komunikaty błędów tylko do wydruku, którego automat nie commituje). Poprawki po przeglądzie 16c nie dodają
połączeń (to samo zapytanie `markPriceKlines`, odtąd tylko dla zdarzeń nierozliczonych); rejestr rozliczeń pisze i czyta
wyłącznie dziennik, a jego teksty w polach logu przechodzą to samo czyszczenie (znaki niedrukowalne, „|”).

**Przegląd kodu** — 16c (orkiestrator, 2026-10-05): **Approve z uwagami** — uwagi 1, 2, 3 poprawione, 4 opisana
w Znanych przybliżeniach. (1) Cena rozliczenia zmieniała się, gdy cena mark przyszła dzień później albo plik mark się
zepsuł („historia zmieniona” na stałe, bez alarmu w logu) → rejestr `dziennik/rozliczenia.csv` (wartości z pierwszego
zapisu, cena mark pobierana tylko dla zdarzeń nierozliczonych) i pola „rozliczenie BŁĄD …”, „cena mark BŁĄD …”,
„rejestr rozliczeń BŁĄD …”. (2) Testy: cena mark spóźniona o dzień, zepsuty plik mark, stabilność wierszy między
przebiegami t i t+k w pięciu scenariuszach, wzmocnione własności (b) i (c). (3) R7 porównuje członków koszyka
z kolumnami panelu cen (plik pusty po pustej odpowiedzi giełdy też daje alarm).

## Poprawka 14 (2026-12-31, decyzja użytkownika z 2026-12-25 — „tak” na trzy poprawki z raportu o alarmie): ślad danych wejściowych

**Po co.** Alarm „historia zmieniona” z grudnia 2026 (`docs/dziennik_historia_zmieniona_2026-12.md`) mówił tylko, ILE pól
różni się od zapisu. Nie mówił, które to pola ani który plik wejściowy się zmienił, a nocne pobranie nadpisuje pliki
w `data/raw/live`, więc po fakcie nie było czego porównać. Od tej poprawki odpowiedź zostaje w gicie.

**Co się zmienia.** Na końcu przebiegu `live_journal.run` dopisuje wpis do nowego pliku `dziennik/slad_wejscia.csv`
(moduł `backtest/journal_inputs.py`). Reguły, pozycje, wyniki, licznik „historia zmieniona” i wszystkie dotychczasowe
pliki — bez zmian. Kolumny: `przebieg` (początek przebiegu UTC, do sekundy — jak początek linii `przebiegi.log`),
`as_of`, `rodzaj`, `plik`, `klucz`, `kolumna`, `wierszy`, `od`, `do`, `suma`, `historia`, `wierszy_poprz_zakres`.

- **`rodzaj = seria`** — jeden wiersz na każdy plik `*.parquet` z danych przebiegu (świece i funding każdej monety,
  Coinbase, spot, Fear & Greed, carry, cena mark, statusy): `wierszy`, `od`, `do`, `suma` (pierwsze 16 znaków sha256
  z treści). Świeca Coinbase z trwającego dnia nie wchodzi, bo dziennik też jej nie używa. Plik statusów nie ma osi
  czasu, więc `od` i `do` są puste. Plik nieczytelny ma „BŁĄD <typ>” zamiast sumy.
- **`historia` i `wierszy_poprz_zakres`** — dodane ponad listę z decyzji, bo bez nich ślad nie spełnia celu: każdej nocy
  dochodzi nowy dzień, więc suma całej serii zmienia się zawsze i dwóch nocy nie da się porównać. Dlatego przebieg liczy
  też sumę dla zakresu dat z POPRZEDNIEGO wpisu tej serii: „bez zmian”, „zmieniona” albo „nowa seria”; druga kolumna mówi,
  ile wierszy ma dziś tamten zakres.
- **`rodzaj = roznica`** — tylko gdy licznik jest większy od zera: jedno pole na wiersz (`plik` dziennika, `klucz` wiersza,
  `kolumna`), bez wartości starej i nowej. Wierszy jest dokładnie tyle, ile wynosi licznik. Różnice carry mają własne pole
  logu i do licznika nie wchodzą, więc tu ich nie ma.

**Jak czytać po alarmie.** (1) Wiersze `seria` tego przebiegu z `historia = zmieniona` wskazują plik wejściowy. (2) Gdy
`wierszy_poprz_zakres` jest mniejsze niż `wierszy` z poprzedniego wpisu tej serii — ubył dzień; gdy równe — ta sama
liczba dni, ale inna wartość. (3) Wiersze `roznica` mówią, których zapisów to dotknęło. (4) Różnice są, a żadna seria nie
jest „zmieniona” — zmienił się kod albo biblioteka, nie dane. Ta sama różnica pokazuje się co noc od nowa, a „zmieniona”
tylko w noc, w którą dane się zmieniły: szukaj pierwszej nocy z danym licznikiem.

**Tylko dopisywanie.** Jedyny zapis to otwarcie w trybie „a” (dopisywanie na końcu); test właściwości sprawdza, że po
każdym przebiegu stara treść jest dokładnym początkiem nowej. Plik zapisuje do gita ten sam automat co resztę
(`zapisz_do_gita.sh` bierze `dziennik/*.csv`).

**Błąd śladu nie zatrzymuje dziennika.** Ślad powstaje po zapisaniu wszystkich plików; gdy sam nie da się zapisać albo
odczytać, linia logu dostaje pole „ślad BŁĄD …” przed „historia zmieniona” (zapala kontrolę (h) strony). Bez błędu linia
logu jest taka jak przed poprawką.

**Rozmiar.** Wiersz `seria` ma około 130 bajtów (zmierzone w próbie na kopii, poprawka 16), a plików z danymi jest około 700
(szacunek: świece, funding i cena mark każdej monety), więc przebieg dopisuje około 90 kB, czyli około 33 MB rocznie. Przy
alarmie dochodzi jeden wiersz (około 95 bajtów) na każde różniące się pole.
GitHub nie przyjmuje plików ponad 100 MB: po około trzech latach plik trzeba będzie podzielić (osobna decyzja).

**Czego ślad nie powie.** Nie wskaże dnia, w którym zmieniła się wartość (tylko serię i to, czy ubył wiersz); nie
odtworzy starych wartości; nie obejmuje zdarzeń sprzed pierwszego przebiegu z tą poprawką.

**Testy:** `tests/test_journal_inputs.py` — czułość sumy na każdą pojedynczą zmianę (`hypothesis`), nowy dzień / ubytek dnia
/ inna wartość, plik tylko dopisywany (`hypothesis`), brak wartości w wierszach `roznica`, zgodność liczby wierszy
z licznikiem, zepsuty plik danych i zepsuty ślad, pełny przebieg na danych syntetycznych. Bez testu leakage: ślad nie jest
cechą i nie wchodzi do żadnego rachunku. **Odwrót:** usunięcie wywołania `trace_error` z `run()`; plik śladu zostaje.

## Poprawka 15 (2026-12-31, decyzja użytkownika z 2026-12-25): kontrola kompletności serii premii

**Po co.** Reguła premii Coinbase porównuje średnią z 7 i z 90 dni, ale średnie liczą się po WIERSZACH, nie po dniach
kalendarza (`backtest/run_coinbase_cp1.py::premium_signal`). Gdy w danych brakuje jednego dnia, okno po cichu sięga o dzień
dalej wstecz i nikt się o tym nie dowiaduje.

**Co się zmienia.** Przebieg sprawdza, czy seria premii ma wartość na każdy dzień kalendarza od swojego początku do `as_of`.
Gdy dnia brakuje, linia `przebiegi.log` dostaje pole „seria premii BŁĄD brak dni N: data, data”, przed „historia
zmieniona” (i za polem „ślad …”, jeśli jest). W logu stoi najwyżej 10 najnowszych dni i pełna liczba N; wydruk przebiegu
podaje wszystkie. Gdy nic nie brakuje, linia logu jest taka jak dotąd. „BŁĄD” w polu zapala kontrolę (h) strony.

**Co się NIE zmienia.** Sposób liczenia średnich, znak reguły, pozycje, wyniki i pliki CSV: ta poprawka tylko zgłasza.
Zmiana rachunku byłaby zmianą reguły i wymagałaby osobnej decyzji.

**Jak czytać.** (1) Brak dnia w środku serii to brak świecy Coinbase albo świecy spot Binance z 16:00 — która z nich, mówi
liczba wierszy obu plików w `slad_wejscia.csv` (poprawka 14). (2) Dzień brakujący na końcu serii nie trafia do tego pola:
wtedy cały dziennik liczy się za wcześniejszy dzień i zgłasza to istniejąca kontrola świeżości (a). (3) Dziura, której
giełda nigdy nie uzupełni, będzie zgłaszana co noc, dopóki jest w pobieranych danych.

**Błąd samej kontroli** nie zatrzymuje dziennika: pole ma wtedy treść „seria premii BŁĄD <typ>”.

**Testy:** `tests/test_journal_inputs.py` — zgłoszone dni to dokładnie dni usunięte z serii (`hypothesis`), pusta wartość
liczy się jak brak, dni po `as_of` się nie liczą, skrócona lista w logu, pełny przebieg z dziurą w Coinbase i w spot:
data w logu, a pliki dziennika bajt w bajt takie jak bez kontroli. Bez testu leakage: kontrola nie jest cechą i nie wchodzi
do rachunku. **Odwrót:** usunięcie wywołania `premium_gap` z `run()`.

## Poprawka 16 (2026-12-31, decyzja użytkownika z 2026-12-25): strona liczy zdarzenia, nie noce

**Po co.** Zapis dziennika jest tylko do dopisywania, więc gdy dane wejściowe się zmienią, ta sama różnica między zapisem
a danymi policzonymi od nowa pokazuje się co noc. Strona liczyła linie logu, więc jedno zdarzenie z grudnia 2026 rosło
o jeden każdej nocy. Napis „Dziennik zmienił wcześniej zapisane liczby” mówił do tego nieprawdę: zapis się nie zmienił.

**Co się zmienia (tylko strona).**
- Licznik „Zmiany wstecz” liczy ZDARZENIA (`tools/strona_dziennika.py::zdarzenia_historii`): kolejne przebiegi z tym samym
  licznikiem „historia zmieniona” większym od zera to jedno zdarzenie, z datą pierwszego z nich. Nowe zdarzenie zaczyna
  inny licznik, powrót po przebiegu bez różnic albo pierwszy wynik dziennika (zdarzenia sprzed niego liczą się osobno).
- Napis (mieszka w `docs/strona_dziennik.html`, nie w skrypcie) brzmi teraz: „Zapis dziennika jest nietknięty, różnią się
  dane wejściowe policzone od nowa”; tak samo mówią kontrola (b), wiersz kryterium spójności i dopisek przy nocy.

**Co się NIE zmienia.** Skrypt odczytu (`backtest/odczyt_dziennika.py`) i funkcje, z których korzysta (`parse_log`,
`build_state`, `checks`): liczy linie logu po swojemu, jak dotąd. Sprawdzone na sztucznym repozytorium (92 dni, 8 linii
z różnicami): stary i nowy kod dają ten sam wydruk i ten sam JSON, a strona pokazuje w tym samym logu 4 zdarzenia. Kontrola
(b) zapala się i gaśnie dokładnie tak jak przedtem (test właściwości): zmienia się tylko podawana liczba.

**Ograniczenie.** Log niesie sam licznik, więc dwie różne zmiany noc po nocy z tym samym licznikiem wyglądają na stronie jak
jedna. Które to pola, mówi `slad_wejscia.csv` (poprawka 14).

**Kiedy to widać.** Rutyna strony ma przypięty commit i sumę skryptu, więc zmiana pokaże się dopiero po wklejeniu nowego
tekstu rutyny z `tools/rutyna_dziennika.md` i po publikacji strony — oba kroki robi albo zleca użytkownik.

**Próba na kopii poprawek 14–16 (2026-12-31): zgodne.** Stary kod `b830e43` i nowy `b7581e3` (poprawka 16 nie zmienia kodu
przebiegu nocnego), te same dane, bez sieci, w katalogach poza klonem dziennika, wszystkie przebiegi z kodem 0:
- *A — dane sztuczne z testów, pusty dziennik, dwie noce po kolei:* 12 plików CSV identycznych bajt w bajt, obie linie logu
  identyczne poza czasem, wydruk identyczny; doszedł tylko `slad_wejscia.csv`.
- *B — kopia prawdziwego dziennika (stan po przebiegu 2026-12-29) i następna noc na świecach oraz fundingu z archiwum Binance:*
  13 plików CSV identycznych, linia logu identyczna poza czasem, wydruk identyczny. Licznik „historia zmieniona” był duży,
  bo premię Coinbase i grudniowy funding trzeba było podstawić; w śladzie jest dokładnie tyle wierszy `roznica`, ile wynosi
  licznik.
- *C — jak B, z jednym dniem usuniętym z danych Coinbase:* 13 plików CSV identycznych, w linii logu doszło tylko pole „seria
  premii BŁĄD brak dni 1: …”, w wydruku jedna linia „UWAGA”.

Kontrola przyrządu: ten sam program porównujący zgłasza różnice, gdy dostaje przebiegi na różnych danych albo plik ze
zmienionym jednym znakiem. Czego próba nie obejmuje: prawdziwych plików `data/raw/live` z serwera (są tylko tam) i samego
pobierania danych, którego te poprawki nie zmieniają.

**Przegląd kodu** (16c, zmiana `b830e43` → poprawka 16): **Approve** — bez uwag blokujących. Przyjęte świadomie: przerwanie
zapisu śladu w połowie wiersza wyłącza porównanie z poprzednią nocą, dopóki pliku się nie odtworzy z gita; od następnej nocy
zgłasza to pole „ślad BŁĄD odczytu …”, a dziennik i dopisywanie śladu działają dalej.

**Testy:** `tests/test_strona_dziennika.py` — przypadki zdarzeń (ta sama różnica, inny licznik, przerwa, granica pierwszego
wyniku), test właściwości „zdarzenia nie gaszą kontroli (b)”, porównanie strony ze skryptem odczytu na tym samym logu, napisy
strony. **Odwrót:** cofnięcie commita tej poprawki i przebudowa `tools/pulpit_clas5.py`.

## Przeniesienie na serwer (2026-09-24, decyzja użytkownika: „tak, przenosimy dziennik”)

Reguły, kod i pliki — bez zmian; zmienia się tylko maszyna (serwer Linux w Polsce działa całą dobę).
Opis commita zawiera nazwę maszyny („Dziennik: przebieg RRRR-MM-DD (host)”), więc `git log --grep='^Dziennik: przebieg'`
pokazuje, gdzie dziennik faktycznie liczy. **Nigdy w dwóch miejscach naraz.**

**Przekazanie jest automatyczne (decyzja użytkownika: „praca dzieje się już na serwerze”):** komputer liczy
dalej jako zabezpieczenie, dopóki serwer nic nie zapisał. Przed każdym przebiegiem `uruchom.bat` woła
`dziennik/przejete.sh`: jeśli w ostatnich 3 dniach na `origin/master` jest zapis dziennika z nazwą INNEJ
maszyny, komputer wyłącza swoje zadanie (`schtasks /change /disable`) i nie liczy
(„===== dziennik przejęty przez inną maszynę” w `ostatni_wydruk.txt` klonu dziennika). Testy:
`tests/test_zapis_dziennika.py`.

Na serwerze (jednorazowo; kopia `~/alpha-dziennik` z `setup_serwer.sh` i dostępem SSH do GitHuba — gotowe
2026-09-24): najlepiej raz ręcznie `bash ~/alpha-dziennik/dziennik/uruchom.sh` (zapis „(dantey1)” trafia na
GitHub i komputer nie liczy już ani razu), potem `crontab -e` → `30 2 * * * bash $HOME/alpha-dziennik/dziennik/uruchom.sh`.
Gdyby pierwszej nocy obie maszyny policzyły naraz: `przebiegi.log` łączy wpisy obu (`merge=union`
w `.gitattributes`), a gdy różnią się wiersze CSV, maszyna, która przegrała wyścig, przy następnym starcie
przyjmuje stan z GitHuba i dolicza bieżący dzień (`dziennik/aktualizuj.sh`, tylko gdy różnią się wyłącznie
pliki dziennika). Od następnej nocy liczy tylko serwer. Kontrola: `git log -1 --format='%cs %s'
--grep='^Dziennik: przebieg'` — w nawiasie nazwa serwera. Powrót na komputer: usunąć wpis crona i
`schtasks /change /tn "CLAS5 dziennik" /enable` (komputer policzy dopiero, gdy od ostatniego zapisu serwera
miną 3 dni — wcześniej sam się wyłączy).
- `uruchom.bat` działa z kopii w `%TEMP%` — `git pull` podmienia plik w trakcie, a cmd czyta `.bat` linia po linii.

## Codziennie

```
PYTHONUTF8=1 py -m backtest.live_journal
```

Najlepiej zaraz po zamknięciu dnia UTC (od 02:00 czasu polskiego latem, od 01:00 zimą); pobranie trwa ~10 min.
Wydruk mówi: mnożniki R1, wynik od startu, obsunięcie i status progów, ekspozycję i depozyt każdej
składowej oraz zlecenia fazy formowanej dziś (kierunek i nominał jako % kapitału).

**Automat (Harmonogram zadań Windows, zadanie „CLAS5 dziennik”):** codziennie 02:30 czasu lokalnego
uruchamia `dziennik/uruchom.bat` w **osobnym klonie `C:\Users\pitge\GIT\alpha-dziennik`** (zawsze
`master`; nikt w nim nie pracuje — od 2026-09-24 wieczór, po przeglądzie). Kolejno:
1. aktualizacja kodu: `git pull --rebase --no-autostash origin master` (nieudana → przebieg na dotychczasowym kodzie);
2. przebieg z **ponowieniami w pliku startowym: 3 próby co 30 min** — akcja `conhost.exe --headless`
   (bez okna) zawsze zwraca Harmonogramowi kod 0, więc ponowienia Harmonogramu nie działają;
3. **zapis do gita (poprawka 5):** `dziennik/zapisz_do_gita.sh` (Git Bash) commituje wyłącznie
   `dziennik/*.csv` i `przebiegi.log` i wypycha na `master`; nie chowa niczyich zmian, nie wypycha cudzej
   pracy, przy konflikcie przerywa rebase i zostawia commit lokalnie (testy `tests/test_zapis_dziennika.py`).
Wydruk i każdy wynik zapisu („===== zapis do gita: …”) → `dziennik/ostatni_wydruk.txt` klonu dziennika.
Ustawienia zadania: start przy najbliższej okazji po przegapionym terminie, budzenie komputera, praca na
baterii, limit 3 h, jedna instancja naraz. Przebieg jest idempotentny — ponowienie tego samego dnia nic nie dubluje.
- **Czy zapis działa — sprawdzenie z dowolnej maszyny:** `git log -1 --format=%cs --grep='^Dziennik: przebieg'` po
  `git pull`. Data starsza niż 2 dni = dziennik nie zapisuje (komputer wyłączony, wygasłe logowanie do GitHuba,
  konflikt) — zajrzyj do `ostatni_wydruk.txt` w klonie dziennika.
- **Pierwszy próbny start (24.09, 18:36)** otwierał czarne okno konsoli i skończył się po minucie kodem
  0xC000013A (okno zamknięte / Ctrl+C) — stąd akcja bez okna.
- **Logowanie:** zadanie działa, gdy użytkownik jest zalogowany (także przy zablokowanym ekranie). Tryb
  „bez logowania” (S4U) **odcina zapisane hasła** (Menedżer poświadczeń), więc push do GitHuba by nie działał —
  nie włączać przy zapisie do gita.
- **Dzień przegapiony w całości** (komputer wyłączony przez dobę) zostaje pusty w `sygnaly.csv` — sygnału nie
  dopisuje się po fakcie; liczy się do kryterium kompletności (≥ 95 % dni).
- Sprawdzenie zadania: `Get-ScheduledTaskInfo -TaskName "CLAS5 dziennik"`; wyłączenie:
  `schtasks /delete /tn "CLAS5 dziennik" /f`.
- **Dziennik działa tylko w jednym miejscu naraz.** Przeniesienie na serwer (decyzja użytkownika): wyłączyć
  zadanie na komputerze, na serwerze osobny klon `~/alpha-dziennik` (`bash tools/setup_serwer.sh`), cron
  `30 2 * * * bash $HOME/alpha-dziennik/dziennik/uruchom.sh` (02:30 czasu serwera; ponowienia i blokada
  jednej instancji są w skrypcie).
- Pliki dziennika zapisuje wyłącznie automat — w pracy badawczej ich nie edytujemy.

## Co zapisujemy (append-only, w gicie)

- `sygnaly.csv` — pozycje ogłoszone na dzień po `as_of` (ostatnia zamknięta świeca): składowa,
  faza, symbol, znak, waga, mnożnik, ekspozycja, depozyt. Raz zapisane — nigdy nie zmieniane.
- `wyniki.csv` — dzienny wynik papierowy: zwroty składowych, mnożniki, zwrot portfela, kapitał,
  obsunięcie. Istniejących wierszy przebieg nie zmienia; różnica przy przeliczeniu → „HISTORIA
  ZMIENIONA” w wydruku i w logu.
- `przebiegi.log` — czas przebiegu, ostatnia świeca każdego źródła, liczba dopisanych wierszy,
  status progów.
- `stan_rynku.csv` — etykieta stanu rynku per dzień (poprawka 7): zmienność 30 dni BTC i jej tercyl,
  zwrot 90 dni i jego znak. Tylko zapis, bez wpływu na pozycje.
- `rozbicie.csv` (poprawka 11) — dzienny zwrot każdej składowej rozbity na cenę, funding, koszt i obrót
  (+ liczba likwidacji; X1 także noga long i short); suma składników = netto = wynik w `wyniki.csv` / `x1_wyniki.csv`.
- `fazy.csv` (poprawka 11) — dzienne netto każdej z 7 faz każdej składowej; średnia faz = wynik składowej.
- `koszyk.csv` (poprawka 11) — ranking obrotu 1–50 na początek każdego miesiąca od 2026-09: pozycja, średni obrót
  30 dni, członek top-20 (= skład koszyka silnika), czy jest funding. Wszystkie trzy tylko do zapisu, bez wpływu na pozycje.
- `carry_wyniki.csv` (poprawka 12) — noga carry COIN-M do weryfikacji, osobno: dzień UTC od 2026-09-29, liczba rozliczeń
  fundingu (oczekiwane 3) i znacznik `komplet`, suma stawek, koszt wejścia (tylko pierwszy dzień), netto, netto skumulowane.
  Tylko zapis, bez wpływu na inne nogi.
- `rozliczenia.csv` (poprawka 13, od 2026-10-06; powstaje przy pierwszym zdarzeniu) — rejestr rozliczeń monet
  wstrzymanych lub wycofanych: symbol, dzień wykrycia, cena i źródło rozliczenia (mark / przybliżona), ekstrema mark,
  `as_of` pierwszego zapisu. Wartości ustala pierwszy przebieg, potem są niezmienne. Pozycja w takiej monecie kończy się
  w `transakcje.csv` powodem „wycofanie” i ceną z rejestru; w `przebiegi.log` pola „wstrzymane: …” i pola z „BŁĄD”
  tylko przy zdarzeniu albo błędzie. Poza gitem, w `data/raw/live`: `binance_status.parquet` (status każdego
  kontraktu) i `binance_mark_daily.parquet` (cena mark monet ze wstrzymaniem).
- `slad_wejscia.csv` (poprawka 14, od pierwszego przebiegu po niej) — ślad danych wejściowych, plik tylko do
  dopisywania: po każdym przebiegu jeden wiersz `seria` na plik z `data/raw/live` (liczba wierszy, pierwsza i ostatnia
  data, suma kontrolna, porównanie z poprzednim wpisem), a przy „historia zmieniona” > 0 po jednym wierszu `roznica`
  na każde pole różne od zapisu (plik, klucz wiersza, kolumna), bez wartości. Bez wpływu na pozycje i wyniki.

## Progi (zapisane z góry)

- **OSTRZEŻENIE:** obsunięcie ≥ **18,4 %** (największe obsunięcie R1 w historii 2021–2026, SZ1 po RU1).
- **STOP:** obsunięcie ≥ **27,6 %** (1,5 × powyższe) — dziennik się nie wyłącza sam; decyzja
  o przerwaniu należy do użytkownika, a sygnał STOP trafia do raportu.

## Odczyt po ~3 miesiącach (ok. 2026-12-25) — kryteria mechaniki

1. **Kompletność:** sygnał policzony w ≥ 95 % dni (liczone z `przebiegi.log`).
2. **Spójność:** 0 niewyjaśnionych przypadków „HISTORIA ZMIENIONA”.
3. **Terminowość:** dane z poprzedniego dnia dostępne przy przebiegu w ≥ 95 % dni.
4. **Zgodność z założeniami SZ1:** depozyt w medianie 15–35 % kapitału, mnożniki w granicach sufitu.
5. **Wynik (opisowo, bez werdyktu):** zwrot z przedziałem, dopisany do wspólnego rachunku „poza
   próbą” razem z CP1P i TP1. Nie jest testem przewagi. *(Zastąpione 2026-09-27 progiem obalenia —
   patrz „Zmiana kryteriów odczytu” niżej.)*
6. **Carry COIN-M (poprawka 12, dopisane 2026-09-28 przed pierwszym wierszem carry):** terminowość, kompletność rozliczeń
   i zgodność z giełdą — kryteria (a)–(c) z sekcji „Poprawka 12”; wynik tylko opisowo, bez progu obalenia.

### Zmiana kryteriów odczytu (decyzja użytkownika 2026-09-27, przed pierwszym odczytem)

Decyzja użytkownika 2026-09-27: „wykonaj wszystkie” (propozycje z `docs/rag/11_przeglad_kandydatow_2026-09-27.md`,
sekcje 2 i 6). Zapis powstał **przed pierwszym odczytem**, przy 3 dniach wyniku R1 i 2 dniach X1 — liczby niżej
nie zależą od wyniku dziennika. Reguły handlu, pozycje i kod dziennika — bez zmian (to nie jest Poprawka N:
skrypt odczytu tylko czyta pliki). Kryteria 1–4 zostają jak wyżej.

**Nowe kryterium 4b — zmienność R1 w paśmie.** Zrealizowana zmienność portfela R1 od pierwszego wyniku
(odchylenie standardowe dziennego `r_port` × √365) po ~92 dniach mieści się w **[13; 31] %/rok** (granice
włącznie). Reguła R1 celuje w 20 %/rok, więc wynik poza pasmem oznacza raczej błąd mechaniki (np. zły mnożnik,
błąd rzędu ≥ 1,5×) niż pecha: na historii R1 poza pasmem leży 5,1 % okien 92-dniowych (sprawdzone drugą
drogą, `docs/rag/11` sekcja 8). Pasmo zapisano tylko dla ~92 dni; przy odczytach po 6 i 12 miesiącach
zmienność jest podawana opisowo (pasmo wiąże tylko w odczycie 1).

**Nowe brzmienie kryterium 5 — próg obalenia (szczebel 3 ADR-09), zamiast „opisowo”.** Dla każdej nogi osobno:
TS1 (`wyniki.csv: r_trend`), CP1 (`r_coinbase`), R1 (`r_port`) i X1 (`x1_wyniki.csv: r_x1`):

- średnia roczna = średnia dzienna × 365 z n dni wyniku (braki pomijane i liczone osobno);
- SE (błąd standardowy średniej) = σ / √(n/365), gdzie σ to zmienność **zakładana** (tabela niżej);
- **próg obalenia = μ − z·SE**; średnia poniżej progu = próg przekroczony, czyli noga obalona
  (ADR-09: obalenie wyłącza strategię z drabiny); średnia nad progiem = brak obalenia.
  **Brak obalenia nie jest potwierdzeniem przewagi** — przy tej długości danych próg odrzuca tylko wyniki
  wyraźnie gorsze od założeń;
- **odczyty wiążące: 3** — po ~3, 6 i 12 miesiącach, czyli przy 92, 182 i 365 dniach wyniku R1 (ostatni dzień
  wyniku 2026-12-24, 2027-03-24, 2027-09-23; odczyt dzień później). **Wiąże WYŁĄCZNIE wydruk z `--as-of` równym
  dacie planu**, gdy migawka dziennika zawiera wynik R1 za ten dzień. Okno 7 dni po planie to tylko zapas: gdy
  migawka na datę planu jest niepełna (przebieg nie doszedł), wiąże pierwsza data w oknie z pełną migawką —
  skrypt sprawdza to sam i pisze „NIE WIĄŻE” przy każdej innej dacie. Ta sama migawka daje ten sam wydruk:
  kolejne uruchomienia to kopie, nie nowe odczyty. Status liczy się raz, z kalendarza, i jest wspólny dla
  wszystkich nóg: X1 (start dzień później) i noga z brakami wiążą razem z R1, a braki zmniejszają tylko ich n
  w SE. Przed pierwszą datą planu skrypt pisze „ZA WCZEŚNIE — tylko podgląd”, bez `--as-of` i między
  odczytami — „podgląd”. Wydruk ostrzega („UWAGA”), gdy migawka nie sięga dnia `--as-of` albo gdy dziennik
  jest starszy niż 2 dni;
- **z = 2,31 na każdym z 3 odczytów** (jeden stały próg). Dobór: łączna jednostronna szansa fałszywego
  obalenia nogi, która naprawdę ma zakładane μ, przez wszystkie 3 odczyty = **2,5 %** — tyle, ile daje
  pojedynczy odczyt przy 1,96. Metoda: symulacja błądzenia losowego (kroki dzienne N(0, 1), statystyka
  odczytu k to suma po n_k dniach / √n_k; odczyty są zagnieżdżone, więc skorelowane: √(n_i/n_j)),
  `simulate_z()` w skrypcie, 10 mln powtórzeń, ziarno 20260927 → 2,3102; druga droga — dokładna całka
  normalna trójwymiarowa (`scipy.stats.multivariate_normal`) → 2,3113. Dla porównania: stałe 1,96 dałoby
  5,7 % fałszywych obaleń. Bonferroni 2,394 (liczba 2,39 z przeglądu) pomija korelację odczytów: łączna
  szansa fałszywego obalenia wyszłaby 2,0 % zamiast 2,5 %, czyli próg obalenia niższy (nogę trudniej obalić),
  niż wymaga założenie. Przy 4 nogach łączna szansa fałszywego obalenia którejkolwiek wynosi do ~10 %
  (nogi są skorelowane, bo R1 składa się z TS1 i CP1).

**Stałe μ i σ** (roczne, arytmetyczne: średnia dzienna × 365, σ dzienna × √365) — konfiguracja dziennika na
historii 2021–2026, zamrożone silniki, statystyka opisowa już raportowana (**0 wariantów, 0 nowych odczytów**).
Komenda: `PYTHONUTF8=1 py -m backtest.odczyt_dziennika_stale` (wydruk z 2026-09-27 poniżej); stałe
w `backtest/odczyt_dziennika.py::LEGS`, zgodność tabeli ze skryptem pilnuje test.

| noga | konfiguracja | μ %/rok | σ %/rok | okres, dni | sprawdzenie drugą drogą | próg obalenia %/rok (Σ za okres) przy 92 / 182 / 365 dniach | lata do wykrycia μ przy 2·SE |
|---|---|---|---|---|---|---|---|
| TS1 | trend 2× z likwidacją izolowaną, pełne uniwersum (silnik RU1 `run_sz1`) | 10,69 | 18,12 | 2021-02-08 → 2026-06-30, 1 969 | CAGR 9,47 %; w oknie wspólnym z CP1 (1 880 dni) CAGR 7,1 / zmienność 18,2 = `runs/2026-09-24_ru1-pelne-uniwersum/raw_output_sz1.txt` l. 5 | −72,7 (−18,3) / −48,6 (−24,2) / −31,2 (−31,2) | 11,5 |
| CP1 | premia Coinbase na BTC, 3× z likwidacją | 31,04 | 35,11 | 2021-05-08 → 2026-06-30, 1 880 | CAGR 28,2 / zmienność 35,1 = RU1 `raw_output_sz1.txt` l. 6 | −130,5 (−32,9) / −83,8 (−41,8) / −50,1 (−50,1) | 5,1 |
| R1 | portfel: budżet ryzyka 1/σ, cel 20 %/rok, sufit 2 | 18,17 | 21,66 | 2021-05-08 → 2026-06-30, 1 880 | CAGR 17,1 / zmienność 21,7 = RU1 `raw_output_sz1.txt` l. 8 | −81,5 (−20,5) / −52,7 (−26,3) / −31,9 (−31,9) | 5,7 |
| X1 | momentum przekrojowe, średnia 7 faz (silnik X1F) | 9,49 | 36,26 | 2021-02-08 → 2026-06-30, 1 969 | +9,5 %/rok = `runs/2026-09-24_x1f-siedem-faz/raw_output.txt` l. 14 | −157,3 (−39,7) / −109,1 (−54,4) / −74,3 (−74,3) | 58,4 |

- **Dlaczego R1 μ = 18,17, a nie 17,1:** 17,1 %/rok w RU1 to CAGR (średnia geometryczna). Próg obalenia porównuje
  średnią arytmetyczną, więc potrzebna jest arytmetyczna — ta sama historia daje 18,17 %. (18,6 z SZ1 to stary
  CAGR na obciętym uniwersum.) TS1 w dzienniku to trend **z likwidacją 2×** — dlatego 10,69, a nie 11,1 z RU1
  (bez likwidacji).
- **Przedział:** obok średniej wydruk podaje przedział 95 % zrealizowanej średniej (średnia ± 1,96 × zrealizowane
  odchylenie / √(n/365)) — opis efektu (bramka 16b), nie część progu.
- **Co to znaczy dla decyzji:** progi są bardzo niskie (np. R1 po kwartale −20,5 % sumy zwrotów), bo 3 miesiące
  to mało danych. Odczyt 25.12 rozstrzyga więc mechanikę (1–4b), a przewagi nie rozstrzyga. Szansa, że noga
  **bez żadnej przewagi** (prawdziwe μ = 0) zostanie obalona w którymś z 3 odczytów: TS1 ~7 %, CP1 ~11 %,
  R1 ~10 %, X1 ~4 % (ta sama symulacja). Potwierdzenie zakładanego zysku wymagałoby 5–58 lat (ostatnia kolumna).
- Założenie symulacji: dzienne zwroty niezależne, a średnia z ~90+ dni w przybliżeniu normalna. Grube ogony
  (np. X1) sprawiają, że rzeczywista szansa fałszywego obalenia może się nieco różnić od 2,5 %.

Wydruk komendy stałych (2026-09-27):

```
μ, σ nóg dziennika na historii 2021–2026 (arytmetycznie; opisowo, 0 wariantów)
  TS1 trend 2× (własne okno)          1969 dni 2021-02-08 → 2026-06-30 | μ +10.69 %/rok | σ 18.12 %/rok | CAGR  +9.47 %
  TS1 trend 2× (okno wspólne z CP1)   1880 dni 2021-05-08 → 2026-06-30 | μ  +8.50 %/rok | σ 18.20 %/rok | CAGR  +7.08 %
  CP1 premia Coinbase 3×              1880 dni 2021-05-08 → 2026-06-30 | μ +31.04 %/rok | σ 35.11 %/rok | CAGR +28.25 %
  R1 portfel (budżet ryzyka)          1880 dni 2021-05-08 → 2026-06-30 | μ +18.17 %/rok | σ 21.66 %/rok | CAGR +17.14 %
  X1 średnia 7 faz                    1969 dni 2021-02-08 → 2026-06-30 | μ  +9.49 %/rok | σ 36.26 %/rok | CAGR  +2.63 %
```

**Komenda odczytu** (czyta tylko `origin/master:dziennik/*`, niczego nie zapisuje; `--as-of` odtwarza stan
z ostatniego commita „Dziennik: przebieg” z datą ≤ as_of + 1 dzień; `git fetch` przed każdym wydrukiem, bo
skrypt czyta lokalny `origin/master`):

```
git fetch && PYTHONUTF8=1 py -m backtest.odczyt_dziennika --as-of 2026-12-24          # odczyt 1
git fetch && PYTHONUTF8=1 py -m backtest.odczyt_dziennika --as-of 2027-03-24          # odczyt 2
git fetch && PYTHONUTF8=1 py -m backtest.odczyt_dziennika --as-of 2027-09-23          # odczyt 3
git fetch && PYTHONUTF8=1 py -m backtest.odczyt_dziennika [--repo .] [--json]         # podgląd
```

Krok (c) kryterium 6 (zgodność carry z giełdą, jedyny krok z siecią) idzie osobną komendą w dniu odczytu, na tym samym
commicie co wydruk wiążący: ta sama komenda z dopisanym `--carry-sprawdz-gielde`; jego wynik jest opisowy i nie zmienia wydruku wiążącego (decyzja użytkownika 2026-09-30).

Skrypt jest reporterem („próg przekroczony / nieprzekroczony”); werdykt o każdej nodze podpisuje Claude
w dokumentacji odczytu, a decyzja o szczeblu 4 należy do użytkownika. Kryteria 1–4 skrypt liczy tymi samymi
definicjami co strona dziennika (`tools/strona_dziennika.build_state`). Testy: `tests/test_odczyt_dziennika.py`.

### Dodatki opisowe w skrypcie odczytu (2026-12-10, decyzje użytkownika 2026-12-07 i 2026-12-09, przed pierwszym odczytem)

Podstawa: decyzje użytkownika z 2026-12-07 („4a, 5b”: poprawka może wejść, przed odczytem tylko osobny dzień
24.09 i porównanie k) oraz z 2026-12-09 („Czwartek 10.12” — dzień wprowadzenia). Zapis powstał **przed pierwszym
odczytem**. Zmianę sprawdzono wyłącznie na danych sztucznych; skryptu odczytu nie uruchamiano przy niej na
prawdziwym dzienniku, więc dodatki nie zależą od wyniku dziennika.

**Co to jest.** Zmiana samego skryptu odczytu (`backtest/odczyt_dziennika.py`). Skrypt tylko czyta pliki
dziennika i niczego nie zapisuje; ta zmiana nie dodała żadnej operacji zapisu. To nie jest Poprawka N: kod
nocnego przebiegu, jego konfiguracja i pliki dziennika zostają bez zmian. **Bez zmian zostają też: reguły handlu,
progi (kryteria 1–6, pasmo zmienności, stałe μ, σ i z), daty odczytów i pozycje.** Komendy odczytu — jak wyżej.

**Co doszło.** Dwa bloki na końcu wydruku i dwa klucze w `--json`. Oba są tylko opisowe: bez werdyktu, bez
progu i bez wpływu na status odczytu.

1. **Dzień startu 2026-09-24 pokazany osobno** (klucz `start_day`). Blok podaje wynik tego dnia z `wyniki.csv`
   (zwroty trendu, premii Coinbase i portfela R1, oba mnożniki k, kapitał, obsunięcie) oraz zastrzeżenie
   z Poprawki 1: wynik liczony od zamknięcia 23.09 (00:00 UTC), a realne wejście byłoby możliwe dopiero
   ok. 09:46 UTC. „Osobno” nie znaczy „wyłączony”: dzień **zostaje** w średniej, w błędzie standardowym
   i w liczbie dni każdej nogi. Pierwszy odczyt nadal liczy 92 dni wyniku R1 (nie 91), więc próg obalenia
   się nie zmienia. Gdy w migawce nie ma wiersza z tego dnia, bloku nie ma (w `--json`: `null`), bez błędu.
2. **Mnożnik k ogłoszony na jutro a k użyte w wyniku** (klucz `k_announced_vs_used`). Mnożnik k to liczba,
   przez którą reguła R1 mnoży pozycje składowej, żeby portfel trzymał docelową zmienność. Skrypt zestawia k
   z `sygnaly.csv` (kolumna `k`, wiersze dnia D) z k w `wyniki.csv` (wiersz dnia D + 1): składowa `trend` ↔
   kolumna `k_trend`, składowa `coinbase` ↔ kolumna `k_coinbase`. Tak przypisuje je kod nocnego przebiegu
   (`next_multipliers`, `positions` i `journal_rows` w `backtest/live_journal.py`). Porównanie jest dokładne,
   bez tolerancji, bo oba pliki zapisują pełną liczbę, bez zaokrąglenia. Każda para (wiersz wyniku, składowa)
   trafia do jednej grupy:
   - **zgodne** — ta sama liczba;
   - **różnica** — inna liczba; raport podaje dzień, składową, obie liczby i ich różnicę;
   - **brak ogłoszenia** — z dnia D nie ma wierszy tej składowej; to nie jest niezgodność;
   - **ogłoszenie niespójne** — wiersze jednego dnia i jednej składowej niosą różne k (np. po ręcznej zmianie
     starego wiersza), więc nie ma jednego k do porównania; raport podaje dzień, składową i te wartości;
   - **nieczytelne** — wartość nie jest liczbą albo data nie jest datą.

   Raport wskazuje dzień i składową; przyczyny nie ocenia. Różnice **nie wchodzą** do licznika „historia
   zmieniona” ani do kryterium 2 (spójność) — sens tych kryteriów zostaje ten sam.

**Czego ta zmiana nie obejmuje.** Porównania wag pozycji ani wyniku przeliczonego z zapisanych pozycji i cen.
Pole z wersją kodu we wpisie `przebiegi.log` dziś nie wchodzi: wejdzie po 24.12 (po pierwszym odczycie).

**Sprawdzenie.** Testy na danych sztucznych w `tests/test_odczyt_dziennika.py`: zgodność, luka, ręcznie
zmieniony stary wiersz ogłoszeń, dzień bez ogłoszenia, blok dnia startu oraz regresja — liczba dni, średnia,
próg, werdykt i status wiążący każdej nogi, okno i pasmo zmienności są takie same jak przed zmianą.

## Sprawdzian przed startem (2026-09-24)

- **Zgodność z backtestem** na wspólnym okresie 2025-10-15 → 2026-06-29 (258 dni), dane świeże vs
  zamrożone cache rund: premia Coinbase — korelacja dzienna **1,0000**, suma +69,6 % vs +69,2 %;
  trend — korelacja **0,981**, suma +10,5 % vs +12,8 %. **Sprostowanie (RU1):** różnica brała się
  głównie z OBCIĘTEGO uniwersum backtestu, nie z monet wycofanych — wobec pełnego uniwersum
  korelacja **0,9990**, suma +10,5 % vs +11,8 %. Skrypt: sprawdzenie jednorazowe w sesji, liczby tutaj.
- **Idempotencja:** drugi przebieg tego samego dnia dopisał 0 wierszy, 0 zmian historii.
- **Przegląd bezpieczeństwa** (`security-review`): brak podatności z realną drogą ataku; wdrożona
  jedna sugestia — nazwa symbolu z odpowiedzi giełdy musi pasować do `[A-Z0-9]{1,40}USDT`, zanim
  trafi do nazwy pliku (test `test_symbol_names_are_safe_for_file_paths`).
- **Błąd znaleziony i poprawiony przed startem:** plik `coinbase_BTC-USD_1d.parquet` był wczytywany
  jak kolejna „moneta” (bez wpływu na pozycje — brak obrotu, poza koszykiem), a świeca Coinbase
  z bieżącego, niezamkniętego dnia trafiała do danych. Teraz: tylko pliki perpetuali i tylko
  zamknięte dni (test `test_coinbase_file_is_not_a_symbol`).
- Pobranie: świece wszystkich ~520 perpetuali, funding tylko dla członków koszyka od 2025-09
  (~75 monet) + BTC — ~10 min.

- **Przegląd kodu** (`engineering:code-review`): **Approve** — silnik bez kopii, zapis tylko dopisuje,
  zmiana historii wykrywana; poprawka: dzień `as_of` liczony z ostatniej świecy BTC, nie z dowolnej monety.

## Znane przybliżenia

- Wyświetlane pozycje to wagi z dnia formowania każdej fazy — bez dryfu cen w tygodniu i bez
  likwidacji w trakcie tygodnia. **Wynik** liczy silnik z dryfem i likwidacjami (jak w backteście).
- Uniwersum na żywo to aktywne perpetuale: moneta wycofana w trakcie miesiąca znika z danych
  (w backteście zostawała do końca notowań).
- Wynik zakłada wykonanie po cenie zamknięcia dnia; realne zlecenie złożone kilka godzin później
  będzie miało inną cenę — to jeden z celów sprawdzianu mechaniki.
- **X1 bez likwidacji** (jak w backteście): nominał = kapitał, strata na jednej monecie nieograniczona
  depozytem. Przy dźwigni izolowanej 3× skok monety w nodze short o +33 % kończy się likwidacją, więc
  realna strata byłaby MNIEJSZA niż papierowa (np. MYX 7–8.09.2025: −44 pkt w średniej 7 faz).
- **Skład koszyka a monety wycofane:** dziennik liczy rozbieg z aktywnych dziś kontraktów, więc moneta
  wycofana później znika z historii (X1F: 2 z 3 różnic składu na 258 dniach — IPUSDT, TONUSDT). X1 jest
  na to wrażliwszy niż trend: trzy zamiany po jednej monecie przesunęły sumę o ~10 pkt w 258 dniach.
- **Moneta wstrzymana lub wycofana (poprawka 13, od 2026-10-06)** — co zostaje przybliżeniem:
  - **oficjalna cena rozliczenia Binance: BRAK DANYCH** (publiczne API jej nie podaje). Dziennik rozlicza po zamknięciu
    ceny mark z dnia wykrycia. Giełda rozlicza w chwili wycofania (pole `deliveryDate`, np. ALPACA 2025-04-30 09:00
    UTC), a zamknięcie mark to koniec dnia — kilka do kilkunastu godzin później; przy gwałtownym ruchu różnica bywa
    duża (ALPACA tego dnia: mark od 0,18 do 1,43, zamknięcie 0,58, cena ostatnia zamrożona na 1,19);
  - **zamknięcie i ekstrema ceny mark z dnia dostawy obejmują godziny PO rozliczeniu** — giełda rozlicza zwykle
    o 09:00 UTC (`deliveryDate`), a świeca dzienna mark trwa do północy. Cena rozliczenia dziennika to więc cena mark
    z końca dnia, a R3 sprawdza likwidację na ekstremach całego dnia — może „zlikwidować” pozycję, którą giełda już
    rozliczyła, albo pominąć ruch sprzed rozliczenia, którego świeca dzienna nie rozróżnia (świadomie bez ceny
    godzinowej; uwaga 4 przeglądu 16c);
  - bez ceny mark w pierwszym przebiegu, który widzi zdarzenie (błąd pobrania), rozliczenie po ostatnim normalnym
    zamknięciu, oznaczone „przybliżona”, bez sprawdzenia likwidacji w dniu wykrycia — **na stałe** (rejestr), nawet
    gdy cena mark przyjdzie później;
  - rejestr ustala cenę zdarzenia, ale nie jego istnienie: gdyby giełda później uzupełniła brakującą świecę (zdarzenie
    znika z danych), przeliczenie wyjdzie inaczej i pokaże to „historia zmieniona”;
  - likwidacja na cenie mark tylko w dniu wykrycia; dni zwykłego handlu przed nim sprawdza cena ostatnia (są już
    zapisane);
  - **historia statusów kontraktów: BRAK DANYCH** — dziennik zna tylko status z bieżącego przebiegu (pobiera świece
    tylko kontraktów TRADING, więc wycofanie widać jako brak świecy od dnia wycofania);
  - **wstrzymanie krótsze niż dzień** (przerwa w trakcie dnia) nie zostawia śladu w świecy dziennej i nie jest wykrywane;
    jednodniowa luka w danych (brak świecy, który giełda potem uzupełni) jest wykrywana jak wstrzymanie (rozliczenie
    i 7 dni przerwy), a uzupełnienie danych zmieni historię — pokaże to „historia zmieniona”;
  - koszt zamknięcia rozliczonej pozycji liczy się przy następnym formowaniu fazy (jak dotąd przy wycofaniu), nie w dniu
    wykrycia; zmienność σ̂ monety, która wróci do handlu, liczy się z cen dziennika (z ceną rozliczenia w oknie
    wyłączenia);
  - seria wstrzymania zaczęta przed 2026-10-06 zostaje przy dawnych zasadach; zanik pliku członka koszyka daje alarm
    (R7), ale przeliczenie historii i tak idzie bez tej monety.
