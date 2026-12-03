// ==========================================================
// DASHBOARD - CONTROLE FUZZY DE NIVEL (MQTT + Chart.js)
// ==========================================================

// Use wss quando a pagina estiver em https; ws quando aberta localmente.
const BROKER_URL = location.protocol === "https:"
  ? "wss://broker.hivemq.com:8884/mqtt"
  : "ws://broker.hivemq.com:8000/mqtt";

// Mesmo prefixo do sketch.ino
const PREFIXO = "finamor/reservatorio/";
const T = {
  telemetria: PREFIXO + "telemetria",
  setpoints: PREFIXO + "cmd/setpoints",
  spAtivo: PREFIXO + "cmd/sp_ativo",
  consumo: PREFIXO + "cmd/consumo",
  iniciar: PREFIXO + "cmd/iniciar",
  pausar: PREFIXO + "cmd/pausar",
  reset: PREFIXO + "cmd/reset",
};

const JANELA = 300;          // pontos visiveis nos graficos (s simulados)
let historico = [];          // tudo o que chegou, para exportar CSV
let ultimoT = -1;
let spsEditados = false;     // evita sobrescrever o que o usuario esta digitando

const $ = (id) => document.getElementById(id);

// ---------------- MQTT ----------------
const client = mqtt.connect(BROKER_URL, {
  clientId: "dash-reservatorio-" + Math.random().toString(16).slice(2, 8),
  clean: true,
  reconnectPeriod: 2000,
});

function setStatus(online, texto) {
  $("mqttIndicator").className = "indicator " + (online ? "online" : "offline");
  $("mqttText").textContent = texto;
}

client.on("connect", () => {
  setStatus(true, "MQTT conectado");
  client.subscribe(T.telemetria);
});
client.on("reconnect", () => setStatus(false, "Reconectando..."));
client.on("close", () => setStatus(false, "MQTT desconectado"));
client.on("error", (e) => setStatus(false, "Erro MQTT: " + e.message));

function publicar(topico, msg) {
  if (!client.connected) {
    alert("MQTT desconectado. Aguarde a conexão.");
    return;
  }
  client.publish(topico, String(msg));
}

client.on("message", (topico, payload) => {
  if (topico !== T.telemetria) return;
  try {
    const d = JSON.parse(payload.toString());
    atualizar(d);
  } catch (e) {
    console.error("Telemetria invalida:", payload.toString());
  }
});

// ---------------- Comandos ----------------
["inSP1", "inSP2", "inSP3"].forEach((id) =>
  $(id).addEventListener("input", () => (spsEditados = true))
);

$("btnEnviarSP").onclick = () => {
  const sps = ["inSP1", "inSP2", "inSP3"].map((id) => parseFloat($(id).value));
  if (sps.some((v) => isNaN(v) || v < 0 || v > 100)) {
    alert("Os set points devem estar entre 0 e 100 %.");
    return;
  }
  publicar(T.setpoints, sps.join(";"));
  spsEditados = false;
};

document.querySelectorAll(".sp-btn").forEach((btn) => {
  btn.onclick = () => publicar(T.spAtivo, btn.dataset.sp);
});

$("btnIniciar").onclick = () => publicar(T.iniciar, "1");
$("btnPausar").onclick = () => publicar(T.pausar, "1");
$("btnReset").onclick = () => {
  publicar(T.reset, "1");
  $("inConsumo").value = 0.15;
  $("txtConsumo").textContent = "0.15 %/s";
  limparGraficos();
};

$("inConsumo").oninput = (e) =>
  ($("txtConsumo").textContent = parseFloat(e.target.value).toFixed(2) + " %/s");
$("inConsumo").onchange = (e) => publicar(T.consumo, e.target.value);

$("btnLimpar").onclick = limparGraficos;
$("btnCSV").onclick = exportarCSV;

