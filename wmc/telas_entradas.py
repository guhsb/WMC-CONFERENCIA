"""Fase 3: Conferência de Entradas + Lotes (desdobramento).

Fluxo igual ao app Android (detalhes em docs/analise-fase3.md):
  Chave de acesso -> Leitura de Produtos -> Resultado Conferência [-> Listar lotes -> Editar lote].
O visual e a organização reaproveitam a conferência de pedidos (telas_conferencia.py).
Use a classe contêiner TelaEntradas numa aba da janela principal.
"""
from __future__ import annotations

import datetime as dt
import threading
import time

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QDoubleValidator, QKeySequence, QRegularExpressionValidator, QShortcut
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
    QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from . import estilo as E
from .api import Retorno
from .api_entradas import ApiEntradas, ConferenciaEntrada, LeituraEntrada
from .config import Config
from .leitor import bipe_leitura, som_erro, som_ok
from .soap import ErroServidor
from .telas_conferencia import TelaLeitura, TelaResultado, inicio_conferencia
from .ui_base import aviso, botao_grande, card, confirmar, fmt_qtde, primario, rodar, rotulo, titulo
from .hora import agora, hoje

# cor_conf do servidor -> estado (cores pedidas pelo usuário; tom do tema em estilo.py)
COR_SEM_LEITURA, COR_CERTO, COR_FALTA, COR_PASSOU = "cinza", "verde", "laranja", "vermelho"
MAPA_COR = {"Y": COR_FALTA, "G": COR_CERTO, "R": COR_PASSOU}
TEXTO_ESTADO = {COR_SEM_LEITURA: "○ Não conferido", COR_CERTO: "✔ Certo",
                COR_FALTA: "▼ Falta", COR_PASSOU: "▲ Passou"}
LEGENDAS_ENTR = [(COR_SEM_LEITURA, "○ Sem leituras"), (COR_CERTO, "✔ Leituras corretas"),
                 (COR_FALTA, "▼ Leituras menores que o total"), (COR_PASSOU, "▲ Leituras maiores que o total")]

MSG_SAIR = ("Deseja sair sem confirmar a conferência de entrada?\nAo sair sem confirmar, este processo será "
            "irreversível e será preciso realizar uma nova conferência.")
MSG_FINALIZAR = ("Deseja finalizar a conferência de entrada? \nCaso uma nova conferência de entrada seja iniciada "
                 "para este documento fiscal, os dados da conferência atual serão removidos.")


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def cor_entrada(p: dict) -> str:
    """A cor vem pronta do servidor (cor_conf Y/G/R)."""
    return MAPA_COR.get(str(p.get("cor_conf") or "").strip().upper(), COR_SEM_LEITURA)


def texto_produto_entrada(p: dict, com_lotes: bool = False) -> str:
    obs = str(p.get("obs") or "")
    linha2 = (f"Lida: {fmt_qtde(_f(p.get('qtdelida')))}   ·   {TEXTO_ESTADO[cor_entrada(p)]}"
              + (f"   ·   {obs}" if obs else ""))
    lotes = ""
    if com_lotes and str(p.get("info_lote") or "") == "E" and p.get("lista_lotes"):
        lotes = f"\n{p.get('lista_lotes')}"
    return f"{p.get('codproduto', '')} - {p.get('descricao', '')}\n{linha2}{lotes}"


def item_produto_entrada(p: dict, negrito_: bool = False, prefixo: str = "",
                         com_lotes: bool = False) -> QListWidgetItem:
    it = QListWidgetItem(prefixo + texto_produto_entrada(p, com_lotes))
    it.setData(Qt.UserRole, p)
    it.setBackground(QBrush(QColor(E.cor(cor_entrada(p)))))
    it.setForeground(QBrush(QColor(E.cor("linha_tx"))))
    if negrito_:
        f = it.font(); f.setBold(True); it.setFont(f)
    return it


def _validade_inatividade(config: Config) -> bool:
    """True = sessão ainda válida (menos de 60 min desde o login/última ação)."""
    try:
        ultimo = dt.datetime.strptime(config.datalogin, "%Y-%m-%d %H:%M:%S")
        return abs((agora() - ultimo).total_seconds()) < 3600
    except ValueError:
        return True


