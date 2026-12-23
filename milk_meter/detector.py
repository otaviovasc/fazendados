"""Segmentação a 5 Hz por sinal de ocupação. Ocupação não representa volume."""
from datetime import datetime
from statistics import median

EMPTY = 0.15
RISE = 0.30
PERSISTENCE = 3

def elapsed(start, end):
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()

class Detector:
    def __init__(self, store):
        self.store = store

    def recover(self, at):
        with self.store.transaction():
            state = self.store.state()
            if state.get("cycle_id"):
                self.store.close_cycle(state["cycle_id"], state.get("last_at") or at,
                                       reason="interrompido", evidence=state.get("evidence", []), saved_at=at)
                self.store.open_gap(state.get("last_at") or at, "reinicio")
                state.update(cycle_id=None, needs_empty=True)
            state.update(rise=[], fall=[], previous=None, recent=[], evidence=[], tail=[], stable=[],
                         station_state="ocioso", frame_status="reiniciado")
            self.store.save_state(state)

    def gap(self, at, reason, evidence=None):
        with self.store.transaction():
            state = self.store.state()
            self._gap(state, at, reason, evidence)
            self.store.save_state(state)

    def _gap(self, state, at, reason, evidence):
        self.store.open_gap(at, reason, evidence)
        state.update(rise=[], fall=[], previous=None, stable=[], last_at=at,
                     frame_status="gap", station_state="finalizando" if state.get("cycle_id") else "ocioso")
        cycle_id = state.get("cycle_id")
        if cycle_id:
            cycle = self.store.cycle(cycle_id)
            if reason not in cycle["reasons"]:
                self.store.update_cycle(cycle, reasons=[*cycle["reasons"], reason])

    def finish(self, at):
        with self.store.transaction():
            state = self.store.state()
            if state.get("cycle_id"):
                self._close(state, at, "interrompido")
                state["needs_empty"] = True
            self.store.save_state(state)

    def mode(self, at, mode):
        if mode not in ("captura", "pausa", "lavagem"):
            raise ValueError("Modo local inválido.")
        with self.store.transaction():
            state = self.store.state()
            if mode != state.get("mode", "captura"):
                if state.get("cycle_id"):
                    self._close(state, at, "sessao_interrompida")
                state.update(mode=mode, rise=[], fall=[], previous=None, stable=[], recent=[], needs_empty=True)
                state["station_state"] = "ocioso"
                self.store.event("modo_posto", at, {"modo": mode})
                self.store.save_state(state)

    def sample(self, at, level, *, evidence=None, reason=None, reading=None):
        if level is not None and not 0 <= level <= 1:
            raise ValueError("Sinal de ocupação fora do intervalo.")
        with self.store.transaction():
            if self.store.is_closed():
                return
            state = self.store.state()
            shared = self.store.state("T1")
            if shared.get("next_context") and not self.store.any_active() and level is not None and level <= EMPTY:
                previous = self.store.session()
                context = shared.pop("next_context")
                self.store.save_state(shared, "T1")
                self.store.apply_next_context(previous, context, at)
                state = {key: state[key] for key in ("recent", "tail") if key in state}
            if evidence is not None or level is not None:
                state["last_frame_at"] = at
                state["frame_status"] = "ok" if level is not None else "sem_imagem"
            if level is not None:
                state["level"] = level
            previous = state.get("last_at")
            if previous and elapsed(previous, at) > 0.8:
                self._gap(state, previous, "intervalo_sem_sinal", None)
            if level is None:
                self._gap(state, at, reason or "sem_imagem", evidence)
                state["reading"] = reading if evidence is not None else None
            else:
                self.store.close_gaps(at)
                demo_litre = (self.store.session() or {}).get("mode") == "demo" and reading \
                    and reading.get("status") == "provisorio" and reading.get("unit") == "L"
                previous_level = state.get("previous")
                descending = state.get("cycle_id") and previous_level is not None and previous_level - level >= 0.07
                if descending and state.get("drain_readings") is None:
                    state["drain_readings"] = state.get("readings", []).copy()
                    plateau = [sample[1] for sample in state.get("stable", []) if elapsed(sample[0], at) <= 3]
                    state["drain_has_plateau"] = len(plateau) >= 5 and max(plateau) - min(plateau) <= 0.06
                if state.get("drain_readings") is not None:
                    # Show the last reading while the vessel empties.
                    if previous_level is not None and level - previous_level >= 0.08:
                        state["drain_readings"] = None
                        state["readings"] = []
                if state.get("drain_readings") is None and level > EMPTY and (
                    reading and reading.get("status") == "provisorio" and reading.get("unit") == "kg" or demo_litre
                ):
                    state["reading"] = reading
                    state["readings"] = [r for r in state.get("readings", []) if elapsed(r["at"], at) <= 3]
                    state["readings"].append({"at": at, **reading})
                elif state.get("drain_readings") is None and level > EMPTY:
                    state["reading"] = reading
                    state["readings"] = []
                self._observe(state, at, level, evidence)
            state["last_at"] = at
            self.store.save_state(state)

    def _observe(self, state, at, level, evidence):
        if evidence:
            point = {"at": at, **evidence}
            recent = [p for p in state.get("recent", []) if elapsed(p["at"], at) <= 10]
            state["recent"] = [*recent[-49:], point]
            self._tail(state, at, point)
        if state.get("mode", "captura") != "captura":
            return
        if state.get("needs_empty"):
            self._wait_for_empty(state, at, level)
            return
        cycle_id = state.get("cycle_id")
        if cycle_id:
            self._during_cycle(state, at, level, evidence, cycle_id)
        else:
            self._look_for_rise(state, at, level)
        state["previous"] = level

    def _wait_for_empty(self, state, at, level):
        empty = [*state.get("fall", []), at] if level <= EMPTY else []
        state["fall"] = empty
        if len(empty) >= PERSISTENCE:
            state.update(needs_empty=False, fall=[], previous=level)

    def _look_for_rise(self, state, at, level):
        rise = [*state.get("rise", []), at] if level >= RISE else []
        state["rise"] = rise
        if len(rise) >= PERSISTENCE:
            self._open(state, rise[0], at)

    def _open(self, state, started, at, *, reasons=()):
        evidence = state.get("recent", []).copy()
        cycle_id = self.store.new_cycle(started, reasons=reasons, evidence=evidence, applied_at=at)
        state.pop("position", None)
        state.update(cycle_id=cycle_id, rise=[], fall=[], stable=[], evidence=evidence, partial=False, readings=[], drain_readings=None,
                     station_state="medindo", finalizing_since=None)

    def _during_cycle(self, state, at, level, evidence, cycle_id):
        previous = state.get("previous")
        fall = state.get("fall", [])
        if level >= RISE and fall:
            self._close(state, fall[0], "limite_ambiguo", saved_at=at)
            self._open(state, at, at, reasons=("segmento_provisorio",))
            return
        if level <= EMPTY:
            if not fall:
                state["station_state"] = "finalizando"
                state["finalizing_since"] = at
                stable = state.get("stable", [])
                recent = [entry[1] for entry in stable if elapsed(entry[0], at) <= 3]
                state["has_plateau"] = (
                    state.get("drain_has_plateau", False) if state.get("drain_readings") is not None
                    else len(recent) >= 5 and max(recent) - min(recent) <= 0.06
                )
                if evidence:
                    state.setdefault("evidence", []).append({"at": at, **evidence})
            state["fall"] = [*fall, at]
            if len(state["fall"]) >= PERSISTENCE:
                reason = None if state.get("has_plateau") else "sem_plato"
                self._close(state, state["fall"][0], reason, saved_at=at)
            return
        state["fall"] = []
        state["station_state"] = "medindo"
        if previous is not None and level > EMPTY and previous - level >= 0.24:
            if not state.get("partial"):
                cycle = self.store.cycle(cycle_id)
                self.store.update_cycle(cycle, reasons=[*cycle["reasons"], "drenagem_parcial"])
            state["partial"] = True
            self.store.event("drenagem_parcial", at, {"evidencia": evidence}, cycle_id)
            state["stable"] = []
        state["stable"] = [item for item in state.get("stable", []) if elapsed(item[0], at) <= 3] + [[at, level]]

    def _close(self, state, at, reason, saved_at=None):
        cycle_id = state["cycle_id"]
        evidence = list({p["at"]: p for p in [*state.get("evidence", []), *state.get("recent", [])]}.values())
        window = state.get("drain_readings")
        if window is None:
            window = state.get("readings", [])
        readings = [item for item in window if 0 <= elapsed(item["at"], at) <= 3]
        values = [item["value"] for item in readings]
        if not reason and len(values) >= 3 and max(values) - min(values) <= 0.5:
            candidate = {key: readings[-1][key] for key in ("unit", "status", "calibration_status", "scale_max") if key in readings[-1]}
            candidate.update(value=round(median(values), 1), samples=len(values))
            self.store.update_cycle(self.store.cycle(cycle_id), reading=candidate)
        self.store.close_cycle(cycle_id, at, reason=reason, evidence=evidence, saved_at=saved_at)
        state.setdefault("tail", []).append({"id": cycle_id, "at": at, "evidence": evidence})
        state.update(cycle_id=None, fall=[], stable=[], evidence=[], reading=None, readings=[], drain_readings=None,
                     station_state="ocioso", finalizing_since=None, frame_status="ok")

    def _tail(self, state, at, point):
        tails = []
        for tail in state.get("tail", []):
            if elapsed(tail["at"], at) > 5:
                continue
            if not tail["evidence"] or tail["evidence"][-1]["at"] != at:
                tail["evidence"].append(point)
                self.store.update_cycle(self.store.cycle(tail["id"]), evidence=tail["evidence"])
            tails.append(tail)
        state["tail"] = tails
