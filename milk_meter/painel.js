"use strict";

const $ = id => document.getElementById(id);
const fold = value => (value ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
const label = { medindo: "Medindo", revisar: "Salvo · revisar", salvo: "Salvo", substituido: "Substituído" };
const roles = ["operador", "observador", "revisor"];
let state = {};
let selected = null;
let setupDirty = false;
let setupStamp = "";
let historyStamp = "";
let pastureStamp = "";
let pastureRole = "primeiro";
let previewAt = null;
let reviewClock = null;
let reviewPaused = false;
let busy = false;
let selectedStation = "T1";
let renderedPhase = null;
let liveSelection = null;
let cameraStamp = "";
let cameraDraft = null;
let recentStamp = "";
const activity = Object.fromEntries(roles.map(role => [role, { actions: 0, seconds: 0 }]));


function text(id, value) {
  $(id).textContent = value;
}

function option(value, caption) {
  const item = document.createElement("option");
  item.value = value;
  item.textContent = caption;
  return item;
}

function item(caption, buttonText, run) {
  const row = document.createElement("li");
  const body = document.createElement("span");
  body.textContent = caption;
  row.append(body);
  if (buttonText) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = buttonText;
    button.addEventListener("click", run);
    row.className = "row";
    row.append(button);
  }
  return row;
}

async function action(kind, payload = {}, status = "editorStatus") {
  try {
    const response = await fetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, payload: { role: $("role").value, station: selectedStation, ...payload } }),
    });
    const result = await response.json();
    if (!response.ok) {
      text(status, result.detail ?? "Edição local indisponível.");
      return null;
    }
    text(status, result.depois_do_ciclo ? "Troca de turno após o ciclo atual." : "Salvo no posto.");
    await refresh();
    return result;
  } catch {
    text(status, "Edição local indisponível.");
    return null;
  }
}

function accountTime() {
  if (!reviewClock) return;
  const now = performance.now();
  activity[reviewClock.role].seconds += (now - reviewClock.at) / 1000;
  reviewClock.at = now;
}

function trackReview() {
  accountTime();
  reviewClock = selected && !reviewPaused && !document.hidden
    ? { role: $("role").value, at: performance.now() } : null;
}

async function flushActivity(beacon = false) {
  accountTime();
  for (const role of roles) {
    const record = activity[role];
    if (!record.actions && !record.seconds) continue;
    const payload = { role, actions: Math.min(1000, record.actions), seconds: Math.min(3600, record.seconds) };
    record.actions -= payload.actions;
    record.seconds -= payload.seconds;
    const body = JSON.stringify({ kind: "activity", payload });
    if (beacon && navigator.sendBeacon("/api/action", new Blob([body], { type: "application/json" }))) continue;
    try {
      const response = await fetch("/api/action", {
        method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: beacon,
      });
      if (!response.ok) throw new Error();
    } catch {
      record.actions += payload.actions;
      record.seconds += payload.seconds;
    }
  }
}

function name(animalId) {
  const animal = state.animals?.find(row => row.id === animalId);
  return animal ? [animal.name, animal.tag].filter(Boolean).join(" · ") : (animalId ?? "Anônimo");
}

function animalCandidates(raw) {
  const query = fold(raw);
  if (!query) return [];
  const animals = state.animals ?? [];
  return animals.filter(animal => [animal.tag, animal.name, animal.id].some(value => fold(value).startsWith(query)))
    .slice(0, 8);
}

function registerSuggestion(container, raw, cycleId, statusId) {
  if (!state.live_catalog?.can_register || !raw) return;
  const row = document.createElement("li");
  row.className = "row";
  const message = document.createElement("span");
  message.textContent = `Nenhum candidato exato para “${raw}”.`;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = `Cadastrar ${raw} no Fazendados`;
  button.onclick = async () => {
    button.disabled = true;
    const result = await action("register_animal", { name: raw, ...(cycleId ? { cycle_id: cycleId } : {}) }, statusId);
    if (result) container.replaceChildren(); else button.disabled = false;
  };
  row.append(message, button);
  container.append(row);
}

function renderAnimalSuggestions(input, container, cycleId, statusId) {
  const raw = input.value.trim();
  container.replaceChildren();
  if (!raw) return;
  const candidates = animalCandidates(raw);
  container.replaceChildren(...candidates.map(animal => item(`${name(animal.id)} · brinco ${animal.tag ?? "—"}`, null, () => {})));
  if (candidates.length) return;
  registerSuggestion(container, raw, cycleId, statusId);
}

