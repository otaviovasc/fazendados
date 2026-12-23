# MilkMeter × Fazendados | plano de execução
Meta operacional • zero interações obrigatórias durante o ciclo. Aproveitar o contexto já disponível no Fazendados. Identificação opcional por teclado enquanto faltar evidência automática. Resolver exceções depois, em lote. Até passar pela validação, prevalece o registro manual.

**Faça agora** — extraia esta pasta como blueprint/ na raiz do Fazendados. Rode codex nessa raiz e cole o conteúdo de INICIO.txt. O repositório não foi inspecionado na elaboração do kit. Nenhum nome de rota ou tabela aqui é contrato existente.

| Marco | Entrega verificável | Condição de avanço |
|---|---|---|
| 0 • bancada | 1 webcam, Debian 13, ensaio gravado e recuperável | dúvidas registradas com defaults, 10 ciclos simulados, inclusive falhas |
| 1 • campo | 1 posto, 20–30 ciclos consecutivos de uma ordenha, planilha e vídeos | pelo menos 20 pares vídeo + referência utilizáveis, zero mistura de IDs. Repetir se necessário |
| 2 • visão | comparação cega entre regra e modelo | erro, cobertura e casos difíceis relatados em sessões inéditas |
| 3 • escala | 3 postos, ~100 vacas/sessão | ensaio de carga, falhas isoladas e critérios de VALIDACAO.md |
| 4 • integração | homologação, depois escrita gradual autorizada | reconciliação por vaca, sessão e unidade. Reversão ensaiada |

Os números são metas propostas para discussão, sem equivalência a certificação. Em 100 vacas com três conjuntos espere cerca de 33 ciclos por conjunto, não 100 amostras no piloto.

## Ponto de controle metrológico
Na foto parece haver “kg”. O manual Waikato Mk V lista frasco 42 kg, orienta ler o nível líquido, ignorar espuma e aguardar quando excessiva. Identificação por foto é provisória. Fotografar placa, unidade, primeira e última graduação de CADA frasco. Não presumir que 30 cm úteis sejam lineares nem que a altura no frasco represente diretamente o volume físico coletado. O medidor pode ser proporcional.

Manter a interface comercial e o histórico em litros conforme solicitado. Na coleta registrar número e unidade impressa em campos técnicos separados. Sem conversão automática. Se a escala for kg e o destino L, segurar a publicação até existir referência volumétrica independente e regra validada pelo responsável. Auditar também a convenção histórica sem editar registros. A concordância com o operador mede leitura da régua. Para alegar produção real, comparar em separado com referência calibrada independente, na mesma unidade, com técnico de ordenha, sem improvisar desvios no circuito.

Fontes de referência
- [Manual Mk V, seções 4 e 5, passo de leitura](https://www.quality-certification.com/Meter_Manuals/Waikato%20MKV%20Technical%20Manual%20C.pdf)
- [ICAR seção 11, avaliação de medidores](https://www.icar.org/Guidelines/11-Milk-Recording-Devices.pdf)

## Ordem de uso
1. INICIO.txt e DECISOES.md com o Codex.
2. MONTAGEM.md para compras e bancada.
3. CAMPO.md para imprimir e levar. coletar.py é um gravador auxiliar independente. O software integrado ainda precisa ser desenvolvido.
4. VALIDACAO.md para anotação, testes, três câmeras e liberação. Use rotulos.csv e resultados.csv como modelos. Mantenha dados reais fora do Git.

## Revisão assistida
Com OpenCV gráfico no Debian e vídeo orientado com topo para cima, execute na pasta blueprint. O tempo em segundos é relativo ao segmento. Exemplo:

    python3 marcar.py /caminho/000001.mkv 4.2 ciclo01 T1 pessoaA cal01 reflexo

Clique no topo da espuma e na superfície líquida na mesma coluna. S grava junto ao vídeo. Repita em mais duas colunas. Sem espuma clique duas vezes no mesmo nível. R limpa, I ilegível, Q sai. Se capturou em retrato com imagem deitada, gere cópia vertical primeiro com ffmpeg -i original.mkv -vf transpose=1 vertical.mkv (use 2 para giro inverso), mantendo essa mesma orientação na calibração. Não altere o original.

Copie resultados.csv para fora do repo. Uma linha por ciclo real, incluindo perdidos. Use ponto decimal, divisão local positiva e valores na mesma unidade. Previsão vazia para ausência de leitura automática, referência vazia se ilegível. autônomo correto, erro de ID e duplicata são 0 ou 1 após auditoria. Segundos e ações são totais daquele ciclo. Desconhecido fica em branco. Rode python3 avaliar.py /caminho/resultados.csv e compare também subconjuntos de espuma e turno. O relatório separa pares avaliáveis do total, e expressa tempo, ações e percentuais por 100 ciclos.
