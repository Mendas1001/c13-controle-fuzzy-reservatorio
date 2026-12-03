// ==========================================================
// CONTROLE FUZZY DE NIVEL DE RESERVATORIO - ESP32 (Wokwi)
// Planta simulada: h[k] = a*h[k-1] + b*u[k] - d
// Controlador: Mamdani, entradas erro e variacao do erro,
//              saida potencia da bomba (0-100 %), centroide
// Comunicacao: MQTT (broker publico HiveMQ)
// ==========================================================

#include <WiFi.h>
#include <PubSubClient.h>

// ---------------- WiFi / MQTT ----------------
const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASSWORD = "";
const char* MQTT_BROKER = "broker.hivemq.com";
const int MQTT_PORT = 1883;

// Troque o prefixo se outro grupo usar o mesmo broker publico
#define PREFIXO "finamor/reservatorio/"
const char* TOPICO_TELEMETRIA = PREFIXO "telemetria";
const char* TOPICO_SETPOINTS  = PREFIXO "cmd/setpoints";   // "30;50;70"
const char* TOPICO_SP_ATIVO   = PREFIXO "cmd/sp_ativo";    // "1", "2" ou "3"
const char* TOPICO_CONSUMO    = PREFIXO "cmd/consumo";     // ex.: "0.30"
const char* TOPICO_INICIAR    = PREFIXO "cmd/iniciar";
const char* TOPICO_PAUSAR     = PREFIXO "cmd/pausar";
const char* TOPICO_RESET      = PREFIXO "cmd/reset";

WiFiClient espClient;
PubSubClient mqtt(espClient);

// ---------------- Planta (calibrada pelo setpoint medio) ----------------
const float A_PLANTA = 0.97;    // inercia: 3 % do nivel escoa pela valvula por passo
const float B_PLANTA = 0.033;   // ganho da bomba: ((1-a)*50 + d)/50
const float D_NOMINAL = 0.15;   // consumo nominal da rede (% por passo)
const float DT = 1.0;           // 1 passo = 1 s simulado
const unsigned long PASSO_MS = 250;      // 1 s simulado a cada 250 ms (4x mais rapido)
const unsigned long PUBLICA_MS = 500;

float nivel = 0.0;              // h[k]   (%)
float bomba = 0.0;              // u[k]   (%)
float consumo = D_NOMINAL;      // d      (% por passo)

// ---------------- Setpoints ----------------
float setpoints[3] = {30.0, 50.0, 70.0};
int spAtivo = 1;                // indice 0..2 (comeca no SP2)

// ---------------- Variaveis do controle ----------------
float erro = 0.0;
float erroAnterior = 0.0;
float deltaErro = 0.0;
bool rodando = false;
bool primeiroPasso = true;
float tempoSim = 0.0;

// ==========================================================
// FUNCOES DE PERTINENCIA
// ==========================================================
float limitar(float v, float mn, float mx) {
  if (v < mn) return mn;
  if (v > mx) return mx;
  return v;
}

float triangular(float x, float a, float b, float c) {
  if (x == b) return 1.0;
  if (x <= a || x >= c) return 0.0;
  if (x < b) return (x - a) / (b - a);
  return (c - x) / (c - b);
}

float trapezoidal(float x, float a, float b, float c, float d) {
  if (x >= b && x <= c) return 1.0;
  if (x <= a || x >= d) return 0.0;
  if (x < b) return (x - a) / (b - a);
  return (d - x) / (d - c);
}

// Termos de entrada: 0=NG 1=NP 2=Z 3=PP 4=PG
// Termos de saida:   0=MB 1=B  2=M 3=A  4=MA
const char* NOME_SAIDA[5] = {"MB", "B", "M", "A", "MA"};

// Linhas = erro, colunas = variacao do erro (igual ao Python)
const int REGRAS[5][5] = {
  //        NG  NP  Z  PP  PG   (variacao do erro)
  /*NG*/  {  0,  0, 0,  0,  1 },
  /*NP*/  {  0,  1, 1,  2,  3 },
  /*Z */  {  1,  1, 2,  3,  3 },
  /*PP*/  {  1,  2, 3,  3,  4 },
  /*PG*/  {  3,  4, 4,  4,  4 }
};