function cycles() {
  return [...(state.cycles ?? []), ...(state.previous_cycles ?? [])];
}

function choose(cycle) {
  selected = cycle?.id ?? null;
  $("animal").value = "";
  $("matches").replaceChildren();
  $("reference").value = cycle?.reference ?? "";
  $("unit").value = cycle?.unit ?? "";
  $("side").value = cycle?.side ?? state.position?.side ?? "";
  $("position").value = cycle?.position ?? state.position?.position ?? "";
  text("editorTarget", cycle ? `Editando ${cycle.id.slice(0, 8)} · ${name(cycle.animal_id)}` : "Escolha um ciclo para editar.");
  if (cycle?.station) selectedStation = cycle.station;
  reviewPaused = false;
  text("pauseReview", "Pausar cronômetro");
  trackReview();
}

function formatTime(value) {
  return new Intl.DateTimeFormat("pt-BR", {
    timeStyle: "medium", timeZone: state.session?.timezone ?? "America/Sao_Paulo",
  }).format(new Date(value));
}

function tick() {
  const start = state.milking?.opened_at ?? state.session?.started_at;
  const isReplay = state.session?.mode === "replay";
  const reference = state.milking?.closed_at ? Date.parse(state.milking.closed_at)
    : isReplay && state.last_frame_at && !state.milking?.opened_at ? Date.parse(state.last_frame_at) : Date.now();
  const age = start ? Math.max(0, Math.floor((reference - Date.parse(start)) / 1000)) : 0;
  const duration = `${Math.floor(age / 3600)}h ${Math.floor(age / 60) % 60}m ${age % 60}s`;
  text("clock", start
    ? `Início ${formatTime(start)} · ${isReplay ? "Replay" : "Agora"} ${formatTime(reference)} · ${duration}` : "");
  const lastFrame = currentStation()?.last_frame_at;
  const frameAge = lastFrame ? Math.max(0, Math.floor((Date.now() - Date.parse(lastFrame)) / 1000)) : null;
  const frame = isReplay ? "Quadros sintéticos" : frameAge === null ? "Aguardando quadro" : `Último quadro há ${frameAge}s`;
  const disk = state.free_mib === undefined ? "" : ` · ${state.free_mib} MiB livres`;
  text("cameraStatus", `${selectedStation} · ${frame}${disk}`);
}

let deskDate = "";
function renderDesk() {
  const desk = state.desk;
  if (!desk) return;
  const catalog = state.live_catalog ?? {};
  text("farmLabel", catalog.farm_name ?? "Captura local");
  document.body.classList.toggle("needs-login", !desk.ready);
  document.body.classList.toggle("signed-out", !desk.signed_in);
  $("catalogLogout").hidden = !desk.signed_in;
  $("catalogConnectForm").hidden = desk.signed_in;
  if (!desk.signed_in) $("catalogConnection").open = true;
  text("catalogSummary", desk.signed_in ? `Fazendados · ${catalog.connected ? "conectado" : "sem conexão agora"}`
    : desk.ready ? "Entre de novo no Fazendados para atualizar as vacas" : "Entre no Fazendados para começar");
  if (desk.failed_animals) text("catalogConnectStatus", `${desk.failed_animals} vaca(s) nova(s) não foram aceitas pelo Fazendados. Confira o cadastro.`);
  else if (desk.pending_animals) text("catalogConnectStatus", `${desk.pending_animals} vaca(s) nova(s) aguardando envio.`);
  if (!setupDirty && state.milking?.phase === "setup" && deskDate !== desk.today) {
    deskDate = desk.today;
    $("operationalDate").value = desk.today;
  }
  for (const station of ["T1", "T2", "T3"]) {
    const row = desk.stations?.[station], bound = state.camera_setup?.bindings?.[station] || row?.fixed;
    const mark = document.querySelector(`[data-camera-mark="${station}"]`);
    mark.hidden = !bound;
    mark.textContent = row?.scaled ? "Refazer régua" : "Marcar régua";
    mark.classList.toggle("primary", Boolean(bound) && !row?.scaled);
    if (bound && !cameraDraft) document.querySelector(`[data-camera-state="${station}"]`).textContent =
      ["desconectada", "sem_sinal"].includes(row?.camera) ? MilkGauge.cameraHelp[row.camera] : row?.scaled ? "Pronta · régua marcada" : "Falta marcar a régua para ler sozinho";
  }
}

function currentStation() {
  return state.stations?.find(station => station.station === selectedStation);
}

