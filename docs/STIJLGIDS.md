# Stijlgids ACE Portaal – stijl "Fris"

Gekozen door Nico op 11/12/2026 (voorstel A uit de mockups
<https://claude.ai/artifact/Cwe2AEDHuBG5jKHifug9Vb>). **Elk nieuw scherm volgt deze stijl**,
voor alle afdelingen. Wijk er alleen van af als Nico dat vraagt.

## Waar zit wat

| Bestand | Inhoud |
|---|---|
| `frontend/src/index.css` | Bovenaan alle ontwerpwaarden als CSS-variabelen (`--acc`, `--line`, …), daarna de gedeelde onderdelen |
| `frontend/src/Icon.tsx` | Alle lijniconen. Nieuwe iconen hier toevoegen |
| `frontend/src/App.tsx` | App-schil: zijbalk met menu, kopbalk met kruimelpad, inhoud |

## Regels

1. **Geen losse kleuren.** Gebruik altijd een variabele (`var(--acc)`, `var(--muted)`, …), ook in
   `style={{ }}`. Een nieuwe kleur komt eerst bij de variabelen in `index.css`.
2. **Gebruik de bestaande klassen** voordat je nieuwe CSS schrijft: `card`, `stack`, `row`,
   `row spread`, `buttons`, `tiles`/`tile`, `badge`, `chip`, `subtabs`, `dash-grid`, `columns`.
3. **Nieuwe pagina in het menu**: voeg ze toe aan `PAGES` in `App.tsx` met een label, een icoon uit
   `Icon.tsx`, de menugroep (afdeling, bv. `Kwaliteit`) en de feature (`afd_<afdeling>`) die ze afschermt.
   De sleutel is meteen het adres (`/facturen`).
4. **Taal**: alle tekst in het Nederlands, kort en in gewone woorden.
5. **Adressen**: tabbladen en geopende items staan in het adres via `useSegment` / `useIdSegment` uit
   `frontend/src/nav.ts` (bv. `/facturen/goedkeuren/12`), zodat terugknop, F5 en doorgestuurde links werken.
   Naar een ander scherm gaan met `go('/…')`, niet met eigen toestand.
6. **Snelzoeken (Ctrl+K)**: een nieuwe module die iets zoekbaars heeft, voegt een groep toe in
   `backend/app/routes/search.py` (met dezelfde rechten als op het eigen scherm) en een adres in
   `frontend/src/QuickSearch.tsx`.
7. **Dashboards**: elke afdeling heeft een dashboard (`/afdeling/<afdeling>`, klik op het kopje in het menu).
   Een nieuwe tegel (`tegel` = kerncijfer, 1 kolom) of lijst (`blok`, 2 kolommen) komt in `WIDGETS` in
   `frontend/src/widgets.tsx` met de afdeling en wie ze mag zien. Gebruikers zetten ze met de ster op hun
   eigen dashboard en kunnen ze daar verslepen of weghalen.

## Kleuren

| Variabele | Waarde | Gebruik |
|---|---|---|
| `--bg` | #f5f6f8 | achtergrond van de app |
| `--surface` | #ffffff | kaarten, zijbalk, kopbalk |
| `--surface-2` | #f8fafc | licht vlak binnen een kaart |
| `--line` / `--line-soft` / `--line-strong` | #e4e7ec / #eef0f3 / #cfd4dc | randen kaart / tussen rijen / velden |
| `--text` | #1b2230 | gewone tekst |
| `--muted` | #5b6474 | labels, uitleg, kolomkoppen |
| `--acc` | #003a70 | **ACE-blauw**: hoofdknop, actief menu, links, focus |
| `--acc-soft` | #e6eef7 | geselecteerde rij, actief menu-item |
| `--brand` | #c8102e | **ACE-rood**: alleen logo, lijn onder actieve tab, cijfers die aandacht vragen. Nooit voor knoppen |
| `--ok` / `--ok-bg` | groen | Voldaan, Goedgekeurd |
| `--warn` / `--warn-bg` | oker | Voorwaardelijk, Vraag, Op wacht |
| `--err` / `--err-bg` | donkerrood | Niet voldaan, Verlopen, fouten |
| `--info` / `--info-bg` | blauw | Nieuw, vragen van de app |

## Typografie

- Lettertype **Inter** (meegeleverd via `@fontsource-variable/inter`, werkt zonder internet).
- Basis 14 px. Paginatitel 24 px vet (`dash-title` of `h1.page-title`), kaarttitel `h2` 16 px vet,
  labels 13 px halfvet, kleine uitleg 12 px (`small muted`).
- Cijfers in tabellen rechts uitlijnen (`td.num`), grote cijfers in tegels met `big`.

## Vorm en ruimte

- Kaarten: wit, rand `--line`, hoek 10 px (`--radius`), binnenruimte 20 px.
- Knoppen en velden: hoogte 40 px (`--control-h`), hoek 8 px (`--radius-sm`). In tabellen 32 px.
- Ruimte tussen blokken 16–20 px; pagina-rand 28 px.

## Onderdelen

- **Knoppen**: `<button>` = hoofdactie (blauw, één per blok). `className="secondary"` = gewone actie
  (wit met rand). `link` = tekstlink. `danger` = verwijderen (wit met rode rand).
- **Statuslabels**: `<span className="badge voldaan|voorwaardelijk|niet_voldaan|vraag">`.
- **Filters**: `chip` / `chip on` (pilvormig).
- **Tabbladen binnen een pagina**: `subtabs` met `button.active` (rode lijn eronder).
- **Kerncijfers**: `tiles` met `tile`, label in `muted small`, getal in `big`.
- **Tabellen**: kolomkoppen klein en grijs, rijen met hover; geselecteerde rij `tr.active`.
  Brede tabellen in een `scroll-x`-blok.
- **Iconen**: `<Icon name="…" />`, lijniconen 18 px, nooit emoji.

## Toegankelijkheid

- Echte `<button>`, `<a>`, `<label>`; nooit `onClick` op een `div`.
- Knop met alleen een icoon krijgt `aria-label`.
- Tekstkleuren halen minstens 4.5:1 contrast; `--muted` is daarvoor gekozen.
- Onder 900 px breedte klapt het menu boven de inhoud; schermen moeten dan nog werken.
