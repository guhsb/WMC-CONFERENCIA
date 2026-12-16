"""Telas: Login, Configurações e a janela principal (barra do topo no padrão do app Freedom)."""
from __future__ import annotations

import datetime as dt
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtPrintSupport import QPrinterInfo
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QMainWindow, QMenu,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import VERSAO
from .api import WMCApi
from .config import PASTA_LOGS, Config
from .estilo import caminho_asset
from .soap import ErroServidor, montar_url
from .api_entradas import ApiEntradas
from .telas_conferencia import TelaConferencia, TelaLeitura, TelaResultado
from .telas_entradas import MSG_SAIR as MSG_SAIR_ENTRADA, TelaEntradas
from .telas_etiquetas import TelaEtiquetas
from .telas_inventario import TelaInventario
from .telas_meu_dia import TelaMeuDia
from .ui_base import Pilulas, botao_grande, card, confirmar, rodar, rotulo, titulo
from .hora import agora, hoje

PADRAO_LEITURA = [("Leitora", "L"), ("Manual", "M")]
CAMPO_FOCO = [("Cód. Produtos", "P"), ("Cód. Barras", "B")]
ABAS = [("Conferência", "conf"), ("Conferência Entradas", "entr"),
        ("Inventário Estoque", "inv"), ("Etiquetas", "etq"), ("Meu Dia", "dia")]


def _logo(altura: int) -> QLabel:
    lb = QLabel()
    pm = QPixmap(caminho_asset("logo.png"))
    if not pm.isNull():
        lb.setPixmap(pm.scaledToHeight(altura, Qt.SmoothTransformation))
    return lb


# ---------------------------------------------------------------- Login
class TelaLogin(QWidget):
    logado = Signal()
    abrir_config = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.usuario = QLineEdit()
        self.usuario.setPlaceholderText("Usuário")
        self.senha = QLineEdit()
        self.senha.setPlaceholderText("Senha")
        self.senha.setEchoMode(QLineEdit.Password)
        for w in (self.usuario, self.senha):
            w.setMinimumHeight(42)
        self.btn_login = botao_grande("Efetuar Login")
        btn_config = QPushButton("⚙  Configurações")
        btn_config.setProperty("tipo", "discreto")
        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        self.aviso.setAlignment(Qt.AlignCenter)
        self.aviso.setStyleSheet("color:#a61b1b; font-weight:600")

        caixa, cl = card()
        caixa.setFixedWidth(400)
        cl.setContentsMargins(28, 28, 28, 24)
        cl.setSpacing(12)
        cl.addWidget(_logo(44), 0, Qt.AlignCenter)
        t = titulo("WMC Conferência")
        t.setAlignment(Qt.AlignCenter)
        cl.addWidget(t)
        cl.addSpacing(6)
        cl.addWidget(rotulo("Usuário"))
        cl.addWidget(self.usuario)
        cl.addWidget(rotulo("Senha"))
        cl.addWidget(self.senha)
        cl.addSpacing(6)
        cl.addWidget(self.btn_login)
        cl.addWidget(self.aviso)
        cl.addWidget(btn_config, 0, Qt.AlignCenter)

        lay = QVBoxLayout(self)
        lay.addStretch()
        lay.addWidget(caixa, 0, Qt.AlignCenter)
        rod = QLabel(f"Freedom · versão {VERSAO}")
        rod.setObjectName("subtitulo")
        lay.addStretch()
        lay.addWidget(rod, 0, Qt.AlignCenter)

        self.btn_login.clicked.connect(self.entrar)
        self.senha.returnPressed.connect(self.entrar)
        self.usuario.returnPressed.connect(self.senha.setFocus)
        btn_config.clicked.connect(self.abrir_config)

    def recarregar(self):
        self.usuario.setText(self.config.usuario)
        self.senha.setText(self.config.ler_senha())
        self.aviso.clear()
        self.btn_login.setEnabled(True)
        (self.senha if self.config.usuario else self.usuario).setFocus()

    def entrar(self):
        usuario, senha = self.usuario.text().strip(), self.senha.text()
        if not usuario or not senha:
            self.aviso.setText("Informe usuário e senha.")
            return
        if not self.config.urlIntegracao:
            self.aviso.setText("Configure a Url Integração antes de entrar.")
            return
        self.config.usuario = usuario
        self.config.datalogin = agora().strftime("%Y-%m-%d %H:%M:%S")
        api = WMCApi(self.config)
        self.btn_login.setEnabled(False)
        self.aviso.setStyleSheet("color:#4b5875")
        self.aviso.setText("Efetuando Login…")
        rodar(lambda: api.login(senha), lambda r: self._fim(r, senha), self._erro)

    def _fim(self, ret, senha):
        self.btn_login.setEnabled(True)
        if ret.ok:
            self.config.gravar_senha(senha)
            self.config.salvar()
            self.aviso.clear()
            self.logado.emit()
        else:
            self._erro(ret.msg or "Login não autorizado.")

    def _erro(self, msg):
        self.btn_login.setEnabled(True)
        self.aviso.setStyleSheet("color:#a61b1b; font-weight:600")
        self.aviso.setText(msg)