# =====================================================================  Chave de acesso
class TelaChaveEntrada(QWidget):
    """Digitar/ler a chave de acesso da nota e iniciar a conferência de entrada."""
    iniciada = Signal(object)  # ConferenciaEntrada
    sessao_expirada = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self._ocupada = False
        self.lb_instrucao = QLabel("Digite a chave de acesso para iniciar a conferência")
        self.lb_instrucao.setWordWrap(True)
        self.lb_instrucao.setObjectName("texto2")
        self.lb_instrucao.setStyleSheet("font-size:12pt")
        self.chave = QLineEdit()
        self.chave.setPlaceholderText("Chave de Acesso")
        self.chave.setValidator(QRegularExpressionValidator(QRegularExpression(r"[-0-9]*"), self))
        f = self.chave.font(); f.setPointSize(16); self.chave.setFont(f)
        self.chave.setMinimumHeight(50)
        self.btn = botao_grande("Iniciar conferência")
        self.btn.setMinimumHeight(50)
        self.lb_situacao = QLabel()
        self.lb_situacao.setWordWrap(True)
        self.lb_situacao.setAlignment(Qt.AlignCenter)

        c, cl = card()
        c.setFixedWidth(720)
        cl.setContentsMargins(28, 24, 28, 24)
        cl.setSpacing(14)
        cl.addWidget(rotulo("Conferência de Entradas"))
        cl.addWidget(self.lb_instrucao)
        linha = QHBoxLayout()
        linha.addWidget(self.chave, 1)
        linha.addWidget(self.btn)
        cl.addLayout(linha)
        cl.addWidget(self.lb_situacao)
        dica = QLabel("Leia a chave de acesso da nota (44 dígitos) ou digite e tecle Enter")
        dica.setObjectName("atalhos")
        dica.setWordWrap(True)
        cl.addWidget(dica)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.addWidget(titulo("Conferência Entradas"))
        lay.addSpacing(8)
        lay.addWidget(c, 0, Qt.AlignHCenter)
        lay.addStretch()

        # Enter dispara uma vez só (o app podia disparar 2×: descida e subida da tecla).
        self.chave.returnPressed.connect(self.leitura_chave_acesso)
        self.btn.clicked.connect(self.leitura_chave_acesso)

    def recarregar(self):
        if self._ocupada:
            return
        self.chave.clear()
        self.lb_situacao.clear()
        self.chave.setFocus()

    def ocupado(self, sim: bool, texto: str = ""):
        self._ocupada = sim
        self.btn.setEnabled(not sim)
        self.chave.setEnabled(not sim)
        cor = E.cor("tx2") if sim else E.cor("erro_tx")
        self.lb_situacao.setStyleSheet(f"color:{cor}; font-size:12pt" + ("" if sim else "; font-weight:600"))
        self.lb_situacao.setText(texto)
        if not sim:
            self.chave.setFocus()

    def leitura_chave_acesso(self):
        texto = self.chave.text().strip()
        if not texto or self._ocupada:
            return
        conf = ConferenciaEntrada(chaveacesso=texto)
        if not self.config.urlIntegracao:
            aviso(self, "Configurações inválidas")
            return
        if not _validade_inatividade(self.config):
            aviso(self, "Você ficou muito tempo inativo, faça login")
            self.sessao_expirada.emit()
            return
        self.config.datalogin = agora().strftime("%Y-%m-%d %H:%M:%S")
        self.config.salvar()

        api = ApiEntradas(self.config)
        self.ocupado(True, "Iniciando conferência de entrada…")

        def tarefa():
            r = api.iniciar_conferencia_entr(conf)
            if r.cod != 1:
                return r, None
            # passo 2: o mesmo JSON enviado no passo 1
            c2 = api.localizar_conferencia_entr(conf)
            if c2 is None:  # o app gravaria null e quebraria; aqui é erro
                return Retorno(False, "Servidor não respondeu", cod=99), None
            return r, c2

        rodar(tarefa, self._iniciado, lambda m: self.ocupado(False, m))

    def _iniciado(self, res):
        r, conf = res
        if r.cod == 1 and conf is not None:
            self.ocupado(False)
            self.lb_situacao.clear()
            self.iniciada.emit(conf)
        else:
            self.ocupado(False, r.msg or "Servidor não respondeu")


# =====================================================================  Unidade de medida
class DialogoUnidade(QDialog):
    """'Selecione a Unidade de Medida' com a lista do ListarFator (sem botões; Esc cancela)."""

    def __init__(self, unidades: list[str], pai=None):
        super().__init__(pai)
        self.setWindowTitle("WMC Conferência")
        self.resize(360, 320)
        self.unidade = ""
        lb = QLabel("Selecione a Unidade de Medida")
        f = lb.font(); f.setBold(True); f.setPointSize(13); lb.setFont(f)
        self.lista = QListWidget()
        self.lista.setObjectName("produtos")
        for un in unidades:
            self.lista.addItem(QListWidgetItem(un))
        if self.lista.count():
            self.lista.setCurrentRow(0)
        lay = QVBoxLayout(self)
        lay.addWidget(lb)
        lay.addWidget(self.lista, 1)
        self.lista.itemClicked.connect(self._escolher)
        self.lista.itemActivated.connect(self._escolher)

    def _escolher(self, it):
        self.unidade = it.text()
        self.accept()


def escolher_unidade(pai, unidades: list[str]) -> str:
    """Abre o diálogo e devolve a unidade escolhida ("" = cancelou)."""
    d = DialogoUnidade(unidades, pai)
    return d.unidade if d.exec() else ""


