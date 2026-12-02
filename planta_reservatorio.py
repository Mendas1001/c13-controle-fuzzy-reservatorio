# ==========================================================
# MODELAGEM DA PLANTA - NIVEL DE UM RESERVATORIO
# ==========================================================
#
# Processo fisico: um reservatorio (caixa d'agua) e abastecido por uma
# bomba e perde agua de duas formas:
#   1) escoamento pela valvula de saida, que e maior quanto mais cheio
#      estiver o tanque (pressao hidrostatica);
#   2) consumo da rede (perturbacao), uma vazao retirada pelo usuario.
#
# Modelo discreto de primeira ordem (um passo k = 1 s simulado):
#
#     h[k] = a * h[k-1] + b * u[k] - d
#
#   h[k] : nivel do reservatorio no instante k, em % da altura (0 a 100 %)
#   u[k] : potencia da bomba (sinal de controle), de 0 a 100 %
#   a    : coeficiente de retencao. (1 - a) e a fracao do nivel que escoa
#          pela valvula de saida a cada passo. Vem do balanco de massa
#          A*dh/dt = Q_bomba - h/R - Q_consumo, discretizado com passo dt:
#          a = 1 - dt/(A*R)  ->  constante de tempo tau = A*R ~ 33 s
#   b    : ganho da bomba. Quantos pontos percentuais de nivel cada 1 %
#          de bomba adiciona por passo. b = dt * Q_bomba_max / (100 * A * H)
#   d    : consumo da rede (perturbacao), em pontos percentuais por passo.
#
# Regime permanente (h[k] = h[k-1] = h_inf):
#
#     h_inf = (b * u - d) / (1 - a)
#
# ==========================================================


# ---------------- Parametros de projeto ----------------
A_PADRAO = 0.97        # inercia do reservatorio
D_PADRAO = 0.15        # consumo nominal (% de nivel por passo)
SETPOINTS = [30.0, 50.0, 70.0]   # SP1 (baixo), SP2 (medio), SP3 (alto)
U_MEDIO_ALVO = 50.0    # bomba desejada no setpoint medio


def projetar_b(a, sp_medio, d, u_medio):
    """
    Otimizacao da calibracao pelo setpoint medio.
    Isola b na equacao de regime permanente para que, no SP medio,
    a bomba trabalhe em u_medio (centro da faixa):
        SP_med = (b*u_med - d)/(1-a)  ->  b = ((1-a)*SP_med + d)/u_med
    """
    return ((1.0 - a) * sp_medio + d) / u_medio


B_PADRAO = round(projetar_b(A_PADRAO, SETPOINTS[1], D_PADRAO, U_MEDIO_ALVO), 4)  # 0.033


class Reservatorio:
    """Planta simulada do nivel de um reservatorio."""

    H_MIN = 0.0      # tanque vazio
    H_MAX = 100.0    # tanque cheio (acima disso transborda pelo ladrao)
    U_MIN = 0.0
    U_MAX = 100.0

    def __init__(self, a=A_PADRAO, b=B_PADRAO, d=D_PADRAO, nivel_inicial=0.0):
        self.a = a
        self.b = b
        self.d = d
        self.dt = 1.0                 # 1 passo = 1 segundo simulado
        self.h = nivel_inicial

    @staticmethod
    def saturar(valor, minimo, maximo):
        return max(min(valor, maximo), minimo)

    def atualizar(self, u):
        """Executa um passo da equacao discreta e devolve o novo nivel."""
        u = self.saturar(u, self.U_MIN, self.U_MAX)
        h_novo = self.a * self.h + self.b * u - self.d
        # Limites fisicos: o nivel nao fica negativo e nao passa de 100 %
        self.h = self.saturar(h_novo, self.H_MIN, self.H_MAX)
        return self.h

    # ---------- Ferramentas de calibracao ----------
    def nivel_regime(self, u):
        """Nivel de equilibrio para a bomba fixa em u (sem saturacao)."""
        return (self.b * u - self.d) / (1.0 - self.a)

    def bomba_regime(self, sp):
        """Bomba necessaria para manter o nivel no setpoint sp."""
        return ((1.0 - self.a) * sp + self.d) / self.b

    def ganho_estatico(self):
        """b/(1-a): pontos de nivel por 1 % de bomba, no equilibrio."""
        return self.b / (1.0 - self.a)


if __name__ == "__main__":
    # Teste em malha aberta: bomba fixa em 0 %, 50 % e 100 %
    import matplotlib.pyplot as plt

    plt.figure()
    for u in [0.0, 50.0, 100.0]:
        tanque = Reservatorio(nivel_inicial=50.0)
        tempo, nivel = [], []
        for k in range(300):
            tempo.append(k * tanque.dt)
            nivel.append(tanque.atualizar(u))
        plt.plot(tempo, nivel, label=f"bomba = {u:.0f} %")

    plt.xlabel("Tempo (s)")
    plt.ylabel("Nivel h (%)")
    plt.title("Reservatorio em malha aberta (nivel inicial 50 %)")
    plt.legend()
    plt.grid(True)
    plt.show()