float pertinenciaSaida(int termo, float z) {
  switch (termo) {
    case 0: return trapezoidal(z, 0, 0, 0, 25);
    case 1: return triangular(z, 0, 25, 50);
    case 2: return triangular(z, 25, 50, 75);
    case 3: return triangular(z, 50, 75, 100);
    default: return trapezoidal(z, 75, 100, 100, 100);
  }
}

// ==========================================================
// 1) LEITURA
// ==========================================================
void leitura() {
  // Em uma planta real aqui estaria o sensor de nivel (ultrassonico, boia...).
  // Na simulacao o "sensor" e o proprio estado da planta.
  float sp = setpoints[spAtivo];
  erro = sp - nivel;                       // e > 0: falta agua
  if (primeiroPasso) {
    erroAnterior = erro;
    primeiroPasso = false;
  }
  deltaErro = erro - erroAnterior;         // de > 0: nivel caindo
  erroAnterior = erro;
}

// ==========================================================
// 2) FUZZIFICACAO
// ==========================================================
void fuzzificarErro(float e, float g[5]) {
  e = limitar(e, -50.0, 50.0);
  g[0] = trapezoidal(e, -50, -50, -10, -1);
  g[1] = triangular(e, -10, -1, 0);
  g[2] = triangular(e, -1, 0, 1);
  g[3] = triangular(e, 0, 1, 10);
  g[4] = trapezoidal(e, 1, 10, 50, 50);
}

void fuzzificarDelta(float de, float g[5]) {
  de = limitar(de, -10.0, 10.0);
  g[0] = trapezoidal(de, -10, -10, -8, -2);
  g[1] = triangular(de, -8, -2, 0);
  g[2] = triangular(de, -2, 0, 2);
  g[3] = triangular(de, 0, 2, 8);
  g[4] = trapezoidal(de, 2, 8, 10, 10);
}

// ==========================================================
// 3) INFERENCIA (AND = min, agregacao entre regras = max)
// ==========================================================
void inferencia(const float ge[5], const float gd[5], float ativ[5]) {
  for (int s = 0; s < 5; s++) ativ[s] = 0.0;
  for (int i = 0; i < 5; i++) {
    if (ge[i] == 0.0) continue;
    for (int j = 0; j < 5; j++) {
      float forca = fminf(ge[i], gd[j]);
      int s = REGRAS[i][j];
      if (forca > ativ[s]) ativ[s] = forca;
    }
  }
}

// ==========================================================
// 4) DEFUZZIFICACAO PELO CENTROIDE (universo 0..100 %, passo 1 %)
// ==========================================================
float defuzzificar(const float ativ[5]) {
  float num = 0.0, den = 0.0;
  for (int i = 0; i <= 100; i++) {
    float z = (float)i;
    float mu = 0.0;
    for (int s = 0; s < 5; s++) {
      if (ativ[s] > 0.0) {
        float corte = fminf(ativ[s], pertinenciaSaida(s, z));  // implicacao Mamdani
        if (corte > mu) mu = corte;                             // agregacao (max)
      }
    }
    num += z * mu;
    den += mu;
  }
  if (den == 0.0) return 50.0;
  return num / den;
}

// ==========================================================
// 5) ATUACAO + PLANTA
// ==========================================================
void atuacao(float u) {
  bomba = limitar(u, 0.0, 100.0);          // saturacao fisica da bomba
  float h = A_PLANTA * nivel + B_PLANTA * bomba - consumo;
  nivel = limitar(h, 0.0, 100.0);          // tanque nao fica negativo nem passa de 100 %
  tempoSim += DT;
}

void passoDeControle() {
  float ge[5], gd[5], ativ[5];
  leitura();
  fuzzificarErro(erro, ge);
  fuzzificarDelta(deltaErro, gd);
  inferencia(ge, gd, ativ);
  float u = defuzzificar(ativ);
  atuacao(u);
}

