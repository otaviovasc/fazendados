# Registro de decisões

## Confirmadas

### D-001 — Fronteira do produto

O V1 é o caderno operacional inteligente de uma fazenda leiteira, não um ERP
rural genérico.

### D-002 — Escopo funcional

Permanecem animais, lotes, leite, coleta, trato, financeiro e mapa com pastos e
instalações. Saem plantio, mastite, cio, reprodução e parentesco animal.

### D-003 — Propriedade dos dados

A Fazenda é proprietária dos dados. Toda consulta e mutação operacional é
obrigatoriamente escopada por `farm_id`.

### D-004 — Identidade no V1

Cada Usuário pertence a uma Fazenda e cada Fazenda possui um único Usuário. O
modelo não oferece colaboração dentro da mesma Fazenda no V1.

### D-005 — IA propõe, pessoa confirma

Capturas originais e interpretações são preservadas. O Assistente produz
Propostas revisáveis; nenhuma Proposta se torna fato sem Confirmação humana.

### D-006 — Simplicidade arquitetural

Adotar monólito modular, PostgreSQL como fonte oficial, casos de uso explícitos
e uma transação local por comando.

### D-007 — Observabilidade como requisito de produto

Logs estruturados, auditoria persistente, métricas e rastreamento fazem parte da
fundação, não de uma fase posterior.

### D-008 — Implementação greenfield

O FazenDados será um sistema novo, construído do zero em `fazendados`. O MVP
antigo serve como fonte de aprendizado, regras válidas e eventual migração de
dados, não como base a ser refatorada incrementalmente.

### D-009 — Persona principal

A persona principal é o agrônomo responsável pelo controle da operação
produtiva da Fazenda. O uso ocorre no sítio, em iPhone e desktop.

### D-010 — Fluxos prioritários

Os três fluxos de maior frequência e valor são Controle leiteiro individual,
Produção diária agregada e Coleta do laticínio.

### D-011 — Resultado de produto

O produto deve tornar visível progresso ou regressão da produção e permitir
comparar o desempenho leiteiro medido de cada Animal para apoiar decisões de
manutenção ou descarte do rebanho.

### D-012 — Fonte atual dos dados

Os dados hoje vivem principalmente em folhas de caderno e na memória. A entrada
do sistema deve respeitar esse vocabulário e permitir transcrição/conferência
sem inventar lacunas.

### D-013 — Limite da etapa de planejamento

Esta etapa define requisitos, dados, regras, comandos, qualidade e guidelines de
UX. Navegação, layouts, componentes, identidade visual e interações específicas
foram decididos na etapa seguinte, por protótipo validado. **Atualização:** as
decisões de UI/UX já foram tomadas via protótipo aprovado e estão registradas em
`docs/UI_UX_DECISIONS.md`; esta decisão está encerrada.

### D-014 — Seleção somente por desempenho no V1

“Melhorar a genética” significa, no escopo atual, apoiar a seleção humana com
base no Desempenho leiteiro confirmado. A V1 não registra genealogia, genômica
ou mérito genético e não transforma desempenho em recomendação automática.

### D-015 — Lotes, permanência em Pastos e satélite

A V1 preserva Lotes, Lotação de Animais e Ocupação temporal dos Lotes nos
Pastos. O Mapa da Fazenda usa imagem de satélite como camada de referência para
visualizar Pastos, Instalações e ocupações; as geometrias e os períodos
confirmados continuam sendo os fatos oficiais.

### D-016 — Geometria espacial no PostgreSQL

Limites da Fazenda e Pastos são polígonos; Instalações começam como pontos. A
persistência usa tipos `geometry` do PostGIS, e GeoJSON fica restrito ao
transporte na API. Isso permite validar, indexar e consultar geometrias sem
esconder estrutura espacial em JSONB. A migration `0001_postgis_real_map`
converte as geometrias legadas, valida SRID 4326 e cria índices GiST; qualquer
geometria inválida aborta a migration.

### D-017 — Nome do produto

O produto chama-se **FazenDados** (não FazenDados). O nome vale para UI,
documentação e comunicação; identificadores técnicos já criados não precisam ser
renomeados por motivo cosmético.

### D-018 — Produção diária é um valor único da Fazenda

A Produção diária é um único volume por data, sempre no escopo da Fazenda. Não
existe divisão manhã/tarde nem escopo por Lote neste fato; a granularidade por
Lote vem do Controle leiteiro. Unicidade: uma Produção diária por data.

