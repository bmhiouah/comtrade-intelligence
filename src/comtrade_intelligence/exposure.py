"""Buyer exposure based on matching World totals, independent of map visibility."""

from collections import defaultdict
from contextlib import closing
import re

from .coverage import read_snapshot


def exposure(data, reporter, product, year):
    if not re.fullmatch(r"[1-9]\d{0,5}", reporter) or not re.fullmatch(r"27\d{4}", product):
        raise ValueError("Invalid buyer or product")
    buyer = int(reporter)
    with closing(data.connect()) as db, read_snapshot(db):
        scopes = data._scopes(db)
        if year not in scopes:
            raise ValueError("Year unavailable")
        countries = data._countries(db)
        periods = {}
        for period, sid in sorted(scopes.items()):
            where, params = data._selection_sql(db, sid)
            records = db.execute(f"""SELECT partner_code, primary_value_usd, classification
                FROM {data._source(db, sid)} WHERE {where} AND period=? AND product_code=?
                AND flow='M' AND reporter_code=?""", (*params, period, product, buyer)).fetchall()
            totals = [r[1] for r in records if r[0] == 0]
            world = totals[0] if len(totals) == 1 else None
            partners = defaultdict(list)
            for partner, value, _ in records:
                if partner and not countries.get(partner, {}).get("is_group"):
                    partners[partner].append(value)
            values = {k: sum(v) if None not in v else None for k, v in partners.items()}
            shares = {k: v / world if world and world > 0 and v is not None else None
                      for k, v in values.items()}
            known = [v for v in values.values() if v is not None]
            periods[period] = dict(world=world, values=values, shares=shares,
                                   classification=sorted({r[2] for r in records if r[2]}),
                                   unallocated=world-sum(known) if world is not None else None,
                                   missing=len(values)-len(known))
    current = periods[year]
    previous = periods.get(str(int(year)-1), {})
    comparable = current["classification"] == previous.get("classification")
    partners = []
    for code, value in current["values"].items():
        share = current["shares"][code]
        prior = previous.get("shares", {}).get(code)
        change = 100*(share-prior) if comparable and share is not None and prior is not None else None
        partners.append(dict(code=code, name=countries.get(code, {}).get("name", str(code)),
                             value=value, share=share, change=change,
                             history={y: row["shares"].get(code) for y, row in periods.items()}))
    partners.sort(key=lambda p: (p["value"] is None, -(p["value"] or 0)))
    top = [p["share"] for p in partners[:3]]
    return dict(partners=partners, world=current["world"], missing=current["missing"],
                unallocated=current["unallocated"], classification=current["classification"],
                comparable=comparable, years=list(periods),
                top_three=sum(top) if len(top) == 3 and None not in top and not current["missing"] else None)
