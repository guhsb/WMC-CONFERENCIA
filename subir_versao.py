"""Sobe a versão em wmc/__init__.py. Regra do usuário (25/11/2026): cada número vai só de 0 a 9;
passou de 9, zera e soma 1 no da esquerda. Ex.: 0.3.8 -> 0.3.9 -> 0.4.0 ... 0.9.9 -> 1.0.0

Uso: python subir_versao.py          (sobe e grava)
     python subir_versao.py --ver    (só mostra a atual e a próxima)
"""
import os
import re
import sys

ARQ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wmc", "__init__.py")


def proxima(versao: str) -> str:
    partes = [int(p) for p in versao.split(".")]
    i = len(partes) - 1
    partes[i] += 1
    while i > 0 and partes[i] > 9:   # vai um para a esquerda
        partes[i] = 0
        i -= 1
        partes[i] += 1
    return ".".join(str(p) for p in partes)


def main():
    texto = open(ARQ, encoding="utf-8").read()
    m = re.search(r'VERSAO = "(\d+(?:\.\d+)*)"', texto)
    if not m:
        sys.exit("Não achei VERSAO em wmc/__init__.py")
    atual = m.group(1)
    nova = proxima(atual)
    if "--ver" in sys.argv:
        print(f"Versão atual: {atual}   ·   próxima: {nova}")
        return
    texto = texto[:m.start(1)] + nova + texto[m.end(1):]
    with open(ARQ, "w", encoding="utf-8") as f:
        f.write(texto)
    print(f"Versão: {atual} -> {nova}   (no GitHub, a tag da Release é v{nova})")


if __name__ == "__main__":
    main()
