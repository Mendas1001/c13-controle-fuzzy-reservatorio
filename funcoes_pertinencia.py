# ==========================================================
# GRAFICOS DO PROJETO FUZZY
# Funcoes de pertinencia, matriz de regras e superficie de controle.
# ==========================================================

import os
import sys
import matplotlib
if "--mostrar" not in sys.argv:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt

from controlador_fuzzy import (ControladorFuzzy, PARAM_ERRO, PARAM_DELTA, PARAM_SAIDA,
                               UNIVERSO_ERRO, UNIVERSO_DELTA, UNIVERSO_SAIDA,
                               TERMOS_ENTRADA, TERMOS_SAIDA, REGRAS, avaliar)

PASTA = "resultados_fuzzy"

NOMES_ENTRADA = {"NG": "Negativo Grande", "NP": "Negativo Pequeno", "Z": "Zero",
                 "PP": "Positivo Pequeno", "PG": "Positivo Grande"}
NOMES_SAIDA = {"MB": "Muito Baixa", "B": "Baixa", "M": "Media",
               "A": "Alta", "MA": "Muito Alta"}


def faixa(inicio, fim, passo):
    n = int(round((fim - inicio) / passo))
    return [inicio + i * passo for i in range(n + 1)]


def plotar(params, universo, nomes, titulo, xlabel, arquivo, zoom=None):
    xs = faixa(universo[0], universo[1], (universo[1] - universo[0]) / 1000)
    fig, ax = plt.subplots(figsize=(8, 4))
    for termo, param in params.items():
        ax.plot(xs, [avaliar(param, x) for x in xs], label=f"{termo} - {nomes[termo]}")
    ax.set_xlabel(xlabel); ax.set_ylabel("Grau de pertinencia")
    ax.set_title(titulo); ax.grid(True); ax.legend(fontsize=8)
    if zoom:
        ax.set_xlim(*zoom)
    fig.savefig(f"{PASTA}/{arquivo}", dpi=150, bbox_inches="tight")


def salvar_regras():
    linhas = ["BASE DE REGRAS FUZZY", "Linhas: Erro | Colunas: Variacao do erro | Saida: bomba", ""]
    cab = "e \\ de".ljust(10) + "".join(t.center(6) for t in TERMOS_ENTRADA)
    linhas += [cab, "-" * len(cab)]
    for te in TERMOS_ENTRADA:
        linhas.append(te.ljust(10) + "".join(REGRAS[te][td].center(6) for td in TERMOS_ENTRADA))
    texto = "\n".join(linhas)
    print(texto)
    with open(f"{PASTA}/base_de_regras_fuzzy.txt", "w", encoding="utf-8") as f:
        f.write(texto + "\n")

    cores = {"MB": "#2c7bb6", "B": "#abd9e9", "M": "#ffffbf", "A": "#fdae61", "MA": "#d7191c"}
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.axis("off")
    celulas = [[REGRAS[te][td] for td in TERMOS_ENTRADA] for te in TERMOS_ENTRADA]
    tab = ax.table(cellText=celulas, rowLabels=[f"e = {t}" for t in TERMOS_ENTRADA],
                   colLabels=[f"de = {t}" for t in TERMOS_ENTRADA], cellLoc="center",
                   loc="center",
                   cellColours=[[cores[c] for c in linha] for linha in celulas])
    tab.scale(1.1, 1.6)
    ax.set_title("Base de regras: Erro x Variacao do erro -> Bomba")
    fig.savefig(f"{PASTA}/matriz_base_regras_fuzzy.png", dpi=150, bbox_inches="tight")


def plotar_superficie(controlador):
    es = faixa(-15.0, 15.0, 0.25)
    ds = faixa(-6.0, 6.0, 0.2)
    matriz = [[controlador.calcular(e, de) for e in es] for de in ds]
    fig, ax = plt.subplots(figsize=(7, 5))
    im = ax.imshow(matriz, extent=[es[0], es[-1], ds[0], ds[-1]], origin="lower",
                   aspect="auto", cmap="viridis")
    fig.colorbar(im, label="Bomba u (%)")
    ax.set_xlabel("Erro e (%)"); ax.set_ylabel("Variacao do erro de (%/s)")
    ax.set_title("Superficie de controle fuzzy (zoom em |e| <= 15 %)")
    fig.savefig(f"{PASTA}/superficie_controle_fuzzy.png", dpi=150, bbox_inches="tight")


def main():
    os.makedirs(PASTA, exist_ok=True)
    plotar(PARAM_ERRO, UNIVERSO_ERRO, NOMES_ENTRADA, "Funcoes de pertinencia - Erro",
           "Erro e = SP - h (%)", "funcoes_pertinencia_erro.png")
    plotar(PARAM_ERRO, UNIVERSO_ERRO, NOMES_ENTRADA, "Funcoes de pertinencia - Erro (zoom)",
           "Erro e = SP - h (%)", "funcoes_pertinencia_erro_zoom.png", zoom=(-12, 12))
    plotar(PARAM_DELTA, UNIVERSO_DELTA, NOMES_ENTRADA,
           "Funcoes de pertinencia - Variacao do erro", "de = e[k] - e[k-1] (%/s)",
           "funcoes_pertinencia_delta_erro.png")
    plotar(PARAM_SAIDA, UNIVERSO_SAIDA, NOMES_SAIDA, "Funcoes de pertinencia - Saida (bomba)",
           "Potencia da bomba u (%)", "funcoes_pertinencia_saida.png")
    salvar_regras()
    plotar_superficie(ControladorFuzzy())
    print(f"\nArquivos salvos em {PASTA}/")
    if "--mostrar" in sys.argv:
        plt.show()


if __name__ == "__main__":
    main()
