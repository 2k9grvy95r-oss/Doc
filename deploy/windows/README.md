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

In `psql` of pgAdmin:

```sql
CREATE USER docapp WITH PASSWORD 'kies-een-sterk-wachtwoord';
CREATE DATABASE docapp OWNER docapp;
```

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
.\deploy\windows\install-service.ps1
```

In `.env` minstens:

- `DATABASE_URL=postgresql+psycopg://docapp:WACHTWOORD@localhost:5432/docapp`
- `SECRET_KEY=` een lange willekeurige tekst
- `ERP_MODE=odbc`, `ERP_ODBC_CONNECTION=DSN=odisy;UID=...;PWD=...` en `ERP_COMPANY=` jullie firmacode

De app draait dan op `http://<servernaam>:8000`. Controleer de verbinding met de databank en het ERP op `http://<servernaam>:8000/api/health`.

## 5. Bijwerken naar een nieuwe versie

```powershell
git pull
cd backend; .\.venv\Scripts\pip install -e .; .\.venv\Scripts\alembic upgrade head; cd ..
.\deploy\windows\build.ps1
nssm restart DocApp
```
