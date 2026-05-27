from __future__ import annotations


# CAEN Rev. 2, Section C - Manufacturing / Industria prelucratoare.
MANUFACTURING_CAEN_DIVISIONS = list(range(10, 34))

CAEN_DIVISION_LABELS = {
    10: "Produse alimentare",
    11: "Băuturi",
    12: "Produse din tutun",
    13: "Textile",
    14: "Articole de îmbrăcăminte",
    15: "Pielărie și produse conexe",
    16: "Prelucrarea lemnului",
    17: "Hârtie și produse din hârtie",
    18: "Tipărire și media înregistrată",
    19: "Cocs și produse petroliere rafinate",
    20: "Substanțe și produse chimice",
    21: "Produse farmaceutice",
    22: "Cauciuc și mase plastice",
    23: "Produse minerale nemetalice",
    24: "Metalurgie",
    25: "Construcții metalice și produse din metal",
    26: "Calculatoare, electronice și optice",
    27: "Echipamente electrice",
    28: "Mașini, utilaje și echipamente",
    29: "Autovehicule și componente auto",
    30: "Alte mijloace de transport",
    31: "Mobilă",
    32: "Alte activități manufacturiere",
    33: "Reparare și instalare utilaje",
}


def caen_division(caen: str | int | float | None) -> int | None:
    if caen is None:
        return None
    value = str(caen).strip().replace(".0", "")
    if len(value) < 2 or not value[:2].isdigit():
        return None
    return int(value[:2])


def is_manufacturing_caen(caen: str | int | float | None) -> bool:
    division = caen_division(caen)
    return division in MANUFACTURING_CAEN_DIVISIONS


def caen_label(caen: str | int | float | None) -> str:
    division = caen_division(caen)
    if division is None:
        return "Necunoscut"
    return CAEN_DIVISION_LABELS.get(division, f"CAEN {division}")
