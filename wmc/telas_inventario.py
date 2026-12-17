"""Fase 4: Inventário Estoque (servidor WMC). Fluxo do app Android (docs/analise-fase4-5.md §1):
  Nº do inventário -> lista de produtos do servidor -> leituras (cada uma vai direto ao servidor)
  -> Finalizar (FinalizarLeituraInventario).
Melhorias em relação ao original: começa sempre em "Código de Barras"; leituras rápidas entram numa
fila (uma de cada vez no servidor); lote pedido pelo servidor (cod 66) é escolhido numa janela e a
leitura é reenviada sozinha; lista vazia não trava; configuração inválida não derruba o programa.
"""
from __future__ import annotations

import datetime as dt
import re

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QDoubleValidator, QKeySequence, QRegularExpressionValidator,
                           QShortcut)
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import estilo as E
from .api_inventario import ApiInventario, ErroInventario, RespostaLeitura
from .config import Config
from .leitor import CampoLeitura, CapturaLeitor, bipe_leitura, som_erro, som_ok, som_remover
from .ui_base import atalhos_clicaveis, aviso, botao_grande, card, confirmar, fmt_qtde, primario, rodar, rotulo, titulo
from .hora import agora, hoje
from .telas_conferencia import _barras_iguais, _codigo_alternativo

MSG_SAIR = "Deseja sair sem finalizar a leitura do Inventário?"
MSG_FINALIZAR_T = "Deseja finalizar o inventário e gerar a movimentação de estoque?"
MSG_FINALIZAR_F = ("Deseja concluir a leitura deste inventário? "
                   "A finalização deverá ser processada pelo gestão WMC.")


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _i(v) -> int:
    try:
        return int(float(v or 0))
    except (TypeError, ValueError):
        return 0


def _chave(p: dict) -> tuple[str, int]:
    return str(p.get("codproduto", "")).strip(), _i(p.get("nrolote"))


def _sessao_valida(config: Config) -> bool:
    try:
        ultimo = dt.datetime.strptime(config.datalogin, "%Y-%m-%d %H:%M:%S")
        return abs((agora() - ultimo).total_seconds()) < 3600
    except ValueError:
        return True


# =====================================================================  Nº do inventário
class TelaNumeroInventario(QWidget):
    aberto = Signal(str, object, object)   # (nº, itens, configurações)
    sessao_expirada = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.numero = QLineEdit()
        self.numero.setPlaceholderText("Nº Inventário")
        self.numero.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9]*"), self))
        f = self.numero.font(); f.setPointSize(16); self.numero.setFont(f)
        self.numero.setMinimumHeight(50)
        self.btn = botao_grande("Abrir inventário")
        self.btn.setMinimumHeight(50)
        self.lb_situacao = QLabel()
        self.lb_situacao.setWordWrap(True)
        self.lb_situacao.setAlignment(Qt.AlignCenter)
        instr = QLabel("Informe o número do Inventário")
        instr.setObjectName("texto2")
        instr.setStyleSheet("font-size:12pt")

        c, cl = card()
        c.setFixedWidth(620)
        cl.setContentsMargins(28, 24, 28, 24)
        cl.setSpacing(14)
        cl.addWidget(rotulo("Inventário Estoque"))
        cl.addWidget(instr)
        linha = QHBoxLayout(); linha.addWidget(self.numero, 1); linha.addWidget(self.btn)
        cl.addLayout(linha)
        cl.addWidget(self.lb_situacao)
        dica = QLabel("O inventário é criado no WMC · cada leitura já fica gravada no servidor")
        dica.setObjectName("atalhos"); dica.setWordWrap(True)
        cl.addWidget(dica)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.addWidget(titulo("Inventário Estoque"))
        lay.addSpacing(8)
        lay.addWidget(c, 0, Qt.AlignHCenter)
        lay.addStretch()

        self.numero.returnPressed.connect(self.abrir)
        self.btn.clicked.connect(self.abrir)

    def recarregar(self):
        if not self.btn.isEnabled():
            return
        self.numero.clear()
        self.lb_situacao.clear()
        self.numero.setFocus()

    def _ocupado(self, sim: bool, texto: str = ""):
        self.btn.setEnabled(not sim)
        self.numero.setEnabled(not sim)
        cor = E.cor("tx2") if sim else E.cor("erro_tx")
        self.lb_situacao.setStyleSheet(f"color:{cor}; font-size:12pt" + ("" if sim else "; font-weight:600"))
        self.lb_situacao.setText(texto)
        if not sim:
            self.numero.setFocus(); self.numero.selectAll()

    def abrir(self):
        nro = self.numero.text().strip()
        if not nro or not self.btn.isEnabled():
            return
        if not _sessao_valida(self.config):
            aviso(self, "Você ficou muito tempo inativo, faça login")
            self.sessao_expirada.emit()
            return
        self.config.datalogin = agora().strftime("%Y-%m-%d %H:%M:%S")
        self.config.salvar()
        api = ApiInventario(self.config)
        self._ocupado(True, "Buscando Inventário…")

        def tarefa():
            try:
                itens = api.localizar_inventario_aberto(nro)
            except ErroInventario as e:
                return str(e), None, None
            return "", itens, api.buscar_configuracoes_inventario()

        def fim(res):
            erro, itens, cfg = res
            if erro:
                self._ocupado(False, erro)
                som_erro()
                return
            self._ocupado(False)
            self.lb_situacao.clear()
            self.aberto.emit(nro, itens, cfg)

        rodar(tarefa, fim, lambda m: (self._ocupado(False, m), som_erro()))