### D-019 — Controle leiteiro é sessão por Lote, data e Turno

Um Controle leiteiro corresponde a uma página do caderno: um Lote, uma data e um
Turno ∈ {manhã, tarde, única}. Unicidade: uma sessão por combinação
Lote + data + Turno. A identificação dos Animais no caderno mistura nome e
brinco; o matching aceita os dois, tolerante a caixa e acentos.

### D-020 — Ordenhas por dia é propriedade do Lote

O Lote declara `milkingsPerDay` (1 ou 2 ordenhas/dia). Lotes de uma ordenha
usam sempre o Turno única; lotes de duas ordenhas usam manhã e tarde.

### D-021 — Métrica individual é litros/dia com cobertura explícita (P-009)

A Medição individual registra os litros daquela Ordenha, com 1 casa decimal. A
métrica de análise individual é **litros/dia**: soma das Ordenhas do Animal na
data (em Lote de uma ordenha, a própria ordenha única). O critério comparável
para progresso e ranking é litros/dia acompanhado de **cobertura** = dias
medidos / dias com Controle leiteiro no período. Comparações sem cobertura
suficiente não recebem conclusão.

### D-022 — Cruzamento manhã/tarde no cartão do dia

Quando um Animal tem Medição em um Turno e não no outro (Lote de duas
ordenhas), a UI apresenta tudo junto num “cartão do dia” por Lote (colunas
manhã/tarde por Animal), com a lacuna destacada em linguagem simples
(“Mimosa — sem medição na tarde”) e resolução em um toque. Ausência não é zero.
O público tem afinidade tecnológica média/baixa: simplicidade é requisito.

### D-023 — Revisão do Assistente: confirmação única com ack gating

A Revisão de uma Proposta segue quatro regras fixas:

1. **Confirmação única** por Proposta (não por linha): a pessoa revisa tudo,
   edita inline e uma única Confirmação cria todos os fatos.
2. **Ack gating:** campos/linhas com confiança média ou baixa bloqueiam a
   Confirmação até serem editados ou conferidos explicitamente (um toque). Alta
   confiança é pré-aceita.
3. **Edit tracking:** campo editado mostra o selo “editado por você” e o valor
   original da IA visível (tachado).
4. **Queue mode:** após Confirmar, um toast compacto de sucesso é exibido e a UI
   avança automaticamente para a próxima Proposta pendente.

### D-024 — Matching de Animais na Revisão

Rótulo não reconhecido (ex.: “Brinco 300”) oferece (a) sugestões por semelhança
(fuzzy, nome e brinco, tolerante a caixa/acentos) com vínculo em um toque e
(b) cadastro rápido inline, sem sair da Revisão. Linha sem vínculo bloqueia a
Confirmação.

### D-025 — Identidade mínima do Animal (P-002)

No V1, a identidade do Animal exige pelo menos nome ou brinco, além do status
(ativo/arquivado). Quando há nome e brinco, o rótulo de exibição segue o formato
`brinco - nome`. O brinco é textual e preserva zeros à esquerda. Nenhum campo
adicional entra sem nova decisão registrada.

### D-026 — Correção de fato confirmado exige motivo

Corrigir um fato confirmado exige motivo obrigatório; o histórico mostra o valor
anterior e o posterior (antes/depois), com autoria e data.

### D-027 — Coleta: retiradas com volume e horário, sem fusão automática

A Coleta é registrada por retirada, com volume e horário; o horário varia e pode
haver mais de uma retirada por dia. O sistema avisa sobre possível duplicata,
mas nunca funde registros automaticamente.

### D-028 — Cardinalidade Lote ↔ Pasto é 1:1 por vez (P-010)

Um Lote ocupa no máximo um Pasto por vez e um Pasto abriga no máximo um Lote por
vez. A regra é definitiva para o V1, não provisória.

### D-029 — Modelo financeiro: previsto e liquidado, sem parcial (P-003)

Lançamentos financeiros têm estado previsto ou liquidado; **não existe
liquidação parcial** no V1. O Resultado de caixa considera somente liquidados e
nunca é chamado de lucro.

### D-030 — Experiência do mapa (P-005)

O Mapa da Fazenda é uma ferramenta operacional: visualizar a situação, mover
Lote entre Pastos e desenhar/editar polígonos de Pastos e pontos de Instalações,
sobre imagem de satélite. Sem gamificação no V1.

