# Eisen voor de DoC-app

Bron: featuredocument van Qastan voor ACE Packaging (FITdoc, 28 oktober 2026), aangeleverd door Nico als lijst van de problemen met FITdoc. Nummers volgen dat document.

## Uitgangspunten

- De DoC van de leverancier is juridisch correct. Haar inhoud komt in de DoC van ACE, in plaats van ze na te bouwen in vaste velden.
- De regelgevingsmodule is de kwaliteitscontrole ernaast: ze toetst de leveranciers-DoC aan de regelgeving.
- Genereren kan zodra elke eis minstens voorwaardelijk voldaan is. Voorwaardelijke punten verschijnen als waarschuwing.

## 0. Vragen bij twijfel (basisregel, Nico 8/12/2026)

Twijfelt het systeem ergens in de flow, dan gokt het niet en laat het niets wegvallen. Het stelt een vraag die de gebruiker ter plekke oplost. Het voorstel van het systeem staat erbij, maar telt nooit als antwoord.

### 0.1 Wat een vraag bevat

| Veld | Inhoud |
| --- | --- |
| Waar | Dossier, leveranciers-DoC (versie), gegenereerde DoC, artikel of regelgeving |
| Stap | De stap in de flow die de vraag stelde (zie 0.3) |
| Soort | Keuze, Bevestigen, Aanvullen of Tegenstrijdigheid |
| Vraag | Een korte zin in mensentaal, bv. "Geldt deze DoC ook voor warm vullen?" |
| Bewijs | De gemarkeerde passage in het brondocument (pagina, plek) en/of de ERP-gegevens waarop de twijfel steunt |
| Voorstel | Wat het systeem zelf zou kiezen, met de reden en de zekerheid. Nooit al ingevuld als antwoord. |
| Opties | De voorgestelde antwoorden, en altijd een vrij antwoord |
| Blokkeert | Ja: de stap kan niet verder. Nee: de stap gaat verder, de vraag blijft als waarschuwing staan. |
| Antwoord | Het gekozen antwoord, wie, wanneer, en optioneel een toelichting |
| Geldt ook voor | Optioneel: hetzelfde antwoord toepassen op andere artikels, dossiers of versies, of bewaren als regel (bv. per leverancier), zodat de vraag niet terugkomt |

### 0.2 Regels

1. **Geen stille gok.** Is het systeem niet zeker, dan komt er een vraag. Dat is zo als de AI een lage zekerheid geeft, als twee bronnen elkaar tegenspreken of als er iets ontbreekt.
2. **Waar de vraag staat.** De vraag staat bij de plek waar de twijfel zit. Daarnaast is er een lijst "Open vragen" per dossier en een algemene lijst. In het overzicht (1.4) staat per dossier het aantal open vragen.
3. **Blokkerend of niet.**
   - Een vraag die de juistheid van de DoC raakt, blokkeert. Voorbeelden: de identiteit van het materiaal, voedselcontact, een limiet, een eis. Een open vraag over een eis telt als niet beoordeeld, dus genereren wacht tot ze beantwoord is.
   - Een vraag over opmaak of volledigheid blokkeert niet. Ze komt als waarschuwing in het genereervenster (1.3).
4. **Antwoord meteen toegepast en gelogd.** Het antwoord wordt meteen toegepast. De geschiedenis van het dossier toont wie het gaf, wanneer, wat het voorstel was en wat er gekozen werd.
5. **Antwoorden worden onthouden en opnieuw getoetst.** Een antwoord geldt voor die versie van het brondocument. Bij een nieuwe versie (2.2) of een gewijzigde regelgeving (3.3) kijkt het systeem of het antwoord nog past. Zo niet, dan gaat de vraag opnieuw open, met het oude antwoord erbij.
6. **Toewijzen.** Een vraag kan aan een collega toegewezen worden. Wie de vraag toewees, ziet wanneer ze beantwoord is.
7. **Vraag aan de leverancier.** Kan niemand intern antwoorden, dan kan je de vraag markeren als "Vraag aan leverancier". De app maakt een tekst om te kopiëren of te mailen, en het dossier wacht op die vraag.

