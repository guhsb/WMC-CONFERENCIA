"""Só um WMC Conferência aberto por vez (pedido do usuário, 25/11/2026), igual ao App Freedom.

O 1º programa abre um "canal" local (QLocalServer, um por usuário do Windows). Se a pessoa abrir de novo,
o 2º encontra o canal, pede para o 1º vir para a frente e fecha sozinho.

Na atualização automática o programa novo é aberto com --esperar enquanto o velho ainda está fechando:
nesse caso ele espera o velho sair (até 20 s) em vez de desistir.
"""
from __future__ import annotations

import getpass
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

ARG_ESPERAR = "--esperar"


def _nome_canal() -> str:
    try:
        usuario = getpass.getuser()
    except Exception:  # noqa: BLE001
        usuario = "usuario"
    limpo = "".join(ch for ch in usuario if ch.isalnum()) or "usuario"
    return f"WMC-Conferencia-{limpo}"


def _ja_aberto(nome: str, avisar: bool = True) -> bool:
    """Se já tem um aberto devolve True (e, com avisar, pede para ele aparecer)."""
    s = QLocalSocket()
    s.connectToServer(nome)
    if not s.waitForConnected(400):
        return False
    if not avisar:
        s.disconnectFromServer()
        return True
    try:  # deixa o programa aberto trazer a janela para a frente (regra de foco do Windows)
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:  # noqa: BLE001
        pass
    s.write(b"mostrar")
    s.flush()
    s.waitForBytesWritten(400)
    s.disconnectFromServer()
    return True


class Instancia(QObject):
    """Guarda o canal deste programa. pedir_mostrar = alguém tentou abrir outro."""
    pedir_mostrar = Signal()

    def __init__(self, nome: str):
        super().__init__()
        self.servidor = QLocalServer(self)
        QLocalServer.removeServer(nome)   # sobra de um programa que fechou à força
        self.servidor.listen(nome)
        self.servidor.newConnection.connect(self._nova)

    def _nova(self):
        while self.servidor.hasPendingConnections():
            c = self.servidor.nextPendingConnection()
            # só vem para a frente com o pedido "mostrar" (a atualização só confere se este ainda está aberto)
            c.readyRead.connect(lambda c=c: b"mostrar" in bytes(c.readAll()) and self.pedir_mostrar.emit())
            c.disconnected.connect(c.deleteLater)


def garantir_unica(argv: list[str]) -> Instancia | None:
    """Chamar logo depois de criar o QApplication. None = já tem outro aberto (fechar este)."""
    nome = _nome_canal()
    esperar = ARG_ESPERAR in argv
    limite = time.monotonic() + (20 if esperar else 0)
    while _ja_aberto(nome, avisar=not esperar):
        if time.monotonic() >= limite:
            return None
        time.sleep(0.5)                  # atualização: o programa velho ainda está fechando
    return Instancia(nome)


def trazer_para_frente(janela) -> None:
    if janela.isMinimized():
        janela.showMaximized()
    janela.show()
    janela.raise_()
    janela.activateWindow()