### D-031 — Stack, autenticação e empacotamento

Monólito Hono + PostgreSQL + Drizzle; frontend Vite + React 19 + Tailwind;
Docker via docker-compose apenas para o banco PostGIS 17; a aplicação roda por
comando no terminal; autenticação por senha
(`APP_PASSWORD`) com sessão em cookie (resolve P-006); seed manipulável
(`pnpm db:seed`). O banco usa PostGIS com `geometry(Polygon,4326)` para
Perímetro/Pastos e `geometry(Point,4326)` para Instalações; GeoJSON fica apenas
no transporte. O backend já está implementado em `fazendados/app` (23 tabelas, API
`/api/bootstrap` + `/api/commands` com idempotência e auditoria transacional).

> A parte de autenticação desta decisão foi substituída por D-035; as demais
> escolhas de stack continuam vigentes.

### D-032 — Descontinuados no V1

Além do já decidido em D-002, ficam definitivamente fora do V1: Peso, Cio,
Mastite, Plantio, Reprodução, Parentesco, genealogia e genômica. O vínculo
automático compra → estoque → despesa também está fora do V1 (P-004 resolvido:
não se aplica).

### D-033 — Provider do Assistente e fronteira de interpretação

O Assistente usa OpenRouter via Chat Completions, com modelo configurável por
ambiente. O provider recebe a Captura e contexto somente de rótulos atuais da
Fazenda; devolve intents JSON validadas e pode fazer uma segunda tentativa de
reparo quando o formato vier inválido. A conversão para Propostas é
determinística, pode gerar várias Propostas para uma Captura e nunca envia IDs
internos ao modelo. LLM, Captura, Proposta, Revisão e Confirmação permanecem
separados; a Confirmação continua sendo a única etapa que cria fatos.

### D-034 — Anexos multimodais da Captura são metadados privados

Uma Captura pode conter texto, áudio, imagem ou documento, inclusive combinar
texto com vários Anexos. O PostgreSQL armazena apenas metadados mínimos e uma
`storage_key` privada por Anexo; bytes não são persistidos no banco. Texto
extraído por OCR ou transcrição é literal e fica separado do texto original da
Captura: extração não é interpretação. Cada Anexo carrega `farm_id` e referencia
a Captura por uma FK composta para impedir associação entre Fazendas.
Interpretar mídia pode gerar Propostas, mas não muda o contrato Captura →
Proposta → Revisão → Confirmação nem cria fatos antes da Confirmação humana.

### D-035 — Contas por Usuário com escopo de Fazenda

Cada conta possui `username` normalizado e único e um `password_hash` gerado
com scrypt; senha em texto puro não é persistida. Uma conta continua pertencendo
a exatamente uma Fazenda no V1, portanto a sessão resolve um único `farm_id`.
Contas legadas sem hash não são autenticáveis até uma redefinição explícita de
senha; a migration não inventa nem reprocessa a antiga `APP_PASSWORD`.

### D-036 — Limite e leitura canônica da Medição individual

Uma Medição individual de leite aceita de 0 a 100 L, com 1 casa decimal. Na
entrada humana e na leitura de imagem, vírgula e ponto decimal são equivalentes
(`12,5` e `12.5`); qualquer texto que misture o número com outros caracteres,
como `12,5 L 3`, é inválido e deve voltar para Revisão sem ser convertido em
fato. A linha esperada em “Leite por vaca” é `animal - volume`, preservando o
texto original antes da confirmação humana.

### D-037 — Nova leitura não sobrescreve Registro confirmado no V1

Uma nova foto ou tentativa de leitura é uma nova Captura e gera uma nova
Proposta; não há versionamento de OCR no V1. Repetir a confirmação da mesma
Proposta é idempotente. Se já existe uma Medição individual para o mesmo
Controle leiteiro e Animal, uma nova Confirmação é rejeitada e o Registro
existente permanece intacto. Qualquer substituição futura deverá ocorrer por
um comando explícito de Correção, com motivo e auditoria antes/depois.

### D-038 — Divergência de Lotação e identidade na Revisão

O Controle leiteiro consulta a Lotação do Animal na data revisada. Se ela não
existir ou pertencer a outro Lote, a Confirmação exige uma decisão humana por
linha: **mover**, criando a nova Lotação a partir da data do Controle, ou
**manter**, preservando o histórico e registrando somente a Medição. Ambas as
decisões são auditáveis e nenhuma inferência da IA movimenta um Animal.

