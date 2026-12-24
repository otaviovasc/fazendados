"use strict";

const MilkOperation = (() => {
  const posts = ["T1", "T2", "T3"];
  const by = id => document.getElementById(id);
  const fmt = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const fold = value => String(value ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
  const icons = {
    waiting: '<circle cx="12" cy="12" r="8"/>', ready: '<path d="M5 12h14m-7-7v14"/>',
    measuring: '<path d="M12 3c4 6 7 8 7 12a7 7 0 0 1-14 0c0-4 3-6 7-12Z"/>',
    unnamed: '<path d="M12 8v4m0 4h.01"/><circle cx="12" cy="12" r="9"/>',
    draining: '<path d="M12 4v15m-5-5 5 5 5-5"/>',
    saved: '<path d="m5 12 4 4L19 6"/>',
    review: '<path d="m12 3 10 18H2zm0 6v4m0 4h.01"/>',
    offline: '<path d="M3 3l18 18M4 8h10l4-3v12M4 8v10h10"/>',
  };
  const titles = { waiting:"Aguardando", ready:"Aguardando leite", measuring:"Em ordenha", unnamed:"Identificar vaca", draining:"Finalizando", saved:"Registrada", review:"Revisar depois", offline:"Sem imagem" };
  const shortcuts = [["F4","Trocar lado"],["F5","Histórico"],["F6","Editar leitura"],["F7","Corrigir último"],["F8","Pendências"],["F9","Câmera"],["F10","Sessão"],["Ctrl+Enter","Contingência"],["Ctrl+Z","Desfazer"],["Esc","Voltar"]];
  let view = {}, station = "T1", booted = false, historyKey = "", undoTarget = null;
  const drafts = new Map(), cards = new Map();
  const put = (node, value) => { if (node.textContent !== String(value)) node.textContent = value; };
  const rowOf = id => view.animals?.find(a => a.id === id);
  const postOf = key => view.stations?.find(entry => entry.station === key) ?? {};
  const time = stamp => stamp ? new Date(stamp).toLocaleTimeString("pt-BR", {hour:"2-digit",minute:"2-digit",timeZone:view.session?.timezone}) : "—";
  const reading = cycle => cycle?.reference != null ? {value:cycle.reference,unit:cycle.unit} : cycle?.reading;
  const button = (key, label) => `<button type="button" data-op-key="${key}"><kbd>${key}</kbd> ${label}</button>`;
  function mount() {
    const root = by("operationRoot");
    if (!root || booted) return;
    booted = true;
    root.innerHTML = `<header class="op-head"><div class="op-brand"><span class="op-mark">M</span><div><strong>MilkMeter</strong><small>FAZENDADOS</small></div></div><div class="op-stats" id="opStats"></div><button type="button" id="opFinish">Encerrar ordenha</button></header>
      <div class="op-cards">${posts.map((key,i)=>`<article class="op-card" data-post="${key}" data-tone="waiting"><div class="op-card-head"><button type="button" data-select="${key}"><kbd>F${i+1}</kbd> TETEIRA ${i+1}</button><span data-camera></span></div><div class="op-state"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"></svg><span></span></div><div class="op-cow"><strong data-name></strong><small data-tag></small></div><div class="op-search"><input type="search" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="op-options-${key}" placeholder="Nome ou brinco" aria-label="Identificar vaca na teteira ${i+1}"><ul class="op-options" id="op-options-${key}" role="listbox" hidden></ul></div><div class="op-volume"><div><span class="op-number">—</span><span class="op-unit"></span><small data-quality></small></div><div class="op-tube" aria-hidden="true"><i></i></div></div><div class="op-actions" hidden><button type="button" class="primary" data-act="main"></button><button type="button" data-act="side"></button></div><div class="op-card-foot"><span data-elapsed></span><span data-last></span></div></article>`).join("")}</div>
      <section class="op-history" aria-labelledby="opHistoryTitle"><div class="op-history-head"><h2 id="opHistoryTitle">Últimos registros</h2><span id="opFeedback"></span></div><table><thead><tr><th>Hora</th><th>Teteira</th><th>Vaca</th><th>Brinco</th><th>Leitura</th><th>Situação</th></tr></thead><tbody id="opRows"></tbody></table></section>
      <footer class="op-shortcuts">${shortcuts.map(([k,l])=>button(k,l)).join("")}</footer><dialog class="op-panel" id="opPanel"></dialog>`;
    for (const card of root.querySelectorAll("[data-post]")) {
      const key=card.dataset.post, input=card.querySelector("input");
      cards.set(key,card);
      card.querySelector("button").onclick=()=>select(key,true);
      input.addEventListener("focus",()=>select(key,false));
      input.addEventListener("input",()=>{
        const post=postOf(key);
        if (!drafts.has(key)) drafts.set(key,{cycle:post.active?.id ?? null, latest:post.latest?.id ?? null,index:-1, query:""});
        const draft=drafts.get(key);
        draft.query=input.value; draft.index=-1;
        suggestions(key);
      });
    }
    root.addEventListener("click", event=>{
      const act=event.target.closest("[data-act]");
      if(act){const key=act.closest("[data-post]").dataset.post;select(key,false);if(act.dataset.act==="main")main(key);else side(key,act);return;}
      const key=event.target.closest("[data-op-key]")?.dataset.opKey;
      if (key) command(key);
    });
    by("opFinish").onclick=()=>showStage("finish");
    by("opPanel").addEventListener("close",()=>select(station,true));
  }
  function select(key, focus) {
    station=key;
    for (const [name,card] of cards) card.classList.toggle("op-selected",name===key);
    if (focus) cards.get(key)?.querySelector("input").focus({preventScroll:true});
  }
  function distance(a,b) {
    if (Math.abs(a.length-b.length)>1) return false;
    let i=0,j=0,miss=0;
    while(i<a.length && j<b.length) {
      if(a[i]===b[j]) {i++;j++;continue;}
      if(++miss>1) return false;
      if(a.length>=b.length)i++;
      if(b.length>=a.length)j++;
    }
    return miss+(a.length-i)+(b.length-j)<=1;
  }
  function matches(query) {
    const term=fold(query);
    if (!term) return [];
    const done=new Set((view.cycles??[]).filter(c=>c.ended_at&&c.state!=="substituido").map(c=>c.animal_id));
    return (view.animals??[]).map(animal=>{
      const name=fold(animal.name), tag=fold(animal.tag);
      const rank=tag===term?0:name===term?1:name.startsWith(term)?2:name.includes(term)||tag.includes(term)||fold(animal.id).includes(term)?3:term.length>=3&&distance(term,name.slice(0,term.length))?4:9;
      return {...animal,rank,done:done.has(animal.id)};
    }).filter(a=>a.rank<9).sort((a,b)=>a.rank-b.rank||Number(a.done)-Number(b.done)||a.name.localeCompare(b.name,"pt-BR")).slice(0,5);
  }
  function suggestions(key) {
    const card=cards.get(key), draft=drafts.get(key), list=card.querySelector("ul"), input=card.querySelector("input");
    const values=matches(draft?.query);
    if (draft && draft.index<0 && values.length && (values.length===1||values[0].rank<values[1].rank)) draft.index=0;
    list.replaceChildren(...values.map((animal,index)=>{
      const li=document.createElement("li"); li.id=`option-${key}-${index}`; li.setAttribute("role","option"); li.setAttribute("aria-selected",String(draft.index===index));
      const hit=fold(animal.name).indexOf(fold(draft.query));
      if(hit>=0){li.append(animal.name.slice(0,hit));const mark=document.createElement("mark");mark.textContent=animal.name.slice(hit,hit+draft.query.length);li.append(mark,animal.name.slice(hit+draft.query.length));}
      else li.append(animal.name);
      li.append(` · ${animal.tag??"sem brinco"}${animal.done?" · já ordenhada":""}`);
      li.onmousedown=event=>event.preventDefault();
      li.onclick=()=>link(key,animal);
      return li;
    }));
    if (!values.length && draft?.query.trim() && view.live_catalog?.can_register) {
      const li=document.createElement("li"), create=document.createElement("button");
      create.textContent=`Cadastrar "${draft.query.trim()}"`;
      create.onmousedown=event=>event.preventDefault();
      create.onclick=()=>view.desk?enroll(key):action("register_animal",{name:draft.query.trim(),...(draft.cycle?{cycle_id:draft.cycle}:{})},"opFeedback");
      li.append(create);list.append(li);
    }
    list.hidden=!list.children.length;
    input.setAttribute("aria-expanded",String(!list.hidden));
    if(draft?.index>=0&&values[draft.index]) input.setAttribute("aria-activedescendant",`option-${key}-${draft.index}`);
    else input.removeAttribute("aria-activedescendant");
  }
  function cancel(key) {
    drafts.delete(key);
    cards.get(key).querySelector("input").value="";
    suggestions(key);
  }
  async function link(key,animal) {
    const draft=drafts.get(key); if(!draft)return;
    if(view.desk&&!draft.cycle){
      const started=await action("start_cycle",{station:key,animal_id:animal.id},"opFeedback");
      if(started){if(drafts.get(key)===draft)cancel(key);put(by("opFeedback"),`${animal.name} na teteira ${key[1]}. Termine quando o leite parar.`);}
      return;
    }
    const target=draft.cycle?{cycle_id:draft.cycle}:{station:key,expected_idle:true,expected_latest:draft.latest};
    const result=await action("identify",{...target,animal_id:animal.id,role:"operador"},"opFeedback");
    if(result && !result.ok){put(by("opFeedback"),"O ciclo mudou. Confira a teteira antes de associar.");return;}
    if(result?.ok){undoTarget=target; if(drafts.get(key)===draft)cancel(key);put(by("opFeedback"),`${animal.name} vinculada a ${key}.`);}
  }
  /* Uso diário: a pessoa abre e fecha cada vaca, e confirma os kg lidos na foto. */
  const scaled=key=>Boolean(view.desk?.stations?.[key]?.scaled);
  const finishing=new Set();
  function enroll(key) {
    const draft=drafts.get(key), session=view.session??{};
    MilkGauge.register(draft.query.trim(),{cycleId:draft.cycle,station:key,groups:view.groups??[],preferred:session.plan==="segundo"?session.second_group_id:session.plan==="primeiro"?session.first_group_id:null,
      done:async(id,label)=>{
        cancel(key);
        const placed=draft.cycle?(await refresh(),true):await action("start_cycle",{station:key,animal_id:id},"opFeedback");
        if(placed)put(by("opFeedback"),`${label} cadastrada na teteira ${key[1]}.`);select(key,true);
      }});
  }
  function mark(key) { MilkGauge.calibrate(key,view.desk?.stations?.[key]?.rotation??0,refresh); }
  function check(cycle) {
    MilkGauge.confirm(cycle,rowOf(cycle.animal_id),{scaled:scaled(cycle.station),mark:()=>mark(cycle.station),
      done:async kg=>{await refresh();put(by("opFeedback"),`${rowOf(cycle.animal_id)?.name??"Sem identificação"} · ${fmt.format(kg)} kg registrado.`);select(cycle.station,true);}});
  }
  async function main(key) {
    const active=postOf(key).active;
    if(!active){
      const draft=drafts.get(key), animal=draft&&matches(draft.query)[draft.index];
      if(animal)return link(key,animal);
      await action("start_cycle",{station:key,animal_id:null},"opFeedback");
      return select(key,true);
    }
    if(finishing.has(key))return;
    finishing.add(key);
    const result=await action("finish_cycle",{station:key,cycle_id:active.id},"opFeedback");
    finishing.delete(key);
    if(result){cancel(key);check(result.cycle);}
  }
  async function side(key,node) {
    const active=postOf(key).active;
    if(!active)return mark(key);
    if(node.dataset.sure!==active.id){node.dataset.sure=active.id;put(node,"Apagar mesmo?");setTimeout(()=>{delete node.dataset.sure;},3000);return;}
    if(await action("discard_cycle",{station:key,cycle_id:active.id},"opFeedback")){cancel(key);put(by("opFeedback"),"Ordenha apagada.");select(key,true);}
  }
  function actions(card,key,cycle) {
    card.querySelector(".op-actions").hidden=!view.desk;
    if(!view.desk)return;
    const [first,second]=card.querySelectorAll("[data-act]");
    put(first,cycle?"Terminar e ler":"Começar sem nome");
    if(!cycle)put(second,scaled(key)?"Refazer régua":"Marcar régua");else if(!second.dataset.sure)put(second,"Cancelar");
    second.hidden=!cycle&&!view.camera_setup?.bindings?.[key]&&!view.desk.stations?.[key]?.fixed;
  }
  function render(state) {
    view=state; mount(); if(!booted)return;
    const latest=(state.cycles??[]).filter(c=>c.ended_at&&c.state!=="substituido").sort((a,b)=>Date.parse(b.ended_at)-Date.parse(a.ended_at));
    const knownTotal=latest.filter(c=>c.unit==="L"&&c.review==="aceito_sombra").reduce((sum,c)=>sum+c.reference,0);
    const stats=[["Turno",{manha:"Manhã",tarde:"Tarde",unica:"Único"}[view.session?.shift]??"Em aberto"],["Hora",time(new Date().toISOString())],["Ciclos",view.operation?.finalized_count??latest.length],view.desk?["Kg confirmados",fmt.format(latest.filter(c=>c.unit==="kg").reduce((sum,c)=>sum+(c.reference??0),0))]:["Litros registrados",fmt.format(view.operation?.confirmed_l_total_l??knownTotal)],["Pendências",view.counts?.revisar??0],["Sincronização",view.session?.mode==="demo"?"Simulação":view.desk?view.live_catalog?.connected?"Conectado":"Offline":view.milking?.start_network==="offline"?"Offline":"Local"]];
    put(by("operationRoot").querySelector('[data-op-key="Ctrl+Enter"]').lastChild,view.desk?" Começar / terminar":" Contingência");
    const header=by("opStats");
    if(!header.children.length) for(const [label] of stats){const div=document.createElement("div");const a=document.createElement("small"), b=document.createElement("strong");a.textContent=label;div.append(a,b);header.append(div);}
    stats.forEach(([,value],index)=>put(header.children[index].lastChild,value));
    for (const [key,card] of cards) {
      const post=postOf(key), cycle=post.active, saved=latest.find(c=>c.station===key)??(post.latest?.ended_at?post.latest:null);
      const age=Date.now()-Date.parse(post.last_frame_at);
      const fresh=age<4000&&post.frame_status!=="sem_imagem", bound=Boolean(view.camera_setup?.bindings?.[key]);
      const cow=rowOf(cycle?.animal_id??(!cycle?post.pending_animal_id:null));
      const showingSaved=saved&&Date.now()-Date.parse(saved.saved_at??saved.ended_at)<4000;
      const tone=(!fresh&&(bound||post.last_frame_at))?"offline":(cycle ? ["finalizing","finalizando"].includes(post.state)?"draining":cow?"measuring":"unnamed":showingSaved?saved.state==="salvo"?"saved":"review":cow?"ready":"waiting");
      const read=cycle?post.reading??reading(cycle):showingSaved?reading(saved):null;
      if(card.dataset.tone!==tone||!card.querySelector(".op-state svg").childNodes.length){card.dataset.tone=tone;card.querySelector(".op-state svg").innerHTML=icons[tone];}
      put(card.querySelector(".op-state span"),titles[tone]);put(card.querySelector("[data-camera]"),fresh?"CÂMERA ATIVA":bound?"SEM SINAL":"SEM CÂMERA");
      const shown=cow??(showingSaved?rowOf(saved.animal_id):null);
      put(card.querySelector("[data-name]"),shown?.name??(cycle||showingSaved?"Sem identificação":"—"));
      put(card.querySelector("[data-tag]"),shown?.tag?`Brinco ${shown.tag}`:" ");
      const usable=Number.isFinite(read?.value);
      put(card.querySelector(".op-number"),usable?fmt.format(read.value):"—");put(card.querySelector(".op-unit"),usable?read.unit:"");
      put(card.querySelector("[data-quality]"),usable?(read.status==="provisorio"?"Leitura provisória":"Referência"):cycle?"Aguardando leitura":" ");
      card.querySelector(".op-tube i").style.height=usable&&read.scale_max>0?`${Math.min(100,read.value*100/read.scale_max)}%`:"0%";
      const seconds=cycle?Math.max(0,Math.floor((Date.now()-Date.parse(cycle.started_at))/1000)):0;
      put(card.querySelector("[data-elapsed]"),cycle?`${String(Math.floor(seconds/60)).padStart(2,"0")}:${String(seconds%60).padStart(2,"0")}`:post.pending_animal_id?"Próximo ciclo":" ");
      actions(card,key,cycle);
      const trouble=["sem_sinal","desconectada","disco_cheio"].includes(view.desk?.stations?.[key]?.camera)&&bound;
      if(trouble&&!usable)put(card.querySelector("[data-quality]"),MilkGauge.cameraHelp[view.desk.stations[key].camera]);
      const last=reading(saved);
      put(card.querySelector("[data-last]"),saved?`Último · ${last?.value!=null?fmt.format(last.value)+" "+last.unit:time(saved.ended_at)}`:" ");
    }
    select(station,false);
    const key=JSON.stringify(latest.slice(0,5).map(c=>[c.id,c.revision]));
    if(key!==historyKey){historyKey=key;const body=by("opRows");body.replaceChildren(...latest.slice(0,5).map(historyRow));if(!latest.length){const r=body.insertRow();const cell=r.insertCell();cell.colSpan=6;cell.textContent="Aguardando a primeira drenagem.";}}
  }
  function historyRow(c) {
    const tr=document.createElement("tr"), animal=rowOf(c.animal_id), read=reading(c);
    const converted = c.conversion;
    const amount = converted ? `${fmt.format(converted.liters)} L · ${fmt.format(converted.source_kg)} kg`
      : read?.value != null ? `${c.reference == null ? "≈ " : ""}${fmt.format(read.value)} ${read.unit}` : "—";
    for(const value of [time(c.ended_at),c.station,animal?.name??"Sem identificação",animal?.tag??"—",amount,c.state==="salvo"?"Registrada":"Pendente"])tr.insertCell().textContent=value;
    return tr;
  }
  function panel(title) {
    const dialog=by("opPanel"); dialog.replaceChildren();
    const h=document.createElement("h2");h.textContent=title;
    const close=document.createElement("button");close.textContent="Esc · Voltar";close.onclick=()=>dialog.close();
    dialog.append(h,close);if(!dialog.open)dialog.showModal();return dialog;
  }
  function command(key) {
    const post=postOf(station), latest=(view.cycles??[]).filter(c=>c.station===station&&c.ended_at&&c.state!=="substituido")[0];
    if(key==="F4") return action("line",{value:view.line?.value==="cima"?"baixo":"cima"},"opFeedback");
    if(key==="F8"){showStage("review");return;}
    if(key==="F6"&&view.desk){if(latest)check(latest);return;}
    if(key==="F6"||key==="F7"){
      const cycle=key==="F6"?post.active??latest:latest;
      if(cycle){showStage("review");choose(cycle);by(key==="F6"?"reference":"animal").focus();}
      return;
    }
    if(key==="F5"){
      const dialog=panel("Histórico da ordenha"), table=document.createElement("table");
      const head=by("operationRoot").querySelector("thead").cloneNode(true);table.append(head);
      const body=table.createTBody();
      const show = rows => body.replaceChildren(...rows.filter(c=>c.ended_at&&c.state!=="substituido").map(historyRow));
      show(view.cycles??[]);dialog.append(table);
      fetch("/api/history").then(r=>r.ok?r.json():null).then(data=>{if(data&&table.isConnected)show(data.cycles);}).catch(()=>{});
      return;
    }
    if(key==="F9"){
      const dialog=panel(`Prévia · ${station}`),img=document.createElement("img");img.alt=`Imagem da teteira ${station}`;const load=()=>{img.src=`/preview.png?station=${station}&t=${Date.now()}`;};
      if(view.desk){MilkGauge.post("aim",{station});const timer=setInterval(()=>{if(img.isConnected&&dialog.open)load();else clearInterval(timer);},1000);}
      load();dialog.append(img);return;
    }
    if(key==="F10"){const dialog=panel("Sessão de ordenha");const p=document.createElement("p");p.textContent=`${view.session?.date??""} · ${view.line?.value==="baixo"?"Linha de baixo":view.line?.value==="cima"?"Linha de cima":"Linha em aberto"} · ${view.live_catalog?.farm_name??"Armazenamento local"}`;dialog.append(p);return;}
    if(key==="Ctrl+Enter"&&view.desk){main(station);return;}
    if(key==="Ctrl+Enter"){action("contingency",{station},"opFeedback");return;}
    if(key==="Ctrl+Z"&&undoTarget){action("undo",undoTarget,"opFeedback");return;}
    if(key==="Esc"){if(by("opPanel").open)by("opPanel").close();else{cancel(station);select(station,true);}}
  }
  document.addEventListener("keydown",event=>{
    if(MilkGauge.isOpen()){if(/^F\d+$/.test(event.key)){event.preventDefault();event.stopImmediatePropagation();}else if(event.key!=="Tab")event.stopImmediatePropagation();return;}
    const active=booted&&!by("operationRoot").closest("[data-stage]").hidden;
    if(!active){if(event.key==="Escape"&&view.milking?.phase==="active"&&!event.defaultPrevented){event.preventDefault();event.stopImmediatePropagation();showStage("milking");select(station,true);}return;}
    if(by("opPanel").open&&event.key!=="Escape")return;
    const key=event.key==="Escape"?"Esc":event.key, target=event.target, input=target.matches?.(".op-search input");
    const post=/^F[123]$/.test(key)?posts[Number(key[1])-1]:event.ctrlKey&&/^[123]$/.test(key)?posts[Number(key)-1]:null;
    let execute;
    if(post)execute=()=>select(post,true);
    else if(input&&key==="Tab")execute=()=>select(posts[(posts.indexOf(station)+(event.shiftKey?2:1))%3],true);
    else if(input&&!event.ctrlKey&&["ArrowUp","ArrowDown","Enter"].includes(key)){
      execute=()=>{
        const draft=drafts.get(station);if(!draft)return;
        const list=matches(draft.query);
        if(key==="Enter"){if(list[draft.index])link(station,list[draft.index]);return;}
        if(list.length){if(draft.index<0){draft.index=key==="ArrowDown"?0:list.length-1;suggestions(station);return;}draft.index=(draft.index+(key==="ArrowDown"?1:list.length-1)+list.length)%list.length;suggestions(station);}
      };
    }
    else if(event.ctrlKey&&key==="Enter")execute=()=>command("Ctrl+Enter");
    else if(event.ctrlKey&&key.toLowerCase()==="z")execute=()=>command("Ctrl+Z");
    else if(shortcuts.some(([shortcut])=>shortcut===key))execute=()=>command(key);
    if(execute){event.preventDefault();event.stopImmediatePropagation();activity.operador.actions++;execute();}
  },true);
  return {render};
})();
