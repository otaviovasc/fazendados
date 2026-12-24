# MilkMeter T1

Captura local para ensaio em sombra. O coletor usa Python, SQLite e uma única
entrada FFmpeg. O painel é outro processo e serve apenas em `127.0.0.1`. Cada
diretório privado pertence a uma Fazenda configurada no posto. Produção diária,
Coleta e Controle leiteiro do Fazendados continuam sendo registros distintos.
A única escrita no Fazendados é o cadastro de Animal novo pelo painel conectado.

## Uso diário

`operar` serve o mesmo painel (`painel.*`, `operation.js`) com webcams, login
lembrado e ciclo manual: escolher a vaca começa, **Terminar e ler** fecha. O
programa propõe os kg lidos na foto (`leitor.py`) e a pessoa confirma
(`medidor.js`). A régua de cada câmera é marcada uma vez, na etapa Câmeras.
Guarda uma foto a cada 3 s, sem vídeo (`fotos.py`). Cadastra Animais novos com ou
sem internet (`operar.py`).

```sh
python3 -m milk_meter --dados "$HOME/milkmeter/dados" operar --janela
# ensaio contra o app local, com câmera simulada:
python3 -m milk_meter --dados "$(mktemp -d)" operar --porta 8791 \
  --fazendados-url http://127.0.0.1:3001 --dispositivo sim
```

## Desenvolvimento na raiz

Python 3.11+ para replay e painel. Defina uma pasta privada fora de qualquer
checkout. No Debian, instale FFmpeg e v4l-utils para o ensaio com câmera.

```sh
umask 077
dados_t1="$(mktemp -d)"
python3 -m milk_meter --dados "$dados_t1" replay
python3 -m unittest discover -v
python3 -m milk_meter --dados "$dados_t1" csv > "$dados_t1/ciclos.csv"
python3 -m milk_meter --dados "$dados_t1" simular-envio
python3 -m milk_meter --dados "$dados_t1" painel --porta 8781
```

Abra `http://127.0.0.1:8781/` na máquina do posto. Um segundo ensaio com
`replay --sem-cadastro` deve usar outra pasta vazia. O replay exercita o detector
a 5 Hz com sinais fictícios, inclusive reinício com ciclo aberto. O 11º ciclo
verifica que a captura segue depois dos 10 casos obrigatórios. Apenas o resumo
de contagem sai no terminal. A correção da troca, o desfazer, os homônimos e a
medição de tempo de revisão são exercitados depois da captura por comandos de
teste. Nenhum quadro ou referência real integra a fixture.

## Uma sessão no posto

O início, a hora corrente no fuso da sessão e o tempo decorrido aparecem no
painel. Deixe lote e turno em branco se ainda forem desconhecidos. A seleção
opcional de primeiro lote, segundo lote ou ambos fica no início da sessão.
Hora do relógio, frequência diária e ordem visual da tela não escolhem turno
nem Animal. Se o turno mudar durante um ciclo, o anterior termina no contexto
original e o novo começa quando o medidor volta ao vazio. Para mudar a data
operacional fora da ordenha, inicie com `--nova-sessao --data-operacional AAAA-MM-DD`.
Uma reinicialização comum retoma a sessão e conserva um ciclo interrompido
para revisão.

O painel começa prevendo a linha de cima. Após três ciclos encerrados com
limite observável, prevê a linha de baixo mesmo com as identidades pendentes.
A contagem deixa de orientar a próxima linha depois de seis ciclos. Falta de
câmera ou perda de referência torna a linha incerta. O observador pode indicar a
linha física, inclusive se pulou vagas ou mudou de lado antes da terceira
drenagem. A indicação vale para ciclos novos. O coletor nunca usa a linha para
atribuir uma vaca.

Na abertura, selecione o Pasto de origem de cada lote no mapa ou na lista.
O mapa local usa os polígonos do `/jogo` exportados no snapshot. Uma ocupação
vigente e inequívoca é pré-sugerida para o lote conhecido. Confirme a origem
uma vez por lote ou deixe em aberto. Se a origem confirmada bate com a
ocupação vigente e a vaca tem uma única Lotação na data, o painel mostra
dias civis desde o mais recente dos dois inícios. Um Pasto diferente fica
auditado sem calcular duração. Sem o mapa e as relações no cache, não há
origem nem tempo presumidos. O cache indica o momento da importação no
snapshot local.

A mesma vaca identificada explicitamente em um ciclo encerrado de manhã e em
outro à tarde na mesma Fazenda/data vira sugestão de primeiro lote quando
ambos os turnos admitem o primeiro lote. Usa ID do cadastro, não nome, e suprime
sugestões em caso de repetição ou identidade posteriormente corrigida. Uma
aparição isolada permanece inconclusiva. A aceitação é auditada em sombra e não
muda a Lotação no Fazendados. Quando um lote de origem conhecido é selecionado
no cache, o painel pode relacionar a sugestão ao ID existente. Um vínculo
operacional auditado depende de homologação.

