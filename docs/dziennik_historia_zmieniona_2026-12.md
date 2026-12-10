# Dziennik papierowy — wyjaśnienie alarmu „HISTORIA ZMIENIONA” (grudzień 2026)

Diagnoza z 2026-12-10. Tylko diagnoza: żaden plik repo ani dziennika nie został zmieniony. Wynik nóg
jest ukryty — tu są tylko nazwy plików i kolumn, daty i liczności.

## Po co ten plik

Kryterium odczytu dziennika (`dziennik/README.md`, l. 666) wymaga: „0 niewyjaśnionych przypadków
HISTORIA ZMIENIONA”. Strona pokazuje „Zmiany wstecz 9” (liczy tylko 14 ostatnich linii logu). Ten plik mówi, co się stało, co jest
udowodnione, a co jest tylko przypuszczeniem.

## Co porównuje alarm

Co noc automat pobiera dane od nowa i liczy całą historię jeszcze raz. Potem porównuje wynik
z tym, co już zapisał. Stary zapis **zostaje bez zmian**; różnice są tylko liczone.

- Porównanie: `backtest/live_journal.py::append_rows` (l. 867–895), tolerancja `TOL = 1e-9` (l. 125).
- Licznik: suma z 10 plików (l. 1905), do logu jako „historia zmieniona: N” (l. 1937).
- Pliki i kolumny w liczniku: `wyniki.csv` (r_trend, r_coinbase, r_port, k_trend, k_coinbase),
  `transakcje.csv` (ceny, wielkosc_proc_kapitalu, data i powód wyjścia), `rozbicie.csv`, `fazy.csv`,
  `koszyk.csv`, `sygnaly.csv`, `x1_sygnaly.csv`, `x1_wyniki.csv`, `stan_rynku.csv`, `fng.csv`,
  `rozliczenia.csv`.
- Poza licznikiem: `carry_wyniki.csv` (osobne pole), kolumny kapitału i obsunięcia, pliki
  nadpisywane (`transakcje_otwarte.csv`, `strategie.csv`).
- Strona: `tools/strona_dziennika.py` (l. 61–62, 173) czyta N z `przebiegi.log`. „Zmiany wstecz”
  to liczba **nocy** z N > 0, a nie liczba zdarzeń.

## Dni z alarmem (wszystkie przebiegi od 2026-09-25 do 2026-12-01 mają N = 0)

Cały `dziennik/przebiegi.log` ma 12 linii z N > 0: trzy z 2026-09-24 i dziewięć z 2026-12-02…12-10.

| Przebieg (UTC) | as_of | N | Co się różni | Przyczyna | Dowód |
|---|---|---|---|---|---|
| 09-24 16:48, 18:09, 19:11 | 09-23 | 147 | sygnały pierwszego dnia (wyniku jeszcze nie było) | zdarzenie 0: zmiana kodu tego dnia (poprawki 3 i 4, ok. 17:00 UTC) | A / B |
| 12-02 02:30 | 12-01 | 1746 | wiersze z dni 09-24…11-30 | zdarzenie 1: zmiana danych premii | A / B |
| 12-03 10:51 | 12-02 | 1746 | te same wiersze | to samo zdarzenie, liczone od nowa | A |
| 12-04 … 12-08 (5 nocy) | 12-03 … 12-07 | 1746 | te same wiersze | to samo zdarzenie | A |
| 12-09 02:30 | 12-08 | 1874 | jak wyżej + 128 pól | zdarzenie 2: druga zmiana danych | A / B |
| 12-10 02:30 | 12-09 | 296 | wiersze z dni 12-01…12-08 | zdarzenie 3: dane wróciły | A / B |

„A” = udowodnione z repo. „B” = przypuszczenie. „A / B” = samo zdarzenie udowodnione, jego źródło nie.

Wniosek z tabeli: w grudniu to nie jest 9 osobnych zmian, tylko **3 zdarzenia**. Każde jest potem liczone
co noc od nowa, bo stary zapis zostaje. Dopóki nic się nie zmieni, licznik strony będzie rósł
o 1 każdej nocy (N ok. 296), bez nowego zdarzenia.

## Zdarzenie 0: 2026-09-24 (dzień startu)

- Udowodnione (A): pięć przebiegów 09-24 rano (09:46–11:39 UTC) ma N = 0, trzy wieczorne
  (16:48–19:11 UTC) mają N = 147, a od pierwszego przebiegu 09-25 znów N = 0. Między nimi
  `dziennik/README.md` zapisuje poprawki 3 (X1 jako osobna reguła) i 4 (filtr nazw monet
  dopuszcza nazwy spoza ASCII), obie ok. 17:00 UTC. Poprawka 4 mówi wprost: „Wynik papierowy nie
  miał jeszcze żadnego wiersza”.
- Przypuszczenie (B): zmiana filtru nazw zmieniła skład koszyka, więc przeliczone sygnały
  pierwszego dnia różniły się od zapisanych rano. Dokładnych kluczy z 09-24 nie ma w repo.
- Ocena: zdarzenie sprzed pierwszego wyniku, wywołane opisaną poprawką. Nie dotyczy żadnego
  wiersza wyniku.

## Grudzień — co jest udowodnione (A)

1. **Kod się nie zmienił.** Między 2026-11-10 a nocą 12-10 w repo są tylko commity przebiegów.
2. **Zapis nie został nadpisany.** Liczby wierszy rosną o stałą porcję na dobę; alarm tylko liczy.
3. **Zmienił się sygnał składowej premii Coinbase (BTC).** Ten sam dzień formowania ma
   w `sygnaly.csv` dwa różne znaki, zależnie od nocy:
   - formowania 11-27…11-30: znak ogłoszony do 12-01 jest przeciwny do ogłoszonego od 12-02;
   - formowania 12-03…12-08: znak ogłoszony do 12-09 jest przeciwny do ogłoszonego 12-10.
