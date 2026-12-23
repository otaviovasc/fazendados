"""Conversão da massa indicada na escala para volume de leite bovino."""
import csv
import json
import os
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .commissioning import saved_bindings

REFERENCE_DENSITY = Decimal("1.030")

def number(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Informe números com separador decimal válido.") from None
    if not result.is_finite() or result <= 0:
        raise ValueError("Informe números positivos e finitos.")
    return result

def estimate(kg, density=REFERENCE_DENSITY):
    return float((number(kg) / number(density)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

def validate(density, stream):
    rho = number(density)
    if not Decimal("1.00") <= rho <= Decimal("1.10"):
        raise ValueError("Confira a densidade em kg/L.")
    pairs = csv.DictReader(stream)
    if not {"kg_waikato", "litros_referencia"}.issubset(pairs.fieldnames or []):
        raise ValueError("CSV esperado: kg_waikato,litros_referencia.")
    masses, deviations = [], []
    for row in pairs:
        kg, reference = number(row["kg_waikato"]), number(row["litros_referencia"])
        if kg > 42:
            raise ValueError("A validação cobre a escala Waikato até 42 kg.")
        published = Decimal(str(estimate(kg, rho)))
        masses.append(kg)
        deviations.append((published - reference) / reference * 100)
    if len(masses) < 10 or max(masses) - min(masses) < 5:
        raise ValueError("Use pelo menos 10 pares independentes cobrindo uma faixa de 5 kg ou mais.")
    bias = sum(deviations) / len(deviations)
    worst = max(map(abs, deviations))
    if abs(bias) > 1 or worst > 3:
        raise ValueError(f"Perfil reprovado: viés {bias:.2f}% e maior desvio {worst:.2f}%.")
    return {"density_kg_l": str(rho), "samples": len(masses), "min_kg": float(min(masses)),
            "max_kg": float(max(masses)), "bias_pct": float(bias), "max_error_pct": float(worst)}

def configure(store, stream, density, meter_id, at):
    binding = saved_bindings(store).get(store.station)
    if not binding or not meter_id.strip():
        raise ValueError("Vincule a webcam ao posto e identifique o medidor antes de ativar a conversão.")
    profile = validate(density, stream) | {"station": store.station, "device_id": binding["device_id"],
              "meter_id": meter_id.strip(), "valid_from": at, "id": str(uuid4())}
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=store.data_dir, delete=False) as output:
        json.dump(profile, output, ensure_ascii=False)
    os.replace(output.name, store.data_dir / f"conversao-{store.station}.json")
    return profile

def accepted_conversion(store, cycle):
    if cycle.get("unit") != "kg" or cycle.get("reference") in (None, 0):
        return None
    station = cycle.get("station")
    if station not in ("T1", "T2", "T3"):
        return None
    try:
        profile = json.loads((store.data_dir / f"conversao-{station}.json").read_text(encoding="utf-8"))
        value = cycle["reference"]
        if (profile["station"] != station or profile["device_id"] != cycle.get("capture_device_id")
            or cycle["started_at"] < profile["valid_from"] or not profile["min_kg"] <= value <= profile["max_kg"]):
            return None
        return {"liters": estimate(value, profile["density_kg_l"]), "source_kg": value,
                "density_kg_l": profile["density_kg_l"], "profile_id": profile["id"], "meter_id": profile["meter_id"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