// ---------------- Atualizacao da tela ----------------
function atualizar(d) {
  $("json").textContent = JSON.stringify(d, null, 2);

  $("cNivel").textContent = d.nivel.toFixed(2) + " %";
  $("cSP").textContent = `SP${d.spAtivo} = ${d.sp.toFixed(1)} %`;
  $("cErro").textContent = comSinal(d.erro, 2) + " %";
  $("cDelta").textContent = comSinal(d.deltaErro, 3) + " %/s";
  $("cBomba").textContent = d.bomba.toFixed(1) + " %";
  $("cConsumo").textContent = d.consumo.toFixed(2) + " %/s";
  $("cTempo").textContent = d.t.toFixed(0) + " s";
  $("cEstado").textContent = d.rodando ? "Rodando" : "Pausado";

  // tanque e bomba
  $("tankWater").style.height = d.nivel + "%";
  $("tankSP").style.bottom = d.sp + "%";
  $("tankLabel").textContent = d.nivel.toFixed(1) + " %";
  $("pumpFill").style.width = d.bomba + "%";
  $("pumpTxt").textContent = d.bomba.toFixed(0) + " %";

  // botoes de SP ativo e campos de SP vindos do ESP32
  document.querySelectorAll(".sp-btn").forEach((b) =>
    b.classList.toggle("ativo", Number(b.dataset.sp) === d.spAtivo)
  );
  if (!spsEditados) {
    $("inSP1").value = d.sp1;
    $("inSP2").value = d.sp2;
    $("inSP3").value = d.sp3;
  }

  // graficos: so adiciona ponto quando o tempo simulado avanca
  if (d.t < ultimoT) limparGraficos();      // ESP32 foi resetado
  if (d.t !== ultimoT) {
    ultimoT = d.t;
    historico.push({ t: d.t, sp: d.sp, nivel: d.nivel, erro: d.erro,
                     deltaErro: d.deltaErro, bomba: d.bomba, consumo: d.consumo });
    adicionar(chartNivel, d.t, [d.nivel, d.sp]);
    adicionar(chartErro, d.t, [d.erro]);
    adicionar(chartBomba, d.t, [d.bomba]);
  }
}

function comSinal(v, casas) {
  const txt = Math.abs(v).toFixed(casas);
  if (Number(txt) === 0) return txt;          // evita "-0.000"
  return (v > 0 ? "+" : "-") + txt;
}

// ---------------- Graficos ----------------
function criarGrafico(id, series, yMin, yMax, unidade) {
  return new Chart($(id), {
    type: "line",
    data: {
      labels: [],
      datasets: series.map((s) => ({
        label: s.label, data: [], borderColor: s.cor, backgroundColor: s.cor,
        borderWidth: 2, pointRadius: 0, tension: 0.15, borderDash: s.dash || [],
        stepped: s.stepped || false,
      })),
    },
    options: {
      animation: false,
      responsive: true,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: "#cbd5e1" } } },
      scales: {
        x: { title: { display: true, text: "Tempo simulado (s)", color: "#94a3b8" },
             ticks: { color: "#94a3b8", maxTicksLimit: 10 }, grid: { color: "#1e2d4d" } },
        y: { min: yMin, max: yMax,
             title: { display: true, text: unidade, color: "#94a3b8" },
             ticks: { color: "#94a3b8" }, grid: { color: "#1e2d4d" } },
      },
    },
  });
}

const chartNivel = criarGrafico("chartNivel", [
  { label: "Nível h (%)", cor: "#38bdf8" },
  { label: "Set point (%)", cor: "#facc15", dash: [6, 4], stepped: true },
], 0, 100, "%");
const chartErro = criarGrafico("chartErro", [{ label: "Erro e = SP − h", cor: "#f87171" }],
  undefined, undefined, "%");
const chartBomba = criarGrafico("chartBomba", [{ label: "Bomba u", cor: "#fb923c" }],
  0, 100, "%");

function adicionar(chart, t, valores) {
  chart.data.labels.push(t);
  valores.forEach((v, i) => chart.data.datasets[i].data.push(v));
  if (chart.data.labels.length > JANELA) {
    chart.data.labels.shift();
    chart.data.datasets.forEach((ds) => ds.data.shift());
  }
  chart.update("none");
}

function limparGraficos() {
  [chartNivel, chartErro, chartBomba].forEach((c) => {
    c.data.labels = [];
    c.data.datasets.forEach((ds) => (ds.data = []));
    c.update("none");
  });
  historico = [];
  ultimoT = -1;
}

function exportarCSV() {
  if (!historico.length) {
    alert("Ainda não há dados para exportar.");
    return;
  }
  const cab = "t_s;setpoint;nivel;erro;delta_erro;bomba;consumo";
  const linhas = historico.map((p) =>
    [p.t, p.sp, p.nivel, p.erro, p.deltaErro, p.bomba, p.consumo]
      .map((v) => String(v).replace(".", ",")).join(";")
  );
  const blob = new Blob([cab + "\n" + linhas.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "ensaio_reservatorio.csv";
  a.click();
}
