# Continuar no Debian — primeiro ensaio real

Este arquivo é o ponto de retomada para o notebook Debian com **uma webcam
fixa no medidor T1**. A etapa é local e em sombra. Não usa RFID, não grava no
Fazendados remoto e não transforma uma leitura provisória em fato confirmado.

## Teste rápido com uma teteira (comece por aqui)

Abra o atalho **MilkMeter** na área de trabalho, ou rode
`milk_meter/kit-debian/operar.sh`. Se o atalho não existir, crie com
`milk_meter/kit-debian/atalho.sh`. Os dados ficam em `~/milkmeter/dados`.

1. **Com internet, uma vez:** entre com a conta do Fazendados. A Fazenda e as
   vacas vêm dessa conta. Ninguém digita ID. O notebook guarda a sessão, nunca
   a senha, e só pede login de novo após 30 dias sem conectar.
2. **Sessão e Pastos:** turno, lotes e pasto de origem.
3. **Câmeras:** escolha a webcam da T1 e salve. Toque em **Marcar régua**,
   enquadre o frasco inteiro e toque nos traços dos números pedidos (pelo menos
   três, incluindo um alto e um baixo) e no meio do frasco. Confira o valor lido
   e salve. Isso é feito uma vez por câmera; refaça se ela mudar de lugar.
4. **Ordenha:** busque a vaca pelo nome ou brinco e aperte Enter. **Terminar e
   ler** antes de esvaziar o frasco. Confira a linha amarela na foto e aperte
   Enter, ou toque na altura certa, ou digite. Busca sem resultado oferece
   **Cadastrar**. `Ctrl+Enter` começa e termina; `F6` reabre a última leitura.

Se a webcam parar de enviar imagem, tire o cabo USB, espere 5 segundos e coloque
na mesma entrada. A imagem volta sozinha.

Não precisa de internet durante a ordenha. Sem a régua marcada, digite os kg. O programa guarda
uma foto a cada 3 segundos (cerca de 100 MB por hora) e uma foto do instante de
**Terminar**, presa ao registro. Não grava vídeo. Vaca nova criada sem internet
vai para o Fazendados sozinha quando a internet voltar. As leituras em
kg ficam só no notebook.

O restante deste arquivo descreve a captura por vídeo com detecção automática,
que continua disponível e depende de calibração.

## Antes de iniciar

Leia `AGENTS.md`, `MilkMeter-Blueprint/CAMPO.md`,
`MilkMeter-Blueprint/DECISOES.md`, `milk_meter/README.md` e
`milk_meter/DECISOES_LOCAIS.md`. O fluxo de captura preserva ciclo anônimo,
lacuna de imagem, referência em kg e pendência de sincronização.

Em um notebook novo, siga `milk_meter/kit-debian/LEIA-PRIMEIRO.md`: o comando
`fazendados-setup` já instala tudo. Para instalar somente o necessário:

```sh
sudo apt update
sudo apt install -y python3 ffmpeg v4l-utils sqlite3 network-manager
```

Confira a webcam sem abrir o coletor auxiliar ao mesmo tempo:

```sh
v4l2-ctl --list-devices
ls -l /dev/v4l/by-path/
v4l2-ctl -d /dev/v4l/by-path/SEU_DISPOSITIVO --list-formats-ext
```

Use o caminho estável em `/dev/v4l/by-path/`. Não use `/dev/videoN` se o posto
puder reiniciar com outra enumeração.

## Pasta local e configuração inicial

Escolha uma pasta fora do checkout para vídeos, SQLite, previews, eventos e
fila. Dados brutos não entram no Git.

```sh
umask 077
dados_t1="$HOME/milkmeter-t1"
mkdir -p "$dados_t1"
chmod 700 "$dados_t1"
```

O comando de preparação do posto cria a sessão local e registra a Fazenda
configurada em um armazenamento vazio (não migra nem sobrescreve dados da
produção). Use:

```sh
python3 -m milk_meter --dados "$dados_t1" preparar-posto \
  --fazenda ID_DA_FAZENDA
```

O painel pode ser aberto em outro terminal. O navegador só revisa e configura
o posto. A captura não depende dele:

```sh
python3 -m milk_meter --dados "$dados_t1" painel --porta 8781
```

Abra `http://127.0.0.1:8781/`. A sessão é organizada em Sessão, Pastos,
Câmeras, Ordenha, Revisão e Encerramento. Se o export autorizado do
`GET /api/bootstrap` estiver disponível, importe-o antes da sessão e confirme
o primeiro lote, o segundo lote, o turno e o Pasto no mapa. Sem export, deixe
identificação e origem em aberto.

Em Câmeras, o painel lista somente dispositivos V4L de captura encontrados em
`/dev/v4l/by-path/`. A confirmação do responsável grava uma associação
persistente `medidor → webcam e porta USB` no armazenamento local; ela é reutilizada após
reiniciar o painel ou o notebook. Depois disso, T1 pode iniciar sem outra
escolha de câmera:

