# ==========================================================
# SIMULACAO EM MALHA FECHADA: RESERVATORIO + CONTROLADOR FUZZY
# Roda os tres setpoints, calcula as metricas e salva os graficos.
# Uso:  python main_simulacao.py            (salva os PNG em resultados/)
#       python main_simulacao.py --mostrar  (tambem abre as janelas)
# ==========================================================

import os
import sys
import matplotlib
if "--mostrar" not in sys.argv:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt

from planta_reservatorio import Reservatorio, SETPOINTS, D_PADRAO
from controlador_fuzzy import ControladorFuzzy

PASTA = "resultados"
TEMPO_MAX = 300          # passos (= segundos simulados)
NIVEL_INICIAL = 0.0      # tanque vazio no inicio de cada ensaio


def simular(sp, tempo_max=TEMPO_MAX, nivel_inicial=NIVEL_INICIAL,
            perturbacao=None):
    """
    Malha fechada para um setpoint.
    perturbacao: (instante, novo_consumo) para testar rejeicao de perturbacao.
    """
    tanque = Reservatorio(nivel_inicial=nivel_inicial)
    fuzzy = ControladorFuzzy()

    erro_anterior = sp - tanque.h
    hist = {k: [] for k in ["t", "h", "sp", "erro", "delta", "u", "consumo"]}

    for k in range(tempo_max):
        if perturbacao and k == perturbacao[0]:
            tanque.d = perturbacao[1]

        # leitura -> erro e variacao do erro
        erro = sp - tanque.h
        delta = erro - erro_anterior
        erro_anterior = erro

        # controlador fuzzy -> atuacao
        u = fuzzy.calcular(erro, delta)

        # planta
        h = tanque.atualizar(u)

        hist["t"].append(k * tanque.dt)
        hist["h"].append(h)
        hist["sp"].append(sp)
        hist["erro"].append(erro)
        hist["delta"].append(delta)
        hist["u"].append(u)
        hist["consumo"].append(tanque.d)

    return hist


def metricas(hist, faixa=0.02):
    """
    Metricas classicas de resposta ao degrau, medidas em relacao ao
    valor final (h_final = media dos ultimos 30 s):
      - erro em regime permanente: SP - h_final
      - sobressinal: quanto o pico passa do valor final (% do degrau)
      - tempo de acomodacao: entrada definitiva na faixa de +-2 % do valor final
    """
    t, h, sp = hist["t"], hist["h"], hist["sp"][0]
    h0 = h[0]
    janela = h[-30:]
    h_final = sum(janela) / len(janela)
    degrau = h_final - h0

    if degrau >= 0:
        sobressinal = max(0.0, max(h) - h_final)
    else:
        sobressinal = max(0.0, h_final - min(h))
    sobressinal_pct = 100.0 * sobressinal / abs(degrau) if degrau else 0.0

    tolerancia = faixa * abs(h_final)
    ts = None
    for i in range(len(h)):
        if all(abs(x - h_final) <= tolerancia for x in h[i:]):
            ts = t[i]
            break

    return {
        "sp": sp,
        "h_final": h_final,
        "u_final": sum(hist["u"][-30:]) / 30,
        "erro_regime": sp - h_final,
        "sobressinal": sobressinal,
        "sobressinal_pct": sobressinal_pct,
        "tempo_acomodacao": ts,
    }


def salvar_graficos(hist, nome):
    os.makedirs(PASTA, exist_ok=True)
    sp = hist["sp"][0]

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(8, 9), sharex=True)
    ax1.plot(hist["t"], hist["h"], label="Nivel h")
    ax1.plot(hist["t"], hist["sp"], "--", label="Setpoint")
    ax1.axhspan(sp * 0.98, sp * 1.02, alpha=0.15, color="green", label="Faixa de 2 % do SP")
    ax1.set_ylabel("Nivel (%)")
    ax1.set_title(f"Resposta do reservatorio - SP = {sp:.0f} %")
    ax1.legend(); ax1.grid(True)

    ax2.plot(hist["t"], hist["erro"], color="tab:red")
    ax2.axhline(0, color="k", lw=0.8)
    ax2.set_ylabel("Erro (%)"); ax2.grid(True)

    ax3.plot(hist["t"], hist["u"], color="tab:orange")
    ax3.set_ylabel("Bomba u (%)"); ax3.set_xlabel("Tempo (s)")
    ax3.set_ylim(-5, 105); ax3.grid(True)

    fig.tight_layout()
    fig.savefig(f"{PASTA}/{nome}.png", dpi=150)


def grafico_comparativo(historicos):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 7), sharex=True)
    for nome, hist in historicos:
        ax1.plot(hist["t"], hist["h"], label=f"{nome} ({hist['sp'][0]:.0f} %)")
        ax1.plot(hist["t"], hist["sp"], "k--", lw=0.7)
        ax2.plot(hist["t"], hist["u"], label=nome)
    ax1.set_ylabel("Nivel (%)"); ax1.set_title("Comparacao dos tres setpoints")
    ax1.legend(); ax1.grid(True)
    ax2.set_ylabel("Bomba u (%)"); ax2.set_xlabel("Tempo (s)")
    ax2.legend(); ax2.grid(True)
    fig.tight_layout()
    fig.savefig(f"{PASTA}/comparacao_setpoints.png", dpi=150)


def main():
    historicos = []
    print("=" * 78)
    print(f"{'SP':>6} {'h final':>9} {'bomba':>8} {'erro reg.':>10} "
          f"{'sobressinal':>13} {'t acomod. (2%)':>15}")
    print("=" * 78)

    for i, sp in enumerate(SETPOINTS, start=1):
        hist = simular(sp)
        m = metricas(hist)
        historicos.append((f"SP{i}", hist))
        salvar_graficos(hist, f"resposta_sp{i}_{sp:.0f}")
        ts = f"{m['tempo_acomodacao']:.0f} s" if m["tempo_acomodacao"] is not None else "nao acomodou"
        print(f"{sp:>5.0f}% {m['h_final']:>8.2f}% {m['u_final']:>7.1f}% "
              f"{m['erro_regime']:>+9.2f}% {m['sobressinal']:>6.2f} ({m['sobressinal_pct']:.1f}%) "
              f"{ts:>15}")

    grafico_comparativo(historicos)

    # Ensaio extra: consumo dobra em t = 150 s com o tanque estabilizado no SP2
    hist = simular(SETPOINTS[1], perturbacao=(150, 2 * D_PADRAO))
    salvar_graficos(hist, "perturbacao_consumo_sp2")
    queda = SETPOINTS[1] - min(hist["h"][150:])
    print("-" * 78)
    print(f"Perturbacao (consumo {D_PADRAO} -> {2*D_PADRAO} %/s em t=150 s, SP2): "
          f"queda maxima {queda:.2f} %, novo erro de regime "
          f"{SETPOINTS[1] - sum(hist['h'][-30:])/30:+.2f} %")
    print(f"Graficos salvos em: {PASTA}/")

    if "--mostrar" in sys.argv:
        plt.show()


if __name__ == "__main__":
    main()
