# Eisen voor de DoC-app

Bron: featuredocument van Qastan voor ACE Packaging (FITdoc, 28 oktober 2026), aangeleverd door Nico als lijst van de problemen met FITdoc. Nummers volgen dat document.

## Uitgangspunten

- De DoC van de leverancier is juridisch correct. Haar inhoud komt in de DoC van ACE, in plaats van ze na te bouwen in vaste velden.
- De regelgevingsmodule is de kwaliteitscontrole ernaast: ze toetst de leveranciers-DoC aan de regelgeving.
- Genereren kan zodra elke eis minstens voorwaardelijk voldaan is. Voorwaardelijke punten verschijnen als waarschuwing.

## 0. Vragen bij twijfel (basisregel, Nico 8/12/2026)

Twijfelt het systeem ergens in de flow, dan gokt het niet en laat het niets wegvallen: het stelt een vraag die de gebruiker ter plekke oplost.

- De vraag staat waar de twijfel zit, met de passage gemarkeerd en wat het systeem denkt (met zekerheid).
- Voorgestelde antwoorden plus vrij antwoord; het antwoord wordt meteen toegepast en gelogd (wie, wanneer).
- Een antwoord kan als regel bewaard worden (bv. per leverancier), zodat de vraag niet terugkomt.
- Lijst van open vragen per dossier en algemeen.
- Een open vraag over een eis telt als niet beoordeeld: genereren wacht tot ze beantwoord is.
- Toepassingen: regelgeving uitlezen, leveranciers-DoC analyseren, tegenstrijdigheid met het ERP, artikels koppelen, DoC samenstellen.

## 1. Gegenereerde documenten (eigen DoC's)

| Nr | Eis | Fase |
| --- | --- | --- |
| 1.1 | Opbouw: ACE-koptekst en productspecificatie, dan inhoud en bijlagen van de leverancier, dan traceability, ondertekening en voettekst. Geen eigen ACE-verklaring of compliancetabel meer. | 3 |
| 1.2 | Samenstellen naast elkaar: origineel links, voorstel rechts, klikken synchroniseert. Leveranciersnaam wordt "the supplier" (gemarkeerd), identiteit van de leverancier niet overgenomen, tabellen ongewijzigd, AI-aanpassingen gemarkeerd, onherkende tabel als afbeelding plakken (Ctrl+V). | 3 |
| 1.3 | Genereren met samenvatting per status (voldaan, voorwaardelijk, niet voldaan), open punten uitgeklapt, bevestigingsvenster bij waarschuwingen; knop uit bij "niet voldaan", met reden. | 3 |
| 1.4 | Overzicht leverancier, dossier, artikel. Artikels zonder DoC als lege rij met "DoC aanmaken". Twee standen: Actueel en Verouderd. Bulk update. | 3 |
| - | Download als Word of PDF, inhoud bewerken als nieuwe versie, verwijderen. | 3 |

## 2. Compliance controle (leveranciers-DoC's)

| Nr | Eis | Fase |
| --- | --- | --- |
| 2.1 | Opladen door slepen; PDF, Word en Excel; voorbeeld vóór bevestigen. | 2 |
| 2.2 | Nieuwe versie in hetzelfde dossier, versielijst, automatisch opnieuw valideren, gegenereerde DoC's worden Verouderd. | 2 |
| 2.3 | Paneel Artikelen op het dossier, per artikelgroep, artikels toevoegen en weghalen. | 2 |
| 2.4 | Dossiers archiveren en terugzetten. | 2 |
| - | Infobanner; datum en versienummer van de leveranciers-DoC in de viewer. | 2 |

## 3. Regelgevingen

| Nr | Eis | Fase |
| --- | --- | --- |
| 3.1 | Ernst van een vereiste (Kritiek, Hoog, Beperkt) zelf bijsturen met toelichting en wetspassage; AI-oordeel blijft zichtbaar, met naam en datum. | 2 |
| 3.2 | Per vereiste of limiet "van toepassing vanaf" en "einde overgangsperiode", met de stand vandaag. | 2 |
| 3.3 | Amendement plakken bij de regelgeving die het wijzigt; AI stelt per regel Nieuw, Wijzigt of Vervalt voor; per regel bevestigen. | 2 |
| 3.4 | Impact: welke dossiers een wijziging raakt; opnieuw controleren en genereren in bulk, of later. | 2 |

## Gegevens uit het ERP

- Productspecificatie: odisy `ItemMst` (omschrijving, vertalingen via adeq `Descrip`), `ItemEan`, specificaties via `ItemGrpS` met namen in `GrpSSpc` en waarden in `GrpSSpVl`.
- Artikelgroepen (2.3): `Group1`-`Group4` in `ItemMst`. Leverancier per artikel: `SuppItem`.
- Extra controle naast de leveranciers-DoC: adeq `AddInfo` per leveranciersartikel (labels in `AddDef`): status, VVO-opmerking, "Geschikt voor", ja/nee per verordening, migratielimieten, vervaldatums.

## Niet

- Geen beeldmodel om tabellen uit afbeeldingen te lezen; een afbeelding plakken volstaat (1.2).