# =====================================================================  Leitura de Produtos
class TelaLeituraEntrada(TelaLeitura):
    """Mesma tela de pedidos, com cabeçalho Fornecedor/Documento, sem 'Ordenar Por', quantidade
    obrigatória no modo Digitar, unidade de medida do servidor e cores por cor_conf."""

    def __init__(self, config: Config):
        super().__init__(config)
        self.conf = ConferenciaEntrada()
        self.leituras: list[LeituraEntrada] = []

        # sem "Ordenar Por" nas entradas
        self.ordenar.hide()
        cartao = self.lb_nro.parentWidget()
        for lb in cartao.findChildren(QLabel):
            if lb.text() == "ORDENAR POR":
                lb.hide()
        # Fornecedor na frente de Número Documento / Nº Conferência
        self.lb_forn = QLabel()
        self.lb_forn.setObjectName("destaque")
        self.lb_forn.setWordWrap(True)
        self.lb_forn.setMinimumWidth(260)
        self.lb_forn.setMaximumWidth(520)
        col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(rotulo("Fornecedor")); col.addWidget(self.lb_forn); col.addStretch()
        linha_d = cartao.layout().itemAt(0).layout()
        linha_d.insertLayout(0, col)
        linha_d.insertSpacing(1, 36)
        self.lb_rot_nro.setText("NÚMERO DOCUMENTO")
        self.qtde.setPlaceholderText("Quantidade")

        # legendas no texto das entradas (sempre visíveis, igual pedidos)
        for (lb, _chave), (_c, txt) in zip(self._lb_legendas, LEGENDAS_ENTR):
            lb.setText(txt)
        self._pintar_legendas()

    # ------------------------------------------------------------- abrir / fechar
    def abrir(self, conf: ConferenciaEntrada, continuar: bool = False):  # noqa: ARG002
        self.conf = conf
        self._ativa.set()
        self.leituras.clear()
        self._itens_leitura.clear()
        self.lista_leituras.clear()
        self.lista_produtos.clear()
        self.lista_certos.clear()
        self.lista_passou.clear()
        self.produtos = []
        self._mostrar_ultima(None)
        self.pesquisa.clear()
        self.lb_msg.clear()
        self.lb_totais.clear()
        self.lb_forn.setText(conf.fornecedor or "—")
        self.lb_nro.setText(conf.nrodocumento or "—")
        self.lb_conf.setText(str(conf.nroconf))
        # início e tempo da conferência (guardado neste PC; "E" separa das conferências de pedido)
        self.inicio = inicio_conferencia(f"E{conf.nroconf}", continuar)
        e_hoje = self.inicio.date() == hoje()
        self.lb_inicio.setText(self.inicio.strftime("%H:%M" if e_hoje else "%d/%m %H:%M"))
        self._atualizar_tempo()
        self._timer_tempo.start(1000)
        foco_produto = self.config.leituraCampoFoco == "P"
        self._aplicar_modo(not (self.config.padraoLeitura == "L" and not foco_produto))
        self.atualizar_produtos()

    def voltar(self):
        if confirmar(self, "Confirmação", MSG_SAIR):
            self.sair.emit()  # o contêiner faz o LimpaConfEntrada e volta para a chave

    # ------------------------------------------------------------- leitura
    def _nova_leitura(self, codbarras: str, codproduto: str, qtde: float, unidade: str = "",
                      qtde_enviado: float | None = None) -> LeituraEntrada:
        self.config.proxleitura += 1
        self.config.salvar()
        return LeituraEntrada(idleitura=self.config.proxleitura, nroconf=self.conf.nroconf,
                              nrolote=self.conf.nroloteconf, codbarras=codbarras, codproduto=codproduto,
                              qtde=qtde, qtde_enviado=qtde_enviado, unidade=unidade)

    def _ler_qtde(self) -> float:
        try:
            return float(self.qtde.text().replace(",", ".") or 0)
        except ValueError:
            return 0.0

    def _erro(self, texto: str, foco=None):
        self._msg(texto, False)
        som_erro()
        if foco is not None:
            foco.setFocus()

    def leitura_produto(self, codigo_lido: str | None):
        barras = (codigo_lido if codigo_lido is not None else self.cod_barras.text()).strip()
        if not self.modo_digitar:
            self.cod_barras.clear()
            if not barras:
                return
            self._enviar(self._nova_leitura(barras, "", 1.0))
            self.cod_barras.setFocus()
            return

        produto_txt = self.cod_produto.text()          # vai sem trim, igual ao app
        produto = produto_txt.strip()
        if not barras and not produto:
            self._erro("Falta informar o código ou leitura do código de barras", self.cod_barras)
            return
        if barras and produto:
            self.cod_barras.setText(barras)
            self._erro("Informe apenas o código de barras ou código do produto", self.cod_barras)
            return
        qtde = self._ler_qtde()
        if qtde == 0:
            self.cod_barras.setText(barras)  # o leitor limpa o campo; devolve o código para não perder
            self._erro("Falta informar a quantidade", self.qtde)
            return
        if barras:
            self.cod_barras.clear(); self.cod_produto.clear(); self.qtde.clear()
            self._enviar(self._nova_leitura(barras, "", qtde))
            self.cod_barras.setFocus()
            return
        # Código do produto digitado: unidade de medida do servidor (ListarFator).
        api = ApiEntradas(self.config)
        self._msg("Buscando unidades de medida…")
        rodar(lambda: api.listar_fator(produto_txt),
              lambda uns: self._unidades_recebidas(produto_txt, qtde, uns),
              lambda m: self._erro(m))

    def _unidades_recebidas(self, produto: str, qtde: float, unidades: list[str]):
        self._msg("")
        un = escolher_unidade(self, unidades)
        if not un:
            return
        leitura = self._nova_leitura("", produto, qtde, unidade=un)
        api = ApiEntradas(self.config)
        self._msg("Localizando produto…")

        def ok(r: Retorno):
            if r.cod == 1:
                self.cod_produto.clear(); self.qtde.clear(); self.cod_barras.clear()
                self._enviar(leitura)
                (self.cod_produto if self.config.leituraCampoFoco == "P" else self.cod_barras).setFocus()
            else:
                self._erro(r.msg or "Servidor não respondeu", self.cod_produto)
                self.cod_produto.selectAll()

        rodar(lambda: api.localizar_cod_produto(produto), ok, lambda m: self._erro(m))

    def _enviar(self, l: LeituraEntrada):
        bipe_leitura(self.config, l.qtde)
        self.leituras.append(l)
        it = QListWidgetItem()
        self._itens_leitura[l.idleitura] = it
        self.lista_leituras.addItem(it)
        self._pintar_leitura(l)
        self.lista_leituras.scrollToBottom()
        self._msg(f"Enviando {l.codbarras or l.codproduto}…")
        api = ApiEntradas(self.config)
        ativa = self._ativa

        def ciclo():
            def tentar(chamada) -> Retorno:
                try:
                    return chamada(l)
                except ErroServidor as e:  # sem rede = cod 0, tenta de novo (igual ao app)
                    return Retorno(False, f"O Servidor não respondeu: {e}", cod=0)

            for etapa, chamada in (("enviado", api.efetuar_leitura_entr),
                                   ("processado", api.processar_leitura_entr)):
                while True:
                    r = tentar(chamada)
                    l.resultadoconf = r.msg
                    if r.cod == 1:
                        setattr(l, etapa, "C"); break
                    if r.cod == 0:
                        setattr(l, etapa, "N")
                        if not ativa.is_set():  # saiu da tela: para o loop
                            return l
                        time.sleep(1)
                        continue
                    setattr(l, etapa, "E"); break
            return l

        rodar(ciclo, self._leitura_concluida, lambda m: self._msg(m, False))

    def _leitura_concluida(self, l: LeituraEntrada):
        if not self._ativa.is_set():
            return
        self._pintar_leitura(l)
        nome = l.codbarras or l.codproduto
        if l.enviado == "C" and l.processado == "C":
            self._msg(f"{nome}: {l.resultadoconf or 'OK'}", True)
            som_ok(self.config, l.qtde)
        elif l.enviado == "N" or l.processado == "N":
            self._msg(f"{nome}: não enviada", False)
        else:
            self._msg(f"{nome}: {l.resultadoconf or 'Erro'}", False)
            som_erro()
        self.atualizar_produtos()

    def _pintar_leitura(self, l: LeituraEntrada):
        it = self._itens_leitura.get(l.idleitura)
        if not it:
            return
        rot = f"Código de Barras: {l.codbarras}" if l.codbarras else f"Código do Produto: {l.codproduto}"
        it.setText(f"{rot}    Quantidade: {self._qtde_un(l)}\n{l.resultadoconf}")
        if self.leituras and self.leituras[-1] is l:
            self._mostrar_ultima(l)

    @staticmethod
    def _qtde_un(l: LeituraEntrada) -> str:
        return (fmt_qtde(l.qtde_exibir) + (f" {l.unidade}" if l.unidade else "")).strip()

    def _mostrar_ultima(self, l):
        super()._mostrar_ultima(l)
        if l is not None:
            self.lb_ult_qtde.setText(self._qtde_un(l))

    # ------------------------------------------------------------- estorno
    def _menu_produto(self, lista, pos, it=None):
        it = it or lista.itemAt(pos)
        if not it:
            return
        p = it.data(Qt.UserRole)
        menu = QMenu(self)
        acao = menu.addAction("🗑  Apagar Leitura")
        escolha = menu.exec(lista.viewport().mapToGlobal(pos)) if pos is not None \
            else menu.exec(self.cursor().pos())
        if escolha is acao:
            self.apagar_leitura(p)

    def apagar_leitura(self, p: dict):
        """Estorno: qtde = -qtdelida, qtde_enviado = -qtde_enviado, mesma unidade."""
        if not p or _f(p.get("qtdelida")) <= 0:
            return
        self._enviar(self._nova_leitura("", str(p.get("codproduto", "")), -_f(p.get("qtdelida")),
                                        unidade=str(p.get("unidade") or ""),
                                        qtde_enviado=-_f(p.get("qtde_enviado"))))

    # ------------------------------------------------------------- produtos
    def atualizar_produtos(self):
        api = ApiEntradas(self.config)
        conf = self.conf
        rodar(lambda: api.localizar_confer_entr_prods(conf, False),
              self._receber_produtos, lambda m: self._msg(m, False))

    def _receber_produtos(self, itens):
        if itens is None:  # resposta vazia: lista não muda
            return
        self.produtos = itens
        self._preencher_produtos()

    def _preencher_produtos(self):
        filtro = self.pesquisa.text().strip().upper()
        self.lista_produtos.clear()
        self.lista_certos.clear()
        self.lista_passou.clear()
        cont = {COR_SEM_LEITURA: 0, COR_CERTO: 0, COR_FALTA: 0, COR_PASSOU: 0}
        for i, p in enumerate(self.produtos):
            cor = cor_entrada(p)
            cont[cor] += 1
            if filtro and not (str(p.get("codproduto", "")).upper() == filtro
                               or filtro in str(p.get("descricao", "")).upper()):
                continue
            it = item_produto_entrada(p, negrito_=(i == 0))
            {COR_CERTO: self.lista_certos, COR_PASSOU: self.lista_passou}.get(
                cor, self.lista_produtos).addItem(it)
        self.lb_rot_pend.setText(
            f"PRODUTOS A CONFERIR · {cont[COR_SEM_LEITURA] + cont[COR_FALTA]}")
        self.lb_rot_certos.setText(f"PRODUTOS CERTOS · {cont[COR_CERTO]}")
        self.lb_rot_passou.setText(f"PRODUTOS QUE PASSARAM · {cont[COR_PASSOU]}")
        self.lb_totais.setText(
            f"Produtos: {len(self.produtos)}   |   Certos: {cont[COR_CERTO]}   |   "
            f"Falta: {cont[COR_FALTA]}   |   Passou: {cont[COR_PASSOU]}   |   "
            f"Não conferidos: {cont[COR_SEM_LEITURA]}")

    # ------------------------------------------------------------- finalizar
    def continuar(self):
        if not self.leituras:  # nas entradas só conta a lista desta sessão
            aviso(self, "Nenhuma leitura foi efetuada")
            return
        if any(l.enviado == "N" for l in self.leituras):
            aviso(self, "Verifique as leituras que não foram enviadas")
            return
        if not self.btn_continuar.isEnabled():
            return
        api = ApiEntradas(self.config)
        conf = self.conf
        self.btn_continuar.setEnabled(False)
        self._msg("Processando conferência de Entrada…")

        def fim(r: Retorno):
            self.btn_continuar.setEnabled(True)
            if r.cod == 1:
                self._msg("")
                self.resultado.emit("")
            else:
                self._msg(r.msg or "Servidor não respondeu", False)

        def erro(m):
            self.btn_continuar.setEnabled(True)
            self._msg(m, False)

        rodar(lambda: api.processar_conferencia_entr(conf), fim, erro)