Para usar o cadastro existente, um export autorizado pode fornecer o corpo
de `GET /api/bootstrap`, ou a projeção do campo `state`. Salve-o fora do Git.
Use o ID da Fazenda fornecido pela autorização local, sem copiar cookies,
senhas ou variáveis de ambiente da produção.

```sh
python3 -m milk_meter --dados "$dados_t1" importar \
  --fazenda ID_AUTORIZADO --snapshot /pasta-privada/bootstrap.json
```

Use uma pasta nova para cada Fazenda. O cache mantém só identificação dos
Animais ativos, grupos, dados de vínculo de sessão, polígonos dos Pastos, Lotação e Ocupação para o cálculo de origem. O painel não cadastra
Animal. Identidade e referência humana são voluntárias. Recursos visuais usam
somente o preview fixo do posto. O vídeo original fica na pasta privada para
revisão autorizada via o caminho relativo e PTS no CSV. Consulte `trechos.csv`
para localizar o segmento pelo intervalo do PTS. Para corrigir uma fronteira
provisória identificada no vídeo, durante a revisão da sessão atual:

```sh
python3 -m milk_meter --dados "$dados_t1" unir CICLO VIZINHO
python3 -m milk_meter --dados "$dados_t1" dividir CICLO '2026-01-15T08:00:02+00:00'
```

As capturas originais e seus eventos permanecem no banco. Os ciclos
resultantes voltam anônimos e sem leitura até confirmação humana.

## Câmera no Debian

Primeiro execute o ensaio FFmpeg sintético em uma pasta nova, interrompa com
Ctrl+C após confirmar que o preview e o MKV crescem e verifique a lacuna
`sem_calibracao`. O processo grava vídeo mesmo sem sinal de segmentação.

```sh
dados_camera_t1="$(mktemp -d)"
python3 -m milk_meter --dados "$dados_camera_t1" capturar \
  --fazenda fazenda-sintetica-t1 --dispositivo sim --resolucao 320x240
```

Para a webcam real, confirme dispositivo estável por `v4l2-ctl --list-devices`
e `/dev/v4l/by-path/`, e use o tamanho e FPS MJPEG anunciados. O mesmo FFmpeg
copia o vídeo segmentado e envia quadros reduzidos ao detector. Não rode
`coletar.py` nem outro consumidor da mesma câmera simultaneamente.

O baseline opcional é JSON privado com `validated`, `roi` em coordenadas
`[x,y,largura,altura]` sobre a imagem 160×120 e `mean_empty` e
`mean_occupied` em luminância 0–255. Use um recorte fixo do frasco, com a
mesma imagem que chega ao detector, e confirme em bancada que o sinal
atravessa os limiares ao subir e voltar ao vazio. O baseline só sinaliza
ocupação e não calibra volume. Com imagem ausente, a lacuna é persistida
quando há disco. Com imagem mas sem baseline válido, fica a evidência
contínua com a lacuna `sem_calibracao`. A falta completa de imagem não permite
deduzir quantas ordenhas ocorreram no intervalo.

`deploy/milk-meter-t1.service` é o modelo de início com a máquina. No Debian,
o responsável provisiona o usuário local `milk-meter`, o checkout, e
`/etc/milk-meter-t1.conf` com `FAZENDA_T1` e `CAMERA_T1` do posto. Ajuste a
resolução segundo a câmera. Instale com `systemctl enable --now milk-meter-t1`
após ensaio seco. Nenhum serviço foi instalado neste workspace. O coletor
reabre a câmera com espera limitada e o painel pode ser aberto depois. O disco
tem reserva e quota de vídeo configuráveis. Quando um limite é atingido,
grave a lacuna, preserve a evidência anterior e libere espaço em cópia
autorizada depois da ordenha.

## Restaurar ou parar o piloto

1. Pare o serviço de captura e feche o painel. Aguarde o FFmpeg fechar o
   segmento. Copie o diretório privado inteiro para armazenamento autorizado.
   A cópia inclui SQLite, eventuais arquivos WAL/SHM, segmentos e seus índices.
2. Para restaurar, faça uma segunda cópia com permissões `700` em uma pasta
   fora do Git. Rode `sqlite3 /pasta-restaurada/t1.sqlite 'PRAGMA integrity_check;'`
   e confira a contagem CSV e primeiro, último e casos difíceis no vídeo.
   Use a pasta restaurada no lugar da anterior apenas após conferir.