```sh
python3 -m milk_meter --dados "$dados_t1" capturar \
  --posto T1
```

O fallback explícito continua disponível para o primeiro ensaio, troca de
webcam ou diagnóstico:

```sh
python3 -m milk_meter --dados "$dados_t1" capturar \
  --fazenda ID_DA_FAZENDA --posto T1 \
  --dispositivo /dev/v4l/by-path/SEU_DISPOSITIVO
```

## Calibração do medidor

O frasco da foto usa escala impressa em **kg**. Não converta kg para litros.
`milk_meter/t1-gauge-demo.json` é uma referência provisória baseada na foto e
não é calibração de campo. Confira ao menos seis marcas reais do frasco na
mesma orientação, unidade e resolução da câmera. Só use `validated: true` após
essa conferência.

O baseline de ocupação é separado da calibração da régua. Ele só detecta
subida, queda e vazio. Uma borda de líquido próxima da espuma retorna lacuna.
Uma leitura em kg pode ser exibida como provisória, mas não pode ser publicada
como litros nem confirmada automaticamente.

Ensaio local da foto, sem persistir a imagem no banco:

```sh
python3 -m milk_meter --dados "$dados_t1" ler-foto \
  /pasta-privada/medidor.jpeg --regua /pasta-privada/T1-regua.json
```

## Primeiro ensaio real T1

Faça primeiro um ensaio seco e depois uma ordenha em sombra. O operador segue
a rotina habitual. Nenhuma tela, validação, pergunta ou nome é obrigatório
durante o ciclo.

```sh
python3 -m milk_meter --dados "$dados_t1" capturar \
  --posto T1 \
  --baseline /pasta-privada/T1-baseline.json \
  --regua /pasta-privada/T1-regua.json \
  --resolucao 1280x720 --fps 10
```

Para um ensaio sem calibração, omita `--baseline` e `--regua`. O vídeo ainda
deve ser gravado, e a ausência deve aparecer como lacuna detectável. Interrompa
com `Ctrl+C` somente fora de risco físico. Os segmentos ficam em
`$dados_t1/camera/T1/`, e o preview em
`$dados_t1/preview.png`.

O início e o encerramento consultam o estado do Wi-Fi uma única vez. Sem Wi-Fi,
o painel informa que a fila e as evidências ficaram locais. Não desligue o
notebook antes de encerrar a sessão ou copiar a pasta.

## Validação obrigatória

Confira contagem externa, primeiro ciclo, último ciclo e todos os casos
difíceis. Inclua ciclos anônimos, espuma alta, frasco ilegível, câmera
desconectada, reinício e troca de linha. A primeira passagem deve atingir dez
ciclos observáveis sem teclado e seguir para o próximo ciclo. Depois, faça
20–30 ciclos reais consecutivos com referência humana independente.

```sh
python3 -m unittest discover -v
python3 -m milk_meter --dados "$dados_t1" csv \
  > /pasta-privada/ciclos-T1.csv
sqlite3 "$dados_t1/t1.sqlite" 'PRAGMA integrity_check;'
```

Meça ações do operador por vaca, ciclos sem identidade, lacunas, duplicatas,
vínculos errados, minutos de revisão e minutos totais por 100 vacas. Preserve
vídeos e referências fora do Git. Não habilite sincronização real antes de
homologar conflito, resposta perdida, reenvio idempotente e isolamento da
Fazenda.

## Depois do T1

Quando o primeiro posto estiver estável, instale uma webcam fixa por medidor e
execute três processos independentes:

```sh
python3 -m milk_meter --dados /var/lib/milk-meter \
  capturar --fazenda ID_DA_FAZENDA --posto T1 --dispositivo /dev/v4l/by-path/T1
python3 -m milk_meter --dados /var/lib/milk-meter \
  capturar --fazenda ID_DA_FAZENDA --posto T2 --dispositivo /dev/v4l/by-path/T2
python3 -m milk_meter --dados /var/lib/milk-meter \
  capturar --fazenda ID_DA_FAZENDA --posto T3 --dispositivo /dev/v4l/by-path/T3
```

Cada câmera tem lock físico, vídeo, preview e lacunas próprios. Um defeito em
T2 não interrompe T1 ou T3. A interface mostra as três câmeras e aprende o
vínculo por posto depois que o responsável confirma o dispositivo. O plano
continua sem RFID.

## Entrega ao próximo Codex

Leve o checkout e este arquivo. Não copie `.env`, cookies, senhas, vídeos,
SQLite, WAL/SHM ou referências reais para o Git. O próximo trabalho deve
começar por `git status`, `python3 -m unittest discover -v`,
`v4l2-ctl --list-devices` e um ensaio `--dispositivo sim` separado do diretório
real.

