// ==========================================================
// SIMULADOR DO ESP32 EM NODE.JS (opcional)
// Faz exatamente o mesmo que o sketch.ino (planta + fuzzy + MQTT),
// util para testar o dashboard sem abrir o Wokwi.
// Uso:  npm install   e depois   node simulador_esp32.js
// ==========================================================

const mqtt = require("mqtt");

const PREFIXO = "finamor/reservatorio/";
const PASSO_MS = 250;     // 1 s simulado a cada 250 ms
const PUBLICA_MS = 500;

// Planta
const A = 0.97, B = 0.033, D_NOMINAL = 0.15;
let nivel = 0, bomba = 0, consumo = D_NOMINAL, tempo = 0;
let setpoints = [30, 50, 70], spAtivo = 1, rodando = false;
let erro = 0, erroAnterior = 0, deltaErro = 0, primeiro = true;

// ---------- fuzzy (mesmos parametros do Python e do ESP32) ----------
const limitar = (v, a, b) => Math.min(Math.max(v, a), b);
const tri = (x, a, b, c) => (x === b ? 1 : x <= a || x >= c ? 0 : x < b ? (x - a) / (b - a) : (c - x) / (c - b));
const trap = (x, a, b, c, d) => (x >= b && x <= c ? 1 : x <= a || x >= d ? 0 : x < b ? (x - a) / (b - a) : (d - x) / (d - c));

const fuzzErro = (e) => { e = limitar(e, -50, 50);
  return [trap(e, -50, -50, -10, -1), tri(e, -10, -1, 0), tri(e, -1, 0, 1), tri(e, 0, 1, 10), trap(e, 1, 10, 50, 50)]; };
const fuzzDelta = (x) => { x = limitar(x, -10, 10);
  return [trap(x, -10, -10, -8, -2), tri(x, -8, -2, 0), tri(x, -2, 0, 2), tri(x, 0, 2, 8), trap(x, 2, 8, 10, 10)]; };
const saida = [(z) => trap(z, 0, 0, 0, 25), (z) => tri(z, 0, 25, 50), (z) => tri(z, 25, 50, 75),
               (z) => tri(z, 50, 75, 100), (z) => trap(z, 75, 100, 100, 100)];
const REGRAS = [[0, 0, 0, 0, 1], [0, 1, 1, 2, 3], [1, 1, 2, 3, 3], [1, 2, 3, 3, 4], [3, 4, 4, 4, 4]];

function fuzzy(e, de) {
  const ge = fuzzErro(e), gd = fuzzDelta(de), ativ = [0, 0, 0, 0, 0];
  for (let i = 0; i < 5; i++) for (let j = 0; j < 5; j++) {
    const f = Math.min(ge[i], gd[j]), s = REGRAS[i][j];
    if (f > ativ[s]) ativ[s] = f;
  }
  let num = 0, den = 0;
  for (let z = 0; z <= 100; z++) {
    let mu = 0;
    for (let s = 0; s < 5; s++) if (ativ[s] > 0) mu = Math.max(mu, Math.min(ativ[s], saida[s](z)));
    num += z * mu; den += mu;
  }
  return den === 0 ? 50 : num / den;
}

function passo() {
  erro = setpoints[spAtivo] - nivel;
  if (primeiro) { erroAnterior = erro; primeiro = false; }
  deltaErro = erro - erroAnterior;
  erroAnterior = erro;
  bomba = limitar(fuzzy(erro, deltaErro), 0, 100);
  nivel = limitar(A * nivel + B * bomba - consumo, 0, 100);
  tempo += 1;
}

function resetar() {
  rodando = false; nivel = 0; bomba = 0; consumo = D_NOMINAL; tempo = 0;
  erro = erroAnterior = deltaErro = 0; primeiro = true;
}

// ---------- MQTT ----------
const client = mqtt.connect("mqtt://broker.hivemq.com:1883", {
  clientId: "sim-reservatorio-" + Math.random().toString(16).slice(2, 8),
});
client.on("connect", () => { console.log("Conectado ao broker."); client.subscribe(PREFIXO + "cmd/#"); });
client.on("message", (topico, payload) => {
  const msg = payload.toString().trim();
  const cmd = topico.replace(PREFIXO + "cmd/", "");
  console.log("<-", cmd, msg);
  if (cmd === "iniciar") rodando = true;
  else if (cmd === "pausar") rodando = false;
  else if (cmd === "reset") resetar();
  else if (cmd === "sp_ativo") { const n = parseInt(msg, 10); if (n >= 1 && n <= 3) spAtivo = n - 1; }
  else if (cmd === "consumo") consumo = limitar(parseFloat(msg) || 0, 0, 2);
  else if (cmd === "setpoints") {
    const v = msg.split(";").map(parseFloat);
    if (v.length === 3 && v.every((x) => !isNaN(x))) setpoints = v.map((x) => limitar(x, 0, 100));
  }
});

setInterval(() => { if (rodando) passo(); }, PASSO_MS);
setInterval(() => {
  if (!client.connected) return;
  client.publish(PREFIXO + "telemetria", JSON.stringify({
    t: tempo, rodando, nivel, sp: setpoints[spAtivo], spAtivo: spAtivo + 1,
    sp1: setpoints[0], sp2: setpoints[1], sp3: setpoints[2],
    erro, deltaErro, bomba, consumo, a: A, b: B,
  }));
}, PUBLICA_MS);

// Exporta para teste automatico
module.exports = { fuzzy };
