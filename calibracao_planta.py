# ==========================================================
# CALIBRACAO DA PLANTA PELO SETPOINT MEDIO
# Reproduz, com os numeros do reservatorio, o roteiro do material
# "Calibracao da Planta Simulada em um Controlador Fuzzy".
# ==========================================================

import os
import sys
import matplotlib
if "--mostrar" not in sys.argv:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt

from planta_reservatorio import (Reservatorio, A_PADRAO, D_PADRAO, SETPOINTS,
                                 U_MEDIO_ALVO, projetar_b)

PASTA = "resultados"


def main():
    a, d = A_PADRAO, D_PADRAO
    sp_med = SETPOINTS[1]

    print("PASSO 0 - Dados: nivel 0-100 %, SPs =", SETPOINTS, "%, bomba 0-100 %,",
          f"consumo d = {d} %/s")
    print(f"PASSO 1 - Setpoint medio: SPmed = {sp_med:.0f} %")
    print(f"PASSO 2 - Bomba-alvo no SPmed: umed = {U_MEDIO_ALVO:.0f} %")
    print(f"PASSO 3 - Inercia escolhida: a = {a}  "
          f"(tau = 1/(1-a) = {1/(1-a):.0f} s)")
    b = projetar_b(a, sp_med, d, U_MEDIO_ALVO)
    print(f"PASSO 4 - b = ((1-a)*SPmed + d)/umed = ((1-{a})*{sp_med:.0f} + {d})/"
          f"{U_MEDIO_ALVO:.0f} = {b:.4f}")

    tanque = Reservatorio(a=a, b=round(b, 4), d=d)
    print("\nPASSO 5 - Bomba necessaria em cada setpoint: u = ((1-a)*SP + d)/b")
    print(f"{'Setpoint':>10} {'Bomba no equilibrio':>22}")
    for sp in SETPOINTS:
        print(f"{sp:>9.0f}% {tanque.bomba_regime(sp):>21.1f}%")

    print("\nPASSO 6 - Autoridade nos extremos:")
    print(f"  bomba 100 % -> h_inf = {tanque.nivel_regime(100):.1f} % "
          f"(acima do maior SP; na pratica o tanque transborda em 100 %)")
    print(f"  bomba   0 % -> h_inf = {tanque.nivel_regime(0):.1f} % "
          f"(abaixo do menor SP; na pratica o tanque esvazia)")
    print(f"  ganho estatico b/(1-a) = {tanque.ganho_estatico():.2f} % de nivel por % de bomba")

    # Grafico: malha aberta com a bomba fixa nos valores de equilibrio
    os.makedirs(PASTA, exist_ok=True)
    plt.figure(figsize=(8, 5))
    for sp in SETPOINTS:
        u = tanque.bomba_regime(sp)
        t = Reservatorio(a=a, b=round(b, 4), d=d, nivel_inicial=0.0)
        h = [t.atualizar(u) for _ in range(250)]
        plt.plot(h, label=f"bomba fixa {u:.1f} % -> {sp:.0f} %")
        plt.axhline(sp, ls="--", lw=0.7, color="k")
    t = Reservatorio(a=a, b=round(b, 4), d=d, nivel_inicial=0.0)
    plt.plot([t.atualizar(100) for _ in range(250)], label="bomba 100 % (transborda)")
    plt.xlabel("Tempo (s)"); plt.ylabel("Nivel (%)")
    plt.title("Validacao da calibracao em malha aberta")
    plt.legend(); plt.grid(True)
    plt.savefig(f"{PASTA}/calibracao_malha_aberta.png", dpi=150, bbox_inches="tight")
    print(f"\nGrafico salvo em {PASTA}/calibracao_malha_aberta.png")
    if "--mostrar" in sys.argv:
        plt.show()


if __name__ == "__main__":
    main()