function readingText(reading) {
  return reading?.status === "provisorio" && Number.isFinite(reading.value)
    ? `≈ ${reading.value.toLocaleString("pt-BR")} ${reading.unit}` : "";
}

function render() {
  const session = state.session;
  $("demoBadge").hidden = !["demo", "replay"].includes(session?.mode);
  const shift = { manha: "Manhã", tarde: "Tarde", unica: "Único" };
  text("session", session ? `${session.date} · ${shift[session.shift] ?? "Turno em aberto"}` : "Aguardando sessão");
  tick();
  const line = state.line ?? {};
  $("top").classList.toggle("current", line.value === "cima");
  $("bottom").classList.toggle("current", line.value === "baixo");
  text("lineStatus", line.source === "prevista" ? "Linha prevista pela sequência de ciclos"
    : line.source === "informada" ? "Linha informada no posto" : "Linha incerta");
  const station = currentStation();
  const cycle = station?.active ?? station?.latest;
  $("cycleState").className = `state ${cycle?.state ?? ""}`;
  text("cycleState", readingText(station?.reading ?? cycle?.reading) || label[cycle?.state] || "Livre");
  text("liveAnimal", cycle ? name(cycle.animal_id) : "");
  const sync = { sombra: "Salvo no notebook", simulado: "Envio de teste salvo", rejeitado: "A publicação deste item foi rejeitada", retentar: "Aguardando nova tentativa", enviado: "Enviado ao Fazendados" };
  text("syncStatus", sync[cycle?.sync] ?? "● Captura no posto");
  const frameKey = `${selectedStation}:${station?.last_frame_at}`;
  if (station?.last_frame_at && frameKey !== previewAt && session?.mode !== "replay") {
    previewAt = frameKey;
    const url = `/preview.png?station=${encodeURIComponent(selectedStation)}&t=${encodeURIComponent(previewAt)}`;
    if (!$("legacyOperation")) $("preview").src = url;
    if (!$("cameraSetupPreview").closest("[data-stage]").hidden) $("cameraSetupPreview").src = url;
  } else if (!station?.last_frame_at) {
    $("preview").hidden = true;
    $("cameraSetupPreview").hidden = true;
  }
  const stamp = JSON.stringify([session, state.groups]);
  if (!setupDirty && stamp !== setupStamp) {
    setupStamp = stamp;
    for (const [id, perDay, key] of [["firstGroup", 2, "first_group_id"], ["secondGroup", 1, "second_group_id"]]) {
      const eligible = (state.groups ?? []).filter(group => group.milkingsPerDay === perDay);
      $(id).replaceChildren(option("", "Vínculo em aberto"),
        ...eligible.map(group => option(group.id, group.name ?? group.id)));
      $(id).value = session?.[key] ?? (!session?.plan && eligible.length === 1 ? eligible[0].id : "");
    }
    $("plan").value = session?.plan ?? "";
    $("shift").value = session?.shift ?? "";
    $("operationalDate").value = session?.date ?? "";
  }
  renderHistory();
  renderPastures();
  renderStations();
  renderCameraSetup();
  const catalog = state.live_catalog ?? {};
  $("catalogConnection").hidden = !catalog.can_connect;
  if (catalog.farm_name && (!state.desk || state.desk.signed_in)) text("catalogConnectStatus", `Conectado à Fazenda ${catalog.farm_name}.`);
  renderNetworkState();
  renderDesk();
  if (state.desk && !state.desk.ready) return;
  MilkOperation.render(state);
}