3. Se houver queda brusca, preserve a pasta até a recuperação. O SQLite volta
   à última transação confirmada e o detector leva o ciclo aberto para revisão.
   O segmento aberto no instante da queda pode estar incompleto.
4. Para desativar o piloto, pare/desabilite apenas a unidade local e mantenha a
   evidência conforme o prazo acordado. Toda escrita desta fase é local.

## Checklist do primeiro campo

- [ ] Confirmar permissão, enquadramento apenas do frasco, prazo de retenção e
  fixação. Validar ID físico da câmera, relógio, bateria, disco e reinício sem rede.
- [ ] Identificar frasco, unidade impressa, divisão, regime de drenagem e regra
  operacional para turno que cruza meia-noite.
- [ ] Rodar os 10 casos e conferir a sentinela. Ensaiar linha de baixo com três
  ciclos anônimos, vagas puladas, troca de turno com ciclo ativo e volta da câmera.
- [ ] Conferir a origem de cada lote no mapa e casos de lotação recente, origem divergente e ocupação ambígua.
- [ ] Filmar 2 minutos, validar foco e crescimento do vídeo. Provar o
  alinhamento PTS e referência independente antes de levar animais.
- [ ] Observar 20–30 ciclos reais consecutivos com caderno e referência manual
  independentes, incluindo perdidos no denominador. Alvo de etapa 1 de pelo
  menos 20 pares utilizáveis e nenhum vínculo errado.
- [ ] Medir cliques/teclas e segundos de atenção por operador, observador e
  revisor, inclusive sessões com zero ações. Dividir pelo total de vacas reais
  e também reportar minutos por 100. Conferir a proporção capturada, vinculada e
  medida corretamente sem intervenção, lacunas, duplicatas, latência,
  pendências e recuperação offline. A reportagem de replay mede captura e
  pendências; o tempo humano real depende do ensaio. Registre as condições
  de frasco, luz, espuma, turno e posto fora do Git.
- [ ] Fazer cópia e restauração, reconciliar contagem, revisar exceções e
  registrar resultado antes de ampliar a captura para os três postos.

## Fluxo completo no notebook

O painel organiza a sessão em **Sessão → Pastos → Câmeras → Ordenha → Revisão
→ Encerramento**. Sessão e Pastos podem ficar em aberto. A etapa de Câmeras
mostra os três sinais separadamente. O controle de posto T1/T2/T3 tem teclas
F1/F2/F3. O campo de identificação fica vinculado ao ciclo selecionado,
inclusive se outra vaca começar a ser medida enquanto há texto em edição.

### Foto atual e régua

Use a foto fornecida em uma pasta privada. A configuração de bancada
`t1-gauge-demo.json` guarda só as marcas aproximadas em coordenadas da imagem
480×640. Para abrir a mesma foto no painel:

```sh
python3 -m milk_meter --dados "$dados_t1" painel --porta 8781 \
  --foto-demo /pasta-privada/medidor.jpeg
python3 -m milk_meter --dados "$dados_t1" ler-foto /pasta-privada/medidor.jpeg \
  --regua milk_meter/t1-gauge-demo.json
```

No painel, abra **Câmeras → Ensaio visual de bancada** e posicione o cursor na
altura da borda inferior da espuma. A foto fornecida produz duas bordas
candidatas e fica como lacuna automática. No ensaio, o cursor interpola as
marcas da régua em kg e o resultado é provisório. A foto, o cursor e a saída
de ensaio não alimentam o Controle Leiteiro.

Para cada frasco no campo, congele o enquadramento, registre seis ou mais
marcas da régua em 480×640, confirme unidade, direção, perspectiva e os casos
vazio, líquido e espuma. O JSON de campo usa o mesmo esquema, com
`validated: true` só após conferir. Configure em separado o baseline de
ocupação 160×120 para segmentar subida/drenagem. Uma leitura provisória em kg
pode aparecer durante a medição mas precisa de evidência temporal para ficar
associada ao ciclo. A régua da foto não é configuração universal entre câmeras.

### Três webcams

Use o mesmo diretório privado e a mesma Fazenda nos três postos. Cada webcam
deve ter um caminho `/dev/v4l/by-path/…` próprio. O [roteiro de T1](CONTINUAR_NO_DEBIAN.md) explica a configuração inicial. O serviço
`deploy/milk-meter-camera@.service` substitui o exemplo anterior de T1 único
para essa implantação. No notebook, prepare `/etc/milk-meter/fazenda.conf`
com `FAZENDA` e os arquivos `/etc/milk-meter/T1.conf`, `T2.conf` e `T3.conf`.
Vincule as webcams uma vez na etapa Câmeras antes de iniciar os serviços.
Cada arquivo de posto contém `RESOLUCAO` (por exemplo 1280x720),
`FPS` e, quando conferida, `REGUA=--regua /etc/milk-meter/T1-regua.json`
(ajuste o posto). Os JSONs de baseline entram em `/etc/milk-meter/T1-baseline.json`
e equivalentes. Use unidade e resolução suportadas por cada webcam.