# =====================================================================  Escolher lote
class DialogoLote(QDialog):
    def __init__(self, codproduto: str, lotes: list[tuple[int, str]], pai=None):
        super().__init__(pai)
        self.setWindowTitle("WMC Conferência")
        self.resize(420, 340)
        self.nrolote = 0
        lb = QLabel(f"Selecione o lote do produto {codproduto}")
        f = lb.font(); f.setBold(True); f.setPointSize(13); lb.setFont(f)
        lb.setWordWrap(True)
        self.lista = QListWidget()
        self.lista.setObjectName("produtos")
        for nro, desc in lotes:
            it = QListWidgetItem(f'{nro} - "{desc}"')
            it.setData(Qt.UserRole, nro)
            self.lista.addItem(it)
        if self.lista.count():
            self.lista.setCurrentRow(0)
        dica = QLabel("Enter ou duplo clique escolhe · Esc cancela")
        dica.setObjectName("atalhos")
        lay = QVBoxLayout(self)
        lay.addWidget(lb); lay.addWidget(self.lista, 1); lay.addWidget(dica)
        self.lista.itemActivated.connect(self._escolher)
        self.lista.itemDoubleClicked.connect(self._escolher)

    def _escolher(self, it):
        self.nrolote = int(it.data(Qt.UserRole))
        self.accept()