# ---------------------------------------------------------------- Em construção
class TelaEmBreve(QWidget):
    def __init__(self, nome: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.addWidget(titulo(nome))
        c, cl = card()
        msg = QLabel("Em breve — versão própria da Freedom.\n"
                     "A etiqueta do pedido já sai ao finalizar a conferência.")
        msg.setAlignment(Qt.AlignCenter)
        msg.setStyleSheet("color:#4b5875; font-size:12pt; padding:40px")
        cl.addWidget(msg)
        lay.addWidget(c)
        lay.addStretch()

    def recarregar(self):
        pass


# ---------------------------------------------------------------- Configurações
class TelaConfiguracoes(QWidget):
    voltar = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.url = QLineEdit()
        self.url.setPlaceholderText("http://192.168.0.10:8080")
        self.impressora = QComboBox()
        self.padrao_leitura = QComboBox()
        for nome, v in PADRAO_LEITURA:
            self.padrao_leitura.addItem(nome, v)
        self.campo_foco = QComboBox()
        for nome, v in CAMPO_FOCO:
            self.campo_foco.addItem(nome, v)
        self.timeout = QSpinBox(); self.timeout.setRange(5, 300); self.timeout.setSuffix(" s")
        self.pausa = QSpinBox(); self.pausa.setRange(30, 1000); self.pausa.setSuffix(" ms")
        self.intervalo = QSpinBox(); self.intervalo.setRange(5, 200); self.intervalo.setSuffix(" ms")
        self.tamanhos = QLineEdit()
        self.tamanhos.setPlaceholderText("8,13,14")
        self.lb_url_final = QLabel()
        self.lb_url_final.setObjectName("subtitulo")
        self.lb_status = QLabel()
        self.lb_status.setWordWrap(True)
        dica = QLabel("<b>Leitora</b> = só bipar (1 unidade por leitura) · <b>Manual</b> = digitar código "
                      "e quantidade. Na tela de leitura dá para trocar a qualquer momento (F2).")
        dica.setWordWrap(True)
        dica.setObjectName("subtitulo")

        c1, l1 = card()
        l1.addWidget(rotulo("Servidor"))
        f1 = QFormLayout(); f1.setSpacing(10)
        f1.addRow("Url Integração", self.url)
        f1.addRow("", self.lb_url_final)
        f1.addRow("Timeout", self.timeout)
        l1.addLayout(f1)
        self.btn_status = QPushButton("Verificar status do servidor")
        btn_logs = QPushButton("Abrir pasta de logs")
        lb = QHBoxLayout(); lb.addWidget(self.btn_status); lb.addWidget(btn_logs); lb.addStretch()
        l1.addLayout(lb)
        l1.addWidget(self.lb_status)

        c2, l2 = card()
        l2.addWidget(rotulo("Leitura"))
        f2 = QFormLayout(); f2.setSpacing(10)
        f2.addRow("Padrão Leitura", self.padrao_leitura)
        f2.addRow("Leitura Manual - Campo Foco", self.campo_foco)
        l2.addLayout(f2)
        l2.addWidget(dica)

        c3, l3 = card()
        l3.addWidget(rotulo("Leitor USB e impressora"))
        f3 = QFormLayout(); f3.setSpacing(10)
        f3.addRow("Impressora das etiquetas", self.impressora)
        self.etq_larg = QSpinBox(); self.etq_larg.setRange(30, 300); self.etq_larg.setSuffix(" mm")
        self.etq_alt = QSpinBox(); self.etq_alt.setRange(20, 300); self.etq_alt.setSuffix(" mm")
        tam = QHBoxLayout(); tam.addWidget(self.etq_larg); tam.addWidget(QLabel("×")); tam.addWidget(self.etq_alt)
        tam.addStretch()
        f3.addRow("Tamanho da etiqueta", tam)
        self.som_bipe = QCheckBox("Tocar som de acerto quando o servidor confirmar a leitura")
        b_teste = QPushButton("▶ Testar sons")
        b_teste.clicked.connect(self._testar_sons)
        ls = QHBoxLayout(); ls.addWidget(self.som_bipe); ls.addStretch(); ls.addWidget(b_teste)
        f3.addRow("Som", ls)
        # escolha do som de acerto e de erro (pedido do usuário, 25/11/2026)
        from .leitor import tocar_som
        self.som_acerto = QComboBox(); self.som_erro = QComboBox()
        for tipo, combo, rot in (("acerto", self.som_acerto, "Som de acerto"),
                                 ("erro", self.som_erro, "Som de erro")):
            combo.setMinimumWidth(200)
            b_ouvir = QPushButton("▶ Ouvir"); b_ouvir.setCursor(Qt.PointingHandCursor)
            b_ouvir.clicked.connect(lambda _c=False, t=tipo, cb=combo: tocar_som(t, cb.currentData()))
            combo.activated.connect(lambda _i, t=tipo, cb=combo: tocar_som(t, cb.currentData()))
            lh = QHBoxLayout(); lh.addWidget(combo); lh.addWidget(b_ouvir); lh.addStretch()
            f3.addRow(rot, lh)
        self.mostrar_cliente = QCheckBox("Mostrar código, nome e cidade do cliente no topo da conferência "
                                         "de pedidos (consulta a operação das etiquetas)")
        f3.addRow("Cliente", self.mostrar_cliente)
        f3.addRow("Pausa de fim de leitura", self.pausa)
        f3.addRow("Intervalo máx. entre teclas", self.intervalo)
        f3.addRow("Tamanhos p/ envio imediato", self.tamanhos)
        l3.addLayout(f3)

        # acesso direto ao banco do WMC, para o "Meu Dia" (02/12/2026). A chave (WMCB1:...) é colada
        # uma vez por PC e fica no cofre do Windows — nunca no GitHub nem no config.json.
        c4, l4 = card()
        l4.addWidget(rotulo("Banco de dados (Meu Dia)"))
        self.lb_banco = QLabel(); self.lb_banco.setWordWrap(True)
        l4.addWidget(self.lb_banco)
        b_colar = QPushButton("Colar chave de acesso")
        self.b_testar_banco = QPushButton("Testar")
        b_apagar = QPushButton("Apagar chave")
        lbb = QHBoxLayout(); lbb.addWidget(b_colar); lbb.addWidget(self.b_testar_banco); lbb.addWidget(b_apagar)
        lbb.addStretch()
        l4.addLayout(lbb)
        b_colar.clicked.connect(self._colar_chave_banco)
        self.b_testar_banco.clicked.connect(self._testar_banco)
        b_apagar.clicked.connect(self._apagar_chave_banco)

        btn_salvar = botao_grande("Salvar")
        btn_voltar = botao_grande("Voltar", "")
        rod = QHBoxLayout(); rod.addStretch(); rod.addWidget(btn_voltar); rod.addWidget(btn_salvar)

        conteudo = QWidget()
        conteudo.setMaximumWidth(820)
        lc = QVBoxLayout(conteudo); lc.setContentsMargins(0, 0, 0, 0); lc.setSpacing(12)
        lc.addWidget(titulo("Configurações"))
        lc.addWidget(c1); lc.addWidget(c2); lc.addWidget(c3); lc.addWidget(c4)
        lc.addLayout(rod)
        lc.addStretch()
        miolo = QWidget()
        lm = QHBoxLayout(miolo)
        lm.setContentsMargins(24, 16, 24, 24)
        lm.addStretch(); lm.addWidget(conteudo, 10); lm.addStretch()
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.NoFrame)
        rolagem.setWidget(miolo)
        miolo.setObjectName("fundoRolagem")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(rolagem)

        self.url.textChanged.connect(self._mostrar_url_final)
        self.btn_status.clicked.connect(self.verificar_status)
        btn_logs.clicked.connect(self.abrir_logs)
        btn_salvar.clicked.connect(self.salvar)
        btn_voltar.clicked.connect(self.voltar)

    def recarregar(self):
        c = self.config
        self.url.setText(c.urlIntegracao)
        self.impressora.clear()
        self.impressora.addItems([""] + QPrinterInfo.availablePrinterNames())
        self.impressora.setCurrentText(c.impressora)
        self.padrao_leitura.setCurrentIndex(max(0, self.padrao_leitura.findData(c.padraoLeitura)))
        self.campo_foco.setCurrentIndex(max(0, self.campo_foco.findData(c.leituraCampoFoco)))
        self.timeout.setValue(c.timeout)
        self.pausa.setValue(c.pausaFimLeituraMs)
        self.intervalo.setValue(c.intervaloTeclasMs)
        self.tamanhos.setText(c.tamanhosEnvioImediato)
        self.som_bipe.setChecked(c.somBipe)
        from .leitor import opcoes_som
        for tipo, combo, atual in (("acerto", self.som_acerto, c.somAcerto),
                                   ("erro", self.som_erro, c.somErro)):
            combo.clear()
            for nome, valor in opcoes_som(tipo):
                combo.addItem(nome, valor)
            combo.setCurrentIndex(max(0, combo.findData(atual)))
        self.mostrar_cliente.setChecked(c.clienteNoTopo)
        self.etq_larg.setValue(c.etiquetaLarguraMm)
        self.etq_alt.setValue(c.etiquetaAlturaMm)
        self.lb_status.clear()
        self._mostrar_banco()

    # ---- banco de dados (Meu Dia)
    def _mostrar_banco(self, extra: str = "", ok: bool | None = None):
        from . import banco
        if banco.configurado():
            txt = "✔ Chave de acesso configurada neste PC. O Meu Dia usa os dados do banco do WMC."
        else:
            txt = ("Sem chave de acesso: o Meu Dia mostra só o que foi conferido NESTE computador. "
                   "Peça a chave ao setor fiscal e clique em “Colar chave de acesso”.")
        cor = {True: "color:#067a54; font-weight:600", False: "color:#a61b1b", None: ""}[ok]
        self.lb_banco.setStyleSheet(cor)
        self.lb_banco.setText(txt + ("\n" + extra if extra else ""))

    def _colar_chave_banco(self):
        from PySide6.QtWidgets import QInputDialog
        from . import banco
        texto, ok = QInputDialog.getText(self, "Chave de acesso ao banco",
                                         "Cole a chave (começa com WMCB1:):", QLineEdit.Password)
        if not ok or not texto.strip():
            return
        try:
            banco.gravar_chave(texto)
        except Exception as e:  # noqa: BLE001
            self._mostrar_banco(f"✖ {e}", False)
            return
        self._mostrar_banco("Chave guardada. Testando…")
        self._testar_banco()

    def _testar_banco(self):
        from . import banco
        if not banco.configurado():
            self._mostrar_banco()
            return
        self.b_testar_banco.setEnabled(False)
        self._mostrar_banco("Testando a conexão (pode levar alguns segundos)…")

        def fim(txt):
            self.b_testar_banco.setEnabled(True)
            self._mostrar_banco(f"✔ {txt}", True)

        def erro(m):
            self.b_testar_banco.setEnabled(True)
            self._mostrar_banco(f"✖ {m}", False)

        rodar(banco.testar, fim, erro)

    def _apagar_chave_banco(self):
        from . import banco
        if banco.configurado() and confirmar(self, "Banco de dados", "Apagar a chave de acesso deste PC?"):
            banco.apagar_chave()
            self._mostrar_banco("Chave apagada.")

    def _mostrar_url_final(self, texto):
        try:
            self.lb_url_final.setText(montar_url(texto) if texto.strip() else "")
        except ErroServidor:
            self.lb_url_final.setText("")

    def _copiar_para_config(self):
        c = self.config
        c.urlIntegracao = self.url.text().strip()
        c.impressora = self.impressora.currentText()
        c.padraoLeitura = self.padrao_leitura.currentData()
        c.leituraCampoFoco = self.campo_foco.currentData()
        c.timeout = self.timeout.value()
        c.pausaFimLeituraMs = self.pausa.value()
        c.intervaloTeclasMs = self.intervalo.value()
        c.tamanhosEnvioImediato = self.tamanhos.text().strip() or "8,13,14"
        c.somBipe = self.som_bipe.isChecked()
        c.somAcerto = self.som_acerto.currentData() or ""
        c.somErro = self.som_erro.currentData() or ""
        c.clienteNoTopo = self.mostrar_cliente.isChecked()
        c.etiquetaLarguraMm = self.etq_larg.value()
        c.etiquetaAlturaMm = self.etq_alt.value()

    def salvar(self):
        self._copiar_para_config()
        self.config.salvar()
        QMessageBox.information(self, "Configurações", "Configurações salvas.")
        self.voltar.emit()

    def verificar_status(self):
        self._copiar_para_config()
        api = WMCApi(self.config)
        self.btn_status.setEnabled(False)
        self.lb_status.setStyleSheet("")
        self.lb_status.setText("Verificando status do servidor…")

        def tarefa():
            status = api.status()
            try:  # igual ao app: falha na versão não invalida o status
                versao = api.data_compilacao()
            except ErroServidor:
                versao = "Erro ao obter a versão do servidor!"
            return status, versao

        rodar(tarefa, self._status_ok, self._status_erro)

    def _status_ok(self, r):
        status, versao = r
        self.btn_status.setEnabled(True)
        self.lb_status.setStyleSheet("color:#067a54; font-weight:600" if status.ok else "color:#a61b1b")
        self.lb_status.setText(f"{'✔' if status.ok else '✖'} {status.msg}  ·  Versão Servidor: {versao}")

    def _status_erro(self, msg):
        self.btn_status.setEnabled(True)
        self.lb_status.setStyleSheet("color:#a61b1b")
        self.lb_status.setText(f"✖ {msg}")

    def _testar_sons(self):
        from PySide6.QtCore import QTimer
        from .leitor import som_remover, tocar_som
        acerto, erro = self.som_acerto.currentData(), self.som_erro.currentData()
        if self.som_bipe.isChecked():
            tocar_som("acerto", acerto)
        QTimer.singleShot(1600, lambda: tocar_som("erro", erro))    # acerto -> erro -> remoção
        QTimer.singleShot(3200, som_remover)

    def abrir_logs(self):
        os.makedirs(PASTA_LOGS, exist_ok=True)
        os.startfile(PASTA_LOGS)