Skills sugeridas para a continuação são `fazendados-field-ux`,
`fazendados-application-patterns`, `fazendados-domain` e `handoff`.

## Usar o cadastro do Cafezinho no ensaio

O Cafezinho de produção tem a Vaca-teste no Lote 1, brinco **333**. Reuse
esse Animal para verificar a busca. Não crie outro registro para o mesmo
teste.

A demonstração aceita um snapshot privado com `demo --snapshot
/pasta-privada/catalogo.json`. Para usar a conexão autenticada, configure no
painel o host verificado no Railway e a Fazenda local. Na etapa **Sessão**,
abra **Conectar ao Fazendados**. O painel usa a API de login existente,
verifica o ID da Fazenda e só então atualiza o cache. O login vale enquanto
o processo do painel estiver rodando. O cadastro e o mapa seguem disponíveis
offline no cache. Neste painel, a senha e o cookie não vão para disco, Git ou log.
A tela diária guarda só o token da sessão em `~/milkmeter/dados/sessao.json`.

Com a sessão autenticada, a busca pode cadastrar explicitamente um Animal
ausente usando o comando auditado do Fazendados. Um Animal já cadastrado
é reaproveitado. Falha no cadastro remoto deixa o ciclo anônimo disponível
para revisão. Rode a primeira experiência com leituras em modo sombra.
Sinais e volumes da demonstração nunca entram no Controle leiteiro real.

## Terminal de operação

Na ordenha, use **F1–F3**, digite nome ou brinco e confirme com **Enter**.
Selecione explicitamente com as setas quando a busca apresentar homônimos.
**Ctrl+1–3** também abrem a busca no posto. O card vermelho marca uma leitura
anônima em andamento e a captura continua. Nenhuma seleção é necessária
para gravar o ciclo. Teste as teclas físicas no Debian em Chrome quiosque
antes de ir a campo. Exemplo para um perfil dedicado:

```sh
chromium --kiosk --no-first-run --app=http://127.0.0.1:8781/
```

Abra o modo `demo` para ensaiar a operação sem câmeras. Litros na demonstração
são sintéticos. A régua real continua registrando a unidade que foi calibrada.

### Sincronização no primeiro teste

Para usar a integração autenticada, inicie o painel com
`--fazendados-url https://fazendados-production.up.railway.app --sincronizar-medicoes`
e conecte o Cafezinho na etapa Sessão. O cache permite buscar offline depois
do primeiro login. Mantenha o painel aberto para o conector que guarda a
sessão em memória. A fila publica apenas referências em litros aceitas por
uma pessoa, com Animal e Controle leiteiro compatíveis. Leituras de webcam
em kg, ciclos anônimos e resultados da demonstração ficam locais. Antes
da ordenha oficial, confira esses casos e a reconexão com um registro real
autorizado.

### Converter a leitura do Waikato de kg para L

A escala bovina do Waikato Mk V indica a massa total estimada pelo medidor
proporcional. Leia a superfície líquida, abaixo da espuma. O ensaio de
água do manual confere o medidor e não mede a densidade do leite.

`L = kg ÷ densidade em kg/L`. A referência bovina ICAR de 1,030 kg/L
permite estimar 11,6 kg como 11,3 L. Essa estimativa não é publicável.

1. Confira o modelo do frasco, a câmera vinculada e o ensaio do medidor
   conforme o manual. Identifique o frasco e meça a densidade do leite com
   referência independente e temperatura conhecida nas condições de uso.
2. Em outra série, compare pelo menos 10 leituras do Waikato em kg com
   o volume de referência independente em L. Anote os pares em CSV privado
   com cabeçalho `kg_waikato,litros_referencia`, usando ponto decimal.
   Não gere a coluna de referência com a fórmula que está sendo testada.
3. Após o ensaio, ative o perfil local:

```sh
python3 -m milk_meter --dados "$dados_t1" validar-conversao \
  --posto T1 --medidor ID_DO_FRASCO --densidade DENSIDADE_MEDIDA \
  --pares /pasta-privada/pares.csv
```

Os limites deste piloto são faixa mínima de 5 kg, viés absoluto até 1%
e desvio individual até 3% após arredondamento para 0,1 L. Esses limites
são critérios do projeto, separados da certificação ICAR e do teste com
água do fabricante. O perfil vale para a câmera vinculada, o frasco
declarado e a faixa ensaiada, a partir da sua ativação. Repita o ensaio
se trocar o frasco, a câmera ou as condições de medição. Excluir o arquivo
local `conversao-T1.json` desativa novas conversões; as revisões anteriores
preservam seu cálculo e perfil.

O Fazendados recebe o valor convertido somente após aceitar uma referência
humana em kg. A revisão preserva a massa original, densidade e perfil. A
estimativa óptica continua uma proposta.
