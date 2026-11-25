"""Campo de leitura para leitor de código de barras USB (que "digita" como teclado).

Envia sozinho, sem Enter, quando:
  1. as teclas chegaram rápido (leitor) e depois houve uma pausa (padrão 100 ms); ou
  2. a leitura foi rápida e o código atingiu um tamanho conhecido (8, 13, 14); ou
  3. chegou Enter/Tab.
Digitação manual (lenta) só envia com Enter.
"""
from __future__ import annotations

import re
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from .config import Config

TAMANHO_MINIMO = 3
VALIDO = re.compile(r"^[0-9A-Za-z\-\.\/ ]+$")


class CampoLeitura(QLineEdit):
    lido = Signal(str)      # código pronto para enviar
    invalido = Signal(str)  # motivo da recusa (aviso na tela)

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self.config = config
        self._ultima_tecla = 0.0
        self._rapidas = 0        # teclas seguidas com intervalo curto
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fim_por_pausa)
        f = self.font(); f.setPointSize(13); self.setFont(f)
        self.setMinimumHeight(34)
        self.setPlaceholderText("Leia o código de barras")

    # ---- configurações
    def _tamanhos(self) -> set[int]:
        out = set()
        for p in str(self.config.tamanhosEnvioImediato).split(","):
            p = p.strip()
            if p.isdigit():
                out.add(int(p))
        return out

    def _leitura_rapida(self) -> bool:
        # Só o primeiro caractere não tem intervalo; os demais precisam ter sido rápidos.
        return len(self.text()) >= 2 and self._rapidas >= len(self.text()) - 1

    # ---- teclado
    def event(self, e):
        # Tab precisa ser tratado aqui, senão o Qt troca o foco antes.
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            if self.text():
                self._enviar()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._enviar()
            return
        agora = time.perf_counter()
        tem_texto = bool(e.text()) and e.text().isprintable()
        super().keyPressEvent(e)
        if not tem_texto:
            return
        intervalo_ms = (agora - self._ultima_tecla) * 1000
        self._ultima_tecla = agora
        if len(self.text()) <= 1:
            self._rapidas = 0
        elif intervalo_ms <= self.config.intervaloTeclasMs:
            self._rapidas += 1
        else:
            self._rapidas = 0  # ficou lento: é digitação manual
        if self._leitura_rapida():
            if len(self.text()) in self._tamanhos():
                # tamanho conhecido: espera um instante só p/ ver se ainda vem caractere (ex.: EAN-13 vs 14)
                self._timer.start(min(40, self.config.pausaFimLeituraMs))
            else:
                self._timer.start(self.config.pausaFimLeituraMs)
        else:
            self._timer.stop()

    def _fim_por_pausa(self):
        if self._leitura_rapida():
            self._enviar()

    def _enviar(self):
        self._timer.stop()
        codigo = self.text().strip()
        self.clear()
        self._rapidas = 0
        if not codigo:
            return
        if len(codigo) < TAMANHO_MINIMO:
            self.invalido.emit(f"Código muito curto: {codigo}")
        elif not VALIDO.match(codigo):
            self.invalido.emit(f"Código com caracteres inválidos: {codigo}")
        else:
            self.lido.emit(codigo)  # o bipe toca em _enviar da tela (vale p/ leitor, Enter, botão e código digitado)
        self.setFocus()


class CapturaLeitor(QObject):
    """Leitor "inteligente": com a tela de leitura aberta, o que o leitor digitar vai para o campo de
    código de barras mesmo que o foco esteja em outro lugar (lista, botão, nada selecionado).
    Não mexe quando o foco está num campo de texto liberado (Pesquisa, código/quantidade digitados)
    nem quando há janela de aviso/menu aberto."""

    def __init__(self, tela, campo: QLineEdit, livres):
        super().__init__(tela)
        self.tela, self.campo, self.livres = tela, campo, livres   # livres(): campos que recebem digitação
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.KeyPress:
            return False
        try:
            if not self.tela.isVisible() or not self.tela.window().isActiveWindow():
                return False
        except RuntimeError:   # tela já destruída
            return False
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return False
        if not isinstance(obj, QWidget) or obj is self.campo or obj in self.livres():
            return False
        if not (obj is self.tela.window() or self.tela.isAncestorOf(obj) or obj is self.tela):
            return False   # tecla de outra parte da janela (barra do topo etc.)
        foco = QApplication.focusWidget()
        if foco is not None and foco is not obj and foco in self.livres():
            return False
        texto = ev.text()
        if not texto or not texto.strip() or not texto.isprintable() \
                or ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            return False
        if not self.campo.isVisible() or not self.campo.isEnabled():
            return False
        self.campo.setFocus()
        QApplication.sendEvent(self.campo, ev)   # repassa a tecla ao campo (inclusive a 1ª)
        return True


