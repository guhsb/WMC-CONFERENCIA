"""Peças comuns das telas: tarefas em 2º plano, botões e títulos."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from .estilo import caminho_asset
from .soap import ErroServidor


class _Sinais(QObject):
    ok = Signal(object)
    erro = Signal(str)


class _Tarefa(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.sinais = _Sinais()

    def run(self):
        try:
            try:
                self.sinais.ok.emit(self.fn())
            except ErroServidor as e:
                self.sinais.erro.emit(str(e))
            except Exception as e:  # noqa: BLE001
                self.sinais.erro.emit(f"Erro inesperado: {e}")
        except RuntimeError:
            pass  # o programa/janela fechou antes da resposta chegar


_ativas: set = set()


def rodar(fn, ao_terminar, ao_falhar=None):
    """Executa fn fora da tela (não trava a janela) e chama ao_terminar/ao_falhar depois."""
    t = _Tarefa(fn)
    _ativas.add(t)

    def fim_ok(r):
        _ativas.discard(t)
        ao_terminar(r)

    def fim_erro(m):
        _ativas.discard(t)
        if ao_falhar:
            ao_falhar(m)

    t.sinais.ok.connect(fim_ok)
    t.sinais.erro.connect(fim_erro)
    QThreadPool.globalInstance().start(t)


def botao_grande(texto: str, tipo: str = "primario") -> QPushButton:
    """Botão de ação. tipo: "primario" (rosa Freedom), "menu" (cartão) ou "" (secundário)."""
    b = QPushButton(texto)
    b.setMinimumHeight(48)
    if tipo:
        b.setProperty("tipo", tipo)
    b.setCursor(Qt.PointingHandCursor)
    return b


def primario(b: QPushButton) -> QPushButton:
    b.setProperty("tipo", "primario")
    b.setCursor(Qt.PointingHandCursor)
    return b


class Cabecalho(QFrame):
    """Topo no padrão Freedom: logo + título + subtítulo pequeno."""

    def __init__(self, texto: str, subtitulo: str = ""):
        super().__init__()
        self.setObjectName("topo")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(14)
        logo = QLabel()
        pm = QPixmap(caminho_asset("logo.png"))
        if not pm.isNull():
            logo.setPixmap(pm.scaledToHeight(34, Qt.SmoothTransformation))
        lay.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.lb_titulo = QLabel(texto)
        self.lb_titulo.setObjectName("tituloPagina")
        self.lb_sub = QLabel(subtitulo)
        self.lb_sub.setObjectName("subtitulo")
        self.lb_sub.setVisible(bool(subtitulo))
        col.addWidget(self.lb_titulo)
        col.addWidget(self.lb_sub)
        lay.addLayout(col, 1)
        self.direita = QHBoxLayout()
        self.direita.setSpacing(8)
        lay.addLayout(self.direita)

    def set_subtitulo(self, texto: str):
        self.lb_sub.setText(texto)
        self.lb_sub.setVisible(bool(texto))


def titulo(texto: str) -> QLabel:
    """Título da tela (o logo fica na barra do topo, igual ao app Freedom)."""
    lb = QLabel(texto)
    lb.setObjectName("tituloTela")
    return lb


class Pilulas(QFrame):
    """Abas em pílula (a selecionada fica azul-marinho), como no app Freedom."""
    mudou = Signal(object)

    def __init__(self, opcoes: list[tuple[str, object]]):
        super().__init__()
        self.setObjectName("pilula")
        self.setFixedHeight(46)  # altura fixa: o arredondado (raio 22) precisa de altura >= 44
        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(2)
        self.botoes: dict[object, QPushButton] = {}
        for texto, valor in opcoes:
            b = QPushButton(texto)
            b.setFixedHeight(34)
            b.setProperty("tipo", "aba")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, v=valor: self.selecionar(v, emitir=True))
            lay.addWidget(b)
            self.botoes[valor] = b

    def selecionar(self, valor, emitir: bool = False):
        for v, b in self.botoes.items():
            b.setChecked(v == valor)
        if emitir:
            self.mudou.emit(valor)

    def mostrar(self, valor, visivel: bool):
        self.botoes[valor].setVisible(visivel)


def card() -> tuple[QFrame, QVBoxLayout]:
    """Cartão branco arredondado (raio 16, padding 16)."""
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 8, 12, 8)
    lay.setSpacing(6)
    return f, lay


def rotulo(texto: str) -> QLabel:
    """Rótulo de seção em MAIÚSCULAS, cinza."""
    lb = QLabel(texto.upper())
    lb.setObjectName("rotulo")
    return lb


def corpo(widget) -> QVBoxLayout:
    """Layout padrão de uma tela: cabeçalho colado no topo e conteúdo com margem de 16."""
    externo = QVBoxLayout(widget)
    externo.setContentsMargins(0, 0, 0, 0)
    externo.setSpacing(0)
    return externo


def area(externo: QVBoxLayout) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setContentsMargins(16, 12, 16, 16)
    lay.setSpacing(12)
    externo.addLayout(lay, 1)
    return lay


def atalhos_clicaveis(itens: list[tuple[str, object]], extra: str = "") -> QLabel:
    """Linha de atalhos do rodapé ("F2 trocar modo · F5 ...") em que cada atalho também é clicável.
    itens: [(texto, função)]; extra: texto fixo no fim (não clicável)."""
    from . import estilo as E
    acoes = {str(i): fn for i, (_t, fn) in enumerate(itens)}
    cor = E.cor("tx2")
    links = [f"<a href='{i}' style='color:{cor}; text-decoration:underline'>{t}</a>"
             for i, (t, _fn) in enumerate(itens)]
    html = "&nbsp;&nbsp;·&nbsp;&nbsp;".join(links + ([extra] if extra else []))
    lb = QLabel(html)
    lb.setObjectName("atalhos")
    lb.setTextFormat(Qt.RichText)
    lb.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
    lb.setFocusPolicy(Qt.NoFocus)   # clicar não tira o foco do leitor
    lb.setWordWrap(True)
    lb.linkActivated.connect(lambda chave: acoes.get(chave, lambda: None)())
    return lb


def negrito(texto: str) -> QLabel:
    lb = QLabel(texto)
    f = lb.font()
    f.setBold(True)
    lb.setFont(f)
    return lb


def confirmar(pai, titulo_: str, texto: str) -> bool:
    caixa = QMessageBox(QMessageBox.Question, titulo_, texto, parent=pai)
    sim = caixa.addButton("Sim", QMessageBox.YesRole)
    caixa.addButton("Não", QMessageBox.NoRole)
    caixa.exec()
    return caixa.clickedButton() is sim


def aviso(pai, texto: str, titulo_: str = "WMC Conferência"):
    QMessageBox.information(pai, titulo_, texto)


def fmt_qtde(v) -> str:
    """Formato 0.## do app, com vírgula."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return str(v)
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")