# =====================================================================  Leitura
class TelaLeituraInventario(QWidget):
    sair = Signal()
    finalizado = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.nro = ""
        self.itens: list[dict] = []
        self.cfg = {"inv_finalizar": "F", "inv_exib_estoque": "F"}
        self.modo_digitar = False
        self._fila: list[dict] = []      # leituras esperando a vez
        self._enviando = False
        self._ultimo: tuple[str, int] | None = None

        # --- topo
        self.btn_voltar = QPushButton("←  Voltar")
        self.btn_modo = QPushButton("Digitar")
        self.btn_finalizar = primario(QPushButton("Finalizar  (F9)"))
        for b in (self.btn_voltar, self.btn_modo, self.btn_finalizar):
            b.setMinimumHeight(40); b.setCursor(Qt.PointingHandCursor)
        self.lb_titulo = titulo("Inventário")
        cab = QHBoxLayout()
        cab.addWidget(self.btn_voltar); cab.addWidget(self.lb_titulo); cab.addStretch()
        cab.addWidget(self.btn_modo); cab.addWidget(self.btn_finalizar)

        # --- lista
        self.pesquisa = QLineEdit(); self.pesquisa.setPlaceholderText("Pesquisa: Cód/Descr")
        self.pesquisa.setMinimumWidth(260)
        self.lista = QListWidget()
        self.lista.setObjectName("produtos")
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.setSpacing(2)
        self.lista.setWordWrap(True)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista.setResizeMode(QListWidget.Adjust)
        self.lb_totais = QLabel(); self.lb_totais.setObjectName("texto2")
        cp, lp = card()
        tp = QHBoxLayout()
        tp.addWidget(rotulo("Produtos do inventário")); tp.addStretch(); tp.addWidget(self.pesquisa)
        lp.addLayout(tp)
        lp.addWidget(self.lista, 1)
        lp.addWidget(self.lb_totais)

        # --- rodapé de leitura
        self.lb_msg = QLabel(); self.lb_msg.setWordWrap(True); self.lb_msg.setMinimumHeight(28)
        self.cod_barras = CampoLeitura(config)
        self.cod_barras.setPlaceholderText("Código de Barras")
        self.cod_barras.setMaxLength(50)
        self.btn_enviar = primario(QPushButton("Enviar")); self.btn_enviar.setMinimumHeight(34)
        self.cod_produto = QLineEdit(); self.cod_produto.setPlaceholderText("Informar Código")
        self.cod_produto.setMaxLength(20)
        self.qtde = QLineEdit(); self.qtde.setPlaceholderText("Quantidade (vazio = 1)")
        # aceita fração (usuário, 16/12/2026): o servidor grava como está (0,67 CX = 4 de uma caixa de 6),
        # sem converter unidade; vírgula vira ponto em api_inventario._qtde (com vírgula o servidor dá erro)
        # vírgula OU ponto (16/12/2026: o validador de número seguia o Windows pt-BR e recusava "0.1")
        self.qtde.setValidator(QRegularExpressionValidator(QRegularExpression(r"-?[0-9]{0,6}([.,][0-9]{0,3})?"), self))
        for w in (self.cod_produto, self.qtde):
            f = w.font(); f.setPointSize(12); w.setFont(f); w.setMinimumHeight(32)
        l1 = QHBoxLayout(); l1.addWidget(self.cod_barras, 1); l1.addWidget(self.btn_enviar)
        self.linha_manual = QWidget()
        l2 = QHBoxLayout(self.linha_manual); l2.setContentsMargins(0, 0, 0, 0)
        l2.addWidget(self.cod_produto, 2); l2.addWidget(self.qtde, 1)
        cr, lr = card()
        lr.addWidget(self.lb_msg); lr.addLayout(l1); lr.addWidget(self.linha_manual)
        atalhos = atalhos_clicaveis(
            [("F2 trocar modo", self.alternar_modo), ("F5 atualizar lista", self.atualizar_lista),
             ("F9 finalizar", self.finalizar), ("Esc voltar", self.voltar)],
            "duplo clique no produto = Reiniciar leitura")
        lr.addWidget(atalhos)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 8); lay.setSpacing(8)
        lay.addLayout(cab); lay.addWidget(cp, 1); lay.addWidget(cr)

        for tecla, acao in (("F2", self.alternar_modo), ("F5", self.atualizar_lista),
                            ("F9", self.finalizar), ("Escape", self.voltar)):
            sc = QShortcut(QKeySequence(tecla), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(acao)

        self._captura = CapturaLeitor(self, self.cod_barras, lambda: (self.pesquisa,) + (
            (self.cod_produto, self.qtde) if self.modo_digitar else ()))
        self.cod_barras.lido.connect(self.leitura)
        self.cod_barras.invalido.connect(self._erro)
        self.btn_enviar.clicked.connect(lambda: self.leitura(None))
        self.cod_produto.returnPressed.connect(self._enter_cod_produto)
        self.qtde.returnPressed.connect(lambda: self.leitura(None))
        self.btn_modo.clicked.connect(self.alternar_modo)
        self.btn_finalizar.clicked.connect(self.finalizar)
        self.btn_voltar.clicked.connect(self.voltar)
        self.pesquisa.textChanged.connect(lambda _t: self._preencher())
        self.lista.customContextMenuRequested.connect(self._menu)
        self.lista.itemDoubleClicked.connect(lambda it: self._menu(None, it))

    # ------------------------------------------------------------- abrir
    def abrir(self, nro: str, itens: list[dict], cfg: dict):
        self.nro, self.itens, self.cfg = nro, list(itens or []), cfg or self.cfg
        self._fila.clear(); self._enviando = False; self._ultimo = None
        self.lb_titulo.setText(f"Inventário nº {nro}")
        self.pesquisa.clear()
        self._msg("" if self.itens else "O servidor não trouxe produtos para este inventário.",
                  None if self.itens else False)
        self._aplicar_modo(False)   # sempre começa em "Código de Barras"
        self._preencher()

    def recarregar(self):
        (self.cod_produto if self.modo_digitar else self.cod_barras).setFocus()

    # ------------------------------------------------------------- modos
    def alternar_modo(self):
        self._aplicar_modo(not self.modo_digitar)

    def _aplicar_modo(self, digitar: bool):
        self.modo_digitar = digitar
        self.linha_manual.setVisible(digitar)
        self.btn_modo.setText("Código de Barras  (F2)" if digitar else "Digitar  (F2)")
        self.cod_barras.clear(); self.cod_produto.clear(); self.qtde.clear()
        (self.cod_produto if digitar else self.cod_barras).setFocus()

    def _enter_cod_produto(self):
        if self.cod_produto.text().strip():
            self.qtde.setFocus(); self.qtde.selectAll()

    # ------------------------------------------------------------- mensagens
    def _msg(self, texto: str, ok: bool | None = None):
        cor = {True: E.cor("ok_tx"), False: E.cor("erro_tx"), None: E.cor("tx2")}[ok]
        self.lb_msg.setStyleSheet(f"color:{cor}; font-size: 12pt; font-weight: bold")
        self.lb_msg.setText(texto)

    def _erro(self, texto: str):
        self._msg(texto, False)
        som_erro()

    # ------------------------------------------------------------- lista
    def _texto(self, p: dict) -> str:
        partes = []
        if self.cfg.get("inv_exib_estoque") == "T":
            partes.append(f"Estoque: {_f(p.get('qtde_estoque')):.0f}")
        partes.append(f"Qtd. lida: {fmt_qtde(_f(p.get('qtde_conv')))}")
        if _i(p.get("nrolote")) > 0:
            partes.append(f"Lote {_i(p.get('nrolote'))}: {p.get('lote') or ''}")
        return f"{p.get('codproduto', '')} - {p.get('produto', '')}\n" + "   ·   ".join(partes)

    def _cor(self, p: dict) -> str:
        lida = _f(p.get("qtde_conv"))
        if lida == 0:
            return "cinza"
        if self.cfg.get("inv_exib_estoque") != "T":
            return "verde"
        est = _f(p.get("qtde_estoque"))
        return "verde" if abs(lida - est) < 1e-9 else ("laranja" if lida < est else "vermelho")

    def _preencher(self):
        filtro = self.pesquisa.text().strip().lower()
        self.lista.clear()
        alvo = None
        for p in self.itens:
            txt = self._texto(p)
            if filtro and filtro not in txt.lower():
                continue
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, p)
            it.setBackground(QBrush(QColor(E.cor(self._cor(p)))))
            it.setForeground(QBrush(QColor(E.cor("linha_tx"))))
            if _chave(p) == self._ultimo:
                f = it.font(); f.setBold(True); it.setFont(f)
                alvo = it
            self.lista.addItem(it)
        if alvo is not None:
            self.lista.setCurrentItem(alvo)
            self.lista.scrollToItem(alvo)
        contados = sum(1 for p in self.itens if _f(p.get("qtde_conv")) != 0)
        self.lb_totais.setText(f"{len(self.itens)} produtos  ·  {contados} já contados")

    def _atualizar_item(self, novo: dict):
        """Substitui a linha de mesmo produto+lote (o servidor manda o total acumulado) ou acrescenta."""
        k = _chave(novo)
        for i, p in enumerate(self.itens):
            if _chave(p) == k:
                self.itens[i] = novo
                break
        else:
            self.itens.append(novo)
        self._ultimo = k
        self._preencher()

    def atualizar_lista(self):
        api = ApiInventario(self.config)
        nro = self.nro
        self._msg("Atualizando lista…")

        def tarefa():
            try:
                return api.localizar_inventario_aberto(nro)
            except ErroInventario as e:
                return str(e)

        def fim(r):
            if isinstance(r, str):
                self._erro(r)
                return
            self.itens = r
            self._msg("Lista atualizada", True)
            self._preencher()

        rodar(tarefa, fim, self._erro)

    def _produto_por_barras(self, codigo: str) -> str:
        """Código do produto do inventário cujo código de barras (na descrição) é o lido; '' se nenhum
        ou mais de um (ex. 18-56100 e 18-56100-1 têm o mesmo código: não adivinha)."""
        cod = (codigo or "").strip()
        if not cod.isdigit() or len(cod) < 8:
            return ""
        achados = {str(p.get("codproduto", "")).strip() for p in self.itens
                   if any(_barras_iguais(cod, n) for n in re.findall(r"\d{8,14}", str(p.get("produto", ""))))}
        return achados.pop() if len(achados) == 1 else ""

    def _lotes_do_produto(self, cod: str) -> list[tuple[int, str]]:
        vistos, out = set(), []
        for p in self.itens:
            c, n = _chave(p)
            if c == cod and n > 0 and n not in vistos:
                vistos.add(n)
                out.append((n, str(p.get("lote") or "")))
        return out

    # ------------------------------------------------------------- leitura
    def leitura(self, codigo_lido: str | None):
        barras = (codigo_lido if codigo_lido is not None else self.cod_barras.text()).strip()
        if not self.modo_digitar:
            self.cod_barras.clear()
            if barras:
                self._enfileirar({"barras": barras, "codigo": "", "qtde": "1", "lote": 0})
            self.cod_barras.setFocus()
            return
        produto = self.cod_produto.text().strip()
        if not barras and not produto:
            self._erro("Falta informar o código ou leitura do código de barras")
            self.cod_produto.setFocus()
            return
        if barras and produto:
            self._erro("Informe apenas o código de barras ou código do produto")
            self.cod_barras.clear(); self.cod_produto.setFocus()
            return
        qtde_txt = self.qtde.text().strip() or "1"
        if _f(qtde_txt.replace(",", ".")) == 0:
            self._erro("Informe a Quantidade para prosseguir")
            self.qtde.setFocus(); self.qtde.selectAll()
            return
        self.cod_barras.clear(); self.cod_produto.clear(); self.qtde.clear()
        self._enfileirar({"barras": barras, "codigo": produto, "qtde": qtde_txt, "lote": 0})
        (self.cod_barras if barras else self.cod_produto).setFocus()

    def _enfileirar(self, l: dict):
        bipe_leitura(self.config, _f(l["qtde"].replace(",", ".")))
        self._fila.append(l)
        self._proxima()

    def _proxima(self):
        if self._enviando or not self._fila:
            return
        self._enviando = True
        l = self._fila.pop(0)
        nome = l["barras"] or l["codigo"]
        espera = f"  (+{len(self._fila)} na fila)" if self._fila else ""
        self._msg(f"Enviando {nome}…{espera}")
        api = ApiInventario(self.config)
        nro = self.nro

        # cadastro de código de barras inconsistente (16/12/2026, inventário 644: FUSCA aceita só com o 0
        # na frente, 12389 aceita com e sem) -> mesma proteção da conferência, na mesma ordem segura
        pelo_produto = self._produto_por_barras(l["barras"]) if l["barras"] else ""

        def tarefa() -> RespostaLeitura:
            if not l["barras"]:
                return api.leitura_codigo(nro, l["codigo"], l["qtde"], l["lote"])
            r = api.leitura_cod_barras(nro, l["barras"], l["qtde"], l["lote"])
            if r.ok or r.pedir_lote:
                return r
            # 1) código lido está na descrição de UM produto do inventário -> lança pelo código do produto
            if pelo_produto:
                r2 = api.leitura_codigo(nro, pelo_produto, l["qtde"], l["lote"])
                if r2.ok or r2.pedir_lote:
                    return r2
            # 2) outro formato do mesmo código (0 a mais/a menos, sem o dígito verificador)
            alt = _codigo_alternativo(l["barras"])
            if alt:
                r3 = api.leitura_cod_barras(nro, alt, l["qtde"], l["lote"])
                if r3.ok or r3.pedir_lote:
                    return r3
            return r

        def fim(r: RespostaLeitura):
            self._enviando = False
            if r.ok and r.item:
                som_ok(self.config, _f(l["qtde"].replace(",", ".")))
                self._atualizar_item(r.item)
                self._msg(f"✔ {r.item.get('codproduto', '')} - {r.item.get('produto', '')}   ·   "
                          f"Qtd. lida: {fmt_qtde(_f(r.item.get('qtde_conv')))}", True)
            elif r.pedir_lote and not l["lote"]:
                self._pedir_lote(l, r.codproduto_lote)
            else:
                self._erro(f"{nome}: {r.msg}")
            self._proxima()

        def falha(m: str):
            self._enviando = False
            self._erro(f"{nome}: {m}")
            self._proxima()

        rodar(tarefa, fim, falha)

    def _pedir_lote(self, l: dict, cod: str):
        lotes = self._lotes_do_produto(cod)
        if not lotes:
            self._erro(f"O produto {cod} exige lote, mas este inventário não tem lotes dele. "
                       f"Confira no WMC.")
            return
        som_erro()
        d = DialogoLote(cod, lotes, self)
        if d.exec() and d.nrolote:
            l = dict(l, lote=d.nrolote)
            self._fila.insert(0, l)   # reenvia já com o lote, antes das próximas
        else:
            self._msg(f"Leitura de {l['barras'] or l['codigo']} cancelada (sem lote)", False)
        (self.cod_produto if self.modo_digitar else self.cod_barras).setFocus()

    # ------------------------------------------------------------- reiniciar leitura de um produto
    def _menu(self, pos, it=None):
        it = it or self.lista.itemAt(pos)
        if not it:
            return
        p = it.data(Qt.UserRole)
        menu = QMenu(self)
        acao = menu.addAction("↺  Reiniciar leitura")
        escolha = menu.exec(self.lista.viewport().mapToGlobal(pos)) if pos is not None \
            else menu.exec(self.cursor().pos())
        if escolha is not acao or not p:
            return
        if not confirmar(self, "Confirmação", "Deseja reiniciar a leitura do produto selecionado?"):
            return
        cod, lote = _chave(p)
        api = ApiInventario(self.config)
        nro = self.nro

        def fim(r: RespostaLeitura):
            if r.ok:
                som_remover()
                for q in self.itens:
                    if _chave(q) == (cod, lote):
                        q["qtde_conv"] = 0
                self._ultimo = (cod, lote)
                self._preencher()
                self._msg(f"Leitura do produto {cod} reiniciada", True)
            else:
                self._erro(r.msg)

        rodar(lambda: api.reset_leitura(nro, cod, lote), fim, self._erro)

    # ------------------------------------------------------------- finalizar / sair
    def finalizar(self):
        if self._enviando or self._fila:
            self._erro("Aguarde: ainda há leituras sendo enviadas")
            return
        if not self.itens:
            self._erro("Nenhuma leitura foi informada!")
            return
        texto = MSG_FINALIZAR_T if self.cfg.get("inv_finalizar") == "T" else MSG_FINALIZAR_F
        if not confirmar(self, "Confirmação", texto):
            return
        api = ApiInventario(self.config)
        nro = self.nro
        self.btn_finalizar.setEnabled(False)
        self._msg("Finalizando inventário…")

        def fim(r):
            self.btn_finalizar.setEnabled(True)
            if r.cod == 1:
                aviso(self, "Inventário finalizado com sucesso")
                self.finalizado.emit()
            else:
                self._erro(r.msg or "Sem retorno do servidor")

        def falha(m):
            self.btn_finalizar.setEnabled(True)
            self._erro(m)

        rodar(lambda: api.finalizar_leitura_inventario(nro), fim, falha)

    def voltar(self):
        if self._enviando or self._fila:
            self._erro("Aguarde: ainda há leituras sendo enviadas")
            return
        if confirmar(self, "Confirmação", MSG_SAIR):
            self.sair.emit()

    def aplicar_tema(self):
        self._preencher()


# =====================================================================  Contêiner da aba
class TelaInventario(QStackedWidget):
    sessao_expirada = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.numero = TelaNumeroInventario(config)
        self.leitura = TelaLeituraInventario(config)
        self.addWidget(self.numero)
        self.addWidget(self.leitura)
        self.numero.aberto.connect(self._aberto)
        self.numero.sessao_expirada.connect(self.sessao_expirada)
        self.leitura.sair.connect(self._voltar_numero)
        self.leitura.finalizado.connect(self._voltar_numero)

    def _aberto(self, nro, itens, cfg):
        self.leitura.abrir(nro, itens, cfg)
        self.setCurrentWidget(self.leitura)

    def _voltar_numero(self):
        self.setCurrentWidget(self.numero)
        self.numero.recarregar()

    def em_andamento(self) -> bool:
        return self.currentWidget() is self.leitura

    def recarregar(self):
        # trocar de aba e voltar não fecha um inventário aberto (as leituras já estão no servidor)
        self.currentWidget().recarregar()

    def aplicar_tema(self):
        self.leitura.aplicar_tema()
