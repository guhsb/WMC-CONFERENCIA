"""Atualização automática pelo GitHub Releases (pedido do usuário, 25/11/2026), igual ao App Freedom.

Como publicar uma versão nova:
  1. Aumentar VERSAO em wmc/__init__.py (ex.: 0.3.0 -> 0.3.1) e rodar "Gerar EXE.bat".
  2. No GitHub (repositório REPO abaixo) › Releases › "Draft a new release": tag = v + versão (ex.: v0.3.1),
     arrastar o dist\\WMC Conferencia.exe e publicar.
Os PCs olham o GitHub ao abrir o programa e a cada 6 h. Achando versão maior, baixam ao lado do .exe
("WMC Conferencia.exe.novo"); a troca acontece ao abrir o programa de novo (ou na hora, se a pessoa
aceitar quando o programa estiver parado na tela de login/inicial). Nunca troca no meio de uma conferência.

Só funciona no .exe (no Python/.bat não faz nada) e a pasta do .exe precisa deixar o usuário gravar
(o instalador do quiosque já libera C:\\Program Files\\WMC Conferencia).
"""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import sys

from . import VERSAO
from .config import PASTA_LOGS

REPO = "guhsb/WMC-CONFERENCIA"     # repositório PÚBLICO só com as versões (releases) do .exe
URL_ULTIMA = f"https://api.github.com/repos/{REPO}/releases/latest"

_log = logging.getLogger("wmc.atualizador")


def _configurar_log():
    if _log.handlers:
        return
    try:
        os.makedirs(PASTA_LOGS, exist_ok=True)
        h = logging.FileHandler(os.path.join(PASTA_LOGS, "atualizacao.log"), encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        _log.addHandler(h)
        _log.setLevel(logging.INFO)
    except OSError:
        pass


def no_exe() -> bool:
    return bool(getattr(sys, "frozen", False))


def caminho_exe() -> str:
    return os.path.abspath(sys.executable)


def _novo() -> str:
    return caminho_exe() + ".novo"


def _versao_tupla(txt: str) -> tuple[int, ...]:
    partes = []
    for p in str(txt).strip().lstrip("vV").split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        partes.append(int(num) if num else 0)
    return tuple(partes)


def _reabrir(exe: str):
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"   # o novo .exe extrai os arquivos dele (não usa os do antigo)
    args = [a for a in sys.argv[1:] if a != "--esperar"] + ["--esperar"]   # espera este fechar (instancia.py)
    subprocess.Popen([exe] + args, env=env, close_fds=True,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def aplicar_pendente() -> bool:
    """Chamar ANTES de abrir a janela. Se já tem versão nova baixada, troca o .exe e reabre.
    Devolve True quando o programa deve fechar (a versão nova já foi aberta)."""
    if not no_exe():
        return False
    _configurar_log()
    exe, novo, velho = caminho_exe(), _novo(), caminho_exe() + ".old"
    try:
        if os.path.exists(velho):
            os.remove(velho)           # sobra da troca anterior
    except OSError:
        pass
    if not os.path.exists(novo):
        return False
    try:
        os.replace(exe, velho)          # o Windows deixa renomear o .exe em uso
        try:
            os.replace(novo, exe)
        except OSError:
            os.replace(velho, exe)      # desfaz: continua na versão atual
            raise
        _log.info("Atualizado: %s -> nova versão; reabrindo", VERSAO)
        _reabrir(exe)
        return True
    except OSError as e:
        _log.info("Não consegui trocar o .exe (%s); continua na %s", e, VERSAO)
        return False


def verificar_e_baixar() -> str:
    """Roda em 2º plano. Devolve a versão baixada (pronta para trocar) ou "" se não há nada novo."""
    if not no_exe():
        return ""
    _configurar_log()
    import requests
    r = requests.get(URL_ULTIMA, timeout=15, headers={"Accept": "application/vnd.github+json"})
    if r.status_code == 404:
        return ""                       # repositório ainda sem versão publicada
    r.raise_for_status()
    dados = r.json()
    tag = str(dados.get("tag_name") or "")
    if not tag or _versao_tupla(tag) <= _versao_tupla(VERSAO):
        return ""
    ativos = [a for a in dados.get("assets") or [] if str(a.get("name", "")).lower().endswith(".exe")]
    if not ativos:
        _log.info("Versão %s no GitHub sem .exe anexado", tag)
        return ""
    ativo = ativos[0]
    novo = _novo()
    if os.path.exists(novo) and os.path.getsize(novo) == int(ativo.get("size") or -1):
        return tag                      # já baixado antes
    parcial = novo + ".parte"
    _log.info("Baixando %s (%s bytes)", tag, ativo.get("size"))
    soma = hashlib.sha256()
    with requests.get(ativo["browser_download_url"], timeout=60, stream=True) as d:
        d.raise_for_status()
        try:
            with open(parcial, "wb") as f:
                for bloco in d.iter_content(256 * 1024):
                    f.write(bloco)
                    soma.update(bloco)
        except PermissionError:
            _log.info("Sem permissão para gravar na pasta do programa (%s)", os.path.dirname(novo))
            raise RuntimeError("sem permissão na pasta do programa") from None
    ok = os.path.getsize(parcial) == int(ativo.get("size") or -1)
    with open(parcial, "rb") as f:
        ok = ok and f.read(2) == b"MZ"      # é mesmo um programa do Windows
    digest = str(ativo.get("digest") or "")
    if ok and digest.startswith("sha256:"):
        ok = digest.split(":", 1)[1].lower() == soma.hexdigest()
    if not ok:
        os.remove(parcial)
        _log.info("Download de %s veio errado; descartado", tag)
        return ""
    os.replace(parcial, novo)
    _log.info("Versão %s baixada; troca ao reabrir", tag)
    return tag


def reiniciar_agora() -> bool:
    """Troca e reabre já (a janela deve fechar logo depois se devolver True)."""
    return aplicar_pendente()
