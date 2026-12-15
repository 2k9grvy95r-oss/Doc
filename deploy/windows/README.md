# Installatie op een Windows-server

## 1. Nodig op de server

| Onderdeel | Opmerking |
| --- | --- |
| Python 3.12 of nieuwer (64-bit) | [python.org](https://www.python.org/downloads/windows/), vink "Add to PATH" aan |
| Node.js 22 LTS | Alleen nodig om de frontend te bouwen |
| PostgreSQL 16 of nieuwer | Databank van de DoC-app zelf |
| Progress OpenEdge ODBC-driver (64-bit) | Moet dezelfde bitversie hebben als Python |
| NSSM | Om de app als Windows-dienst te laten draaien |

## 2. Databank aanmaken

Na stap 4 (de app staat in de map), vanuit de hoofdmap van de repository:

```powershell
.\deploy\windows\create-database.ps1
```

Het script vraagt het wachtwoord van de PostgreSQL-beheerder en een nieuw wachtwoord voor de databank van de app, en zet `DATABASE_URL` in `backend\.env`.

## 3. ODBC-verbinding naar het ERP

1. Open **ODBC-gegevensbronnen (64-bits)** en maak een **systeem-DSN** aan met de Progress OpenEdge-driver, bijvoorbeeld `odisy`.
2. Gebruik een Progress-gebruiker die alleen **SELECT**-rechten heeft (schema `PUB`): in odisy `ItemMst`, `ItemEan`, `ItemGrpS`, `GrpSSpc`, `GrpSSpVl`, `GrpStruc`; in adeq `Descrip`.
3. Test de verbinding in het ODBC-venster.

Krijg je later de fout *"Column ... has value exceeding its max length or precision"*, dan moet de SQL-breedte van die kolom in Progress vergroot worden (met `dbtool`, optie "SQL Width Scan"). Dat is een bekende eigenschap van Progress en geen fout in de app.

## 4. App installeren

Vanuit de hoofdmap van de repository, in PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -e .
copy .env.example .env      # en vul .env in (zie hieronder)
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m app.cli create-admin --email jij@bedrijf.be --name "Jouw naam"
cd ..
.\deploy\windows\build.ps1
.\deploy\windows\install-service.ps1 -ServiceAccount "DOMEIN\gebruiker"   # als administrator
```

Is Python enkel voor een bepaalde gebruiker geinstalleerd, laat de dienst dan als die gebruiker draaien (`-ServiceAccount`); het script vraagt het wachtwoord. Het script opent ook poort 8000 in de Windows-firewall (domein- en privenetwerk).

In `.env` minstens:

- `DATABASE_URL=postgresql+psycopg://docapp:WACHTWOORD@localhost:5432/docapp`
- `SECRET_KEY=` een lange willekeurige tekst
- `ERP_MODE=odbc`, `ERP_ODBC_CONNECTION=DSN=odisy;UID=...;PWD=...` en `ERP_COMPANY=` jullie firmacode

De app draait dan op `http://<servernaam>:8000`. Controleer de verbinding met de databank en het ERP op `http://<servernaam>:8000/api/health`.

## 4b. AI-sleutel (regelgevingen en leveranciers-DoC's)

Het lezen van regelgevingen en leveranciers-DoC's gebeurt met de Claude API van Anthropic.

1. Maak een API-sleutel aan op https://platform.claude.com (Settings > API keys).
2. Zet hem in `C:\Apps\doc\backend\.env` op de regel `ANTHROPIC_API_KEY=...` (zelf typen, niet in een chat plakken).
3. De server moet uitgaand HTTPS naar `api.anthropic.com` mogen (firewall/proxy).
4. `nssm restart DocApp`

Zonder sleutel werkt de rest van de app gewoon; opladen kan, maar de analyse meldt dan dat de sleutel ontbreekt.

## 4c. Aanmelden met het Windows-account (Active Directory)

1. Maak in Active Directory twee groepen: `DocApp-gebruikers` (wie de app mag gebruiken) en
   `DocApp-beheerders` (wie gebruikers mag beheren). Zet de collega's erin.
2. Vul in `C:\Apps\doc\backend\.env` in (zie `.env.example`):
   - `AD_DOMAIN=` de DNS-naam van het domein (in PowerShell: `$env:USERDNSDOMAIN`)
   - `AD_SERVER=ldaps://<naam van een domeincontroller>` (of `ldap://<domein>` als LDAPS niet ingesteld is;
     dan gaat het wachtwoord onversleuteld over het interne netwerk)
   - `AD_GROUP=DocApp-gebruikers` en `AD_ADMIN_GROUP=DocApp-beheerders`
   - optioneel `AD_BIND_USER=svc-portaal@<domein>` en `AD_BIND_PASSWORD=`: een gewoon AD-account
     (geen beheerdersrechten nodig, wachtwoord verloopt best niet) waarmee de app bij een e-mailadres de
     Windows-gebruikersnaam opzoekt. Dan kan iedereen zich meteen met zijn e-mailadres aanmelden.
3. `nssm restart DocApp`

Collega's melden zich daarna aan met hun Windows-gebruikersnaam (`jan`, `DOMEIN\jan`) of hun e-mailadres
en hun Windows-wachtwoord, en komen bij hun eerste
aanmelding vanzelf in de lijst onder Gebruikers. Wie uit de groep gaat, kan niet meer binnen.
De beheerder met e-mail en wachtwoord blijft werken, ook als AD onbereikbaar is.

## 4d. Documentenarchief

Zet in `backend\.env` de map waar de archiefbestanden komen, bv. op een aparte schijf:

```
ARCHIVE_DIR=D:\Archief
```

De service-account (dmcorne\it) moet in die map kunnen schrijven. Neem deze map mee in de
back-up, samen met de PostgreSQL-databank: de bestanden staan in de map, de gegevens
(soort, koppelingen, versies, logboek) in de databank.

Een netwerkpad mag (`ARCHIVE_DIR=\\server\share\Archief`), maar geen stationsletter zoals
`Z:\`: de service ziet geen gekoppelde stationsletters.

### Bestaande mappen overzetten

Per map met één soort document. Probeer eerst met `--proef` (telt enkel, bewaart niets):

```
cd C:\Apps\doc\backend
.\.venv\Scripts\python -m app.cli importeer "\\server\share\CMR" --soort cmr --afdeling vervoer --proef
.\.venv\Scripts\python -m app.cli importeer "\\server\share\CMR" --soort cmr --afdeling vervoer
```

- Soorten: foto, technische_fiche, doc, cmr, zendnota, factuur, certificaat, ander.
- `--koppel-map klant` (of artikel, leverancier, order, zending) koppelt elk bestand aan de
  naam van zijn eerste submap, handig als er per klant een map is.
- De netwerkmap blijft ongewijzigd. Opnieuw starten is veilig: wat al overgezet is, wordt
  overgeslagen; een bestand dat intussen gewijzigd is, wordt een nieuwe versie.

## 4e. Leveringsslots (leveranciers melden hun levering aan)

Na het bijwerken (stap 5) verschijnt **Leveringen** voor wie de afdeling Magazijn heeft (Beheer > Functies).

1. **Leveringen > Poorten en uren**: maak de poorten aan met het maximum aantal paletten en containers per slot,
   en stel de uren, pauzes, leverdagen en gesloten dagen in.
2. **Beheer > Leveranciers**: zoek de leverancier in het ERP en maak een aanmelding met het e-mailadres van de
   contactpersoon. Het wachtwoord wordt één keer getoond; geef het door. Bij de eerste aanmelding kiest de
   leverancier een eigen wachtwoord.
3. De leverancier meldt zich aan op `http://srvace-rf:8000/leveren` (voorlopig enkel intern), kiest zijn open
   bestelbonnen, het aantal paletten en containers en een vrij tijdslot. De app kiest de poort.

### Later: het portaal naar buiten zetten

Zet nooit poort 8000 (het interne ACE Portaal) open. Draai het leveranciersdeel als aparte dienst, die enkel
`/leveren` en `/api/leverancier/...` kent, op een poort die alleen lokaal luistert:

```powershell
& C:\Tools\nssm\nssm.exe install DocAppLeveren "C:\Apps\doc\backend\.venv\Scripts\python.exe" "-m uvicorn app.supplier_main:app --host 127.0.0.1 --port 8001 --proxy-headers"
& C:\Tools\nssm\nssm.exe set DocAppLeveren AppDirectory C:\Apps\doc\backend
& C:\Tools\nssm\nssm.exe start DocAppLeveren
```

Een reverse proxy (bv. Caddy) zorgt voor HTTPS en stuurt een publieke naam door naar `127.0.0.1:8001`; de
Stormshield stuurt poort 443 van het publieke adres door naar die proxy.

## 4f. Facturen goedkeuren (Boekhouding)

Na het bijwerken (stap 5) staat **Facturen** in het menu. Iedereen kan er de facturen goedkeuren die voor hem
klaarstaan (functie "Facturen goedkeuren"); wie de afdeling Boekhouding heeft, ziet ook **Inboeken** en
**Instellingen**.

1. **Facturen > Instellingen**: zoek elke leverancier in Adequat en kies de goedkeurder, de inboeker en het type
   (automatisch: met een bestelbon uit Adequat is het goederen, anders diensten). Een collega staat pas in de lijst
   nadat die één keer aangemeld heeft.
2. Zonder mailbox kan je facturen al testen met **Inboeken > Factuur opladen** (Peppol-XML of pdf).

### De facturenmailbox koppelen (Microsoft 365)

De app leest de mailbox alleen (ze verplaatst of wist niets) en kijkt elke 10 minuten. Een beheerder van
Microsoft 365 doet één keer:

1. entra.microsoft.com > **App-registraties** > **Nieuwe registratie**, naam "ACE Portaal facturen".
   Noteer de **Toepassings-id (client)** en de **Map-id (tenant)**.
2. **API-machtigingen** > Toevoegen > Microsoft Graph > **Toepassingsmachtigingen** > `Mail.Read`, daarna
   **Beheerderstoestemming verlenen**.
3. **Certificaten en geheimen** > Nieuw clientgeheim. Kopieer de waarde meteen (ze wordt maar één keer getoond).
4. Beperk de app tot de facturenmailbox, anders mag ze alle mailboxen lezen. In Exchange Online PowerShell:

   ```powershell
   Connect-ExchangeOnline
   New-ApplicationAccessPolicy -AppId <client-id> -PolicyScopeGroupId facturen@acepackaging.be -AccessRight RestrictAccess -Description "ACE Portaal facturen"
   Test-ApplicationAccessPolicy -AppId <client-id> -Identity facturen@acepackaging.be
   ```

5. In `backend\.env` op de server (typ het geheim zelf, nooit in een chat):

   ```
   GRAPH_TENANT_ID=<map-id>
   GRAPH_CLIENT_ID=<client-id>
   GRAPH_CLIENT_SECRET=<geheim>
   INVOICE_MAILBOX=facturen@acepackaging.be
   ```

   Optioneel: `INVOICE_MAIL_FOLDER` (standaard `inbox`), `INVOICE_MAIL_DAYS` (hoeveel dagen terug, standaard 30)
   en `INVOICE_POLL_MINUTES` (standaard 10).
6. `nssm restart DocApp`. In **Facturen > Inboeken** staat wanneer de mailbox laatst gelezen is; met
   **Mailbox nu lezen** kan het meteen.

Een Peppol-mail met XML wordt volledig gelezen (leverancier via btw-nummer, lijnen, bestelbon, pdf). Een mail met
alleen een pdf komt bij **Niet herkend** en wordt door de AI gelezen:

- Met `ANTHROPIC_API_KEY` in `.env` gebeurt dat meteen.
- Zonder sleutel (testfase): open de factuur bij **Inboeken**, klik **Laten lezen**, download de pdf, kopieer de
  opdracht naar een nieuw gesprek in Claude Desktop met de pdf erbij en plak het antwoord terug.

De inboeker kijkt de gelezen gegevens na (twijfels van de AI staan erboven) en klikt **Klopt, naar de goedkeurder**.

## 4g. Vertegenwoordigers (gsm-app) en Mijn acties

Na het bijwerken (stap 5, migratie 0015) staat **Mijn acties** in het menu van iedereen, en voor wie de afdeling
Vertegenwoordigers heeft (Beheer > Functies) een link **Vertegenwoordigers** naar de gsm-app op `/vertegenwoordiger`.

1. **Beheer > Gebruikers**: kies per vertegenwoordiger zijn nummer in Adequat (CustMst.SalesRep) en
   "alleen eigen klanten" of "alle vertegenwoordigers" (bv. de verkoopleider). Vink **Van buitenaf** aan voor wie
   van buiten het bedrijfsnetwerk mag aanmelden. Een collega staat pas in de lijst nadat die één keer aangemeld heeft
   (op het netwerk, of met Microsoft van buitenaf).
2. Op het netwerk werkt `http://srvace-rf:8000/vertegenwoordiger` meteen, met het Windows-account.
3. Na te kijken op het echte ERP (zeg het als iets niet klopt): welke orderfasen (OrdStat) en offertefasen (OffStat)
   "afgewerkt" zijn. Zet ze in `.env` als `ERP_ORDER_CLOSED_STATUSES=…` en `ERP_QUOTE_CLOSED_STATUSES=…`
   (komma-gescheiden). Zonder lijst geldt een order als open zolang een lijn niet volledig geleverd is, en een
   offerte als open zolang ze geen order heeft en niet vervallen is. Creditnota's: InvCredCde begint met C.

### Van buitenaf: aanmelden met Microsoft (Office 365 + MFA)

Buiten het netwerk is er geen Windows-wachtwoord: de vertegenwoordiger meldt zich aan met zijn Office 365-account
en Microsoft vraagt de MFA. Eén keer instellen:

1. entra.microsoft.com > **App-registraties** > **Nieuwe registratie**, naam "ACE Portaal vertegenwoordigers",
   enkel accounts in deze organisatie. **Omleidings-URI**: platform **Web**,
   `https://<publiek adres>/api/auth/microsoft/callback` (bv. `https://vertegenwoordigers.acepackaging.be/...`).
   Noteer de **Toepassings-id (client)** en de **Map-id (tenant)**. Er zijn geen extra API-machtigingen nodig.
2. **Certificaten en geheimen** > Nieuw clientgeheim; kopieer de waarde.
3. In `.env` op de server:
   ```
   MS_LOGIN_TENANT_ID=<map-id>
   MS_LOGIN_CLIENT_ID=<toepassings-id>
   MS_LOGIN_CLIENT_SECRET=<geheim>
   MS_LOGIN_REDIRECT_URI=https://<publiek adres>/api/auth/microsoft/callback
   ```
4. Draai het vertegenwoordigersdeel als aparte dienst die enkel lokaal luistert. Die kent alleen de gsm-app,
   aanmelden met Microsoft en de vertegenwoordigers-API, en laat enkel gebruikers met "Van buitenaf" binnen:
   ```powershell
   & C:\Tools\nssm\nssm.exe install DocAppVertegenwoordigers "C:\Apps\doc\backend\.venv\Scripts\python.exe" "-m uvicorn app.rep_main:app --host 127.0.0.1 --port 8002 --proxy-headers"
   & C:\Tools\nssm\nssm.exe set DocAppVertegenwoordigers AppDirectory C:\Apps\doc\backend
   & C:\Tools\nssm\nssm.exe set DocAppVertegenwoordigers ObjectName DMCORNE\it <wachtwoord>
   & C:\Tools\nssm\nssm.exe start DocAppVertegenwoordigers
   ```
5. De reverse proxy zorgt voor HTTPS (Let's Encrypt) en stuurt het publieke adres door naar `127.0.0.1:8002`,
   bv. in Caddy:
   ```
   vertegenwoordigers.acepackaging.be {
       reverse_proxy 127.0.0.1:8002
   }
   ```
   De Stormshield stuurt poort 443 door naar de proxy. Zet poort 8000 nooit open.
6. Na elke update ook `nssm restart DocAppVertegenwoordigers`.

## 5. Bijwerken naar een nieuwe versie

```powershell
git pull
cd backend; .\.venv\Scripts\pip install -e .; .\.venv\Scripts\alembic upgrade head; cd ..
.\deploy\windows\build.ps1
nssm restart DocApp
```