function renderStations() {
  const stations = state.stations ?? [
    { station: "T1", active: true, latest: state.active, mode: state.mode, last_frame_at: state.last_frame_at },
    { station: "T2", active: false, mode: "aguardando" },
    { station: "T3", active: false, mode: "aguardando" },
  ];
  for (const station of stations) {
    const card = document.querySelector(`[data-station="${station.station}"]`);
    if (!card) continue;
    card.classList.toggle("active", station.station === selectedStation);
    card.setAttribute("aria-pressed", String(station.station === selectedStation));
    const cycle = station.active ?? station.latest;
    card.dataset.reading = cycle?.state ?? "";
    const reading = station.reading ?? cycle?.reading;
    card.querySelector("[data-station-state]").textContent = readingText(reading) || "—";
    const fresh = station.last_frame_at && Date.now() - Date.parse(station.last_frame_at) < 4000;
    const connected = state.camera_setup?.bindings?.[station.station]?.connected;
    const detail = station.active ? `${fresh ? "Medindo" : "Ciclo aberto · sem quadros"} · ${name(cycle.animal_id)}`
      : cycle ? `Último ciclo salvo · ${name(cycle.animal_id)}` : fresh ? "Pronto"
        : connected ? "Aguardando câmera" : "Sem webcam ativa";
    card.querySelector("[data-station-detail]").textContent = detail;
    const tube = card.querySelector(".tube");
    if (tube) {
      const maximum = reading?.scale_max;
      tube.hidden = !Number.isFinite(maximum) || maximum <= 0 || !Number.isFinite(reading?.value);
      if (!tube.hidden) tube.style.setProperty("--level", `${Math.max(0, Math.min(100, reading.value * 100 / maximum))}%`);
    }
  }
  const recent = (state.cycles ?? []).filter(cycle => cycle.ended_at && cycle.state !== "substituido").slice(0, 3);
  const stamp = JSON.stringify(recent.map(cycle => [cycle.id, cycle.revision, cycle.reading]));
  if (stamp === recentStamp) return;
  recentStamp = stamp;
  const items = recent.map(cycle => {
    const reading = readingText(cycle.reading) || "sem referência";
    return item(`${cycle.station} · ${reading} · ${name(cycle.animal_id)}`);
  });
  $("recentCycles").replaceChildren(...(items.length ? items : [item("Aguardando a primeira drenagem.")]));
}

function cameraSetupData() {
  const setup = state.camera_setup ?? {};
  const devices = setup.devices ?? [];
  const bindings = { ...(setup.bindings ?? {}) };
  return { devices, bindings };
}

function renderCameraSetup(force = false) {
  const data = cameraSetupData();
  const stamp = JSON.stringify(data);
  if (!force && stamp === cameraStamp) return;
  cameraStamp = stamp;
  for (const station of ["T1", "T2", "T3"]) {
    const select = document.querySelector(`[data-camera-select="${station}"]`);
    if (!select) continue;
    const stored = data.bindings[station];
    const current = cameraDraft ? cameraDraft[station] : stored?.device_id;
    select.replaceChildren(option("", station === "T1" ? "Nenhuma webcam selecionada" : "Sem webcam neste posto"),
      ...data.devices.map(device => option(device.id, device.label)));
    if (current && !data.devices.some(device => device.id === current)) {
      select.append(option(current, stored?.label ? `${stored.label} · desconectada` : "Webcam indisponível"));
    }
    select.value = current ?? "";
    const status = document.querySelector(`[data-camera-state="${station}"]`);
    if (status) status.textContent = cameraDraft && current !== (stored?.device_id ?? null)
      ? "Alteração ainda não salva" : stored ? stored.connected ? "Vínculo salvo" : "Webcam desconectada"
      : data.devices.length ? "Medidor sem webcam" : "Nenhuma webcam disponível";
  }
}

function renderNetworkState() {
  const run = state.milking ?? {};
  const closed = run.phase === "closed";
  const net = closed ? run.end_network : run.start_network;
  const queue = run.sync_counts ?? {};
  const pending = (queue.sombra ?? 0) + (queue.retentar ?? 0) + (queue.enviando ?? 0);
  const labels = {
    online: [closed ? "Wi-Fi disponível no encerramento" : "Wi-Fi disponível na abertura",
      "A captura fica guardada no notebook."],
    offline: [closed ? "Sem Wi-Fi no encerramento" : "Sem Wi-Fi na abertura",
      "Tudo ficou guardado no notebook. O envio habilitado retoma quando o Wi-Fi voltar."],
    pendente: ["Conferindo Wi-Fi", "A captura permanece local."],
    desconhecido: ["Wi-Fi não identificado", "Tudo continua guardado no notebook."],
  };
  const [title, detail] = labels[net] ?? ["Captura local", "O Wi-Fi será conferido ao iniciar e encerrar."];
  $("networkTitle").textContent = title;
  $("networkText").textContent = ` ${detail}`;
  $("finishClose").hidden = closed;
  $("prepareNext").hidden = !closed;
  $("startMilking").disabled = closed || run.phase === "active";
  $("finishSync").hidden = !closed || !state.sync_configured;
  text("finishSummary", `${pending} na fila local · ${queue.enviado ?? 0} enviados · ${queue.rejeitado ?? 0} rejeitados. ${state.sync_configured ? "Só registros elegíveis seguem para o Fazendados." : "Envio ao Fazendados em modo sombra."}`);
}