// ==========================================================
// 6) PUBLICACAO
// ==========================================================
void publicacao() {
  char json[400];
  snprintf(json, sizeof(json),
           "{\"t\":%.0f,\"rodando\":%s,\"nivel\":%.3f,\"sp\":%.2f,\"spAtivo\":%d,"
           "\"sp1\":%.2f,\"sp2\":%.2f,\"sp3\":%.2f,\"erro\":%.3f,\"deltaErro\":%.3f,"
           "\"bomba\":%.2f,\"consumo\":%.3f,\"a\":%.3f,\"b\":%.4f}",
           tempoSim, rodando ? "true" : "false", nivel, setpoints[spAtivo], spAtivo + 1,
           setpoints[0], setpoints[1], setpoints[2], erro, deltaErro,
           bomba, consumo, A_PLANTA, B_PLANTA);
  mqtt.publish(TOPICO_TELEMETRIA, json);
}

// ==========================================================
// COMANDOS DO DASHBOARD
// ==========================================================
void resetar() {
  rodando = false;
  nivel = 0.0;
  bomba = 0.0;
  consumo = D_NOMINAL;
  erro = erroAnterior = deltaErro = 0.0;
  primeiroPasso = true;
  tempoSim = 0.0;
  Serial.println("Reset: tanque vazio, consumo nominal.");
}

void aoReceber(char* topico, byte* payload, unsigned int len) {
  String msg;
  for (unsigned int i = 0; i < len; i++) msg += (char)payload[i];
  msg.trim();
  String t = String(topico);
  Serial.printf("MQTT <- %s : %s\n", topico, msg.c_str());

  if (t == TOPICO_INICIAR) {
    rodando = true;
  } else if (t == TOPICO_PAUSAR) {
    rodando = false;
  } else if (t == TOPICO_RESET) {
    resetar();
  } else if (t == TOPICO_SP_ATIVO) {
    int n = msg.toInt();
    if (n >= 1 && n <= 3) spAtivo = n - 1;
  } else if (t == TOPICO_CONSUMO) {
    consumo = limitar(msg.toFloat(), 0.0, 2.0);
  } else if (t == TOPICO_SETPOINTS) {
    // formato "sp1;sp2;sp3"
    int p1 = msg.indexOf(';');
    int p2 = msg.indexOf(';', p1 + 1);
    if (p1 > 0 && p2 > p1) {
      setpoints[0] = limitar(msg.substring(0, p1).toFloat(), 0.0, 100.0);
      setpoints[1] = limitar(msg.substring(p1 + 1, p2).toFloat(), 0.0, 100.0);
      setpoints[2] = limitar(msg.substring(p2 + 1).toFloat(), 0.0, 100.0);
    }
  }
}

void conectarWiFi() {
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Conectando ao WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }
  Serial.println(" ok");
}

void conectarMQTT() {
  while (!mqtt.connected()) {
    String id = "esp32-reservatorio-" + String(random(0xffff), HEX);
    Serial.print("Conectando ao MQTT... ");
    if (mqtt.connect(id.c_str())) {
      Serial.println("ok");
      mqtt.subscribe(PREFIXO "cmd/#");
    } else {
      Serial.printf("falhou (rc=%d), tentando de novo\n", mqtt.state());
      delay(2000);
    }
  }
}

void setup() {
  Serial.begin(115200);
  Serial.println("\nControle fuzzy de nivel - reservatorio");
  conectarWiFi();
  mqtt.setServer(MQTT_BROKER, MQTT_PORT);
  mqtt.setCallback(aoReceber);
  mqtt.setBufferSize(1024);
  conectarMQTT();
  resetar();
}

void loop() {
  if (!mqtt.connected()) conectarMQTT();
  mqtt.loop();

  static unsigned long ultimoPasso = 0, ultimaPub = 0, ultimoLog = 0;
  unsigned long agora = millis();

  if (rodando && agora - ultimoPasso >= PASSO_MS) {
    ultimoPasso = agora;
    passoDeControle();
  }
  if (agora - ultimaPub >= PUBLICA_MS) {
    ultimaPub = agora;
    publicacao();
  }
  if (agora - ultimoLog >= 2000) {
    ultimoLog = agora;
    Serial.printf("t=%.0fs SP=%.1f h=%.2f e=%.2f de=%.2f u=%.1f d=%.2f %s\n",
                  tempoSim, setpoints[spAtivo], nivel, erro, deltaErro, bomba, consumo,
                  rodando ? "" : "(pausado)");
  }
}