### 0.3 Waar twijfel ontstaat (voorbeelden)

| Stap | Voorbeeld van een vraag | Blokkeert |
| --- | --- | --- |
| Regelgeving uitlezen | "Is dit een vereiste of een toelichting? (art. 8, lid 2)" | Ja, voor die vereiste |
| Amendement verwerken (3.3) | "Wijzigt dit amendement limiet FCM 1086 of voegt het een nieuwe toe?" | Ja, voor die regel |
| Leveranciers-DoC lezen | "Deze tabel op pagina 2 kon niet gelezen worden. Plak een afbeelding of typ de waarden over." | Ja |
| Leveranciers-DoC lezen | "Het document vermeldt twee materialen (PP en PE). Over welk materiaal gaat deze DoC?" | Ja |
| Artikels koppelen (2.3) | "Deze DoC noemt 'NF-PP 40'. Bij welke artikels hoort ze? Voorstel: VP04127, VP04128 (zelfde leverancier, groep PP-deksels)." | Ja |
| Tegenstrijdigheid met het ERP | "Het ERP zegt 'Niet voedingsgeschikt' voor HY00002, de leverancier zegt geschikt voor alle levensmiddelen. Wat klopt?" | Ja |
| Tegenstrijdigheid met het ERP | "Volgens het ERP verloopt de migratietest op 31/12/2026. De DoC noemt geen datum. Overnemen?" | Nee |
| Toetsing aan de regelgeving | "Voor warm vullen is geen migratietest aangetoond. Is warm vullen een beoogd gebruik?" | Ja, tot beantwoord. Daarna "voorwaardelijk voldaan" als het antwoord het gebruik beperkt. |
| Toetsing aan de regelgeving | "Deze vereiste geldt pas vanaf 20/07/2028. Nu al toetsen?" | Nee |
| DoC samenstellen (1.2) | "Hier noemt de leverancier zichzelf ('Nordfilm Oy'). Vervangen door 'the supplier'?" | Nee, standaard ja |
| DoC samenstellen (1.2) | "De AI liet de handelsnaam 'NF-PP 40' weg. Akkoord?" | Nee |
| Nieuwe versie (2.2) | "Bij de vorige versie was het antwoord 'enkel koude vulling'. Geldt dat nog?" | Ja |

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

- Productspecificatie: odisy `ItemMst` (omschrijving, vertalingen via adeq `Descrip`), `ItemEan`, specificaties via `ItemGrpS` met namen in `GrpSSpc` en waarden in `GrpSSpVl`. De waardetekst staat in adeq `Descrip` via `GrpSSpVl.DescId`, tenzij `ItemGrpS.SpecVal` ingevuld is. Let op: sommige specificatienamen klinken als een waarde (bv. spec 430 "NIET voedselgeschikt"), dus beslis altijd op de waarde.
- Alleen E-SHOP-specificaties (Nico, 8/12/2026): `GrpSSpc.GrpID` → `GrpStruc.GrpType` = `E-SHOP`, niet `ACE`. Instelling `ERP_SPEC_GROUP_TYPE`.
- Lezen zonder record locks (READ UNCOMMITTED), anders faalt een opzoeking als iemand in het ERP hetzelfde record bewerkt.
- Artikelgroepen (2.3): `Group1`-`Group4` in `ItemMst`. Leverancier per artikel: `SuppItem`.
- Extra controle naast de leveranciers-DoC: adeq `AddInfo` per leveranciersartikel (labels in `AddDef`): status, VVO-opmerking, "Geschikt voor", ja/nee per verordening, migratielimieten, vervaldatums.

## Niet

- Geen beeldmodel om tabellen uit afbeeldingen te lezen; een afbeelding plakken volstaat (1.2).
