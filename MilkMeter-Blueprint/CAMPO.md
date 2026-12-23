# Folha de campo • T1
Data ____ Turno ____ Operador ____ Observador ____ Posto ____ Unidade ____ d ____ Hora local ____ Configuração óptica ____

## P0 • contrato do software antes do piloto
- Uma tela, sem mouse. F1–F3 escolhem conjunto, campo dentro do cartão, busca local por brinco exato e nome sem acento, mostrar ambos. Digitar substitui seleção e Enter confirma. Mudança de identidade gera versão auditável e opção desfazer sem modal. F4 lado, posição explícita, F6 corrige referência, Esc cancela edição. Histórico e pendências no rodapé. Ctrl+Enter apenas contingência manual.
- Cinza livre, azul medindo com identificação pendente, azul identificado em medição, amarelo revisar, verde salvo localmente. Escrever estado e ícone de sincronização separados. Exibir tempo desde último quadro, espaço livre, preview, ligação câmera–posto e tecla no botão. Não depender só de cor.
- Início e drenagem automáticos por padrão. Registrar vídeo contínuo segmentado como contingência se o detector falhar. Marcações opcionais exclusivas do observador. Registrar timestamps, ID de ciclo, sessão, posto, lado, vaga, vaca opcional, unidade, referência humana, problemas e vídeo. Manter início sem nome. Não sobrescrever eventos. Gravar local primeiro em SQLite com transações e export CSV. Separar lavagem e pausa. Recuperar abertos como pendentes após queda.
- Aceite com replay de 10 ciclos: normal, espuma alta, sem nome, nomes iguais, troca corrigida, vaga 2 vazia, drenagem parcial, câmera desconectada, reinício e rede ausente. Verificar um ciclo por evento real, ausência de publicação e manutenção dos dados. Não levar o protótipo como registro oficial.
- O operador não digita nenhum dos comandos abaixo. O vídeo continua sem eventos manuais e pode ser segmentado depois. Se a interface atrasar, um observador pode usar o coletor abaixo para uma sessão exploratória. Ele não detecta nível, não sincroniza e não implementa P0 completo.

## Ensaio seco no Debian já preparado
    sudo apt update && sudo apt install -y ffmpeg v4l-utils
    python3 coletar.py T1 sim
    v4l2-ctl --list-devices
    ls -l /dev/v4l/by-path/
    v4l2-ctl -d /dev/video2 --list-formats-ext
    v4l2-ctl -d /dev/video2 --list-ctrls-menus
    df -h "$HOME"
    FPS=10 RES=1280x720 python3 coletar.py T1 /dev/video2

Substitua o dispositivo pelo caminho by-path correto e selecione MJPG e FPS anunciados pela câmera. Sem MJPG, adapte o comando e teste CPU antes. Não abra duas vezes a mesma câmera. Informe um comando por linha com Enter.

    i E2 A017
    n espuma alta
    l 12,4 kg
    d
    q

i inicia na posição real E2 com código pseudônimo A017. Use código temporário único se desconhecida. l registra referência independente com unidade impressa ou l ? se ilegível. d logo depois da drenagem completa. Parcial recebe n parcial. q fecha a sessão inteira. MKV de 30 s, eventos, tempos relativos aproximados, lista de segmentos e logs em ~/milk-campo/real. Para simulação, pasta sim. Vídeo contínuo entre vacas, sem áudio. Pare nas pausas longas. Atraso de digitação e abertura da câmera exige alinhar visualmente na revisão. Testar com gesto diante da lente e n sincronismo. Não enquadrar pessoas.

## Dia do teste
- [ ] T−40 min • responsável da fazenda aprova fixação. Lente limpa. Relógio, bateria, rede desligada para ensaio, suspensão desativada durante sessão. Verificar disco. Grave 2 min, confira reprodução e tamanho com du -sh. Reserve tamanho × duração prevista / 2 min × 1,5. MJPEG pode ocupar muitos GB. Se insuficiente, reduza FPS suportado ou faça blocos menores.
- [ ] T−20 • filmar régua vazia e marcas de calibração. Comparar as três luzes sem interferir no manejo. Verificar contraluz das aberturas do galpão, reflexo da janela e listras do LED. Salvar parâmetros reais com v4l2-ctl -d /dev/video2 --all. Travar controles suportados após ajuste. Não mudar configuração sem marcar versão.
- [ ] T−5 • assistir ao último trecho, conferir imagem em foco e CSV. Medir se a webcam está realmente gravando pelo crescimento dos arquivos. Registrar uma referência simulada. Sem confirmação, corrigir a coleta fora do fluxo e manter a ordenha habitual.
- [ ] Durante • operador segue rotina habitual. Observador marca início e identidade, lê à altura da escala sem ver previsão, registra valor imediatamente antes de drenar e marca fim. Não pedir para segurar a drenagem. Se espuma impedir leitura, registrar ? e motivo. Anotar se houve tempo de assentamento. Segunda pessoa lê independentemente ao menos 5 casos fáceis e difíceis. Após 3 vacas verificar pareamento, depois a cada 10. Incluir falhas consecutivas no denominador.
- [ ] Parar se obstrução, calor anormal, água, cabo solto, frasco deslocado, risco ao animal ou interferência na rotina. Não deixar falha de software atrasar ordenha.
- [ ] Fim • q, comparar ciclos com caderno, reproduzir primeiro, último e falhas. Copiar pasta para segundo armazenamento autorizado e conferir integridade. Tratar dados conforme prazo acordado. Nunca subir vídeo real para Git ou serviços externos por padrão.
- [ ] Debrief de 5 min • Em qual vaca a leitura foi difícil? O que fez você distinguir espuma? Quando faltou uma mão? Qual correção seria mais rápida? Algum suporte atrapalhou? Anotar segundos extras, erros de identidade, quadros perdidos e 3 mudanças com responsável. Modificar uma variável por rodada.