function showStage(stage) {
  const target = stage === "pasture" ? "pasture" : stage;
  document.querySelectorAll("[data-stage]").forEach(section => {
    section.hidden = section.dataset.stage !== target;
  });
  document.querySelectorAll("[data-stage-button]").forEach(button => {
    button.setAttribute("aria-current", button.dataset.stageButton === target ? "step" : "false");
  });
  if (stage === "pasture") renderPastures(true);
  if (stage === "cameras") {
    $("photoBench").hidden = !state.photo_demo;
    if (state.photo_demo && !$("photoDemo").getAttribute("src")) {
      $("photoDemo").src = "/foto-demo.jpg";
      const result = state.photo_demo.result;
      text("photoAuto", readingText(result) || "A leitura automática ficou em aberto. A espuma e o líquido formam bordas próximas.");
    }
  }
  if (stage === "milking") refresh();
}

function renderHistory() {
  const records = cycles().filter(cycle => cycle.state !== "substituido");
  const hints = state.lot_hints ?? [];
  const counts = state.counts ?? {};
  const metrics = roles.map(role => {
    const totals = state.metrics?.[role];
    return `${role} ${totals?.actions ?? 0} ações / ${Math.round(totals?.seconds ?? 0)} s`;
  });
  text("metrics", `${counts.revisar ?? 0} pendentes nesta sessão · ${metrics.join(" · ")}`);
  const stamp = JSON.stringify([records.map(cycle => [cycle.id, cycle.revision, cycle.state, cycle.sync]), hints]);
  if (stamp === historyStamp) return;
  historyStamp = stamp;
  const priority = cycle => cycle.sync === "rejeitado" ? 0 : cycle.state === "revisar" && cycle.review !== "adiado" ? 1 : 2;
  records.sort((first, second) => priority(first) - priority(second));
  $("history").replaceChildren(...records.map(cycle => {
    const ref = cycle.reference === null ? "Sem referência" : `${cycle.reference} ${cycle.unit ?? ""}`;
    return item(`${formatTime(cycle.started_at)} · ${name(cycle.animal_id)} · ${ref} · ${label[cycle.state]}`,
      "Selecionar", () => choose(cycle));
  }));
  $("hints").replaceChildren(...hints.map(hint => item(
    `${name(hint.animal_id)} · ${hint.state === "aceito_sombra" ? "Primeiro lote aceito em sombra" : "Vínculo de manhã e à tarde"}`,
    hint.state === "sugerido" ? "Aceitar em sombra" : null, () => action("lot_accept", { animal_id: hint.animal_id }),
  )));
}

async function refresh() {
  if (busy) return;
  busy = true;
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) return;
    state = await response.json();
    render();
    const phase = state.milking?.phase ?? "setup";
    if (phase !== renderedPhase) {
      const first = renderedPhase === null;
      renderedPhase = phase;
      if (first && phase === "closed" && state.desk) {
        await MilkGauge.post("milking_prepare", {});
        renderedPhase = null;
        setTimeout(refresh);
        return;
      }
      showStage(phase === "active" ? "milking" : phase === "closed" ? "finish" : "setup");
    }
  } catch {
    text("syncStatus", "Painel local sem atualização.");
  } finally {
    busy = false;
  }
}

function identify() {
  if (!selected) return;
  const raw = $("animal").value.trim();
  if (!raw) return;
  const animals = state.animals ?? [];
  const exact = animals.filter(animal => animal.id === raw || animal.tag === raw);
  const matches = exact.length ? exact : animals.filter(animal => fold(animal.name) === fold(raw));
  $("matches").replaceChildren();
  if (matches.length === 1) {
    action("identify", { cycle_id: selected, animal_id: matches[0].id });
  } else {
    const target = selected;
    text("editorStatus", matches.length ? "Selecione o Animal pelo brinco." : "Animal indisponível no cache.");
    $("matches").replaceChildren(...matches.map(animal => item(name(animal.id), "Usar este Animal", () => {
      if (selected !== target) return;
      action("identify", { cycle_id: target, animal_id: animal.id });
      $("matches").replaceChildren();
    })));
    if (!matches.length) registerSuggestion($("matches"), raw, target, "editorStatus");
  }
}

function submitPosition() {
  action("position", { cycle_id: selected, station: selectedStation, side: $("side").value || null,
    position: $("position").value ? Number($("position").value) : null });
}

