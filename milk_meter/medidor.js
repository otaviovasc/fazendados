"use strict";

/* Janelas do medidor: conferir a leitura na foto, marcar a régua e cadastrar vaca. */
const MilkGauge = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const kgText = value => value.toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const parseKg = raw => /^\d{1,3}([.,]\d)?$/.test(raw.trim()) ? Number(raw.trim().replace(",", ".")) : null;
  const reasons = {
    camera_mexeu: "A câmera saiu do lugar. Digite o valor e marque a régua de novo depois.",
    sem_borda: "Não achei a linha do leite nesta foto.",
    fora_da_escala: "O leite está fora dos números marcados na régua.",
    frasco_pequeno: "O frasco está muito pequeno na imagem. Aproxime a câmera.",
    nao_parece_leite: "Não reconheci leite dentro do frasco.",
  };

  /* O que a pessoa pode fazer quando a imagem não chega. */
  const cameraHelp = {
    ligando: "Ligando a câmera…",
    sem_sinal: "A webcam não está enviando imagem. Tire o cabo USB, espere 5 segundos e coloque na mesma entrada. A imagem volta sozinha.",
    desconectada: "A webcam está desconectada. Coloque o cabo na mesma entrada USB, ou escolha a webcam de novo na etapa Câmeras.",
    sem_camera: "Escolha a webcam desta teteira na etapa Câmeras.",
    disco_cheio: "O notebook está sem espaço para guardar fotos.",
  };

  function el(tag, attributes = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) {
      if (key.startsWith("on")) node[key] = value; else if (value === true) node.setAttribute(key, ""); else if (value !== false && value != null) node.setAttribute(key, value);
    }
    node.append(...children.filter(child => child != null));
    return node;
  }
  function shape(tag, attributes) {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  }
  async function post(kind, payload) {
    try {
      const response = await fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, payload }) });
      const result = await response.json();
      return response.ok ? result : { error: result.detail ?? "Não deu certo. Tente de novo." };
    } catch {
      return { error: "O MilkMeter não respondeu. Tente de novo." };
    }
  }
  function open(title, className = "") {
    document.querySelector("dialog.gauge")?.close();
    const heading = el("h2", {}, title);
    const close = el("button", { type: "button", onclick: () => dialog.close() }, "Esc · Voltar");
    const body = el("div", { class: "gauge-body" });
    const dialog = el("dialog", { class: `gauge ${className}` }, el("header", { class: "gauge-head" }, heading, close), body);
    dialog.addEventListener("close", () => {
      const back = document.activeElement;
      dialog.remove();
      // Sem isto o campo volta com foco, mas sem cursor, e o teclado não escreve.
      if (back && back !== document.body) { back.blur(); back.focus({ preventScroll: true }); }
    });
    document.body.append(dialog);
    dialog.showModal();
    return { dialog, body, heading };
  }

  /* Foto em SVG: a altura vale 1000, a largura acompanha a proporção. */
  function photo(url, ready) {
    const svg = shape("svg", { class: "gauge-photo", role: "img", "aria-label": "Foto do frasco" });
    const image = shape("image", { x: 0, y: 0, height: 1000 }), layer = shape("g", {});
    svg.append(image, layer);
    const probe = new Image();
    probe.onload = () => {
      svg.aspect = probe.naturalWidth / probe.naturalHeight;
      image.setAttribute("width", 1000 * svg.aspect);
      image.setAttribute("href", url);
      svg.setAttribute("viewBox", `0 0 ${1000 * svg.aspect} 1000`);
      ready?.(svg, layer);
    };
    probe.onerror = () => svg.replaceWith(el("p", { class: "gauge-empty" }, "Sem foto da câmera."));
    probe.src = url;
    return svg;
  }
  function position(svg, event) {
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse());
    const width = 1000 * svg.aspect;
    return point.x < 0 || point.y < 0 || point.x > width || point.y > 1000 ? null : { x: point.x / width, y: point.y / 1000 };
  }
  function crop(svg, reading) {
    if (!reading?.table) return;
    const width = 1000 * svg.aspect, xs = [...reading.table.map(row => row[1]), reading.center[0]].map(x => x * width), ys = reading.table.map(row => row[2] * 1000);
    const tall = Math.max(...ys) - Math.min(...ys), left = Math.max(0, Math.min(...xs) - tall * .3), top = Math.max(0, Math.min(...ys) - tall * .1);
    svg.setAttribute("viewBox", `${left} ${top} ${Math.min(width - left, Math.max(...xs) - Math.min(...xs) + tall * .6)} ${Math.min(1000 - top, tall * 1.2)}`);
  }
  function drawLevel(svg, layer, reading, y) {
    layer.replaceChildren();
    if (!reading?.table || y == null) return;
    const width = 1000 * svg.aspect, center = reading.center[0] * width, slope = reading.tilt ?? 0;
    const ruler = reading.table[0][1] * width, reach = Math.abs(ruler - center) + 60;
    const line = extra => shape("line", { x1: center - reach, x2: center + reach, y1: y * 1000 - reach * slope, y2: y * 1000 + reach * slope, ...extra });
    layer.append(line({ class: "gauge-line-shadow" }), line({ class: "gauge-line" }));
  }
  /* Mesma conta do leitor: segue a linha do leite até a coluna de números. */
  function valueAt(svg, reading, y) {
    const width = 1000 * svg.aspect, center = reading.center[0] * width, slope = reading.tilt ?? 0;
    const gap = reading.table.map(([, x, tick]) => tick * 1000 - (y * 1000 + (x * width - center) * slope));
    const index = gap.findIndex((value, i) => i + 1 < gap.length && value <= 0 && gap[i + 1] > 0);
    if (index < 0) return null;
    const [above, below] = [reading.table[index][0], reading.table[index + 1][0]];
    return above + -gap[index] / (gap[index + 1] - gap[index]) * (below - above);
  }

  /* ---------- conferir a leitura ---------- */
  function confirm(cycle, animal, { scaled, done, mark } = {}) {
    const reading = cycle.reading?.unit === "kg" ? cycle.reading : null;
    const sure = reading?.status === "provisorio" && !reading.weak;
    const { dialog, body } = open(`Conferir leitura · Teteira ${cycle.station.slice(1)}`, "gauge-confirm");
    const input = el("input", { inputmode: "decimal", autocomplete: "off", maxlength: 5, "aria-label": "Leitura em kg", placeholder: "—" });
    if (cycle.reference != null) input.value = kgText(cycle.reference);
    else if (sure) input.value = kgText(reading.value);
    const hint = el("p", { class: "gauge-hint", role: "status" });
    hint.textContent = sure ? "Leitura feita pela câmera. Confira a linha amarela na foto."
      : reading?.status === "provisorio" ? `A linha está fraca nesta foto (talvez ${kgText(reading.value)} kg). Toque na altura do leite ou digite.`
      : reading ? `${reasons[reading.reason] ?? "Não consegui ler."} ${reading.table ? "Toque na altura do leite ou digite." : "Digite o que você vê no frasco."}`
      : scaled ? "Sem imagem da câmera neste momento. Digite o que você vê no frasco."
      : "A régua desta câmera ainda não foi marcada. Digite o que você vê no frasco.";
    const save = el("button", { type: "submit", class: "primary" }, "Enter · Confirmar");
    const form = el("form", { class: "gauge-form" },
      el("p", { class: "gauge-cow" }, animal ? [animal.name, animal.tag && `brinco ${animal.tag}`].filter(Boolean).join(" · ") : "Sem identificação"),
      el("label", { class: "gauge-value" }, input, el("span", {}, "kg")), hint, save,
      el("button", { type: "button", onclick: () => dialog.close() }, "Deixar para depois"),
      !scaled && mark ? el("button", { type: "button", onclick: () => { dialog.close(); mark(); } }, "Marcar a régua") : null);
    const picture = photo(`/foto.jpg?cycle=${encodeURIComponent(cycle.id)}`, (svg, layer) => {
      crop(svg, reading);
      drawLevel(svg, layer, reading, reading?.level);
      if (!reading?.table) return;
      svg.classList.add("gauge-touch");
      svg.onclick = event => {
        const point = position(svg, event);
        if (!point) return;
        const slope = (reading.tilt ?? 0) * (point.x - reading.center[0]) * svg.aspect;
        const value = valueAt(svg, reading, point.y - slope);
        if (value == null) { hint.textContent = "Fora dos números marcados na régua."; return; }
        drawLevel(svg, layer, reading, point.y - slope);
        input.value = kgText(value);
        hint.textContent = "Valor da altura que você tocou.";
        input.focus();
      };
    });
    form.onsubmit = async event => {
      event.preventDefault();
      const kg = parseKg(input.value);
      if (kg == null || kg > 100) { hint.textContent = "Digite um número de 0 a 100, como 12,5."; input.focus(); return; }
      save.disabled = true;
      const result = await post("reading", { cycle_id: cycle.id, station: cycle.station, kg });
      if (result.error) { save.disabled = false; hint.textContent = result.error; return; }
      dialog.close();
      done?.(kg);
    };
    body.append(picture, form);
    input.focus();
    input.select();
  }

  /* ---------- marcar a régua ---------- */
  function calibrate(station, rotation, done) {
    const { dialog, body } = open(`Marcar a régua · Teteira ${station.slice(1)}`, "gauge-mark");
    let live = null, renew = null;
    dialog.addEventListener("close", () => { clearInterval(live); clearInterval(renew); done?.(); });
    const aim = () => post("aim", { station });

    function framing() {
      aim(); clearInterval(renew); renew = setInterval(aim, 60000);
      const picture = el("img", { alt: "Imagem ao vivo da câmera", class: "gauge-live" });
      const status = el("p", { class: "gauge-hint", role: "status" }, "Ligando a câmera…");
      const use = el("button", { type: "button", class: "primary", disabled: true }, "Usar esta imagem");
      const refresh = () => { const next = new Image(); next.onload = () => { if (!picture.isConnected) return; picture.src = next.src; use.disabled = false; status.textContent = ""; }; next.onerror = () => { use.disabled = true; const camera = state.desk?.stations?.[station]?.camera; status.textContent = cameraHelp[camera] ?? cameraHelp.ligando; }; next.src = `/preview.png?station=${station}&rotation=${rotation}&t=${Date.now()}`; };
      clearInterval(live); live = setInterval(refresh, 1000); refresh();
      use.onclick = async () => {
        use.disabled = true;
        const result = await post("freeze", { station, rotation });
        if (result.error) { use.disabled = false; status.textContent = result.error; return; }
        clearInterval(live);
        marking();
      };
      body.replaceChildren(el("div", { class: "gauge-stage" }, picture), el("div", { class: "gauge-form" },
        el("h3", {}, "1 · Enquadre o frasco"),
        el("p", {}, "O frasco inteiro precisa aparecer, em pé, com os números legíveis. Quanto maior na imagem, melhor a leitura."),
        el("button", { type: "button", onclick: () => { rotation = (rotation + 90) % 360; use.disabled = true; refresh(); } }, "Girar imagem"), status, use));
    }

    function marking() {
      const rows = [40, 30, 20, 10, 5].map(kg => ({ kg, point: null }));
      const center = { point: null };
      let active = rows[0], trial = 0;
      const guide = el("p", { class: "gauge-guide", role: "status" }), result = el("p", { class: "gauge-hint", role: "status" });
      const list = el("div", { class: "gauge-rows" });
      const save = el("button", { type: "button", class: "primary", disabled: true }, "Está certo, salvar");
      const lens = shape("svg", { class: "gauge-lens", "aria-hidden": "true" });
      let layer, svg;
      const payload = () => ({ station, center: center.point, marks: rows.filter(row => row.point && Number.isFinite(row.kg)).map(row => ({ kg: row.kg, ...row.point })) });
      const choose = row => { active = row; render(); };
      const next = () => choose(active === center ? null : rows.slice(rows.indexOf(active) + 1).find(row => !row.point) ?? (center.point ? null : center));

      function render() {
        guide.textContent = active === center ? "Agora toque no meio do frasco, longe dos números."
          : active ? `Toque no traço do número ${active.kg}, na régua em kg.` : "Confira a linha amarela. Para corrigir uma marca, toque nela na lista.";
        list.replaceChildren(...rows.map(row => {
          const number = el("input", { inputmode: "numeric", maxlength: 4, value: row.kg, "aria-label": "Número da régua" });
          number.onfocus = () => { if (active !== row) { active = row; paint(); } };
          number.onchange = () => { const value = parseKg(number.value); if (value) row.kg = value; choose(row); check(); };
          return el("div", { class: "gauge-row", "data-active": String(active === row) }, number, el("span", {}, "kg"),
            el("button", { type: "button", onclick: () => choose(row) }, row.point ? "Marcado ✓" : "Marcar"),
            el("button", { type: "button", "aria-label": `Pular ${row.kg}`, onclick: () => { row.point = null; active = row; next(); check(); } }, "Pular"));
        }), el("div", { class: "gauge-row", "data-active": String(active === center) }, el("strong", {}, "Meio do frasco"),
          el("button", { type: "button", onclick: () => choose(center) }, center.point ? "Marcado ✓" : "Marcar")));
        paint();
      }
      function paint(reading) {
        if (!layer) return;
        const width = 1000 * svg.aspect;
        layer.replaceChildren();
        if (reading) drawLevel(svg, layer, reading, reading.level);
        for (const row of [...rows, center]) {
          if (!row.point) continue;
          const x = row.point.x * width, y = row.point.y * 1000;
          layer.append(shape("circle", { cx: x, cy: y, r: 5, class: "gauge-dot" }));
          if (row !== center) { const label = shape("text", { x: x + 12, y: y + 6, class: "gauge-label" }); label.textContent = row.kg; layer.append(label); }
        }
      }
      async function check() {
        const data = payload(), turn = ++trial;
        save.disabled = true;
        result.textContent = "";
        if (!data.center) return;
        if (data.marks.length < 3) { result.textContent = "Marque pelo menos três números."; return; }
        result.textContent = "Lendo…";
        const answer = await post("scale_try", data);
        if (turn !== trial) return;
        if (answer.error) { result.textContent = answer.error; return; }
        save.disabled = false;
        const reading = answer.reading;
        paint(reading);
        const seen = reading.status === "provisorio";
        result.textContent = seen ? `Li ${kgText(reading.value)} kg${reading.weak ? ", mas a linha está fraca" : ""}. É isso que você vê no frasco?`
          : `${reasons[reading.reason] ?? "Não consegui ler."} Se o frasco está vazio, pode salvar assim mesmo.`;
        result.classList.toggle("gauge-result", seen);
        save.textContent = seen ? "Está certo, salvar" : "Salvar a régua";
      }
      save.onclick = async () => {
        save.disabled = true;
        const answer = await post("scale_save", payload());
        if (answer.error) { save.disabled = false; result.textContent = answer.error; return; }
        dialog.close();
      };
      const url = `/congelada.jpg?station=${station}&t=${Date.now()}`;
      const picture = photo(url, (node, group) => {
        svg = node; layer = group;
        const target = shape("circle", { r: 4, class: "gauge-target" });
        lens.append(shape("image", { x: 0, y: 0, width: 1000 * svg.aspect, height: 1000, href: url }), target);
        svg.classList.add("gauge-touch");
        svg.onmousemove = event => {
          const point = position(svg, event);
          lens.classList.toggle("on", Boolean(point));
          if (!point) return;
          target.setAttribute("cx", point.x * 1000 * svg.aspect);
          target.setAttribute("cy", point.y * 1000);
          lens.setAttribute("viewBox", `${point.x * 1000 * svg.aspect - 45} ${point.y * 1000 - 45} 90 90`);
        };
        svg.onclick = event => {
          const point = position(svg, event);
          if (!point || !active) return;
          active.point = point;
          next();
          check();
        };
        paint();
      });
      body.replaceChildren(el("div", { class: "gauge-stage" }, picture, lens), el("div", { class: "gauge-form" },
        el("h3", {}, "2 · Mostre os números"), guide, list, result, save,
        el("button", { type: "button", onclick: framing }, "Tirar outra foto")));
      render();
    }
    framing();
  }

  /* ---------- vaca nova ---------- */
  function register(query, { cycleId, station, groups, preferred, done }) {
    const { dialog, body } = open("Cadastrar vaca", "gauge-small");
    const digits = /^\d+$/.test(query);
    const name = el("input", { maxlength: 60, autocomplete: "off", value: digits ? "" : query });
    const tag = el("input", { maxlength: 30, autocomplete: "off", inputmode: "numeric", value: digits ? query : "" });
    const group = el("select", {}, el("option", { value: "" }, "Sem lote por enquanto"), ...groups.map(row => el("option", { value: row.id, selected: row.id === preferred }, row.name ?? row.id)));
    const hint = el("p", { class: "gauge-hint", role: "status" }, "Funciona sem internet. O cadastro sobe para o Fazendados quando a conexão voltar.");
    const save = el("button", { type: "submit", class: "primary" }, "Enter · Cadastrar e usar nesta teteira");
    const form = el("form", { class: "gauge-form" }, el("label", {}, "Nome", name), el("label", {}, "Brinco", tag), el("label", {}, "Lote", group), hint, save);
    form.onsubmit = async event => {
      event.preventDefault();
      save.disabled = true;
      const result = await post("register_animal", { station, name: name.value, tag: tag.value, group_id: group.value || null, role: "operador", ...(cycleId ? { cycle_id: cycleId } : {}) });
      if (result.error) { save.disabled = false; hint.textContent = result.error; return; }
      dialog.close();
      done(result.animal_id, name.value.trim() || tag.value.trim());
    };
    body.append(form);
    (digits ? name : tag).focus();
  }

  return { confirm, calibrate, register, post, cameraHelp, isOpen: () => Boolean(document.querySelector("dialog.gauge")) };
})();
