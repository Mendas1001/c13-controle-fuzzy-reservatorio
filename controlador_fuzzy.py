# ==========================================================
# CONTROLADOR FUZZY MAMDANI (sem skfuzzy)
# Entradas: erro (e) e variacao do erro (de)
# Saida   : potencia da bomba u (0 a 100 %)
# Inferencia: AND = minimo, implicacao = minimo, agregacao = maximo
# Defuzzificacao: centroide
# ==========================================================
#
# Convencao de sinais:
#   e  = SP - h          -> e > 0: nivel ABAIXO do setpoint (falta agua)
#   de = e[k] - e[k-1]   -> de > 0: erro crescendo (nivel caindo)
# ==========================================================

TERMOS_ENTRADA = ["NG", "NP", "Z", "PP", "PG"]
TERMOS_SAIDA = ["MB", "B", "M", "A", "MA"]   # Muito Baixa ... Muito Alta

# Universos de discurso
UNIVERSO_ERRO = (-50.0, 50.0)        # pontos percentuais de nivel
UNIVERSO_DELTA = (-10.0, 10.0)       # pontos percentuais por passo
UNIVERSO_SAIDA = (0.0, 100.0)        # % da bomba


def limitar(valor, minimo, maximo):
    return max(min(valor, maximo), minimo)


def triangular(x, a, b, c):
    """Triangulo com pes em a e c e pico em b."""
    if x == b:
        return 1.0
    if x <= a or x >= c:
        return 0.0
    if x < b:
        return (x - a) / (b - a)
    return (c - x) / (c - b)


def trapezoidal(x, a, b, c, d):
    """Trapezio com base [a, d] e topo [b, c]. a == b ou c == d formam ombros."""
    if b <= x <= c:
        return 1.0
    if x <= a or x >= d:
        return 0.0
    if x < b:
        return (x - a) / (b - a)
    return (d - x) / (d - c)


# ---------------- Funcoes de pertinencia ----------------
# Erro: alta resolucao perto do setpoint (NP/PP com pico em +-1 %) e
# saturacao a partir de +-10 % (erro "grande" -> bomba no limite).
PARAM_ERRO = {
    "NG": ("trap", (-50.0, -50.0, -10.0, -1.0)),
    "NP": ("tri", (-10.0, -1.0, 0.0)),
    "Z":  ("tri", (-1.0, 0.0, 1.0)),
    "PP": ("tri", (0.0, 1.0, 10.0)),
    "PG": ("trap", (1.0, 10.0, 50.0, 50.0)),
}

# Variacao do erro: |de| = 2 %/passo ja e uma variacao "pequena" relevante;
# a bomba a 100 % muda o nivel em no maximo ~3,3 %/passo.
PARAM_DELTA = {
    "NG": ("trap", (-10.0, -10.0, -8.0, -2.0)),
    "NP": ("tri", (-8.0, -2.0, 0.0)),
    "Z":  ("tri", (-2.0, 0.0, 2.0)),
    "PP": ("tri", (0.0, 2.0, 8.0)),
    "PG": ("trap", (2.0, 8.0, 10.0, 10.0)),
}

# Saida: termo M centrado em 50 %, que e onde a planta foi calibrada
# para operar no setpoint medio.
PARAM_SAIDA = {
    "MB": ("trap", (0.0, 0.0, 0.0, 25.0)),
    "B":  ("tri", (0.0, 25.0, 50.0)),
    "M":  ("tri", (25.0, 50.0, 75.0)),
    "A":  ("tri", (50.0, 75.0, 100.0)),
    "MA": ("trap", (75.0, 100.0, 100.0, 100.0)),
}

# ---------------- Base de regras ----------------
# Linhas: erro | Colunas: variacao do erro | Celula: bomba
REGRAS = {
    "NG": {"NG": "MB", "NP": "MB", "Z": "MB", "PP": "MB", "PG": "B"},
    "NP": {"NG": "MB", "NP": "B",  "Z": "B",  "PP": "M",  "PG": "A"},
    "Z":  {"NG": "B",  "NP": "B",  "Z": "M",  "PP": "A",  "PG": "A"},
    "PP": {"NG": "B",  "NP": "M",  "Z": "A",  "PP": "A",  "PG": "MA"},
    "PG": {"NG": "A",  "NP": "MA", "Z": "MA", "PP": "MA", "PG": "MA"},
}


def avaliar(param, x):
    tipo, p = param
    return triangular(x, *p) if tipo == "tri" else trapezoidal(x, *p)


class ControladorFuzzy:

    def __init__(self, passo_saida=1.0):
        # Universo discreto da saida usado no centroide (0, 1, 2, ..., 100 %)
        n = int((UNIVERSO_SAIDA[1] - UNIVERSO_SAIDA[0]) / passo_saida)
        self.universo_saida = [UNIVERSO_SAIDA[0] + i * passo_saida for i in range(n + 1)]

    # 1) Fuzzificacao
    def fuzzificar_erro(self, erro):
        erro = limitar(erro, *UNIVERSO_ERRO)
        return {t: avaliar(PARAM_ERRO[t], erro) for t in TERMOS_ENTRADA}

    def fuzzificar_delta(self, delta):
        delta = limitar(delta, *UNIVERSO_DELTA)
        return {t: avaliar(PARAM_DELTA[t], delta) for t in TERMOS_ENTRADA}

    @staticmethod
    def pertinencia_saida(termo, z):
        return avaliar(PARAM_SAIDA[termo], z)

    # 2) Inferencia: forca de disparo de cada regra
    def inferencia(self, graus_erro, graus_delta):
        """Devolve {termo_saida: maior ativacao} (min para AND, max entre regras)."""
        ativacao = {t: 0.0 for t in TERMOS_SAIDA}
        for te in TERMOS_ENTRADA:
            if graus_erro[te] == 0.0:
                continue
            for td in TERMOS_ENTRADA:
                forca = min(graus_erro[te], graus_delta[td])
                saida = REGRAS[te][td]
                if forca > ativacao[saida]:
                    ativacao[saida] = forca
        return ativacao

    # 3) Agregacao + defuzzificacao pelo centroide
    def defuzzificar(self, ativacao):
        numerador = 0.0
        denominador = 0.0
        for z in self.universo_saida:
            mu = 0.0
            for termo, forca in ativacao.items():
                if forca > 0.0:
                    # implicacao Mamdani (corte) e agregacao pelo maximo
                    mu = max(mu, min(forca, self.pertinencia_saida(termo, z)))
            numerador += z * mu
            denominador += mu
        if denominador == 0.0:
            return 50.0
        return numerador / denominador

    def calcular(self, erro, delta_erro):
        graus_e = self.fuzzificar_erro(erro)
        graus_d = self.fuzzificar_delta(delta_erro)
        ativacao = self.inferencia(graus_e, graus_d)
        u = self.defuzzificar(ativacao)
        return limitar(u, *UNIVERSO_SAIDA)