$("setup").addEventListener("input", () => { setupDirty = true; });
$("setup").addEventListener("submit", async event => {
  event.preventDefault();
  const result = await action("session_context", {
    plan: $("plan").value || null, shift: $("shift").value || null,
    operational_date: $("operationalDate").value || null,
    first_group_id: $("firstGroup").value || null, second_group_id: $("secondGroup").value || null,
  }, "setupStatus");
  if (result) {
    setupDirty = false;
    showStage("pasture");
  }
});
$("preview").onload = () => { $("preview").hidden = false; };
$("preview").onerror = () => { $("preview").hidden = true; };
$("cameraSetupPreview").onload = () => { $("cameraSetupPreview").hidden = false; };
$("cameraSetupPreview").onerror = () => { $("cameraSetupPreview").hidden = true; };
$("live").onclick = () => selectLive(selectedStation, true);
$("manualTop").onclick = () => action("line", { value: "cima" }, "liveStatus");
$("manualBottom").onclick = () => action("line", { value: "baixo" }, "liveStatus");
$("role").onchange = trackReview;
$("pauseReview").onclick = () => {
  reviewPaused = !reviewPaused;
  trackReview();
  text("pauseReview", reviewPaused ? "Retomar cronômetro" : "Pausar cronômetro");
};
$("identityForm").onsubmit = event => { event.preventDefault(); identify(); };
 $("animal").addEventListener("input", () => renderAnimalSuggestions($("animal"), $("matches"), selected, "editorStatus"));
$("positionForm").onsubmit = event => { event.preventDefault(); submitPosition(); };
$("referenceForm").onsubmit = event => {
  event.preventDefault();
  if (!selected) return;
  const value = $("reference").value.trim().replace(",", ".");
  if (value && !/^\d+(\.\d+)?$/.test(value)) {
    text("editorStatus", "Referência inválida. O valor anterior continua salvo.");
    return;
  }
  action("reference", { cycle_id: selected, reference: value ? Number(value) : null, unit: $("unit").value || null });
};
for (const kind of ["accept", "skip", "undo"]) {
  $(kind).onclick = () => { if (selected) action(kind, { cycle_id: selected }); };
}
document.addEventListener("keydown", event => {
  if (MilkGauge.isOpen()) return;
  if (event.key !== "Tab" && event.key !== "Shift" && event.key !== "Control" && event.key !== "Alt") {
    activity[$("role").value].actions++;
  }
  const shortcuts = {
    F1: () => selectLive("T1", true),
    F2: () => selectLive("T2", true),
    F3: () => selectLive("T3", true),
    F4: () => $("side").focus(),
    F6: () => { showStage("review"); if (!selected) choose(currentStation()?.active ?? currentStation()?.latest); $("reference").focus(); },
    Escape: () => { choose(null); document.activeElement.blur(); },
  };
  if (shortcuts[event.key]) {
    event.preventDefault();
    shortcuts[event.key]();
  } else if (event.ctrlKey && event.key === "Enter") {
    event.preventDefault();
    action("contingency", { station: selectedStation }, "liveStatus");
  } else if (event.ctrlKey && event.key.toLowerCase() === "z" && selected) {
    event.preventDefault();
    action("undo", { cycle_id: selected });
  }
});
document.addEventListener("click", event => {
  if (event.detail) activity[$("role").value].actions++;
});
document.addEventListener("visibilitychange", trackReview);
window.addEventListener("pagehide", () => flushActivity(true));
setInterval(tick, 1000);
setInterval(refresh, 500);
setInterval(flushActivity, 10000);
refresh();

function svg(name, attributes) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  return element;
}

function renderPastures(force = false) {
  const data = state.pasture;
  if (!data) return;
  const stamp = JSON.stringify([data, state.session?.first_group_id, state.session?.second_group_id, pastureRole]);
  if (!force && stamp === pastureStamp) return;
  pastureStamp = stamp;
  $("pasturePanel").hidden = false;
  $("pastureFirst").setAttribute("aria-pressed", String(pastureRole === "primeiro"));
  $("pastureSecond").setAttribute("aria-pressed", String(pastureRole === "segundo"));
  const options = data.pastures ?? [];
  const groupId = pastureRole === "primeiro" ? state.session?.first_group_id : state.session?.second_group_id;
  const confirmed = data.confirmed.find(row => row.slot === pastureRole);
  const suggested = data.suggested_origins[groupId];
  const pastureName = id => options.find(row => row.id === id)?.name ?? "Em aberto";
  $("pastureChoice").replaceChildren(option("", "Deixar origem em aberto"),
    ...options.map(row => option(row.id, row.name)));
  $("pastureChoice").value = confirmed?.pasture_id ?? suggested ?? "";
  const summary = ["primeiro", "segundo"].map(slot => {
    const row = data.confirmed.find(entry => entry.slot === slot);
    return `${slot === "primeiro" ? "Primeiro lote" : "Segundo lote"} · ${pastureName(row?.pasture_id)}`;
  });
  text("originSummary", options.length
    ? `${summary.join(" / ")}${!confirmed && suggested ? ` · Sugestão do mapa: ${pastureName(suggested)}` : ""}`
    : "Pastos indisponíveis no cache local.");
  const completed = ["primeiro", "segundo"].filter(slot => data.confirmed.some(row => row.slot === slot && row.pasture_id)).length;
  text("originProgress", `${completed}/2 origens registradas · ${completed === 2 ? "Pronto para continuar" : "Você pode continuar sem bloquear a captura; complete depois se necessário."}`);
  $("pastureMap").hidden = options.length === 0;
  drawPastureMap(options);
  $("pastureTimes").replaceChildren(...data.suggestions.map(row => item(
    `${name(row.animalId)} · ${row.days} dias no histórico local · ${pastureName(row.pastureId)}`,
  )));
}