# =====================================================================  Resultado
class TelaResultadoEntrada(TelaResultado):
    """Resultado da conferência de entrada: situação C/P/A, desdobramento de lotes, finalizar sem SOAP."""

    def __init__(self, config: Config):
        super().__init__(config)
        self.conf = ConferenciaEntrada()
        self._itens: list[dict] = []
        self.lb_forn = QLabel()
        self.layout().insertWidget(2, self.lb_forn)
        self.lista.setObjectName("produtos")
        self.lista.setSpacing(2)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(lambda pos: self._menu(pos))
        self.lista.itemDoubleClicked.connect(lambda it: self._menu(None, it))
        self.lb_dica = QLabel("Duplo clique ou botão direito no produto = Desdobrar Lotes  ·  "
                              "F9 ou Enter continuar  ·  Esc voltar")
        self.lb_dica.setObjectName("atalhos")
        self.layout().insertWidget(self.layout().count() - 1, self.lb_dica)
        # Enter e Esc já vêm da TelaResultado (repetir o atalho deixa os dois sem funcionar)
        for tecla, acao in (("F9", self._finalizar),):
            sc = QShortcut(QKeySequence(tecla), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(acao)

    def abrir(self, conf: ConferenciaEntrada, ordem: str = ""):  # noqa: ARG002
        self.conf = conf
        self._ativa = True
        self._finalizando = False
        QTimer.singleShot(0, self.btn_continuar.setFocus)   # Enter/Esc funcionam já ao abrir
        self._itens = []
        self.lb_forn.setText(f"Fornecedor: {conf.fornecedor}")
        self.lb_nro.setText(f"Número Documento: {conf.nrodocumento}")
        self.lb_conf.setText(f"Nº Conferência: {conf.nroconf}")
        self.lb_sit.setText("Situação: Atualizando")
        self.lb_dica.setVisible(conf.controlaloteprods == "T")
        self.lista.clear()
        self._consultar_situacao()
        self.recarregar_produtos()

    def recarregar_produtos(self):
        api = ApiEntradas(self.config)
        conf = self.conf
        rodar(lambda: api.localizar_confer_entr_prods(conf, True),
              lambda itens: itens is not None and self._mostrar(itens),
              lambda m: self.lb_sit.setText(f"Situação: {m}"))

    def _consultar_situacao(self):
        if not self._ativa:
            return
        api = ApiEntradas(self.config)
        conf = self.conf

        def fim(r: Retorno):
            if not self._ativa:
                return
            if r.cod == 0:  # ainda processando: consulta de novo em 1 s
                self.timer.start(1000)
                return
            if r.cod == 1:
                txt = {"C": "Conferido", "P": "Parcial", "A": "Não Conferido"}.get(r.msg.strip(), "Atualizando")
            else:
                txt = r.msg or "Servidor não respondeu"
            self.lb_sit.setText(f"Situação: {txt}")

        rodar(lambda: api.verificar_situacao_conf_entr(conf), fim,
              lambda m: self._ativa and self.timer.start(1000))

    def _mostrar(self, itens):
        self._itens = itens or []
        self.lista.clear()
        validos = [p for p in self._itens if p.get("codproduto") is not None]
        conferidos = sum(1 for p in validos if str(p.get("conferido")) == "T")
        divergentes = len(validos) - conferidos
        separadores = 0
        anterior = None
        for p in self._itens:
            conf = str(p.get("conferido")) == "T"
            if separadores < 2 and conf != anterior:  # no máximo 2 separadores, igual ao app
                sep = QListWidgetItem(f"Conferidos - {conferidos}" if conf else f"Divergentes - {divergentes}")
                sep.setBackground(QBrush(QColor(E.cor("sf3"))))
                sep.setForeground(QBrush(QColor(E.cor("ok_tx" if conf else "erro_tx"))))
                f = sep.font(); f.setBold(True); sep.setFont(f)
                sep.setFlags(Qt.NoItemFlags)
                self.lista.addItem(sep)
                separadores += 1
                anterior = conf
            self.lista.addItem(item_produto_entrada(p, prefixo="✔  " if conf else "✖  ", com_lotes=True))
        return True

    def aplicar_tema(self):
        self._mostrar(self._itens)

    # ------------------------------------------------------------- lotes
    def _menu(self, pos, it=None):
        if self.conf.controlaloteprods != "T":
            return
        it = it or self.lista.itemAt(pos)
        if not it or not isinstance(it.data(Qt.UserRole), dict):
            return
        p = it.data(Qt.UserRole)
        if str(p.get("info_lote") or "") != "E":
            return
        menu = QMenu(self)
        acao = menu.addAction("Desdobrar Lotes")
        escolha = menu.exec(self.lista.viewport().mapToGlobal(pos)) if pos is not None \
            else menu.exec(self.cursor().pos())
        if escolha is acao:
            self.desdobrar_lotes(p)

    def desdobrar_lotes(self, p: dict):
        if _f(p.get("qtdelida")) <= 0:
            aviso(self, "Nenhuma quantidade lida para desdobrar!")
            return
        d = DialogoListarLotes(self.config, self.conf, p, self)
        d.exec()
        self.recarregar_produtos()  # o app sempre recarrega ao voltar dos lotes

    # ------------------------------------------------------------- sair
    def _voltar(self):
        api = ApiEntradas(self.config)
        conf = self.conf

        def fim(r: Retorno):
            if r.cod == 1 and r.msg.strip().upper() == "F":
                aviso(self, "A conferência foi finalizada pelo sistema! Não é possível voltar.")
            elif r.cod == 1:
                self._parar()
                self.voltar.emit()
            else:
                aviso(self, f"Erro ao verificar status: {r.msg or 'Servidor não respondeu'}")

        rodar(lambda: api.verificar_status_conf_entr(conf), fim,
              lambda m: aviso(self, f"Erro ao verificar status: {m}"))

    def _finalizar(self):
        soma_lida = soma_desd = 0.0
        for p in self._itens:
            if str(p.get("info_lote") or "") == "E":
                soma_lida += _f(p.get("qtdelida"))
                soma_desd += _f(p.get("qtde_desd"))
        if soma_lida > 0 and abs(soma_lida - soma_desd) > 1e-6:
            aviso(self, "Verifique os produtos que controlam lote!")
            return
        if not confirmar(self, "Confirmação", f"{MSG_FINALIZAR}\n{self.lb_sit.text()}"):
            return
        self._parar()
        self.finalizada.emit()  # nenhuma chamada SOAP, igual ao app


# =====================================================================  Lotes
class DialogoListarLotes(QDialog):
    """'Listar lotes' de um produto da conferência."""

    def __init__(self, config: Config, conf: ConferenciaEntrada, produto: dict, pai=None):
        super().__init__(pai)
        self.setWindowTitle("Listar lotes")
        self.resize(640, 600)
        self.config = config
        self.conf = conf
        self.codproduto = str(produto.get("codproduto", ""))
        self.qtde_lida = _f(produto.get("qtdelida"))
        self.qtde_desd = _f(produto.get("qtde_desd"))
        self.lotes: list[dict] = []
        self._recalcular = False

        lb_prod = QLabel(f"{self.codproduto} - {produto.get('descricao', '')}")
        lb_prod.setObjectName("destaque")
        lb_prod.setWordWrap(True)
        self.lb_totais = QLabel()
        self.lb_totais.setObjectName("valor")
        self.lb_msg = QLabel()
        self.lb_msg.setObjectName("texto2")
        self.lista = QListWidget()
        self.lista.setObjectName("produtos")
        self.lista.setSpacing(2)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.ck_validos = QCheckBox("Somente válidos"); self.ck_validos.setChecked(True)
        self.ck_desd = QCheckBox("Somente desdobrados")
        self.campo_lote = QLineEdit(); self.campo_lote.setPlaceholderText("Lote"); self.campo_lote.setMaxLength(50)
        self.btn_pesquisar = QPushButton("🔍  Pesquisar")
        self.btn_adicionar = primario(QPushButton("＋  Adicionar"))
        btn_fechar = QPushButton("←  Voltar")

        cab = QHBoxLayout()
        cab.addWidget(btn_fechar); cab.addWidget(titulo("Listar lotes")); cab.addStretch()
        cab.addWidget(self.btn_adicionar)
        filtros = QHBoxLayout()
        filtros.addWidget(self.ck_validos); filtros.addWidget(self.ck_desd); filtros.addStretch()
        busca = QHBoxLayout(); busca.addWidget(self.campo_lote, 1); busca.addWidget(self.btn_pesquisar)
        lay = QVBoxLayout(self)
        lay.addLayout(cab)
        lay.addWidget(lb_prod)
        lay.addWidget(self.lb_totais)
        lay.addWidget(self.lista, 1)
        lay.addWidget(self.lb_msg)
        lay.addLayout(filtros)
        lay.addLayout(busca)
        dica = QLabel("Duplo clique ou botão direito no lote = Editar / Desvincular Desdobramento")
        dica.setObjectName("atalhos")
        lay.addWidget(dica)

        btn_fechar.clicked.connect(self.accept)
        self.btn_adicionar.clicked.connect(lambda: self.abre_editar_lote(None))
        self.btn_pesquisar.clicked.connect(self.filtrar)
        self.campo_lote.returnPressed.connect(self.filtrar)
        self.ck_desd.clicked.connect(lambda _c: self.filtrar())
        self.ck_validos.clicked.connect(lambda _c: self.filtrar())
        self.lista.customContextMenuRequested.connect(lambda pos: self._menu(pos))
        self.lista.itemDoubleClicked.connect(lambda it: self._menu(None, it))

        self.atualiza_totais()
        self.filtrar()

    def atualiza_totais(self):
        dif = round(self.qtde_lida - self.qtde_desd, 2)
        self.lb_totais.setText(f"Qtde Lida: {fmt_qtde(self.qtde_lida)}     |     "
                               f"Qtde Desd.: {fmt_qtde(self.qtde_desd)}     |     Dif.: {fmt_qtde(dif)}")

    def atualiza_qtde_desdobrada(self):
        self.qtde_desd = sum(_f(l.get("qtde")) for l in self.lotes)

    def filtrar(self):
        api = ApiEntradas(self.config)
        filtros = api.montar_filtros(self.campo_lote.text(), self.ck_desd.isChecked(),
                                     self.ck_validos.isChecked(), self.codproduto)
        c = self.conf
        self.lb_msg.setText("Pesquisando…")
        rodar(lambda: api.listar_lotes(c.nroconf, c.nroloteconf, self.codproduto, filtros),
              self._mostrar, self.lb_msg.setText)

    def _mostrar(self, lotes):
        if lotes is None:  # o app quebrava; aqui mantém a lista e avisa
            self.lb_msg.setText("Servidor não respondeu")
            return
        self.lotes = lotes
        if self._recalcular:  # depois de editar/desvincular: total desdobrado = soma dos lotes listados
            self._recalcular = False
            self.atualiza_qtde_desdobrada()
            self.atualiza_totais()
        self.lb_msg.setText(f"{len(lotes)} lote(s)" if lotes else "Nenhum lote encontrado")
        self.lista.clear()
        for l in lotes:
            q = _f(l.get("qtde"))
            txt = (f"{l.get('nro_lote', '')}  {l.get('lote_desc', '')}\n"
                   f"Data Fab.: {l.get('data_fabricacao') or ''}     Data Val.: {l.get('data_validade') or ''}")
            if q > 0:
                txt += f"\nQtde desdobrada: {fmt_qtde(q)}"
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, l)
            it.setBackground(QBrush(QColor(E.cor("verde" if q > 0 else "cinza"))))
            it.setForeground(QBrush(QColor(E.cor("linha_tx"))))
            self.lista.addItem(it)

    def _menu(self, pos, it=None):
        it = it or self.lista.itemAt(pos)
        if not it:
            return
        lote = it.data(Qt.UserRole)
        menu = QMenu(self)
        a_editar = menu.addAction("Editar Desdobramento")
        a_desv = menu.addAction("Desvincular Desdobramento")
        escolha = menu.exec(self.lista.viewport().mapToGlobal(pos)) if pos is not None \
            else menu.exec(self.cursor().pos())
        if escolha is a_editar:
            self.abre_editar_lote(lote)
        elif escolha is a_desv:
            self.desvincular(lote)

    def desvincular(self, lote: dict):
        if _f(lote.get("qtde")) <= 0:
            aviso(self, "Nenhuma quantidade desdobrada nesse lote!")
            return
        api = ApiEntradas(self.config)
        c = self.conf
        self.lb_msg.setText("Desvinculando lote...")

        def fim(r: Retorno):
            self.lb_msg.clear()
            if r.cod == 100:
                self._recalcular = True
                self.filtrar()
                aviso(self, r.msg or "Lote desvinculado")
            else:  # o app não mostrava nada; aqui mostra a mensagem do servidor
                aviso(self, r.msg or "Servidor não respondeu")

        rodar(lambda: api.desvincula_lote(int(_f(lote.get("nro_lote"))), c.nroconf, c.nroloteconf,
                                          self.codproduto),
              fim, lambda m: (self.lb_msg.clear(), aviso(self, m)))

    def abre_editar_lote(self, lote: dict | None):
        self.atualiza_qtde_desdobrada()
        dif = round(self.qtde_lida - self.qtde_desd, 6)
        if abs(dif) < 1e-9 and (lote is None or _f(lote.get("qtde")) == 0):
            aviso(self, "A quantidade desdobrada já está igual a quantidade lida!")
            return
        d = DialogoEditarLote(self.config, self.conf, self.codproduto, dif, lote, self)
        if d.exec():
            self.qtde_desd = self.qtde_desd - d.qtde_anterior + d.qtde_confirmada
            self._recalcular = True
            self.filtrar()
        self.atualiza_totais()