4. **Trend i X1 bez zmian.** Wagi tych samych formowań są identyczne (do 1e-12) we wszystkich
   nocach. Zestaw monet też. Czyli dzienne ceny perpetuali się nie zmieniły.
5. **Mnożniki ryzyka (k) zmieniły się trzy razy.** Mnożnik ogłoszony dzień wcześniej różni się
   od użytego dokładnie w dniach 12-01, 12-08 i 12-09 (plus znany dzień startu 09-24).
6. **Harmonogram tygodniowy się nie przesunął.** W każdym stanie krok mnożnika wypada po
   niedzieli. Przypuszczenie z 3 grudnia („przesunięty tydzień”) jest obalone.
7. **Rejestr rozliczeń (poprawka 13) nie brał udziału.** Pliku `rozliczenia.csv` nie ma.

Z punktów 3–4 wynika: zmieniły się dane wejściowe premii, czyli plik świec Coinbase BTC-USD (1d)
albo plik świec spot Binance BTC/USDT (8h). Innych wejść ten sygnał nie ma (`load_live`, l. 216–220).

## Grudzień — co jest przypuszczeniem (B)

- **Który z dwóch plików i które dni.** Nieznane. Dane w `data/raw/live/` są co noc nadpisywane
  i nie ma ich w gicie. Stanów z 12-02 i 12-09 nie da się już odtworzyć.
- **Dlaczego.** Możliwości: dostawca podał inną świecę (potem ją poprawił) albo odpowiedź była
  niepełna (brak dnia). Sygnał premii to różnica dwóch średnich (7 i 90 dni). Pod koniec listopada
  była bliska zera, więc drobna różnica w danych odwraca znak.
- **Czy 12-10 dane wróciły do stanu sprzed 12-02.** Mocna poszlaka: 296 = 32 (`wyniki.csv`, 8 dni
  × 4 kolumny) + 174 (transakcje dopisane w 8 nocach) + 50 (`fazy.csv`) + 40 (`rozbicie.csv`, przy
  założeniu 5 kolumn). Rachunek zgadza się co do sztuki, ale to nie jest dowód.
- **Pełny rozkład 1746 i 1874.** Pewne minimum to 1634 pola od mnożników (204 w `wyniki.csv`
  + 1430 w `transakcje.csv`). Pozostałych 112 i 128 pól nie przypisano do plików.

## Skutek dla dziennika

Wiersze z dni 12-01…12-08 zapisano na danych, które potem się zmieniły: składowa premii ma w nich
znak przeciwny do tego, co dają dane z 12-10. Zapis zostaje (append-only). Przy odczycie 24.12
trzeba to pokazać jako opisane zdarzenie. Wyniku tu nie oceniamy.

## Czy potrzebna poprawka kodu

Błędu w kodzie nie znaleziono. Są trzy wady budowy. **Nic nie wdrożono.** Każda zmiana
`backtest/live_journal.py` lub `data/fetch_live.py` wymaga decyzji użytkownika i wpisu
„Poprawka N” w `dziennik/README.md`. Żadna z propozycji nie zmienia zapisanych wierszy.

1. **Ślad wejścia (zalecane, tylko zapis).** Przy każdym przebiegu dopisać do nowego pliku
   odcisk danych wejściowych (nazwa pliku, liczba wierszy, pierwsza i ostatnia data, suma
   kontrolna). Przy N > 0 zapisać pełną listę kluczy „plik, klucz, kolumna” — bez wartości.
   Miejsce: `run()` przy l. 1905–1956. Test: przebieg na katalogu tymczasowym z jedną zmienioną
   świecą ma dać listę kluczy i inny odcisk.
2. **Kontrola kompletności premii.** Sprawdzać, czy szereg premii ma każdy dzień kalendarzowy
   do `as_of`; lukę zapisać w logu. Dziś średnie liczą się po wierszach, więc brak jednego dnia
   przesuwa okno po cichu.
3. **Strona.** Liczyć zdarzenia (zmianę N), a nie noce (`tools/strona_dziennika.py`, l. 424–429,
   1008). Napis „zmienił zapisane liczby” zastąpić zdaniem, że zapis jest nietknięty.

Większa zmiana (trzymać raz ogłoszone sygnały i mnożniki, zamiast liczyć je co noc od nowa)
zmienia sens kontroli spójności — to osobna decyzja użytkownika, nie przed odczytem.

## Czego nie ustalono i jak to rozstrzygnąć

Jedno polecenie tylko do odczytu, w klonie dziennika na serwerze. Drukuje znaczniki czasu,
liczbę dni w pliku Coinbase i pierwsze 5 kluczy alarmu. Nie drukuje żadnych wartości:

```
grep -aE '^===== start|\[external\] coinbase|HISTORIA ZMIENIONA' dziennik/ostatni_wydruk.txt | tail -150
```

- Liczba dni Coinbase powinna rosnąć o 1 na dobę. Skok lub postój w nocy 12-02, 12-09 albo 12-10
  = luka w danych Coinbase (przypuszczenie staje się dowodem).
- Pierwsze klucze z nocy 12-10: jeśli zaczynają się od dat grudniowych, dane wróciły do stanu
  sprzed 12-02. Jeśli od 09-24 — nie wróciły.
- Jeśli liczby dni są równe, zmieniły się wartości świec (Coinbase albo spot). Tego po fakcie nie
  da się ustalić; rozstrzygnie dopiero ślad wejścia z punktu 1.

## Użyte skille

clas5-quant, engineering:debug — niedostępne w sesji; procedura z repo (CLAUDE.md, zasady 11–19).