function drawPastureMap(pastures) {
  const field = $("pastureChoice");
  const data = state.pasture ?? {};
  window.MilkPastureBoard.draw($("pastureMap"), {
    pastures, fullExtent: $("mapExtent").getAttribute("aria-pressed")==="true", boundary: data.boundary, occupancy: data.occupancy, selected: field.value,
    onSelect: id => {
      field.value = id;
      savePasture(id);
      drawPastureMap(pastures);
      $("pastureMap").querySelector(`[data-pasture-id="${CSS.escape(id)}"]`)?.focus({preventScroll:true});
    }
  });
}

$("mapExtent").onclick = () => {
  const button = $("mapExtent");
  const full = button.getAttribute("aria-pressed") !== "true";
  button.setAttribute("aria-pressed", String(full));
  button.textContent = full ? "Aproximar pastos" : "Ver fazenda inteira";
  drawPastureMap(state.pasture?.pastures ?? []);
};
$("pastureFirst").onclick = () => { pastureRole = "primeiro"; renderPastures(true); };
$("pastureSecond").onclick = () => { pastureRole = "segundo"; renderPastures(true); };
let pastureWrites = Promise.resolve();
function savePasture(id) {
  const slot = pastureRole;
  pastureWrites = pastureWrites.then(async () => {
    const result = await action("pasture_origin", {slot, pasture_id: id || null}, "pastureStatus");
    if (!result) renderPastures(true);
  });
}
$("pastureChoice").onchange = () => {
  savePasture($("pastureChoice").value);
  drawPastureMap(state.pasture?.pastures ?? []);
};

document.querySelectorAll("[data-stage-button]").forEach(button => {
  button.addEventListener("click", () => showStage(button.dataset.stageButton));
});
document.querySelectorAll("[data-next]").forEach(button => {
  button.addEventListener("click", () => showStage(button.dataset.next));
});
$("finishSync").onclick = () => action("milking_send", {}, "finishStatus");
$("finishClose").onclick = () => action("milking_end", {}, "finishStatus");
$("prepareNext").onclick = () => action("milking_prepare", {}, "finishStatus");
$("startMilking").onclick = async () => {
  if (state.milking?.phase !== "setup") return;
  if (cameraDraft && !(await saveCameraSetup())) return;
  const result = await action("milking_start", {}, "setupStatus");
  if (result) showStage("milking");
};

function pinStation(station) {
  selectedStation = station;
  liveSelection = currentStation()?.active?.id ?? null;
  $("liveAnimalInput").value = "";
  $("liveMatches").replaceChildren();
  text("liveTarget", liveSelection ? `${station} · ${liveSelection.slice(0, 8)}` : `${station} · sem ciclo em andamento`);
  render();
}

function selectLive(station, edit = false) {
  showStage("milking");
  pinStation(station);
  if (edit) {
    $("liveLink").open = true;
    $("liveAnimalInput").focus();
  }
}

document.querySelectorAll("[data-station]").forEach(card =>
  card.addEventListener("click", () => selectLive(card.dataset.station)));
