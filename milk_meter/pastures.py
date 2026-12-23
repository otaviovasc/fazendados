"""Projeção local do mapa de pastos para o início de uma ordenha.

Este módulo não escreve Lotação nem Ocupação. A seleção do operador é uma
origem provisória da sessão. O tempo por vaca só é calculado quando as duas
relações datadas são inequívocas.
"""
from __future__ import annotations

from datetime import date
from math import isfinite
from typing import Any


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _rows(value: Any, name: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"{name} inválido")
    return value


def project_pastures(state: dict[str, Any], farm_id: str) -> dict[str, list[dict[str, Any]]]:
    """Retorna apenas geometrias e relações pertencentes à Fazenda.

    O bootstrap já é escopado no servidor, mas a checagem é repetida antes de
    alimentar o processo local. Uma relação sem chave de Fazenda só é aceita
    quando o seu grupo e pasto passam pela mesma verificação de escopo.
    """
    if not isinstance(state, dict) or not isinstance(farm_id, str) or not farm_id:
        raise ValueError("estado ou Fazenda inválidos")
    if isinstance(state.get("state"), dict):
        state = state["state"]
    pastures = _rows(state.get("pastures", []), "pastos")
    groups = _rows(state.get("groups", []), "lotes")
    group_ids = {row["id"] for row in groups if row.get("farmId", farm_id) == farm_id and isinstance(row.get("id"), str)}
    selected: list[dict[str, Any]] = []
    pasture_ids: set[str] = set()
    for row in pastures:
        if row.get("farmId") != farm_id or not isinstance(row.get("id"), str):
            continue
        polygon = row.get("polygon")
        if not isinstance(polygon, list) or len(polygon) < 3 or not all(
            isinstance(point, list) and len(point) == 2
            and all(type(value) in (int, float) and isfinite(value) for value in point)
            and -90 <= point[0] <= 90 and -180 <= point[1] <= 180 for point in polygon
        ):
            continue
        selected.append({"id": row["id"], "name": str(row.get("name") or row["id"]), "polygon": polygon})
        pasture_ids.add(row["id"])
    occupations: list[dict[str, Any]] = []
    for row in _rows(state.get("occupancies", []), "ocupações"):
        if row.get("groupId") in group_ids and row.get("pastureId") in pasture_ids:
            occupations.append({key: row.get(key) for key in ("id", "groupId", "pastureId", "start", "end")})
    assignments = [
        {key: row.get(key) for key in ("id", "animalId", "groupId", "start", "end")}
        for row in _rows(state.get("assignments", []), "lotações")
        if row.get("groupId") in group_ids and isinstance(row.get("animalId"), str)
    ]
    return {"pastures": selected, "occupancies": occupations, "assignments": assignments}


def _active(row, at):
    start, end = _date(row.get("start")), _date(row.get("end"))
    return start is not None and start <= at and (
        row.get("end") is None or end is not None and at < end
    )


def _days_in_pasture(assignment: dict[str, Any], occupancy: dict[str, Any], at: date) -> int | None:
    assignment_start, occupancy_start = _date(assignment.get("start")), _date(occupancy.get("start"))
    if not assignment_start or not occupancy_start:
        return None
    start = max(assignment_start, occupancy_start)
    assignment_end, occupancy_end = _date(assignment.get("end")), _date(occupancy.get("end"))
    ends = [end for end in (assignment_end, occupancy_end) if end is not None]
    end = min([at, *ends])
    if end < start:
        return None
    return (end - start).days


def pasture_context(
    cache: dict[str, Any],
    session: dict[str, Any],
    origins: dict[str, Any] | list[dict[str, Any]],
    animals: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Monta opções visuais e evidências de tempo por animal.

    ``origins`` aceita ``{group_id: pasture_id}`` ou linhas com
    ``groupId,pastureId,confirmed``. Só uma origem explicitamente confirmada
    entra no cálculo. Ambiguidade mantém a opção para revisão e não produz
    duração.
    """
    if not isinstance(session, dict):
        raise ValueError("sessão inválida")
    at = _date(session.get("date"))
    if not at:
        raise ValueError("sessão sem data operacional")
    if isinstance(origins, dict):
        origin_rows = [{"groupId": group_id, "pastureId": pasture_id, "confirmed": True}
                       for group_id, pasture_id in origins.items()]
    else:
        origin_rows = _rows(origins, "origens")
    pasture_by_id = {row["id"]: row for row in cache.get("pastures", [])}
    valid_origins: dict[str, str] = {}
    ambiguous: set[str] = set()
    for row in origin_rows:
        group_id, pasture_id = row.get("groupId", row.get("group_id")), row.get("pastureId", row.get("pasture_id"))
        if row.get("confirmed") is not True or not isinstance(group_id, str) or pasture_id not in pasture_by_id:
            continue
        if group_id in valid_origins and valid_origins[group_id] != pasture_id:
            ambiguous.add(group_id)
        else:
            valid_origins[group_id] = pasture_id
    valid_origins = {group_id: pasture_id for group_id, pasture_id in valid_origins.items() if group_id not in ambiguous}
    animal_by_id = {row["id"]: row for row in (cache.get("animals", []) if animals is None else animals)}
    active_assignments = {}
    for assignment in cache.get("assignments", []):
        if assignment["animalId"] in animal_by_id and _active(assignment, at):
            active_assignments.setdefault(assignment["animalId"], []).append(assignment)
    active_occupancies = [row for row in cache.get("occupancies", []) if _active(row, at)]
    by_group, by_pasture = {}, {}
    for row in active_occupancies:
        by_group.setdefault(row["groupId"], []).append(row)
        by_pasture.setdefault(row["pastureId"], []).append(row)
    suggested_origins = {
        group: rows[0]["pastureId"] for group, rows in by_group.items()
        if len(rows) == 1 and len(by_pasture[rows[0]["pastureId"]]) == 1
    }
    suggestions = []
    for group_id, pasture_id in valid_origins.items():
        if suggested_origins.get(group_id) != pasture_id:
            continue
        occupancy = by_group[group_id][0]
        for animal_id, assignments in active_assignments.items():
            if len(assignments) != 1 or assignments[0]["groupId"] != group_id:
                continue
            assignment = assignments[0]
            days = _days_in_pasture(assignment, occupancy, at)
            if days is None:
                continue
            animal = animal_by_id[animal_id]
            suggestions.append({"animalId": assignment["animalId"], "name": animal.get("name"),
                                "tag": animal.get("tag"), "groupId": group_id, "pastureId": pasture_id,
                                "days": days, "basis": "lotacao+ocupacao_confirmadas"})
    options = list(pasture_by_id.values())
    return {"pastures": options, "origins": valid_origins, "ambiguousGroups": sorted(ambiguous),
            "suggested_origins": suggested_origins, "suggestions": suggestions}