Datas de Lotação são inclusivas: uma movimentação em `D` encerra a Lotação
anterior em `D-1`. Movimentações concorrentes do mesmo Animal são serializadas
na transação e sobreposições preexistentes bloqueiam a Confirmação.

O reconhecimento aproximado de Animal gera apenas sugestões. Brinco normalizado
repetido sempre bloqueia novo cadastro. Nome normalizado repetido bloqueia
quando um dos Animais não tem brinco; dois Animais com o mesmo nome só podem
coexistir quando ambos possuem brincos não vazios e distintos.

### D-039 — Galeria de Anexos reutilizáveis

A Galeria é uma view autenticada dos Anexos da Captura ativos da Fazenda. Cada
Anexo possui nome e categoria editáveis; imagens e PDFs podem ser
visualizados/baixados; remoção é um arquivamento auditado, preservando a
Captura original e sem apagar fatos. Reutilizar um Anexo no Assistente cria uma
nova Captura apontando para o mesmo objeto privado e mantém o fluxo Captura →
Proposta → Revisão → Confirmação. O `storage_key` nunca é exposto à UI.

### D-040 — Mapa de pastejo estilizado em /jogo, separado do /mapa

A operação rápida de pastejo ganha uma segunda visualização: a rota `/jogo`,
um tabuleiro SVG estilizado derivado das geometrias reais (PostGIS), inspirado
no "game" do sitio-cafezinho. O `/mapa` (Leaflet + satélite) permanece a
ferramenta utilitária de desenho e edição de Pastos e Instalações; o `/jogo`
não edita geometrias. A interação central é clicar num Pasto e mover um Lote
para ele, reutilizando o comando existente e respeitando a cardinalidade 1:1
(D-028). Ficam fora do porte: Caderno, loja/economia, plantação/talhões,
streaks, caminhão animado e o editor de mapa — o primeiro porque o registro
oficial continua sendo o Assistente, e os demais por serem gamificação ou
escopo já descontinuado (D-002, D-030, D-032). O áudio é reduzido a soundtrack
e clique (arquivos mp3 copiados); o sintetizador WebAudio do jogo original foi
descartado. Melhorias incorporadas ao /jogo: descanso do Pasto visível,
sugestão de próximo Pasto, resumo do dia no HUD, atalho de registro pelo
Assistente nas Instalações e paleta que varia por estação do ano. Adendo: o
`/mapa` saiu da navegação principal e virou ferramenta de edição acessada de
dentro do `/jogo` (botão "Editar mapa" no HUD), mantendo a rota ativa.

### D-041 — PWA do app inteiro com auto-update

O app inteiro é distribuído como PWA via vite-plugin-pwa, com
`registerType: 'autoUpdate'`: a cada deploy o service worker se atualiza sozinho,
sem intervenção do usuário. O manifest usa o nome FazenDados e theme color
`#3E6B42`; os ícones são gerados manualmente por
`app/scripts/generate-pwa-icons.mjs` e commitados em `app/public/icons`. O cache segue a sensibilidade dos
dados: tiles de satélite (Esri) e arquivos de áudio em CacheFirst; chamadas a
`/api` são NetworkOnly, pois dado operacional nunca deve ser servido de cache.

### D-042 — Administração de recuperação de acesso

A rota `/admin` permite ao operador listar contas de todas as Fazendas e
redefinir senhas por solicitação humana. O acesso administrativo usa
`ADMIN_PASSWORD` exclusiva no ambiente do servidor, independente das contas
operacionais; sem essa configuração, a API administrativa fica desativada.
O segredo aceita de 12 a 200 caracteres e nunca é enviado ao bundle do
navegador. A sessão administrativa é separada, curta e protegida por cookie
httpOnly, com limite de tentativas
de entrada e proteção contra requisições de outros sites.

A redefinição resolve a Fazenda pela conta selecionada no banco e, em uma
transação, altera o hash scrypt, encerra as sessões operacionais da conta e
registra auditoria com ator administrativo, sem armazenar senha ou hash na
auditoria. Essa permissão global fica restrita às rotas administrativas;
o escopo operacional continua vindo da sessão de cada Usuário.

### D-043 — Análise em abas: Visão geral e Produção individual