# ---- sons escolhíveis (pedido do usuário, 25/11/2026): Configurações › Som de acerto / Som de erro.
# Cada opção é um WAV em assets/sons/acerto/<Nome>.wav ou assets/sons/erro/<Nome>.wav (o nome do arquivo
# é o nome mostrado). "" = Padrão (assets/acerto.wav e assets/erro.wav). Para pôr um som novo: converter o
# MP3 para WAV (winsound só toca WAV), salvar na pasta com o nome desejado e gerar o .exe de novo.
SOM_PADRAO = ""
_config = None   # a mesma Config da janela: escolha salva vale na hora, sem reiniciar


def usar_config(config) -> None:
    global _config
    _config = config


def opcoes_som(tipo: str) -> list[tuple[str, str]]:
    """[(nome mostrado, valor salvo)] para tipo "acerto" ou "erro"; Padrão primeiro."""
    import os

    from .estilo import caminho_asset
    pasta = caminho_asset(os.path.join("sons", tipo))
    try:
        nomes = sorted(os.path.splitext(n)[0] for n in os.listdir(pasta) if n.lower().endswith(".wav"))
    except OSError:
        nomes = []
    return [("Padrão", SOM_PADRAO)] + [(n, n) for n in nomes]


def arquivo_som(tipo: str, escolha: str | None) -> str:
    """Caminho relativo a assets do som escolhido; volta ao padrão se o arquivo não existir."""
    import os

    from .estilo import caminho_asset
    if escolha:
        rel = os.path.join("sons", tipo, escolha + ".wav")
        if os.path.exists(caminho_asset(rel)):
            return rel
    return f"{tipo}.wav"


def tocar_som(tipo: str, escolha: str | None):
    """Toca uma opção (botão Ouvir das Configurações), sem depender do que está salvo."""
    _tocar(arquivo_som(tipo, escolha), (1200, 120) if tipo == "acerto" else (400, 350))


def _tocar(arquivo: str, bipe_reserva: tuple[int, int]):
    """Toca um WAV pelo tocador nativo do Windows (rápido, não engole sons curtos).
    Assíncrono: não trava a tela. Um som novo interrompe o anterior (sem sobreposição/eco)."""
    try:
        import winsound

        from .estilo import caminho_asset
        winsound.PlaySound(caminho_asset(arquivo),
                           winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return
    except Exception:
        pass
    try:
        import winsound
        winsound.Beep(*bipe_reserva)
    except Exception:
        QApplication.beep()


def som_bipe():
    """Bipe de leitor (assets/bipe.wav, convertido de bip-scanner.mp3) a cada código lido."""
    _tocar("bipe.wav", (1500, 90))


def som_remover():
    """Produto retirado (Apagar Leitura / quantidade negativa): assets/remover.wav."""
    _tocar("remover.wav", (700, 250))


def bipe_leitura(config, qtde: float = 1.0):  # noqa: ARG001
    """Som ao aceitar uma leitura para envio. O leitor já apita sozinho (pedido do usuário em
    18/11/2026), então só a remoção (qtde negativa) toca algo aqui; o acerto toca em som_ok()."""
    if qtde < 0:
        som_remover()


def som_ok(config=None, qtde: float = 1.0):
    """Leitura confirmada pelo servidor: som de acerto (assets/acerto.wav, de answer-correct.mp3),
    se ligado em Configurações. Remoção confirmada não repete som (já tocou o de remoção)."""
    if qtde < 0:
        return
    if config is None or getattr(config, "somBipe", True):
        tocar_som("acerto", getattr(config or _config, "somAcerto", SOM_PADRAO))


def som_erro():
    """Som de erro: o escolhido em Configurações (padrão assets/erro.wav, de sonic-error-sound.mp3)."""
    tocar_som("erro", getattr(_config, "somErro", SOM_PADRAO))
