# Controle Fuzzy de Nível de Reservatório (C213 – Trabalho Final)

Controle de **nível de um reservatório** com lógica fuzzy. A planta é de 1ª ordem, com os parâmetros `a` e `b`, e foi calibrada pelo setpoint médio, como pede o material *Calibração da Planta Simulada*.

## Divisão do trabalho

| Parte | Integrante | Conteúdo | Arquivos |
|---|---|---|---|
| 1 | Mateus Mendonça | Aplicação, variáveis, set points, modelagem e calibração da planta (4.1 a 4.3, 4.8, 4.11) | `planta_reservatorio.py`, `calibracao_planta.py` |
| 2 | Matheus José Almeida Finamor | Projeto fuzzy, simulação em malha fechada e resultados (4.4 a 4.7, 4.10) | `controlador_fuzzy.py`, `funcoes_pertinencia.py`, `main_simulacao.py` |
| 3 | Luiz Gustavo de Oliveira Costa | ESP32 com MQTT e dashboard (4.8.1, 4.9) | `esp32_wokwi/`, `dashboard/`, `simulador_esp32.js` |

## Estrutura

| Arquivo | O que faz |
|---|---|
| `planta_reservatorio.py` | Planta discreta `h[k] = a·h[k−1] + b·u[k] − d`, saturações e funções de regime permanente |
| `calibracao_planta.py` | Roteiro de calibração pelo SP médio (passos 0 a 6 do material) e gráfico em malha aberta |
| `controlador_fuzzy.py` | Mamdani escrito à mão (sem skfuzzy): fuzzificação, inferência, defuzzificação por centroide |
| `funcoes_pertinencia.py` | Gráficos das funções de pertinência, matriz de regras e superfície de controle |
| `main_simulacao.py` | Malha fechada nos 3 SPs, métricas (ts, sobressinal, erro de regime), ensaio de perturbação |
| `esp32_wokwi/sketch.ino` | Mesmo controlador em C/C++ no ESP32, com MQTT, organizado em leitura → fuzzificação → inferência → defuzzificação → atuação → publicação |
| `dashboard/` | Dashboard web (MQTT + Chart.js): edita os 3 SPs, escolhe o SP ativo, mostra nível, erro, Δe, bomba e gráficos em tempo real, exporta CSV |
| `simulador_esp32.js` | Opcional: faz o papel do ESP32 em Node.js para testar o dashboard sem abrir o Wokwi |

As três implementações (Python, ESP32 e Node) foram conferidas e dão **o mesmo resultado numérico** em cada passo.

## Como rodar

```bash
pip install matplotlib
python calibracao_planta.py        # contas da calibração + gráfico
python funcoes_pertinencia.py      # gráficos do projeto fuzzy
python main_simulacao.py           # 3 SPs + perturbação (use --mostrar para abrir as janelas)
```

- **Wokwi:** crie um projeto ESP32 e cole os três arquivos da pasta `esp32_wokwi/`: `sketch.ino`, `diagram.json` e `libraries.txt` (PubSubClient).
- **Dashboard:** abra `dashboard/index.html` no navegador, clique em *Enviar set points*, escolha o SP e clique em *Iniciar*.
- **Sem Wokwi:** rode `npm install` e depois `node simulador_esp32.js`.
- **Broker público:** se outro grupo usar o mesmo broker, troque o prefixo `finamor/reservatorio/` em `esp32_wokwi/sketch.ino`, `dashboard/app.js` e `simulador_esp32.js`.

---

## Material para o relatório

### 4.1 Aplicação
Uma caixa d'água abastece uma rede de consumo. Os componentes são:
- **Sensor:** nível (ultrassônico ou boia), em % da altura.
- **Atuador:** bomba com acionamento PWM/inversor, de 0 a 100%.
- **Perdas:** a válvula de saída escoa mais quanto mais cheio está o tanque, e o consumo da rede retira água.

É um problema de controle porque o consumo varia. Sem realimentação, o tanque esvazia (falta água) ou transborda (desperdício). Com a bomba ligada direto em 100%, ela liga e desliga o tempo todo.

### 4.2 Variáveis

| Variável | Tipo | Faixa |
|---|---|---|
| Nível h | controlada | 0 a 100% |
| Bomba u | manipulada | 0 a 100% |
| Consumo d | perturbação | 0 a 0,6 %/s (nominal 0,15) |
| Escoamento pela válvula (1−a)·h | perturbação interna | depende de h |

Diagrama de blocos: SP → (+) → e → [Fuzzy: e, Δe] → u → [Reservatório] → h → realimentação (−), com d entrando na planta.

### 4.3 Set points
- SP1 = 30% (baixo)
- SP2 = 50% (médio)
- SP3 = 70% (alto)