document.querySelectorAll("[data-camera-select]").forEach(select => {
  select.addEventListener("change", () => {
    cameraDraft = Object.fromEntries(["T1", "T2", "T3"].map(station => [
      station, document.querySelector(`[data-camera-select="${station}"]`)?.value || null,
    ]));
    text("cameraSetupStatus", "Alterações ainda não salvas.");
  });
});
document.querySelectorAll("[data-camera-mark]").forEach(button => {
  button.addEventListener("click", () => {
    const station = button.dataset.cameraMark;
    MilkGauge.calibrate(station, state.desk?.stations?.[station]?.rotation ?? 0, refresh);
  });
});
$("catalogLogout").onclick = () => action("logout", {}, "catalogConnectStatus");
document.querySelectorAll("[data-camera-test]").forEach(button => {
  button.addEventListener("click", () => {
    selectedStation = button.dataset.cameraTest;
    if (state.desk) action("aim", { station: selectedStation }, "cameraSetupStatus");
    const preview = $("cameraSetupPreview");
    preview.src = `/preview.png?station=${encodeURIComponent(selectedStation)}&t=${Date.now()}`;
    preview.hidden = false;
    preview.scrollIntoView({ block: "nearest" });
    text("cameraSetupStatus", state.desk ? "A imagem aparece aqui embaixo em alguns segundos." : `${selectedStation}: prévia solicitada. A captura continua em processo único.`);
  });
});
async function saveCameraSetup() {
  if (!cameraDraft) return true;
  const result = await action("camera_bindings", { bindings: cameraDraft }, "cameraSetupStatus");
  if (!result) return false;
  cameraDraft = null;
  text("cameraSetupStatus", "Vínculos guardados neste notebook.");
  renderCameraSetup(true);
  return true;
}
$("saveCameraBindings").onclick = saveCameraSetup;

$("liveAnimalInput").addEventListener("focus", () => {
  if (!liveSelection && !($("liveAnimalInput").value)) pinStation(selectedStation);
});
 $("liveAnimalInput").addEventListener("input", () => renderAnimalSuggestions($("liveAnimalInput"), $("liveMatches"), liveSelection, "liveStatus"));

$("liveIdentity").onsubmit = async event => {
  event.preventDefault();
  const target = liveSelection;
  const raw = $("liveAnimalInput").value.trim();
  if (!target || !raw) return;
  const animals = state.animals ?? [];
  const exact = animals.filter(animal => animal.id === raw || animal.tag === raw);
  const matches = exact.length ? exact : animals.filter(animal => fold(animal.name) === fold(raw));
  const link = async animal => {
    if (liveSelection !== target) return;
    const result = await action("identify", { cycle_id: target, animal_id: animal.id, role: "operador" }, "liveStatus");
    if (result && liveSelection === target) pinStation(selectedStation);
  };
  if (matches.length === 1) await link(matches[0]);
  else {
    text("liveStatus", matches.length ? "Escolha o Animal pelo brinco." : "Animal indisponível no cache.");
    $("liveMatches").replaceChildren(...matches.map(animal => item(name(animal.id), "Vincular", () => link(animal))));
    if (!matches.length) registerSuggestion($("liveMatches"), raw, target, "liveStatus");
  }
};

$("catalogConnectForm").onsubmit = async event => {
  event.preventDefault();
  const user = $("catalogUser").value.trim();
  const password = $("catalogPassword").value;
  if (!user || !password) return;
  text("catalogConnectStatus", "Conectando ao Fazendados…");
  const result = await action("connect_catalog", { username: user, password }, "catalogConnectStatus");
  $("catalogPassword").value = "";
  if (result && state.desk) $("catalogConnection").open = false;
  if (result) text("catalogConnectStatus", state.desk ? "Conectado. Não precisa entrar de novo neste notebook." : "Conexão solicitada. A Fazenda será exibida quando o serviço confirmar.");
};

function photoCursor(y) {
  const photo = state.photo_demo;
  const anchors = photo?.calibration?.anchors ?? [];
  if (!anchors.length || !Number.isFinite(y)) return;
  $("photoMark").hidden = false;
  $("photoMark").style.top = `${100 * y / photo.height}%`;
  const index = anchors.findIndex(([position], index) => index > 0 && y <= position && y >= anchors[index - 1][0]);
  if (index < 1) {
    text("photoReading", "Cursor fora da escala de demonstração.");
    return;
  }
  const [a, lower] = anchors[index - 1], [b, upper] = anchors[index];
  const value = lower + (y - a) / (b - a) * (upper - lower);
  text("photoReading", `≈ ${value.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} kg · cursor de bancada`);
}

$("photoDemo").addEventListener("click", event => {
  if (!state.photo_demo) return;
  const rect = $("photoDemo").getBoundingClientRect();
  const y = Math.round((event.clientY - rect.top) / rect.height * state.photo_demo.height);
  $("photoCursor").value = y;
  photoCursor(y);
});
$("photoCursor").oninput = event => photoCursor(Number(event.target.value));
showStage("setup");
