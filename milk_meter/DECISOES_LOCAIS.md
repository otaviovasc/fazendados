# Decisões locais — captura de ordenha T1

Documento de trabalho para a fatia offline em modo sombra. Ele responde somente
ao fluxo de ordenha e não autoriza publicação, migração ou escrita no
Fazendados. O adaptador de escrita permanece falso até haver contrato e
homologação aprovados.

## Evidências verificáveis do Fazendados

- O cadastro atual cria Fazenda e Usuário juntos e audita o provisionamento em [`app/src/server/app.ts:136-159`](../app/src/server/app.ts#L136). A Fazenda é resolvida pela sessão autenticada. `resolveAuth` relaciona o
  cookie de sessão ao Usuário e à Fazenda em
  [`app/src/server/auth.ts:59-72`](../app/src/server/auth.ts#L59), e
  `requireAuth` bloqueia chamadas sem sessão em
  [`app/src/server/auth.ts:92-99`](../app/src/server/auth.ts#L92).
- Cada Animal e Lote tem `farmId`. Animal possui `id`, `name`, `tag` e
  `status`, enquanto a Lotação é datada em
  [`app/src/db/schema.ts:93-143`](../app/src/db/schema.ts#L93). O código exige
  nome ou brinco ao cadastrar em
  [`app/src/server/commands.ts:560-579`](../app/src/server/commands.ts#L560),
  mas essa exigência não será aplicada à captura anônima T1.
- O snapshot autorizado já entrega animais e lotes ordenados por ID, e traz
  sessões, lotações e medições vinculadas à fazenda em
  [`app/src/server/bootstrap.ts:54-114`](../app/src/server/bootstrap.ts#L54).
  Esse é o único contrato de leitura usado pelo adaptador local. O cache será
  mínimo, por Fazenda, e receberá somente um snapshot explicitamente exportado.
- A interface atual filtra somente Animais ativos e calcula os turnos a partir
  de `milkingsPerDay` em
  [`app/src/modules/leite/ControleTab.tsx:196-205`](../app/src/modules/leite/ControleTab.tsx#L196).
  A ordem atual dos lotes é por nome, com opção de ordenar por pendências, em
  [`app/src/modules/leite/ControleTab.tsx:680-695`](../app/src/modules/leite/ControleTab.tsx#L680).
- A sessão atual é uma combinação única de Lote, data e turno no banco em
  [`app/src/db/schema.ts:229-250`](../app/src/db/schema.ts#L229), e a tela a
  cria quando o operador inicia o caminho em
  [`app/src/modules/leite/ControleTab.tsx:697-719`](../app/src/modules/leite/ControleTab.tsx#L697).
- A medição persistida atual é `sessionId + animalId + liters`, com unicidade
  por sessão e Animal em [`app/src/db/schema.ts:252-268`](../app/src/db/schema.ts#L252).
  O comando atual rejeita Animal ausente, duplicata e valor fora de 0–100 L em
  [`app/src/server/commands.ts:438-469`](../app/src/server/commands.ts#L438).
- Produção diária é um fato separado, único por Fazenda e data, em
  [`app/src/db/schema.ts:214-227`](../app/src/db/schema.ts#L214), e não será
  inferida de ciclos T1. A correção atual exige validação e auditoria em
  [`app/src/server/commands.ts:508-549`](../app/src/server/commands.ts#L508).
- O endpoint de comandos grava uma chave de idempotência junto com a resposta,
  dentro da transação, em [`app/src/server/app.ts:382-427`](../app/src/server/app.ts#L382).
  T1 não o chama durante a captura offline. A fila falsa guardará uma chave por
  item e poderá simular rejeição isolada.
- O schema usa timestamps com timezone técnico, mas não há campo de fuso da
  Fazenda no modelo observado. T1 guarda timestamps UTC, fuso configurável com default `America/Sao_Paulo` e data operacional local. O turno vem do contexto informado ou inequívoco do Lote.

## Respostas verificáveis e decisões provisórias

| Pergunta de `MilkMeter-Blueprint/DECISOES.md` | Resposta para T1 | Evidência ou verificação pendente |
| --- | --- | --- |
| ID imutável da vaca e da Fazenda | `farm_id` e `animal.id` são chaves opacas. `tag` e `name` são rótulos auxiliares. | Confirmado no schema. Brinco repetido, homônimos, inativos e recém-chegados permanecem dúvidas de campo. |
| Brinco repetido e homônimos | Nunca escolher silenciosamente. Captura pode ficar sem `animal_id`, com rótulo bruto separado para revisão. | O cadastro rejeita identidade duplicada, mas isso não resolve homônimos históricos. Verificar com export autorizado. |
| Ordem dos lotes, sessão e turno | Pré-carregar lotes e sessões, sem usar a ordem do snapshot como ordem de ordenha. Usar lote/turno informados uma vez por sessão e vincular por ID quando o cache permite. | O bootstrap ordena lotes por ID, enquanto a tela ordena por nome. Não há agenda de ordenha observada no código. |
| Unidade e leitura | T1 separa `reading` (ausente nesta etapa), referência humana `reference` e unidade impressa `unit`. Sem unidade legível, valor fica ausente. | O comando do Fazendados aceita litros com uma casa decimal. A escala real deve ser conferida em bancada. |
| Turno após meia-noite | Guardar data operacional fornecida pelo operador/exportador e `observed_at_utc`. Não derivar o turno da hora local. | O schema possui `date` e `shift`, sem regra de timezone da Fazenda. |
| Manual contra automático | Captura local é evidência provisória. Nenhuma previsão vira fato confirmado. Revisão posterior mantém original e correção como eventos distintos. | Alinhado à separação Medição/Captura do produto e ao comando de correção auditada. |
| Offline, retorno e escrita | SQLite local, com fechamento e fila na mesma transação por ciclo. Export autorizado alimenta cache. Escrita falsa por padrão, com rejeição de sincronização isolada por item. | Não existe contrato de ingestão local no repositório. Adaptação para `/api/commands` fica bloqueada até homologação. |
| Imagem ausente | Persistir ciclo e evento `lacuna_aberta` com motivo. Não preencher volume, identidade ou imagem. | Exigência de campo P0. Testar no replay sintético. |

## Ações que a fatia remove

| Ação atual | Evidência no código | Como eliminar na captura T1 | Risco | Métrica |
| --- | --- | --- | --- | --- |
| Abrir a tela e iniciar cada passeio | Botão por turno em [`ControleTab.tsx:257-266`](../app/src/modules/leite/ControleTab.tsx#L257) e `startWalk` em [`ControleTab.tsx:712-719`](../app/src/modules/leite/ControleTab.tsx#L712) | Serviço local observa o posto continuamente e cria um ciclo ao detectar subida/queda. O painel só acompanha estado. | Falsos inícios, segmentos incompletos. | Ciclos observáveis gravados / ciclos observáveis, e toques durante a ordenha. |
| Digitar valor e confirmar avanço por Animal | `saveAndAdvance` exige valor parseado e despacha a medição em [`ControleTab.tsx:501-510`](../app/src/modules/leite/ControleTab.tsx#L501) | Gravar leitura bruta ou lacuna automaticamente. Teclado fica reservado ao revisor depois. | Leitura automática errada ou ilegível. | Ações do operador por vaca, cobertura capturada, MAE/P95 somente após referência humana. |
| Escolher nome antes de registrar | A tela atual deriva `animalIds` da Lotação em [`ControleTab.tsx:712-718`](../app/src/modules/leite/ControleTab.tsx#L712), e o cadastro exige identidade em [`commands.ts:560-576`](../app/src/server/commands.ts#L560) | `animal_id` anulável no ciclo local. Associação por horário, lote ou nome só vira sugestão revisável e nunca fato. | Mistura de vacas, homônimo atribuído errado. | % ciclos sem vínculo, vínculos errados, revisões por 100 ciclos. |
| Confirmar revisão antes de seguir para a próxima vaca | A tela mostra revisão e botão de conclusão em [`ControleTab.tsx:760-839`](../app/src/modules/leite/ControleTab.tsx#L760) | Revisão é adiada para lote. O coletor não abre modal, alerta, validação ou tela de erro e segue o próximo ciclo. | Pendências acumuladas e revisão excessiva. | Minutos de operação + revisão por 100 ciclos, % pendente, latência até revisão. |
| Criar sessão manualmente | `ensureSession` cria sessão somente ao clicar em [`ControleTab.tsx:697-709`](../app/src/modules/leite/ControleTab.tsx#L697) | O ciclo guarda `remote_session_id` quando a combinação existente é inequívoca. A vinculação real fica na fila de revisão se o contrato de sessão não for inequívoco. | Data/turno incompatível, duplicata na publicação. | % ciclos com sessão sugerida, conflitos de sessão, itens rejeitados isoladamente. |
| Repetir o lançamento após falha de rede | O endpoint de comandos usa idempotência transacional em [`app/src/server/app.ts:403-433`](../app/src/server/app.ts#L403), mas a captura atual depende do backend | Fila local mantém cada item e tenta depois. Falha permanente marca somente aquele item como pendente. | Duplicata ou perda após queda de energia. | % recuperado offline, duplicatas, itens perdidos, replays após resposta perdida. |
| Digitar correção na ordenha | Correção valida volume e exige `reason` em [`app/src/server/commands.ts:508-549`](../app/src/server/commands.ts#L508) | Capturar evento original e motivo opcional automático. Correção humana acontece depois, sem bloquear a fila. | Revisor pode esquecer caso difícil. | Tempo de revisão, correções por 100 ciclos, % acertos amostrados. |

## Contrato local T1 e defaults reversíveis

Cada ciclo SQLite possui UUID, Fazenda local obrigatória, sessão local, horário
UTC, posto, lado e posição opcionais, Animal anulável, referência humana e
unidade opcionais, motivos, versão do detector, estado e ponteiro relativo
para a evidência de vídeo. Sessão guarda fuso, data operacional, turno e vínculo
opcional ao Controle existente. Uma queda preserva o ciclo observável como
pendente. O resultado e a pendência entram na mesma transação. Falha de envio
simulada altera somente o item. Captura e referência não alteram fatos do
Fazendados.

Defaults adotados até revisão assíncrona:

1. T1 opera em modo sombra, com escrita falsa e sem credencial de produção.
2. O serviço local inicia sem exigir navegador, rede, teclado, RFID ou cadastro.
3. A posição do posto é configuração local explícita. Lado ou vaga desconhecida
   fica nulo, sem alternância presumida.
4. O coletor não abre a mesma câmera em dois processos. Em falha de câmera,
   registra a lacuna e continua os demais ciclos observáveis.
5. O painel loopback serve apenas estado e revisão posterior. Não recebe caminho
   de arquivo, comando de shell ou credencial do navegador.
6. Dados brutos e vídeos ficam fora do Git e fora dos logs de teste.

## Dúvidas residuais para revisão assíncrona

- Responsável precisa confirmar marca, escala, unidade e menor divisão de cada
  frasco. Até lá, o adaptador não converte kg para litros.
- Responsável precisa confirmar data operacional, fuso e regra de turno para
  ordenhas que cruzam meia-noite.
- Campo precisa fornecer ordem física dos lotes, postos, lados e vagas. Até lá,
  a ordem do snapshot não indica a sequência física.
- Fazenda precisa autorizar o formato de exportação de leitura e o destino da
  fila. Nenhuma tentativa de integração remota ou gravação real é feita antes
  dessa autorização.
- Revisão precisa definir amostra humana e prazo de retenção de evidências. O
  modo sombra conserva o mínimo necessário para medir lacunas e trabalho de
  revisão.

## Aceite P0 do replay sintético

O replay obrigatório contém dez ciclos sem teclado: normal, espuma alta, sem
  nome, homônimos, troca corrigida, vaga 2 vazia, drenagem parcial, câmera
  desconectada, reinício e rede ausente. O resultado aceito é dez ciclos
  observáveis gravados, cada ciclo com UUID, nenhum modal ou bloqueio e avanço
  para o seguinte. Ambiguidade e falta de imagem permanecem detectáveis e
  revisáveis. O relatório mede ações do operador e também minutos e ações
  transferidos ao revisor. Falha de sincronização de um item não pode reduzir a
  contagem dos outros.


## Linha física e primeiro/segundo lote

| Ação atual | Evidência no código | Como eliminar | Risco | Métrica |
| --- | --- | --- | --- | --- |
| Repetir data, horário e contexto dos lotes por vaca | O Controle cria a sessão por Lote/data/turno em [`ControleTab.tsx:698`](../app/src/modules/leite/ControleTab.tsx#L698). | Relógio e duração vêm da sessão local iniciada pelo coletor. O painel oferece primeiro, segundo ou ambos uma vez por sessão, com turno opcional. | Troca enquanto ainda há leite ou data em virada de dia. O ciclo ativo mantém a sessão anterior; a próxima começa no vazio e conserva a data operacional até mudança explícita. | Ações de contexto por sessão e ciclos enviados para a sessão incorreta. |
| Aguardar todos os nomes para mudar de linha | O formulário atual avança a partir do Animal explícito em [`ControleTab.tsx:501`](../app/src/modules/leite/ControleTab.tsx#L501). | Separar posição física, projeção da linha e identificação. Após três limites observados, prever a linha de baixo sem consumir nem bloquear os anônimos. | Vagas puladas, deriva do sinal óptico e mangueira cruzada. Sem evidência suficiente, exibir linha incerta; a previsão não atribui Animal. | Ciclos capturados durante a troca de linha, acerto da previsão e intervenções de linha. |
| Comparar manualmente a passagem de manhã e à tarde | `milkingsPerDay` define os turnos de cada Lote em [`leite/utils.ts:10`](../app/src/modules/leite/utils.ts#L10). | Cruzar o mesmo ID explicitamente vinculado nos dois turnos no mesmo dia operacional/Fazenda, se o primeiro lote era possível nos dois. Mostrar uma sugestão local auditável durante a operação. | Homônimos, reaproveitamento de brinco, repetição, troca de turno e ausência de evidência da tarde. Sem dois vínculos inequívocos, não inferir lote; não classificar a passagem única como segundo lote. | Sugestões aceitas e invalidadas, identificações ambíguas e minutos de revisão por 100 vacas. |

## Origem por Pasto

| Ação atual | Evidência no código | Como eliminar | Risco | Métrica |
| --- | --- | --- | --- | --- |
| Digitar o Pasto de cada vaca ou procurar a origem em outra tela | O `/jogo` projeta os polígonos dos Pastos em [`ZoneLayer.tsx:60`](../app/src/modules/jogo/layers/ZoneLayer.tsx#L60); o bootstrap entrega ocupações e lotações datadas em [`bootstrap.ts:106-111`](../app/src/server/bootstrap.ts#L106). | O mapa local usa os mesmos polígonos e sugere a ocupação inequívoca. Indicar ou confirmar uma origem por lote, sem formulário por vaca. | Cache antigo ou lote vindo de outro Pasto. Guardar a origem declarada e suas revisões no contexto da sessão sem alterar a ocupação cadastrada. | Ações de origem por lote, correções de sugestão e conflitos de cache. |
| Contar dias no Pasto à mão | Lotação e Ocupação têm início e fim próprios em [`schema.ts:125-143`](../app/src/db/schema.ts#L125) e [`schema.ts:192-205`](../app/src/db/schema.ts#L192). | Calcular dias civis desde o mais recente dos dois inícios, somente com vínculos únicos vigentes no dia e origem compatível. | Histórico incompleto, data de troca ou intervalos sobrepostos. Exibir somente a duração apoiada pelo cache. | Cobertura com duração verificável, divergências e tempo de verificação do revisor. |

Sem contrato do cadastro de campo, o mapa não deduz entrada ou saída de
Pasto, data anterior, ordem física nem hora da movimentação. O responsável
confere a data operacional e a validade do histórico antes de interpretar a
duração. Origem digitada e transferência formal são eventos distintos.

## Tela diária com ciclo manual (24/12/2026)

Pedido do responsável pela Fazenda para o primeiro teste em uma teteira.

- **Foto a cada 3 s no lugar do vídeo**, por webcam. O detector atual espera 5
  amostras por segundo e não lê essas fotos. Antes de voltar à detecção
  automática, ele precisa ser refeito para esse ritmo.
- **Uma tela só.** O uso diário evolui o painel existente; não há segunda interface.
- **Ciclo aberto e fechado pela pessoa.** A foto do instante
  de terminar fica presa ao ciclo e serve depois como par foto–referência.
- **A Fazenda vem da sessão autenticada**, nunca de um ID digitado.
- **Vaca nova pode nascer sem internet**, com ID provisório local. No envio, usa
  `RegisterAnimal` e troca o ID em todos os ciclos. A regra de identidade
  duplicada é a mesma do Fazendados.
- **Leituras em kg continuam locais.** Nenhuma medição é publicada por esta tela.
- Turno e lote seguem escolhidos pela pessoa, sem dedução pelo relógio.
- **Login lembrado.** O token da sessão fica em `sessao.json` (`600`), na pasta privada.
  A senha não é gravada. Ver D-044 em `docs/DECISIONS.md`.
- **Leitura por foto é proposta.** `leitor.py` procura a borda do líquido abaixo da espuma e
  converte pela régua marcada, supondo frasco cônico. Fica em `reading`; só a confirmação
  da pessoa vira `reference`. Borda fraca não preenche o valor. Foi medida apenas em
  fotos de catálogo com leite pintado; falta comparar com leituras humanas no frasco real.
