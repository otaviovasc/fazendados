"""Fixture sintética por caso, sem mídia ou cadastro real."""
CASES = (
    "normal", "espuma_alta", "sem_nome", "homonimos", "troca_corrigida",
    "vaga_2_vazia", "drenagem_parcial", "camera_desconectada", "reinicio", "rede_ausente",
)

def catalog(farm_id):
    return {"authenticated": True, "state": {
        "farm": {"id": farm_id},
        "animals": [
            {"id": "a-demo-01", "name": "Íris", "tag": "001", "status": "ativo"},
            {"id": "a-demo-02", "name": "Iris", "tag": "002", "status": "ativo"},
            {"id": "a-demo-03", "name": "Fictícia", "status": "arquivado"},
        ],
        "groups": [
            {"id": "lote-demo", "name": "Lote sintético 2", "milkingsPerDay": 1},
            {"id": "lote-demo-1", "name": "Lote sintético 1", "milkingsPerDay": 2},
        ],
        "sessions": [{"id": "controle-demo", "date": "2026-01-15", "groupId": "lote-demo",
                      "status": "em_andamento", "shift": "unica"}],
        "pastures": [
            {"id": "p-demo-1", "farmId": farm_id, "name": "Pasto fictício Norte",
             "polygon": [[-1, -1], [-1, -0.9], [-1.06, -0.9], [-1.05, -1]]},
            {"id": "p-demo-2", "farmId": farm_id, "name": "Pasto fictício Sul",
             "polygon": [[-1.08, -0.99], [-1.08, -0.9], [-1.16, -0.92], [-1.14, -1]]},
        ],
        "occupancies": [{"id": "ocupacao-demo", "groupId": "lote-demo-1", "pastureId": "p-demo-1",
                         "start": "2026-01-04", "end": None}],
        "assignments": [{"id": "lotacao-demo", "animalId": "a-demo-01", "groupId": "lote-demo-1",
                         "start": "2026-01-07", "end": None}],
    }}

def samples(case):
    lead = [0.01] * (10 if case == "vaga_2_vazia" else 4)
    body = {
        "espuma_alta": [0.32, 0.54, 0.71, 0.57, 0.83, 0.65, 0.89],
        "drenagem_parcial": [0.70] * 5 + [0.29, 0.31, 0.46] + [0.70] * 8,
        "camera_desconectada": [0.67] * 7 + [None] * 8 + [0.67] * 5,
    }.get(case, [0.62] * 9)
    return lead + body + [0.01] * 5
