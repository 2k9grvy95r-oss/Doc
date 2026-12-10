from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import PatternFill
from sqlalchemy import select

from app.models import ArticleProduction, Machine, PaperShipment, PaperStock, PlanEntry, ProductionRun, Truck
from app.planning_import import import_planning


def _row(n, **cols):
    r = [None] * n
    for k, v in cols.items():
        r[int(k[1:])] = v
    return r


def _workbook(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Turning tabel PL"  # oudere kopie: mag niet gebruikt worden
    ws.append(_row(47, c19="Camion 64 (9/11) AQKJ-198", c20="Camion 65 (11/11) QAUC-938"))
    ws = wb.create_sheet("Planning machines")
    ws.append(_row(47, c10="N° POT", c19="Camion 72 (5/12) QADX-923", c20="Camion 71 (1/12) QAKK-918"))
    ws.append(_row(47, c10=32915, c12="zp10121", c16=120271, c17=311729, c22="10/12 - 54.000!!!"))
    ws.cell(row=2, column=23).fill = PatternFill("solid", fgColor="FFFFFF00")
    ws.append(_row(47, c10=32908, c18=20000))
    ws.append(_row(47, c10="#REF!"))
    ws = wb.create_sheet("camion de yosra 1")
    ws.append(["WO", "Ref"])
    ws.append([32908, "ZP08160", "sac", 1, 40, 40, "55*26*16", 7, 1000, 40000, 8.55, 342, 8959154, "PEFC"])
    ws = wb.create_sheet("table T")
    ws.append(["KAM"])
    ws.append([])
    ws.append(_row(16, c5=32908, c9="PROMO WEEK 47", c10="17-12-2026*", c12="32000 lijst 72"))
    ws.append(_row(16, c5=32915, c10="SUPER URGENT*"))
    ws = wb.create_sheet("stock Ridha")
    for _ in range(3):
        ws.append([])
    ws.append(_row(28, c0="GR01962", c1="kraft blanc", c3=35, c5=143, c6=32890, c16="GR00024", c17="BOPP", c18=8, c20=36, c21=324))
    ws = wb.create_sheet("Wesly")
    ws.append(["camion Wesly en route"])
    ws.append(["gr", "description", "kg"])
    ws.append(["GR01772", "Pap Bob", 7932, 638, datetime(2026, 12, 1)])
    ws = wb.create_sheet("Ideal machine")
    ws.append(["Intern artikelnr."])
    ws.append(_row(16, c0="ZP08160", c12=2, c13="D2685", c14=0, c15="BP3790"))
    ws = wb.create_sheet("statistique mois")
    ws.append(["nrarticle"])
    ws.append(["zp08160", "P-KL", 240, "LL", 3000, 500])
    ws = wb.create_sheet("renseignement sur les échantilo")
    ws.append(["machine"])
    ws.append(_row(40, c0="M3", c1="zp08160", c5=27987, c6="D2685", c22=162000, c23=datetime(1900, 1, 27), c24=30, c25=25, c35="GR01303", c39=2025))
    ws.append(_row(40, c0="leeg"))
    wb.save(path)


def test_import_planning_excel_is_repeatable(session_factory, tmp_path):
    path = tmp_path / "planning.xlsx"
    _workbook(path)
    with session_factory() as db:
        counts = import_planning(db, path, log=lambda *_: None, this_year=2026)
        db.commit()
        assert counts["camions"] == 2 and counts["paklijstlijnen"] == 1 and counts["runs"] == 1

        e = db.get(PlanEntry, "32915")
        assert e.urgent and e.in_production == 120271 and e.at_girls == 311729 and e.remark == "10/12 - 54.000!!!"
        e = db.get(PlanEntry, "32908")
        assert e.ready == 20000 and e.latest_departure == date(2026, 12, 17) and not e.urgent
        assert e.remark == "PROMO WEEK 47 · 32000 lijst 72"

        trucks = db.scalars(select(Truck).order_by(Truck.number)).all()
        assert [(t.number, t.plate, t.departure) for t in trucks] == [("71", "QAKK-918", date(2026, 12, 1)),
                                                                     ("72", "QADX-923", date(2026, 12, 5))]
        line = trucks[1].lines[0]
        assert (line.order_num, line.item_num, line.pallets, line.boxes_per_pallet, line.pieces_per_box) == (
            "32908", "ZP08160", 1, 40, 1000)

        assert db.get(PaperStock, "GR01962").stock_kg == 32890 and db.get(PaperStock, "GR00024").rolls == 36
        assert db.scalar(select(PaperShipment)).kg == 7932
        a = db.get(ArticleProduction, "ZP08160")
        assert (a.machine, a.glue1, a.glue2, a.bottom_glue, a.pieces_per_shift, a.pieces_per_pallet) == (
            "M2", "D2685", "", "BP3790", 3000, 500)
        run = db.scalar(select(ProductionRun))
        assert run.machine == "M3" and run.day == date(2025, 1, 1) and "onvolledig" in run.remark
        assert {m.code for m in db.scalars(select(Machine))} == {"M2", "M3"}

        again = import_planning(db, path, log=lambda *_: None, this_year=2026)
        db.commit()
        assert again["orders"] == again["camions"] == again["paklijstlijnen"] == again["runs"] == 0
        assert len(db.scalars(select(ProductionRun)).all()) == 1