A rota `/analise` passa a ter duas abas: **Visão geral** (`/analise/geral`) e
**Produção individual** (`/analise/producao-individual`). A Visão geral resume
Produção diária, Coleta, Diferença observada (somente nos dias com os dois
registros) e Resultado de caixa; a soma das Medições individuais deixa de
aparecer no gráfico da Fazenda, pois não equivale à Produção diária.

Produção individual é uma consulta somente leitura sobre os Controles
leiteiros, Medições individuais, Animais, Lotes e Lotações já carregados pela
Sessão; não cria fatos nem altera registros. Regras:

- Atalhos de período contam Controles (último, últimos 3, últimos 6, todos),
  não dias corridos, no escopo do Lote/Turno filtrado; a tela mostra as datas
  exatas e um aviso quando o último Controle tem mais de 14 dias. Filtros,
  seção, ordenação e modo do gráfico ficam na URL e valem para todos os
  números. Cada opção de filtro mostra o que existe nela; escolher um Lote
  sem o Turno selecionado volta para o dia inteiro.
- Litros/dia só existe em dia completo (todas as ordenhas do Lote medidas) e é
  sempre exibido por Lote, porque Lotes de 1 e 2 ordenhas não se comparam.
  Com filtro de Turno, a métrica passa a ser a média por ordenha.
- “Último Controle × anterior” compara os mesmos Animais nos dois Controles
  comparáveis mais recentes do Lote, declarando datas puladas; variação abaixo
  de 3% é descrita como praticamente estável.
- Destaque de Animal: (último valor − mediana dos seus valores nos até 3
  Controles anteriores do Lote, mínimo 2) − variação típica do Lote; destacado
  com afastamento ≥ 2 L/dia (Lote de 2 ordenhas) ou ≥ 1,5 L (1 ordenha ou
  Turno) e ≥ 15% da referência. A referência pode vir de antes do período.
- Leitura para conferir: ≥ 2 L e ≥ 30% da mediana do próprio Animal no Turno
  (mínimo 3), manhã × tarde fora da faixa usual do Lote (Tukey) com diferença
  ≥ 2 L, ou 0,0 L registrado.
- Posição no Lote: Animal abaixo/acima da mediana do Lote em todas as datas
  comparadas (mínimo 3) é listado como fato, sem motivo atribuído.
- Cobertura da sessão = Animais da Lotação medidos ÷ Animais com Lotação no
  Lote na data (Controles concluídos). Cobertura do Animal usa só as datas em
  que ele era esperado ou foi medido. Medição sem nenhuma Lotação na data é
  informativa; Medição com Lotação em outro Lote é apontada para conferir.
- Lacunas ficam separadas de produção baixa e nunca viram zero. Textos são
  observações para conferir, sem causa, saúde ou fase da lactação.

### D-044 — Sessão renovada pelo uso e lembrada no notebook da ordenha

- **Contexto:** o notebook da ordenha não pode pedir login a cada abertura.
- **Decisão:** a sessão do Fazendados vale 30 dias a partir do último uso, com no
  máximo uma renovação por dia. O MilkMeter guarda o token da sessão, nunca a
  senha, em arquivo privado do usuário (`600`), fora do Git.
- **Consequências:** o notebook só volta a pedir login após 30 dias sem conectar,
  ao sair da conta ou se a sessão for revogada. O cookie do navegador continua
  com 30 dias a partir do login. Quem tiver acesso ao usuário do notebook tem
  acesso à conta; **Sair da conta** revoga a sessão no servidor.

## Pendentes

| ID | Decisão | Recomendação atual |
| --- | --- | --- |
| P-007 | Retenção de logs e auditoria | Logs técnicos por 30 dias; auditoria por prazo maior |

## Resolvidas

| ID | Resultado | Registro |
| --- | --- | --- |
| P-002 | Identidade mínima = nome/brinco + status | D-025 |
| P-003 | Previsto/liquidado, sem parcial, nunca “lucro” | D-029 |
| P-004 | Fora do V1: sem acoplamento compra → estoque → despesa | D-032 |
| P-005 | Visualizar, mover Lote, desenhar Pastos e Instalações | D-030 |
| P-006 | Senha (`APP_PASSWORD`) com sessão em cookie | D-031 |
| P-009 | Litros/dia + cobertura dias medidos/dias com controle | D-021 |
| P-010 | Lote ↔ Pasto 1:1 por vez | D-028 |