### 4.8 / 4.11 Planta e significado dos termos
O ponto de partida é o balanço de massa `A·dh/dt = Q_bomba − h/R − Q_consumo`. Discretizando com dt = 1 s:

- **a = 1 − dt/(A·R) = 0,97:** a cada segundo, 3% do nível escoa pela válvula. A constante de tempo é τ ≈ 33 s. Um valor próximo de 1 indica um tanque com bastante inércia.
- **b·u:** água que a bomba adiciona. Com b = 0,033, a bomba a 100% sobe 3,3 pontos/s.
- **−d:** consumo da rede, retirado a cada passo (0,15 %/s nominal).

### Calibração pelo SP médio
Com SPméd = 50%, uméd = 50% e a = 0,97:

**b = ((1−a)·SPméd + d)/uméd = (0,03·50 + 0,15)/50 = 0,033**

| SP | Bomba no equilíbrio |
|---|---|
| 30% | 31,8% |
| 50% | 50,0% |
| 70% | 68,2% |

Nos extremos, a bomba a 100% levaria o nível a 105% (o tanque transborda, então há autoridade de controle). Com a bomba a 0%, o nível iria a −5%, ou seja, o tanque esvazia.

**Por que a = 0,97 e não 0,90:** com 0,90, o controlador fuzzy PD ficou oscilando ou deixou de 3 a 10% de erro de regime. O erro de regime desse controlador é proporcional a (1−a). Um tanque real tem mais inércia que o exemplo da sala, então a escolha é fisicamente justificável.

### 4.4 a 4.7 Projeto fuzzy
- **Entradas:**
  - e = SP − h (universo ±50%)
  - Δe = e[k] − e[k−1] (universo ±10 %/s)
- **Saída:** u (0 a 100%), com 5 termos: MB, B, M, A, MA. O termo **M fica centrado em 50%**, que é o ponto onde a planta foi calibrada.
- **Erro:** os termos NP/PP têm pico em ±1% e o "grande" começa em ±10%. Isso dá alta resolução perto do SP, onde se decide o erro de regime, e bomba no limite quando está longe.
- **Δe:** o termo pequeno é ±2 %/s, porque a bomba no máximo muda o nível cerca de 3,3 %/s.
- **Inferência:** AND = mínimo, implicação = mínimo, agregação = máximo. Defuzzificação pelo centroide, com passo de 1%.

Base de regras (linhas = e, colunas = Δe):

| e \ Δe | NG | NP | Z | PP | PG |
|---|---|---|---|---|---|
| **NG** | MB | MB | MB | MB | B |
| **NP** | MB | B | B | M | A |
| **Z** | B | B | M | A | A |
| **PP** | B | M | A | A | MA |
| **PG** | A | MA | MA | MA | MA |

Exemplos de justificativa:
- **e = Z, Δe = Z → M:** o nível está no SP e parado, então a bomba fica no ponto de equilíbrio calibrado.
- **e = PG, Δe = NP → MA:** falta muita água e o nível sobe devagar, então a bomba vai ao máximo.
- **e = PG, Δe = NG → A:** ainda falta muita água, mas o nível já sobe rápido, então a bomba alivia um pouco para não passar do SP.
- **e = NP, Δe = PG → A:** o nível está um pouco acima do SP, mas despencando (consumo alto), então a bomba já se antecipa.

### 4.10 Resultados (`main_simulacao.py`, tanque vazio no início)

| SP | Nível final | Bomba | Erro de regime | Sobressinal | ts (2%) |
|---|---|---|---|---|---|
| 30% | 30,74% | 32,5% | −0,74% | 0% | 16 s |
| 50% | 50,00% | 50,0% | 0,00% | ≈0% | 29 s |
| 70% | 69,26% | 67,5% | +0,74% | 0% | 56 s |

Perturbação: com o consumo dobrando em t = 150 s no SP2, a queda máxima foi de 0,15% e o novo erro de regime ficou em +0,14%.

**Análise:**
- O erro de regime é zero no SP médio e pequeno nos extremos. Isso é esperado num fuzzy PD, que não tem ação integral (ver seção 8 do material). A calibração pelo SP médio é o que mantém esse erro pequeno e simétrico.
- O SP3 é o mais lento porque precisa encher mais. Além disso, a bomba chega a no máximo cerca de 92%, porque o centroide do termo MA nunca atinge 100%. Essa é uma limitação conhecida da defuzzificação por centroide.
- Para zerar o erro de regime, seria preciso acrescentar a integral do erro (fuzzy PI/PID). Isso pode ser citado como melhoria futura.

> **Lembrete:** o enunciado exige declarar no relatório o uso de IA, e o grupo precisa saber explicar cada escolha acima.
