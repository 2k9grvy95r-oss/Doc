# DoC-app

Genereert Declarations of Conformity (DoC) voor voedselverpakkingen. Leveranciers-DoC's worden gecontroleerd tegen zelf opgeladen regelgeving, en de eigen DoC wordt gemaakt uit een Word-template met artikelgegevens uit het ERP (Adequat op Progress).

De app draait op een eigen Windows-server en leest het ERP **alleen** via ODBC; ze schrijft nooit naar het ERP.

## Stand van zaken

Fase 1 (fundament):

- Aanmelden met eigen accounts (beheerder maakt gebruikers aan)
- Artikels opzoeken en bekijken uit het ERP: omschrijving, groepen, EAN-codes en specificaties
- Testmodus met demo-artikels, zodat de app ook zonder ERP werkt

Nog te doen: regelgeving, leveranciers-DoC's met AI-controle, templates en generatie van de DoC.

### Productieplanning Tunis

Vervangt de planning-Excel. Tabbladen: Orders (POT), Camions (paklijst, Excel-export), Papier & film, Machines,
Productieregistratie en Overzicht Adequat. Zichtbaar voor wie in Beheer > Functies de afdeling Productieplanning heeft.

- Uit Adequat (alleen lezen): open productieorders (MnfOrdM van type `ERP_MNF_TYPE`, fase niet `ERP_MNF_CLOSED_STATUS`),
  klantorder en klant (OrdMst, OrdDtl, CustMst), papier en film per order (MnfOrdC), open aankooporders (PoDtl, PoMst).
- In de app: in productie, bij de meisjes, klaar, urgent, opmerking, laatste vertrek, machine en volgorde per POT;
  camions en paklijsten; papierstock in Tunis en zendingen onderweg; machines, artikelfiche productie en runs.
  Elke wijziging wordt bewaard met naam en tijdstip.
- Eenmalig de bestaande Excel overnemen (op de server, in `backend`):
  `.\.venv\Scripts\python -m app.cli importeer-planning "C:\pad\naar\planning.xlsx" --proef` toont wat er zou
  gebeuren; zonder `--proef` wordt het bewaard. Opnieuw uitvoeren mag: niets wordt dubbel ingelezen.

## Opbouw

| Map | Inhoud |
| --- | --- |
| `backend/` | Python (FastAPI), PostgreSQL via SQLAlchemy en Alembic |
| `backend/app/erp/` | Leesverbinding met het ERP: `odbc.py` (Progress) en `demo.py` (testgegevens) |
| `frontend/` | React + TypeScript (Vite) |
| `deploy/windows/` | Installatie als Windows-dienst |

## Lokaal ontwikkelen

```bash
cd backend
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head          # zonder .env gebruikt dit een lokaal SQLite-bestand
python -m app.cli create-admin --email jij@bedrijf.be --name Jij
uvicorn app.main:app --reload
pytest
```

In een tweede venster:

```bash
cd frontend
npm install
npm run dev                   # http://localhost:5173, stuurt /api door naar poort 8000
```

## Installatie op de server

Zie [deploy/windows/README.md](deploy/windows/README.md).
