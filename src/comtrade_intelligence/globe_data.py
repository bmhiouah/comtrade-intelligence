"""Transparent, non-overlapping display aggregations over observed trade rows."""

from collections import defaultdict
from contextlib import closing
import re

from .coverage import read_snapshot

# Fixed membership for the requested 2024/2025 period. This is EU27, not Europe.
# https://european-union.europa.eu/principles-countries-history/eu-countries_en
EU27 = frozenset("AUT BEL BGR HRV CYP CZE DNK EST FIN FRA DEU GRC HUN IRL ITA LVA LTU LUX MLT NLD POL PRT ROU SVK SVN ESP SWE".split())
FAMILIES = [
    {"id": "coal", "label": "Charbon & combustibles solides", "color": "#aa8c68", "prefixes": ("2701", "2702", "2703", "2704"), "description": "Charbon, lignite, tourbe et coke de charbon."},
    {"id": "crude", "label": "Pétrole brut", "color": "#e3ad56", "prefixes": ("2709",), "description": "Huiles brutes de pétrole et de minéraux bitumineux."},
    {"id": "refined", "label": "Produits pétroliers", "color": "#d17660", "prefixes": ("2710", "2713"), "description": "Produits pétroliers, huiles usées, coke et résidus de pétrole."},
    {"id": "gas", "label": "Gaz", "color": "#39a99b", "prefixes": ("2705", "2711"), "description": "Gaz naturel, GPL et gaz dérivés du charbon."},
    {"id": "electricity", "label": "Électricité", "color": "#9387d1", "prefixes": ("2716",), "description": "Énergie électrique."},
    {"id": "other", "label": "Autres produits HS27", "color": "#7a9aaa", "prefixes": ("2706", "2707", "2708", "2712", "2714", "2715"), "description": "Goudrons, cires, bitumes et autres produits du thème HS27, dont certains usages ne sont pas énergétiques."},
]
BY_FAMILY = {f["id"]: f for f in FAMILIES}


def energy_family(code):
    return next((f["id"] for f in FAMILIES if str(code).startswith(f["prefixes"])), None)