class CampoData(QDateEdit):
    """Data dd/MM/yyyy que pode ficar vazia (abre na data de hoje ao clicar)."""
    VAZIA = QDate(1900, 1, 1)

    def __init__(self):
        super().__init__()
        self.setDisplayFormat("dd/MM/yyyy")
        self.setCalendarPopup(True)
        self.setMinimumDate(self.VAZIA)
        self.setSpecialValueText(" ")
        self.setDate(self.VAZIA)

    def vazia(self) -> bool:
        return self.date() == self.VAZIA

    def _hoje_se_vazia(self):
        if self.vazia() and self.isEnabled():
            self.setDate(QDate.currentDate())

    def mousePressEvent(self, e):
        self._hoje_se_vazia()
        super().mousePressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            self._hoje_se_vazia()


class DialogoEditarLote(QDialog):
    """'Editar lote': Lote, Data Val. (dd/MM/yyyy) e Qtde. No modo editar só a quantidade muda."""

    def __init__(self, config: Config, conf: ConferenciaEntrada, codproduto: str, qtde_max: float,
                 lote: dict | None = None, pai=None):
        super().__init__(pai)
        self.setWindowTitle("Editar lote")
        self.resize(460, 300)
        self.config = config
        self.conf = conf
        self.codproduto = codproduto
        self.edicao = lote is not None
        self.nrolote = int(_f(lote.get("nro_lote"))) if lote else 0
        self.qtde_anterior = _f(lote.get("qtde")) if lote else 0.0
        self.qtde_max = qtde_max + self.qtde_anterior
        self.qtde_confirmada = self.qtde_anterior

        self.campo_lote = QLineEdit(); self.campo_lote.setMaxLength(25); self.campo_lote.setPlaceholderText("Lote")
        self.data_val = CampoData()
        self.campo_qtde = QLineEdit(); self.campo_qtde.setPlaceholderText("Qtde")
        # vírgula OU ponto (16/12/2026: o validador de número seguia o Windows pt-BR e recusava "0.1")
        self.campo_qtde.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9]{0,6}([.,][0-9]{0,3})?"), self))
        self.lb_msg = QLabel(); self.lb_msg.setWordWrap(True)
        self.btn_confirmar = primario(QPushButton("Confirmar"))
        btn_fechar = QPushButton("Fechar")

        c, cl = card()
        for rot, w in (("Lote", self.campo_lote), ("Data Val.", self.data_val), ("Qtde", self.campo_qtde)):
            cl.addWidget(rotulo(rot)); cl.addWidget(w)
        cl.addWidget(self.lb_msg)
        botoes = QHBoxLayout(); botoes.addWidget(btn_fechar); botoes.addStretch(); botoes.addWidget(self.btn_confirmar)
        lay = QVBoxLayout(self)
        lay.addWidget(titulo("Editar lote"))
        lay.addWidget(c)
        lay.addLayout(botoes)

        if self.edicao:
            self.campo_lote.setText(str(lote.get("lote_desc") or ""))
            d = QDate.fromString(str(lote.get("data_validade") or ""), "dd/MM/yyyy")
            if not d.isValid():
                d = QDate.fromString(str(lote.get("data_validade") or ""), "d/M/yyyy")
            if d.isValid():
                self.data_val.setDate(d)
            if self.qtde_anterior:
                self.campo_qtde.setText(fmt_qtde(self.qtde_anterior).replace(",", "."))
            self.campo_lote.setEnabled(False)
            self.data_val.setEnabled(False)
            self.campo_qtde.setFocus()
        else:
            self.campo_lote.setFocus()

        btn_fechar.clicked.connect(self.reject)
        self.btn_confirmar.clicked.connect(self.confirmar)
        self.campo_qtde.returnPressed.connect(self.confirmar)

    def confirmar(self):
        nome = self.campo_lote.text().strip()
        if not nome:
            aviso(self, "Preencha o lote!"); self.campo_lote.setFocus(); return
        if self.data_val.vazia():
            aviso(self, "Preencha a data de validade!"); self.data_val.setFocus(); return
        texto = self.campo_qtde.text().strip().replace(",", ".")
        try:
            q = float(texto) if texto else 0.0
        except ValueError:
            q = 0.0
        if q <= 0:
            aviso(self, "Preencha a quantidade!"); self.campo_qtde.setFocus(); return
        if q > self.qtde_max + 1e-9:
            aviso(self, "A quantidade preenchida ultrapassa a quantidade lida!"); self.campo_qtde.setFocus(); return
        data = self.data_val.date().toString("dd/MM/yyyy")
        api = ApiEntradas(self.config)
        c = self.conf
        self.btn_confirmar.setEnabled(False)
        self.lb_msg.setText("Verificando lote...")

        def fim(r: Retorno):
            self.btn_confirmar.setEnabled(True)
            self.lb_msg.clear()
            if r.cod == 100:
                self.qtde_confirmada = q
                self.accept()
            else:
                aviso(self, r.msg or "Servidor não respondeu")

        def erro(m):
            self.btn_confirmar.setEnabled(True)
            self.lb_msg.clear()
            aviso(self, m)

        rodar(lambda: api.edita_lote(self.nrolote, nome, c.nroconf, c.nroloteconf, self.codproduto, data, texto),
              fim, erro)