O responsável pelo notebook instala as unidades e usa:

```sh
sudo systemctl enable --now milk-meter-camera@T1 milk-meter-camera@T2 milk-meter-camera@T3 milk-meter-panel
```

Também é possível iniciar três terminais com `capturar --posto T1`,
`--posto T2` e `--posto T3` mais `--fazenda`, `--dispositivo` e os parâmetros
do posto. Use `--dispositivo sim` para ensaiar os três sem hardware. Segmente
a verificação de energia, USB, quota, perda de um dispositivo e relógio antes
da ordenha. O piloto não usa identificação por radiofrequência.

### Wi-Fi e fila após encerramento

A abertura e o encerramento consultam o Wi-Fi local do NetworkManager uma
vez cada. Não há sondagem de internet em segundo plano durante a ordenha.
O painel registra explicitamente o resultado do encerramento. O notebook
conserva vídeo, eventos e fila mesmo se o Wi-Fi estiver desligado. A ativação
do dispatcher `deploy/70-milk-meter` em
`/etc/NetworkManager/dispatcher.d/70-milk-meter` chama
`milk-meter-sync.service` quando o Wi-Fi sobe. O próprio sincronizador ignora
esse gatilho enquanto houver uma ordenha ativa e tenta os itens elegíveis
após o encerramento. O painel local não recebe cookies nem credenciais.

Envio real vem desligado. Para homologar, configure um JSON **fora do Git,
chmod 600**, legível pelo usuário local do serviço, com `allow_homologation:
true`, `url` da origem HTTPS, `allowed_host` igual ao host autorizado,
`farm_id` e `session_cookie` de uma conta **de homologação**. A sessão deve
ser renovada conforme a política desse ambiente. Configure em
`/etc/milk-meter/painel.conf` tanto `PAINEL_OPCOES=--sync-config /pasta/config.json`
como `SYNC_OPCOES=--sync-config /pasta/config.json`. O export autorizado continua
disponível para abrir uma ordenha offline.

O sincronizador confere a Fazenda via `GET /api/bootstrap` e usa o comando
existente `RecordIndividualMilkMeasurement` em `POST /api/commands`, com
idempotência estável por revisão. Envia somente um item revisado e aceito em
litros, com animal ativo e Controle Leiteiro inequívocos. Anônimos, kg,
duplicidades e itens sem contexto continuam locais. Os eventos e vídeos
permanecem no notebook. Uma rejeição preserva o fato manual remoto e afeta
só o item correspondente. Sem ambiente de homologação autorizado, o
adaptador permanece sem publicar.

Para uso sem painel, após preparar os trabalhadores:

```sh
python3 -m milk_meter --dados "$dados_t1" ordenha iniciar
python3 -m milk_meter --dados "$dados_t1" ordenha encerrar
```

### Critérios antes de usar como registro da Fazenda

1. Repetir a bancada em Debian com três webcams reais e ensaiar uma ordenha
   inteira mais margem. Desconectar o T2 e verificar continuidade do T1/T3 e
   retorno do T2 à mesma associação. Medir FPS real, uso de disco e carga.
2. Em campo, validar T1 com 20–30 ciclos consecutivos e pelo menos 20 pares
   com referência independente e sem troca de identidade. Conferir a
   interpretação da escala de kg com o responsável antes de comparar em L.
3. Repetir com três postos e horários distintos. Conciliar anônimos,
   duplicatas, ações e minutos totais por 100 vacas. Separar cobertura de
   captura, acerto de identidade e cobertura de leitura.
4. Homologar offline → encerramento → Wi-Fi restaurado com conta restrita.
   Confirmar conflito com lançamento manual, resposta perdida e reenvio.
   Habilitar publicação na Fazenda somente após autorização própria.

## Ensaio interativo do operador

```sh
dados_demo_milk="$(mktemp -d)"
python3 -m milk_meter --dados "$dados_demo_milk" demo --porta 8781
```

A demonstração começa com lotes fictícios, mapa e três vínculos de webcam.
Abra Câmeras para trocar as associações ou deixar somente T1. Inicie a ordenha
e observe os ciclos entrarem no histórico sem tocar no teclado. Se quiser
vincular um Animal, use o brinco 001 ou 002. Em uma instalação real, a etapa
de Câmeras lista apenas as webcams de captura do notebook; ao salvar, guarda
a configuração no SQLite. Use `capturar --posto T1` para reaproveitá-la.