# ---------------------------------------------------------------- Barra do topo
class BarraTopo(QFrame):
    aba = Signal(str)
    config = Signal()
    sair = Signal()
    tema = Signal()

    def set_tema(self, tema: str):
        escuro = tema == "escuro"
        self.b_tema.setText("☀" if escuro else "☾")
        self.b_tema.setToolTip("Mudar para tema claro" if escuro else "Mudar para tema escuro")

    def __init__(self):
        super().__init__()
        self.setObjectName("barraTopo")
        self.setFixedHeight(72)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 12, 20, 8)
        lay.setSpacing(12)

        marca = QFrame(); marca.setObjectName("marca")  # logo sempre em fundo branco
        lm = QHBoxLayout(marca); lm.setContentsMargins(14, 6, 14, 6)
        lm.addWidget(_logo(24))
        lay.addWidget(marca)
        lay.addStretch()
        self.abas = Pilulas(ABAS)
        self.abas.mudou.connect(lambda v: self.aba.emit(v))
        lay.addWidget(self.abas)
        lay.addStretch()

        botoes = QFrame(); botoes.setObjectName("pilula")
        lb = QHBoxLayout(botoes); lb.setContentsMargins(5, 5, 5, 5)
        b_cfg = QPushButton("⚙"); b_cfg.setProperty("tipo", "icone"); b_cfg.setToolTip("Configurações")
        b_cfg.setCursor(Qt.PointingHandCursor)
        b_cfg.clicked.connect(self.config)
        self.b_tema = QPushButton(); self.b_tema.setProperty("tipo", "icone")
        self.b_tema.setCursor(Qt.PointingHandCursor)
        self.b_tema.clicked.connect(self.tema)
        lb.addWidget(self.b_tema)
        lb.addWidget(b_cfg)
        lay.addWidget(botoes)

        self.usu = QPushButton(); self.usu.setFlat(True)
        usu = QFrame(); usu.setObjectName("pilula"); usu.setCursor(Qt.PointingHandCursor)
        lu = QHBoxLayout(usu); lu.setContentsMargins(5, 5, 14, 5); lu.setSpacing(9)
        self.avatar = QLabel("?"); self.avatar.setObjectName("avatar")
        col = QVBoxLayout(); col.setSpacing(0)
        self.lb_nome = QLabel(); self.lb_nome.setObjectName("usuNome")
        self.lb_sub = QLabel(); self.lb_sub.setObjectName("usuSub")
        col.addWidget(self.lb_nome); col.addWidget(self.lb_sub)
        lu.addWidget(self.avatar); lu.addLayout(col)
        usu.mousePressEvent = lambda _e: self._menu_usuario(usu)
        lay.addWidget(usu)

    def set_usuario(self, nome: str, datalogin: str):
        self.avatar.setText((nome[:1] or "?").upper())
        self.lb_nome.setText(nome)
        hora = datalogin[11:16] if len(datalogin) >= 16 else ""
        self.lb_sub.setText(f"Login {hora} · clique para sair")

    def _menu_usuario(self, ancora):
        m = QMenu(self)
        a = m.addAction("Sair")
        if m.exec(ancora.mapToGlobal(ancora.rect().bottomLeft())) is a:
            self.sair.emit()