# =====================================================================  Contêiner (aba "Conferência Entradas")
class TelaEntradas(QWidget):
    """Chave de acesso -> Leitura -> Resultado, numa pilha própria (para ligar numa aba da janela)."""
    sessao_expirada = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.pilha = QStackedWidget()
        self.chave = TelaChaveEntrada(config)
        self.leitura = TelaLeituraEntrada(config)
        self.resultado = TelaResultadoEntrada(config)
        for t in (self.chave, self.leitura, self.resultado):
            self.pilha.addWidget(t)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(self.pilha)

        self.chave.iniciada.connect(self._abrir_leitura)
        self.chave.sessao_expirada.connect(self.sessao_expirada)
        self.leitura.sair.connect(self.sair_sem_confirmar)
        self.leitura.resultado.connect(self._abrir_resultado)
        self.resultado.voltar.connect(lambda: self.pilha.setCurrentWidget(self.leitura))
        self.resultado.finalizada.connect(self._finalizada)

    def recarregar(self):
        if self.em_andamento():
            return
        self.chave.recarregar()
        self.pilha.setCurrentWidget(self.chave)

    def em_andamento(self) -> bool:
        return self.pilha.currentWidget() in (self.leitura, self.resultado)

    def sair_sem_confirmar(self):
        """Igual ao app: LimpaConfEntrada (em 2º plano) e volta para a tela da chave."""
        if not self.em_andamento():
            return
        nroconf = self.leitura.conf.nroconf
        self.leitura.fechar()
        self.resultado._parar()
        self.pilha.setCurrentWidget(self.chave)
        self.chave.recarregar()
        self.chave.ocupado(True, "Limpando informações…")
        api = ApiEntradas(self.config)
        rodar(lambda: api.limpa_conf_entrada(nroconf), lambda _r: self._limpo(), lambda _m: self._limpo())

    def _limpo(self):
        self.chave.ocupado(False)
        self.chave.recarregar()

    def _abrir_leitura(self, conf: ConferenciaEntrada):
        self.leitura.abrir(conf)
        self.pilha.setCurrentWidget(self.leitura)

    def _abrir_resultado(self, _ordem=""):
        self.resultado.abrir(self.leitura.conf)
        self.pilha.setCurrentWidget(self.resultado)

    def _finalizada(self):
        self.leitura.fechar()
        self.pilha.setCurrentWidget(self.chave)
        self.chave.recarregar()

    def aplicar_tema(self):
        self.leitura.aplicar_tema()
        self.resultado.aplicar_tema()