def globe_view(data, year, families=None, flow="M", grouping="eu27", focus="all", limit=25):
    year, focus = str(year), str(focus)
    if not re.fullmatch(r"\d{4}", year) or not 1962 <= int(year) <= 2100:
        raise ValueError("Année invalide")
    if flow not in {"M", "X"} or grouping not in {"countries", "eu27"}:
        raise ValueError("Flux ou regroupement invalide")
    if type(limit) is not int or not 5 <= limit <= 80:
        raise ValueError("Nombre de routes invalide")
    if focus not in {"all", "EU27"} and not re.fullmatch(r"[1-9]\d{0,5}", focus):
        raise ValueError("Focus invalide")
    selected = list(BY_FAMILY) if families is None else list(dict.fromkeys(families))
    if set(selected) - BY_FAMILY.keys():
        raise ValueError("Famille inconnue")
    with closing(data.connect()) as db, read_snapshot(db):
        countries = data._countries(db)
        scope = data._scope(db, year)
        where, params = data._selection_sql(db, scope)
        rows = db.execute(f"SELECT reporter_code,partner_code,product_code,primary_value_usd FROM current_trades WHERE {where} AND period=? AND flow=?", (*params, year, flow)).fetchall()
        coverage = data._coverage(db, scope)
    nodes, routes, world = {}, {}, []
    internal = unmapped_value = 0.0
    omitted = missing = observation_count = 0

    def node(code):
        country = countries.get(code, {})
        eu = grouping == "eu27" and country.get("iso") in EU27
        key = "EU27" if eu else code
        if key not in nodes:
            nodes[key] = ({"code": key, "name": "Union européenne · 27", "iso": "EU27", "lat": 50, "lon": 10,
                           "member_isos": sorted(EU27)} if eu else
                          {k: country.get(k) for k in ("code", "name", "iso", "lat", "lon")})
        return key

    for reporter, partner, code, value in rows:
        family = energy_family(code)
        if family not in selected:
            continue
        observation_count += 1
        if partner == 0:
            world.append({"reporter": reporter, "partner": 0, "flow": flow, "product": code, "value": value})
            continue
        if value is None:
            missing += 1
            continue
        if (not countries.get(reporter, {}).get("mapped") or not countries.get(partner, {}).get("mapped")
                or countries.get(reporter, {}).get("is_group") or countries.get(partner, {}).get("is_group")):
            omitted += 1
            unmapped_value += value
            continue
        source, target = (partner, reporter) if flow == "M" else (reporter, partner)
        source, target = node(source), node(target)
        if source == target:
            internal += value
            continue
        r = routes.setdefault((source, target), {"source": source, "target": target, "value": 0.0, "families": defaultdict(float)})
        r["value"] += value
        r["families"][family] += value
    for r in routes.values():
        dominant = max(r["families"], key=r["families"].get)
        r.update(dominant_family=dominant, color=BY_FAMILY[dominant]["color"], families=dict(r["families"]))
    all_routes = list(routes.values())
    external_total = sum(r["value"] for r in all_routes)
    focus_codes = {str(k) for k, n in nodes.items() if n.get("iso") in EU27} if focus == "EU27" and grouping == "countries" else {focus}
    focused = [r for r in all_routes if focus == "all" or focus_codes.intersection({str(r["source"]), str(r["target"])})]
    focused.sort(key=lambda r: (-r["value"], str(r["source"]), str(r["target"])))
    total = sum(r["value"] for r in focused)
    displayed = focused[:limit]
    visible = sum(r["value"] for r in displayed)
    for n in nodes.values():
        n.update(inbound_value=0.0, outbound_value=0.0)
    for r in focused:
        nodes[r["source"]]["outbound_value"] += r["value"]
        nodes[r["target"]]["inbound_value"] += r["value"]
    maximum = max((abs(n["outbound_value"] - n["inbound_value"]) for n in nodes.values()), default=0)
    for n in nodes.values():
        n["net_value"] = n["outbound_value"] - n["inbound_value"]
        n["total_value"] = n["outbound_value"] + n["inbound_value"]
        # Colour intensity denotes observed directional imbalance, not a claim
        # about the country's complete national trade balance.
        strength = abs(n["net_value"]) / maximum if maximum else 0
        neutral, endpoint = (143, 166, 169), ((41, 166, 152) if n["net_value"] >= 0 else (227, 173, 86))
        n["color"] = "#" + "".join(f"{round(a+(b-a)*strength):02x}" for a, b in zip(neutral, endpoint))
    visible_nodes = {n for r in displayed for n in (r["source"], r["target"])}
    return {"nodes": [nodes[k] for k in sorted(visible_nodes, key=str)], "links": displayed,
            "focus_options": [{"code": k, "name": n["name"]} for k, n in sorted(nodes.items(), key=lambda x: x[1]["name"])],
            "families": [{k: v for k, v in f.items() if k != "prefixes"} for f in FAMILIES],
            "world_totals": world, "coverage": coverage,
            "selection": {"year": year, "families": selected, "flow": flow, "grouping": grouping, "focus": focus, "limit": limit},
            "stats": {"records": observation_count, "total_value_usd": total, "visible_value_usd": visible,
                      "visible_share": visible / total if total else None, "all_external_value_usd": external_total,
                      "total_routes": len(focused), "visible_routes": len(displayed), "internal_group_value_usd": internal,
                      "omitted_area_records": omitted, "omitted_area_value_usd": unmapped_value, "missing_values": missing},
            "notices": ["Les familles sont un regroupement analytique sans chevauchement du thème HS27.",
                        "UE27 désigne ses 27 membres en 2024/2025, pas toute l’Europe. Ses flux internes sont exclus en mode regroupé.",
                        "Couleurs des pays : solde directionnel des seuls flux observés, pas balance commerciale nationale.",
                        "Un seul flux déclaré est utilisé à la fois pour éviter d’additionner déclarations miroir."]}