# ---------------------------------------------------------------- Janela principal
class PilhaTelas(QStackedWidget):
    """Pilha de telas cujo tamanho mínimo é o da tela ABERTA (o QStackedWidget normal usa o da maior
    tela; em notebook isso fazia a leitura rolar/encavalar por causa das Configurações e Entradas)."""

    def __init__(self):
        super().__init__()
        self.layout().setSizeConstraint(QLayout.SetNoConstraint)
        self.currentChanged.connect(lambda _i: self.updateGeometry())

    def minimumSizeHint(self):
        w = self.currentWidget()
        return w.minimumSizeHint().expandedTo(w.minimumSize()) if w else super().minimumSizeHint()

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w else super().sizeHint()


class JanelaPrincipal(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WMC Conferência · Freedom")
        self.resize(1100, 780)
        self.config = Config.carregar()
        from .leitor import usar_config
        usar_config(self.config)          # som de erro escolhido vale em todas as telas

        self.raiz = QStackedWidget()          # login | área logada
        self.setCentralWidget(self.raiz)
        self.login = TelaLogin(self.config)
        self.configs_fora = TelaConfiguracoes(self.config)   # antes do login
        self.raiz.addWidget(self.login)
        self.raiz.addWidget(self.configs_fora)

        self.area = QWidget()
        la = QVBoxLayout(self.area); la.setContentsMargins(0, 0, 0, 0); la.setSpacing(0)
        self.topo = BarraTopo()
        self.pilha = PilhaTelas()        # tamanho mínimo = o da tela aberta (notebook, 25/11/2026)
        la.addWidget(self.topo); la.addWidget(self.pilha, 1)
        self.raiz.addWidget(self.area)

        self.configs = TelaConfiguracoes(self.config)
        self.conferencia = TelaConferencia(self.config)
        self.leitura = TelaLeitura(self.config)
        self.resultado = TelaResultado(self.config)
        self.entradas = TelaEntradas(self.config)
        self.inventario = TelaInventario(self.config)
        self.etiquetas = TelaEtiquetas(self.config)
        self.meu_dia = TelaMeuDia(self.config)
        for t in (self.conferencia, self.leitura, self.resultado, self.entradas,
                  self.inventario, self.etiquetas, self.meu_dia, self.configs):
            self.pilha.addWidget(t)
        self._telas_aba = {"conf": self.conferencia, "entr": self.entradas,
                           "inv": self.inventario, "etq": self.etiquetas,
                           "dia": self.meu_dia}
        self._aba_atual = "conf"

        # ligações
        self.login.logado.connect(self._entrou)
        self.login.abrir_config.connect(lambda: self._raiz(self.configs_fora))
        self.configs_fora.voltar.connect(lambda: self._raiz(self.login))
        self.topo.aba.connect(self._ir_aba)
        self.topo.config.connect(self._abrir_config)
        self.topo.sair.connect(lambda: self._sair(esquecer=True))   # "Sair" clicado: login em branco
        self.topo.tema.connect(self._alternar_tema)
        self.topo.set_tema(self.config.tema)
        self.configs.voltar.connect(lambda: self._ir_aba(self._aba_atual))

        self.conferencia.sessao_expirada.connect(self._sair)
        self.entradas.sessao_expirada.connect(lambda: self._raiz(self.login))
        self.inventario.sessao_expirada.connect(lambda: self._raiz(self.login))
        self.conferencia.iniciada.connect(self._abrir_leitura)
        self.leitura.sair.connect(lambda: self.mostrar(self.conferencia))
        self.leitura.resultado.connect(self._abrir_resultado)
        self.resultado.voltar.connect(lambda: self.pilha.setCurrentWidget(self.leitura))
        self.resultado.finalizada.connect(self._finalizada)

        self._raiz(self.login if self.config.urlIntegracao else self.configs_fora)

        # atualização automática pelo GitHub (25/11/2026): olha ao abrir e a cada 6 h
        from PySide6.QtCore import QTimer
        self._versao_baixada = ""
        self._perguntou_versao = ""
        self._t_atualiza = QTimer(self)
        self._t_atualiza.timeout.connect(self._procurar_versao)
        self._t_atualiza.start(6 * 3600 * 1000)
        QTimer.singleShot(8000, self._procurar_versao)
        self._t_parado = QTimer(self)          # oferece reiniciar quando o programa estiver parado
        self._t_parado.timeout.connect(self._oferecer_reinicio)
        self._t_parado.start(30 * 1000)

    # ---- atualização automática
    def _procurar_versao(self):
        from . import atualizador
        if not atualizador.no_exe():
            return

        def ok(tag):
            if tag:
                self._versao_baixada = tag
                self._oferecer_reinicio()

        rodar(atualizador.verificar_e_baixar, ok, lambda _m: None)

    def _parado(self) -> bool:
        """Sem trabalho em andamento: tela de login ou telas sem leitura aberta."""
        if self.raiz.currentWidget() is self.login:
            return True
        if self.raiz.currentWidget() is not self.area:
            return False
        tela = self.pilha.currentWidget()
        if tela is self.conferencia:
            return not self.conferencia.numero.text().strip()
        return tela in (self.etiquetas, self.meu_dia)

    def _oferecer_reinicio(self):
        from PySide6.QtWidgets import QApplication
        tag = self._versao_baixada
        if not tag or self._perguntou_versao == tag or not self._parado():
            return
        if QApplication.activeModalWidget() is not None:
            return                      # tem outra janela/pergunta aberta
        self._perguntou_versao = tag    # pergunta 1 vez; se disser "Depois", troca ao abrir de novo
        caixa = QMessageBox(QMessageBox.Information, "Versão nova",
                            f"Chegou a versão {tag.lstrip('vV')} do WMC Conferência.\n\n"
                            "Atualizar agora? O programa fecha e abre de novo em alguns segundos.\n"
                            "(Se escolher Depois, atualiza sozinho na próxima vez que abrir.)", parent=self)
        sim = caixa.addButton("Atualizar agora", QMessageBox.YesRole)
        caixa.addButton("Depois", QMessageBox.NoRole)
        caixa.setDefaultButton(sim)
        caixa.exec()
        if caixa.clickedButton() is sim and self._parado():
            from . import atualizador
            if atualizador.reiniciar_agora():
                QApplication.quit()

    # ---- navegação
    def _raiz(self, tela):
        if hasattr(tela, "recarregar"):
            tela.recarregar()
        self.raiz.setCurrentWidget(tela)

    def _entrou(self):
        self.topo.set_usuario(self.config.usuario, self.config.datalogin)
        self.raiz.setCurrentWidget(self.area)
        self._ir_aba("conf", forcar=True)

    def _em_conferencia(self) -> bool:
        return self.pilha.currentWidget() in (self.leitura, self.resultado)

    def _pode_sair_da_conferencia(self) -> bool:
        if self.pilha.currentWidget() is self.entradas and self.entradas.em_andamento():
            caixa = QMessageBox(QMessageBox.Question, "Confirmação", MSG_SAIR_ENTRADA, parent=self)
            sim = caixa.addButton("Sim", QMessageBox.YesRole)
            caixa.addButton("Não", QMessageBox.NoRole)
            caixa.exec()
            if caixa.clickedButton() is not sim:
                return False
            self.entradas.sair_sem_confirmar()
            return True
        if not self._em_conferencia():
            return True
        caixa = QMessageBox(QMessageBox.Question, "Confirmação",
                            "Deseja sair sem confirmar a conferência?", parent=self)
        sim = caixa.addButton("Sim", QMessageBox.YesRole)
        caixa.addButton("Não", QMessageBox.NoRole)
        caixa.exec()
        if caixa.clickedButton() is not sim:
            return False
        self.leitura.liberar_no_servidor()
        self.leitura.fechar()
        self.resultado._parar()
        return True

    def _ir_aba(self, chave: str, forcar: bool = False):
        if not forcar and chave == "conf" and self._em_conferencia():
            self.topo.abas.selecionar("conf")
            return
        if not forcar and chave == "entr" and self.pilha.currentWidget() is self.entradas:
            return  # já está na aba (não reinicia uma conferência de entrada em andamento)
        if not forcar and not self._pode_sair_da_conferencia():
            self.topo.abas.selecionar(self._aba_atual)
            return
        self._aba_atual = chave
        self.topo.abas.selecionar(chave)
        self.mostrar(self._telas_aba[chave])

    def _alternar_tema(self):
        from PySide6.QtWidgets import QApplication
        from . import estilo
        self.config.tema = "claro" if self.config.tema == "escuro" else "escuro"
        self.config.salvar()
        estilo.aplicar(QApplication.instance(), self.config.tema)
        self.topo.set_tema(self.config.tema)
        self.leitura.aplicar_tema()
        self.resultado.aplicar_tema()
        self.entradas.aplicar_tema()
        self.inventario.aplicar_tema()

    def _abrir_config(self):
        if self._pode_sair_da_conferencia():
            self.topo.abas.selecionar(None)
            self.mostrar(self.configs)

    def _sair(self, esquecer: bool = False):
        """esquecer=True só no "Sair" clicado pela pessoa; sessão expirada mantém usuário e senha."""
        if self._pode_sair_da_conferencia():
            if esquecer:
                self.config.esquecer_login()
            self._raiz(self.login)

    def _abrir_leitura(self, pedidos, continuar):
        self.leitura.abrir(pedidos, continuar)
        self.pilha.setCurrentWidget(self.leitura)

    def _abrir_resultado(self, ordem):
        self.resultado.abrir(self.leitura.pedidos, ordem)
        self.pilha.setCurrentWidget(self.resultado)

    def _finalizada(self):
        self.leitura.fechar()
        self.mostrar(self.conferencia)

    def mostrar(self, tela):
        tela.recarregar()
        self.pilha.setCurrentWidget(tela)

    def closeEvent(self, e):
        # Igual a sair da leitura: libera o pedido no servidor se fechar no meio da conferência.
        if self._em_conferencia():
            if QMessageBox.question(self, "Confirmação",
                                    "Deseja sair sem confirmar a conferência?") != QMessageBox.Yes:
                e.ignore()
                return
            try:
                self.leitura.liberar_no_servidor(esperar=True)
            except ErroServidor:
                pass
        elif self.entradas.em_andamento():
            if QMessageBox.question(self, "Confirmação", MSG_SAIR_ENTRADA) != QMessageBox.Yes:
                e.ignore()
                return
            try:  # direto (sem 2º plano) para terminar antes de o programa fechar
                ApiEntradas(self.config).limpa_conf_entrada(self.entradas.leitura.conf.nroconf)
            except Exception:  # noqa: BLE001
                pass
        self.leitura.fechar()
        super().closeEvent(e)
