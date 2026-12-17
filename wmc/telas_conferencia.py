"""Fase 2: Conferência de Pedidos / Romaneios / Lotes de Carga.

Fluxo igual ao app Android (detalhes em docs/analise-fase2.md):
  Conferência (número) -> Leitura de Produtos -> Resultado Conferência.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time

from PySide6.QtCore import QEvent, QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QDoubleValidator, QIntValidator, QPixmap, QIcon,
                           QRegularExpressionValidator)
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QMessageBox, QPushButton, QSizePolicy, QTabBar, QVBoxLayout, QWidget, QFrame,
)

from .api import ROTULO_NRO, Leitura, Pedido, Retorno, WMCApi
from .config import PASTA_DADOS, Config
from .leitor import CampoLeitura, CapturaLeitor, bipe_leitura, som_erro, som_ok
from .soap import ErroServidor
from PySide6.QtGui import QKeySequence, QShortcut

from . import estilo as E
from .ui_base import (Pilulas, atalhos_clicaveis, aviso, botao_grande, card, confirmar, fmt_qtde,
                      negrito, primario, rodar, rotulo, titulo)
from .hora import agora, hoje
from . import produtividade

ORDENAR = [("Cód. Produto", "C"), ("Descrição", "D")]
# Estados das linhas (cores pedidas pelo usuário; o tom vem do tema claro/escuro em estilo.py):
COR_SEM_LEITURA = "cinza"     # não conferido
COR_CERTO = "verde"           # quantidade certa
COR_FALTA = "laranja"         # falta produto
COR_PASSOU = "vermelho"       # passou produto
LEGENDAS = [(COR_SEM_LEITURA, "○ Não conferido"), (COR_CERTO, "✔ Quantidade certa"),
            (COR_FALTA, "▼ Falta produto"), (COR_PASSOU, "▲ Passou produto")]


def _cor_qtde(p: dict) -> str:
    """Devolve a chave do estado (use E.cor(chave) para a cor do tema atual)."""
    lida, qtde = float(p.get("qtdelida") or 0), float(p.get("qtde") or 0)
    if lida == 0:
        return COR_SEM_LEITURA
    if lida < qtde:
        return COR_FALTA
    if lida == qtde:
        return COR_CERTO
    return COR_PASSOU


def _item_produto(p: dict, negrito_: bool = False, prefixo: str = "") -> QListWidgetItem:
    it = QListWidgetItem(prefixo + _texto_produto(p))
    it.setData(Qt.UserRole, p)
    it.setBackground(QBrush(QColor(E.cor(_cor_qtde(p)))))
    it.setForeground(QBrush(QColor(E.cor("linha_tx"))))
    if negrito_:
        f = it.font(); f.setBold(True); it.setFont(f)
    return it


def _texto_produto(p: dict) -> str:
    obs = str(p.get("obs") or "")
    lida, qtde = float(p.get("qtdelida") or 0), float(p.get("qtde") or 0)
    if lida == 0:
        estado = "○ Não conferido"
    elif lida < qtde:
        estado = f"▼ Falta {fmt_qtde(qtde - lida)}"
    elif lida == qtde:
        estado = "✔ Certo"
    else:
        estado = f"▲ Passou {fmt_qtde(lida - qtde)}"
    linha2 = (f"Pedido: {fmt_qtde(qtde)}   ·   Lida: {fmt_qtde(lida)}   ·   {estado}"
              + (f"   ·   {obs}" if obs else ""))
    lotes = ""
    if str(p.get("info_lote") or "") == "E" and p.get("lista_lotes"):
        lotes = f"\nLotes: {p.get('lista_lotes')}"
    return f"{p.get('codproduto', '')} - {p.get('descricao', '')}\n{linha2}{lotes}"


def _situacao(p: dict) -> str:
    lida, qtde = float(p.get("qtdelida") or 0), float(p.get("qtde") or 0)
    if lida == 0:
        return "○ Não conferido"
    if lida < qtde:
        return f"▼ Falta {fmt_qtde(qtde - lida)}"
    if lida == qtde:
        return "✔ Conferido"
    return f"▲ Passou {fmt_qtde(lida - qtde)}"


def _codigo_alternativo(cod: str) -> str:
    """Outra forma do mesmo código para tentar quando o servidor não acha a leitura. '' se não se aplica.
    - 12 dígitos -> 0 + código (leitor manda UPC-A; cadastro em EAN-13 com 0 — ex. cabo CBT003)
    - 13 dígitos começando com 0 -> sem o 0 (o contrário)
    - 13 dígitos sem 0 na frente -> sem o ÚLTIMO dígito (cadastro feito sem o dígito verificador —
      ex. óculos OC0073 cadastrado 789300229525, etiqueta 7893002295252; visto em 18/11/2026)"""
    cod = (cod or "").strip()
    if not cod.isdigit():
        return ""
    if len(cod) == 12:
        return "0" + cod
    if len(cod) == 13:
        return cod[1:] if cod.startswith("0") else cod[:12]
    return ""


ARQ_INICIOS = os.path.join(PASTA_DADOS, "inicios_conferencia.json")


def _inicios() -> dict:
    try:
        with open(ARQ_INICIOS, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar_inicios(d: dict):
    # guarda só os últimos 7 dias
    limite = agora() - dt.timedelta(days=7)
    d = {k: v for k, v in d.items() if _ler_data(v) and _ler_data(v) > limite}
    try:
        os.makedirs(PASTA_DADOS, exist_ok=True)
        with open(ARQ_INICIOS, "w", encoding="utf-8") as f:
            json.dump(d, f)
    except OSError:
        pass


def _ler_data(txt) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(txt))
    except ValueError:
        return None


def inicio_conferencia(nroloteconf: int, continuar: bool) -> dt.datetime:
    """Hora em que a conferência foi aberta neste PC (o servidor não informa). Continuar mantém a hora
    guardada; conferência nova/reiniciada começa agora."""
    d = _inicios()
    chave = str(nroloteconf)
    if continuar and _ler_data(d.get(chave)):
        return _ler_data(d[chave])
    momento = agora().replace(microsecond=0)
    d[chave] = momento.isoformat()
    _gravar_inicios(d)
    return momento


def esquecer_inicio(nroloteconf: int):
    d = _inicios()
    if d.pop(str(nroloteconf), None) is not None:
        _gravar_inicios(d)


def fmt_duracao(seg: float) -> str:
    seg = max(0, int(seg))
    h, r = divmod(seg, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _barras_iguais(a: str, b: str) -> bool:
    """Mesmo código de barras apesar dos erros de cadastro vistos: 0 a mais/a menos e falta do último dígito."""
    if not (a.isdigit() and b.isdigit()) or min(len(a), len(b)) < 8:
        return False
    za, zb = a.lstrip("0"), b.lstrip("0")
    return (za == zb or (len(a) == 13 and a[:12].lstrip("0") == zb)
            or (len(b) == 13 and b[:12].lstrip("0") == za))


def _pesquisar_produtos(api, texto: str, produtos: list[dict]) -> list[dict]:
    """Pesquisa da lupa (roda em 2º plano). Devolve [{codproduto, produto, _no_pedido}] sem repetir;
    os do pedido aberto primeiro."""
    texto = texto.strip()
    tu = texto.upper()
    achados: dict[str, dict] = {}

    def add(cod, desc, no_pedido=False):
        cod = str(cod or "").strip()
        if not cod:
            return
        k = cod.upper()
        if k not in achados:
            achados[k] = {"codproduto": cod, "produto": str(desc or ""), "_no_pedido": no_pedido}
        elif no_pedido:
            achados[k]["_no_pedido"] = True
            achados[k]["produto"] = achados[k]["produto"] or str(desc or "")

    # 1) lista do pedido aberto: código (inteiro ou parte), código de barras (qualquer formato), nome
    for p in produtos:
        cod, desc = str(p.get("codproduto", "")), str(p.get("descricao", ""))
        nums = re.findall(r"\d{8,14}", desc)
        if tu in cod.upper() or tu in desc.upper() or any(_barras_iguais(texto, n) for n in nums):
            add(cod, desc, True)
    # 2) pesquisa do servidor (só na descrição), com os outros formatos do código de barras
    termos = [texto]
    if texto.isdigit():
        termos += [t for t in {_codigo_alternativo(texto), texto[:12] if len(texto) == 13 else "",
                               "0" + texto if len(texto) == 12 else ""} if t and t != texto]
    for t in termos:
        try:
            for it in api.localizar_produtos(t):
                add(it.get("codproduto"), it.get("produto"))
        except Exception:  # noqa: BLE001 — um termo com erro não impede os outros
            pass
    # 3) código do produto exato (o servidor não acha código pela pesquisa por nome)
    if " " not in texto and tu not in achados:
        try:
            r = api.localizar_cod_produto(tu)
            if r.cod == 1:
                add(tu, "(produto localizado no cadastro pelo código)")
        except Exception:  # noqa: BLE001
            pass
    ordem = sorted(achados.values(), key=lambda d: (not d["_no_pedido"],))
    return ordem


def _excesso(p: dict) -> float:
    return max(0.0, float(p.get("qtdelida") or 0) - float(p.get("qtde") or 0))


def _linha_produto(p: dict, destaque: bool = False, compacto: bool = False) -> QFrame:
    """Linha em colunas (sem texto encavalado): Código/Descrição | Pedido | Lida | Situação.
    p com "_fora" = leitura recusada pelo servidor (produto fora do pedido): mostra para tirar do volume."""
    if p.get("_fora"):
        return _linha(p["codigo"], p.get("produto") or "Identificando produto…", E.cor(COR_PASSOU),
                      [("Bipado", f"{p.get('vezes', 1)}x"),
                       ("Situação", "✖ Fora" if compacto else "✖ Fora do pedido")],
                      destaque, compacto)
    obs = str(p.get("obs") or "")
    if str(p.get("info_lote") or "") == "E" and p.get("lista_lotes"):
        obs = (obs + "  " if obs else "") + f"Lotes: {p.get('lista_lotes')}"
    return _linha(str(p.get("codproduto", "")), str(p.get("descricao", "")) + (f"  ·  {obs}" if obs else ""),
                  E.cor(_cor_qtde(p)),
                  [("Pedido", fmt_qtde(p.get("qtde") or 0)), ("Lida", fmt_qtde(p.get("qtdelida") or 0)),
                   ("Situação", _situacao(p))], destaque, compacto)


def _linha(codigo: str, descricao: str, fundo: str, colunas: list[tuple[str, str]],
           destaque: bool, compacto: bool) -> QFrame:
    from PySide6.QtWidgets import QSizePolicy
    tx = E.cor("linha_tx")
    w = QFrame()
    w.setObjectName("linhaProd")
    borda = f"border:2px solid {tx};" if destaque else "border:none;"
    w.setStyleSheet(f"#linhaProd {{background:{fundo}; border-radius:6px; {borda}}}"
                    f"#linhaProd QLabel {{color:{tx}; background:transparent; border:none}}")
    # tudo numa linha só (cabe o dobro de produtos sem rolar): CÓDIGO  descrição | PEDIDO n | LIDA n | situação
    lay = QHBoxLayout(w)
    lay.setContentsMargins(8, 3, 8, 3)
    lay.setSpacing(8)

    cod = QLabel(codigo)
    f = cod.font(); f.setBold(True); cod.setFont(f)
    cod.setFixedWidth(72 if compacto else 110)
    cod.setToolTip(codigo)
    desc = QLabel(descricao)
    desc.setToolTip(descricao)
    desc.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # corta no fim, não empurra as colunas
    lay.addWidget(cod)
    lay.addWidget(desc, 1)

    n, s = (62, 92) if compacto else (82, 140)
    for k, (titulo_, valor) in enumerate(colunas):
        ultima = k == len(colunas) - 1
        rot = "" if ultima else f"<span style='font-size:7pt'>{titulo_.upper()}</span> "
        lb = QLabel(f"{rot}<b>{valor}</b>")
        lb.setTextFormat(Qt.RichText)
        lb.setAlignment(Qt.AlignVCenter | (Qt.AlignLeft if ultima else Qt.AlignRight))
        lb.setFixedWidth(s if ultima else n)
        lay.addWidget(lb)
    return w


def _adicionar_linha(lista: QListWidget, p: dict, destaque: bool = False, compacto: bool = False):
    from PySide6.QtCore import QSize
    it = QListWidgetItem()
    it.setData(Qt.UserRole, p)
    lista.addItem(it)
    w = _linha_produto(p, destaque, compacto)
    it.setSizeHint(QSize(1, w.sizeHint().height()))   # largura = a da lista (nunca passa da borda)
    lista.setItemWidget(it, w)


class DialogoResumo(QDialog):
    """Resumo antes de continuar: certos, a mais (tirar), fora do pedido (tirar) e faltando."""

    def __init__(self, produtos: list[dict], fora: list[dict], pai=None):
        super().__init__(pai)
        self.setWindowTitle("Resumo da conferência")
        self.resize(760, 560)
        certos = [p for p in produtos if _cor_qtde(p) == COR_CERTO]
        passou = [p for p in produtos if _cor_qtde(p) == COR_PASSOU]
        falta = [p for p in produtos if _cor_qtde(p) in (COR_FALTA, COR_SEM_LEITURA)]

        lay = QVBoxLayout(self)
        tudo_ok = not passou and not fora and not falta
        self._tudo_ok = tudo_ok
        self._n_prod = len(produtos)
        self._unidades = sum(float(p.get("qtdelida") or 0) for p in produtos)
        self._pendencias = len(passou) + len(fora) + len(falta)
        topo = QLabel("✔ Tudo certo! Confira os produtos abaixo antes de enviar:" if tudo_ok
                      else f"✖ Não dá para enviar: {self._pendencias} item(ns) para corrigir")
        f = topo.font(); f.setBold(True); f.setPointSize(14); topo.setFont(f)
        topo.setStyleSheet(f"color:{E.cor('ok_tx') if tudo_ok else E.cor('erro_tx')}")
        lay.addWidget(topo)

        lista = QListWidget()
        lista.setObjectName("produtos")
        lista.setSpacing(2)
        lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        def secao(texto: str, cor: str):
            it = QListWidgetItem(texto)
            fs = it.font(); fs.setBold(True); fs.setPointSize(11); it.setFont(fs)
            it.setForeground(QBrush(QColor(cor)))
            it.setFlags(Qt.NoItemFlags)
            lista.addItem(it)

        if fora:
            secao(f"✖ NÃO SÃO DO PEDIDO — tirar do volume ({len(fora)})", E.cor("erro_tx"))
            for f_ in fora:
                _adicionar_linha(lista, f_)
        if passou:
            secao(f"▲ A MAIS — tirar o excesso ({len(passou)})", E.cor("erro_tx"))
            for p in passou:
                _adicionar_linha(lista, p)
        if falta:
            secao(f"▼ FALTANDO ({len(falta)})", E.cor("aviso_tx"))
            for p in falta:
                _adicionar_linha(lista, p)
        secao(f"✔ CERTOS ({len(certos)})", E.cor("ok_tx"))
        for p in certos:
            _adicionar_linha(lista, p)
        lay.addWidget(lista, 1)

        # Só envia com tudo certo (pedido do usuário): com pendência não existe botão de enviar.
        # Esc = voltar (padrão do QDialog: reject); Enter = botão padrão (Conferi, ou Voltar se há pendência)
        b_voltar = QPushButton("←  Voltar e corrigir  (Esc)")
        b_voltar.setMinimumHeight(38)
        lb = QHBoxLayout(); lb.addWidget(b_voltar); lb.addStretch()
        b_voltar.clicked.connect(self.reject)
        lista.setFocusPolicy(Qt.NoFocus)   # o foco fica no botão, para o Enter valer
        if tudo_ok:
            b_voltar.setAutoDefault(False)
            b_ok = primario(QPushButton("✔  Conferi os produtos  (Enter)"))
            b_ok.setMinimumHeight(38)
            b_ok.setDefault(True)
            lb.addWidget(b_ok)
            b_ok.clicked.connect(self._segunda_confirmacao)
            b_ok.setFocus()
        else:
            b_voltar.setDefault(True)
            b_voltar.setText("←  Voltar e corrigir  (Enter / Esc)")
            b_voltar.setFocus()
        lay.addLayout(lb)

    def _segunda_confirmacao(self):
        """Confirmação dupla: depois de conferir a lista, pergunta de novo antes de enviar.
        Enter = Sim (envia), Esc = Não (volta para a lista)."""
        if not self._tudo_ok:
            return
        texto = (f"Confirma o envio da conferência?\n\n{self._n_prod} produtos  ·  "
                 f"{fmt_qtde(self._unidades)} unidades lidas.")
        caixa = QMessageBox(QMessageBox.Question, "Confirmar envio", texto, parent=self)
        sim = caixa.addButton("Sim, enviar  (Enter)", QMessageBox.YesRole)
        nao = caixa.addButton("Não  (Esc)", QMessageBox.NoRole)
        caixa.setDefaultButton(sim)
        caixa.setEscapeButton(nao)
        caixa.exec()
        if caixa.clickedButton() is sim:
            self.accept()


# =====================================================================  Conferência
class TelaConferencia(QWidget):
    """Digitar o nº do pedido/romaneio/lote de carga e iniciar.
    Vários pedidos juntos (pedido do usuário, 02/12/2026: ex. venda + venda + bonificação do mesmo cliente,
    bipados juntos): números separados por espaço, vírgula ou +. Cada um vira uma conferência no servidor;
    a ordem digitada é a prioridade (o 1º recebe o produto primeiro)."""
    iniciada = Signal(object, object)  # (list[Pedido], {nro: continuar})
    voltar = Signal()
    sessao_expirada = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.lb_instrucao = QLabel()
        self.lb_instrucao.setWordWrap(True)
        self.lb_instrucao.setAlignment(Qt.AlignCenter)
        self.numero = QLineEdit()
        self.numero.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9 ,;+/]*"), self))
        f = self.numero.font(); f.setPointSize(16); self.numero.setFont(f)
        self.numero.setMinimumHeight(50)
        self.btn = botao_grande("Iniciar conferência")
        self.btn.setMinimumHeight(50)
        # Vários pedidos (02/12/2026, regra do usuário): tecla "+" = adiciona o pedido à lista;
        # Enter = abre TODOS (a lista + o que estiver no campo). Tudo também com botão.
        self.btn_add = QPushButton("+  Adicionar  (+)")
        self.btn_add.setMinimumHeight(50)
        self.btn_add.setToolTip("Adiciona o pedido à lista (tecla +)")
        self.numero.installEventFilter(self)
        self.lista_ped = QListWidget()
        self.lista_ped.setMaximumHeight(150)
        self.lista_ped.setToolTip("Duplo clique ou Delete = tirar da lista")
        f2 = self.lista_ped.font(); f2.setPointSize(13); f2.setBold(True); self.lista_ped.setFont(f2)
        self.lista_ped.hide()
        self._nros: list[int] = []
        self.lb_situacao = QLabel()
        self.lb_situacao.setWordWrap(True)
        self.lb_situacao.setAlignment(Qt.AlignCenter)
        self.tipos = Pilulas([("Pedidos", 1), ("Romaneios", 2), ("Lotes de Carga", 3)])
        self.tipos.mudou.connect(self._mudar_tipo)

        c, cl = card()
        c.setFixedWidth(620)
        self.lb_instrucao.setAlignment(Qt.AlignLeft)
        self.lb_instrucao.setStyleSheet("font-size:12pt; color:#4b5875")
        cl.setContentsMargins(28, 24, 28, 24)
        cl.setSpacing(14)
        cl.addWidget(rotulo("Tipo da conferência"))
        cl.addWidget(self.tipos, 0, Qt.AlignLeft)
        cl.addWidget(self.lb_instrucao)
        linha = QHBoxLayout()
        linha.addWidget(self.numero, 1)
        linha.addWidget(self.btn_add)
        cl.addLayout(linha)
        cl.addWidget(self.lista_ped)
        cl.addWidget(self.btn)
        cl.addWidget(self.lb_situacao)
        dica = QLabel("Um pedido: número e Enter · vários do mesmo cliente: bipe o pedido e tecle + "
                      "(entra na lista), bipe o próximo e +, e Enter abre TODOS · o 1º da lista recebe os "
                      "produtos primeiro · se já existir conferência, você escolhe Continuar ou Reiniciar")
        dica.setObjectName("atalhos")
        dica.setWordWrap(True)
        cl.addWidget(dica)
        # resumo do dia do conferente (detalhes na aba "Meu Dia")
        self.lb_dia = QLabel()
        self.lb_dia.setObjectName("destaque")
        self.lb_dia.setAlignment(Qt.AlignCenter)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.addWidget(titulo("Conferência"))
        lay.addSpacing(8)
        lay.addWidget(c, 0, Qt.AlignHCenter)
        lay.addSpacing(10)
        lay.addWidget(self.lb_dia, 0, Qt.AlignHCenter)
        lay.addStretch()

        self.numero.returnPressed.connect(self._enter)
        self.btn_add.clicked.connect(lambda: self._adicionar(self.numero.text()))
        self.btn.clicked.connect(self.leitura_pedido)
        self.lista_ped.itemDoubleClicked.connect(self._remover)
        sc = QShortcut(QKeySequence("Delete"), self.lista_ped)
        sc.setContext(Qt.WidgetShortcut)
        sc.activated.connect(lambda: self.lista_ped.currentItem() and self._remover(self.lista_ped.currentItem()))

    # ---- lista de pedidos (vários juntos)
    def _numeros(self, texto: str) -> list[int]:
        nros = []
        for t in re.findall(r"\d+", texto or ""):
            n = int(t)
            if 0 < n <= 2_000_000_000 and n not in nros:
                nros.append(n)
        return nros

    def _enter(self):
        """Enter = abre todos (a lista + o número do campo)."""
        if self.btn.isEnabled():
            self.leitura_pedido()

    def eventFilter(self, obj, ev):
        # tecla "+" (do teclado ou do numérico) no campo do número = adiciona o pedido à lista
        if obj is self.numero and ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Plus:
            if self.btn_add.isEnabled() and self.config.tipoConferencia == 1:
                self._adicionar(self.numero.text())
            return True
        return super().eventFilter(obj, ev)

    def _adicionar(self, texto: str):
        nros = self._numeros(texto)
        self.numero.clear()
        if not nros:
            if texto.strip():
                self._ocupado(False, f"{ROTULO_NRO[self.config.tipoConferencia]} inválido")
                som_erro()
            self.numero.setFocus()
            return
        if self.config.tipoConferencia != 1:
            self.numero.setText(str(nros[0]))
            self.leitura_pedido()
            return
        repetidos = [n for n in nros if n in self._nros]
        for n in nros:
            if n not in self._nros:
                self._nros.append(n)
        self._mostrar_lista()
        self._ocupado(False, f"Pedido {repetidos[0]} já está na lista" if repetidos else "")
        self.numero.setFocus()

    def _remover(self, it):
        n = it.data(Qt.UserRole)
        if n in self._nros:
            self._nros.remove(n)
        self._mostrar_lista()
        self.numero.setFocus()

    def _mostrar_lista(self):
        self.lista_ped.clear()
        for i, n in enumerate(self._nros):
            it = QListWidgetItem(f"{i + 1}º   Pedido {n}")
            it.setData(Qt.UserRole, n)
            self.lista_ped.addItem(it)
        self.lista_ped.setVisible(bool(self._nros))
        q = len(self._nros)
        self.btn.setText("Iniciar conferência  (Enter)" if q == 0
                         else f"Abrir {'o pedido' if q == 1 else f'os {q} pedidos'}  (Enter)")
        self.numero.setPlaceholderText("próximo pedido e +  ·  Enter = abrir todos" if q
                                       else ROTULO_NRO[self.config.tipoConferencia])

    def _mudar_tipo(self, t):
        self.config.tipoConferencia = t
        self.config.salvar()
        self.recarregar()

    def recarregar(self):
        self.tipos.mostrar(3, self.config.lotes)
        if self.config.tipoConferencia == 3 and not self.config.lotes:
            self.config.tipoConferencia = 1
        self.tipos.selecionar(self.config.tipoConferencia)
        t = self.config.tipoConferencia
        nome = {1: "pedido", 2: "romaneio", 3: "lote de carga"}[t]
        self.lb_instrucao.setText(f"Digite o número do {nome} para iniciar a conferência"
                                  + (" (um ou vários)" if t == 1 else ""))
        self.numero.clear()
        self._nros = []
        self._mostrar_lista()
        self.btn_add.setVisible(t == 1)
        self.lb_situacao.clear()
        self.numero.setFocus()
        self._mostrar_dia()

    def _mostrar_dia(self):
        """Resumo do dia do conferente (banco do WMC, ou histórico deste PC sem a chave do banco)."""
        usuario = self.config.usuario

        def ok(res):
            itens, _origem, _aviso = res
            r = produtividade.resumo(itens)
            if r["pedidos"]:
                n = r["pedidos"]
                self.lb_dia.setText(f"Seu dia: {n} pedido{'s' if n > 1 else ''} conferido{'s' if n > 1 else ''}"
                                    f"  ·  {fmt_duracao(r['segundos'])} bipando  ·  "
                                    f"média {fmt_duracao(r['media'])} por pedido")
            else:
                self.lb_dia.setText("Seu dia: nenhum pedido conferido ainda")

        rodar(lambda: produtividade.do_dia_melhor(usuario, hoje()), ok, lambda _m: None)

    def _ocupado(self, sim: bool, texto: str = ""):
        self.btn.setEnabled(not sim)
        self.btn_add.setEnabled(not sim)
        self.lista_ped.setEnabled(not sim)
        self.numero.setEnabled(not sim)
        if not sim:
            self.numero.setFocus()
        self.lb_situacao.setStyleSheet("color:#4b5875; font-size:12pt" if sim else
                                       "color:#a61b1b; font-size:12pt; font-weight:600")
        self.lb_situacao.setText(texto)

    def leitura_pedido(self):
        """Iniciar: os pedidos da lista + o que estiver no campo."""
        if not self.btn.isEnabled():
            return
        texto = self.numero.text().strip()
        nros = list(self._nros) if self.config.tipoConferencia == 1 else []
        nros += [n for n in self._numeros(texto) if n not in nros]
        if not nros:
            if texto:
                aviso(self, f"{ROTULO_NRO[self.config.tipoConferencia]} inválido")
            self.numero.setFocus()
            return
        if len(nros) > 1 and self.config.tipoConferencia != 1:
            aviso(self, "Vários números juntos só na conferência de Pedidos.")
            return
        # Inatividade: igual ao app, 60 min ou mais desde o login/última ação => novo login.
        try:
            ultimo = dt.datetime.strptime(self.config.datalogin, "%Y-%m-%d %H:%M:%S")
            if abs((agora() - ultimo).total_seconds()) >= 3600:
                aviso(self, "Você ficou muito tempo inativo, faça login")
                self.sessao_expirada.emit()
                return
        except ValueError:
            pass
        self.config.datalogin = agora().strftime("%Y-%m-%d %H:%M:%S")
        self.config.salvar()

        self._fila = [Pedido(nro=n, tipo=self.config.tipoConferencia) for n in nros]
        self._varios = len(nros) > 1
        self._prontos: list[Pedido] = []
        self._continuar: dict[int, bool] = {}
        self._proximo()

    def _proximo(self):
        """Verifica e inicia o próximo pedido da fila; com todos iniciados, abre a leitura."""
        if not self._fila:
            self._ocupado(False)
            self.config.nrolote = self._prontos[0].nroloteconf
            self.config.salvar()
            self.iniciada.emit(list(self._prontos), dict(self._continuar))
            return
        pedido = self._fila[0]
        api = WMCApi(self.config)
        quem = f"Pedido {pedido.nro}: " if self._varios else ""
        self._ocupado(True, f"{quem}Validando Conferência…")
        rodar(lambda: api.verificar_conferencia(pedido),
              lambda r: self._verificado(r, pedido), self._erro)

    def _desistir(self, msg: str = ""):
        """Parou no meio (cancelou ou erro): libera no servidor os pedidos que já tinham sido abertos."""
        abertos = [p.nroloteconf for p in self._prontos if p.nroloteconf]
        self._fila, self._prontos = [], []
        if abertos:
            api = WMCApi(self.config)
            rodar(lambda: [api.processar_conferindo("F", n) for n in abertos], lambda _r: None)
        self._ocupado(False, msg)

    def _verificado(self, r: Retorno, pedido: Pedido):
        if r.cod == 13:
            self._ocupado(False)
            quem = f"Pedido {pedido.nro}: já existe conferência.\n" if self._varios else ""
            caixa = QMessageBox(QMessageBox.Question, "WMC Conferência",
                                f"{quem}Deseja Continuar ou Reiniciar a conferência informada?", parent=self)
            b_cont = caixa.addButton("Continuar", QMessageBox.AcceptRole)
            b_rei = caixa.addButton("Reiniciar", QMessageBox.DestructiveRole)
            caixa.addButton("Cancelar", QMessageBox.RejectRole)
            caixa.exec()
            if caixa.clickedButton() is b_cont:
                self._iniciar(pedido, True)
            elif caixa.clickedButton() is b_rei:
                self._iniciar(pedido, False)
            else:
                self._desistir()
        elif r.cod == 1:
            self._iniciar(pedido, False)
        else:
            self._desistir((f"Pedido {pedido.nro}: " if self._varios else "") + (r.msg or "Servidor não respondeu"))

    def _iniciar(self, pedido: Pedido, continuar: bool):
        api = WMCApi(self.config)
        self._ocupado(True, "Iniciando conferência…")

        def tarefa() -> Retorno:
            pedido.nroloteconf = 0
            def localizar() -> Retorno:
                r = api.localizar_nro_conferencia(pedido)
                if r.cod == 1:
                    try:
                        pedido.nroloteconf = int(r.msg)
                    except ValueError:
                        return Retorno(False, f"Nº da conferência inválido: {r.msg}")
                    pedido.tipoconf = r.tipo_conf or pedido.tipoconf
                return r

            if continuar:
                r = localizar()
                if r.cod == 1:
                    api.processar_conferindo("T", pedido.nroloteconf)
                return r
            r = api.iniciar_conferencia(pedido)
            if r.cod == 13:
                r2 = api.reiniciar_conferencia(pedido)
                r = api.iniciar_conferencia(pedido) if r2.cod == 1 else r2
            if r.cod == 1:
                r = localizar()
            return r

        rodar(tarefa, lambda r: self._iniciado(r, pedido, continuar), self._erro)

    def _iniciado(self, r: Retorno, pedido: Pedido, continuar: bool):
        if r.cod == 1:
            self._prontos.append(pedido)
            self._continuar[pedido.nro] = continuar
            self._fila.pop(0)
            self._proximo()
        else:
            self._desistir((f"Pedido {pedido.nro}: " if self._varios else "") + (r.msg or "Servidor não respondeu"))

    def _erro(self, msg):
        self._desistir(msg)


# =====================================================================  Localizar Produtos
class DialogoLocalizarProdutos(QDialog):
    """Lupa: pesquisa por NOME, CÓDIGO DO PRODUTO ou CÓDIGO DE BARRAS e devolve o código escolhido.
    A pesquisa do servidor (LocalizarProdutos) só procura na descrição; por isso também procura na lista
    do pedido aberto, nos outros formatos do código de barras e confere o código com LocalizarCodProduto
    (pedido do usuário, 18/11/2026: "só aparece por nome")."""

    def __init__(self, config: Config, pai=None, produtos: list[dict] | None = None):
        super().__init__(pai)
        self.setWindowTitle("Localizar Produtos")
        self.resize(560, 480)
        self.config = config
        self.produtos = list(produtos or [])
        self.codigo = ""
        self.pesquisa = QLineEdit()
        self.pesquisa.setPlaceholderText("Nome, código do produto ou código de barras")
        btn = QPushButton("Pesquisar")
        self.lista = QListWidget()
        self.lb = QLabel()
        linha = QHBoxLayout(); linha.addWidget(self.pesquisa, 1); linha.addWidget(btn)
        lay = QVBoxLayout(self)
        lay.addLayout(linha); lay.addWidget(self.lb); lay.addWidget(self.lista, 1)
        btn_fechar = QPushButton("Fechar"); lay.addWidget(btn_fechar)
        self.pesquisa.returnPressed.connect(self.buscar)
        btn.clicked.connect(self.buscar)
        btn_fechar.clicked.connect(self.reject)
        self.lista.itemActivated.connect(self._escolher)
        self.lista.itemClicked.connect(self._escolher)

    def buscar(self):
        texto = self.pesquisa.text().strip()
        if not texto:
            return
        self.lb.setText("Pesquisando…")
        api = WMCApi(self.config)
        produtos = self.produtos
        rodar(lambda: _pesquisar_produtos(api, texto, produtos), self._mostrar, self.lb.setText)

    def _mostrar(self, itens):
        self.lista.clear()
        self.lb.setText(f"{len(itens)} produto(s)" if itens else "Nenhum produto encontrado")
        for p in itens:
            marca = "   •  NO PEDIDO" if p.get("_no_pedido") else ""
            it = QListWidgetItem(f"Código: {p.get('codproduto', '')}{marca}\nProduto: {p.get('produto', '')}")
            it.setData(Qt.UserRole, str(p.get("codproduto", "")))
            self.lista.addItem(it)

    def _escolher(self, it):
        self.codigo = it.data(Qt.UserRole)
        self.accept()


# =====================================================================  Leitura de Produtos
class TelaLeitura(QWidget):
    resultado = Signal(str)  # ordenarPor
    sair = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.pedido = Pedido()             # pedido da aba aberta (o único, se for um só)
        self.pedidos: list[Pedido] = []    # vários pedidos juntos (02/12/2026); a ordem é a prioridade
        self.prods: dict[int, list[dict]] = {}   # produtos de cada pedido (nº do pedido -> lista)
        self.produtos: list[dict] = []     # produtos da aba aberta
        self.leituras: list[Leitura] = []
        self._itens_leitura: dict[int, QListWidgetItem] = {}
        self._ativa = threading.Event()  # enquanto a tela está aberta os reenvios continuam
        self.modo_digitar = True

        # --- topo
        self.ordenar = QComboBox()
        for nome, valor in ORDENAR:
            self.ordenar.addItem(nome, valor)
        self.btn_modo = QPushButton()
        self.btn_modo.setMinimumHeight(34)
        self.btn_continuar = QPushButton("Continuar")
        self.btn_continuar.setMinimumHeight(34)
        self.btn_voltar = QPushButton("Voltar")
        self.btn_voltar.setMinimumHeight(34)
        self.pesquisa = QLineEdit()
        self.pesquisa.setPlaceholderText("Pesquisa: Cód/Descr")
        topo = QHBoxLayout()
        topo.addWidget(self.btn_voltar)
        topo.addWidget(negrito("Ordenar Por"))
        topo.addWidget(self.ordenar)
        topo.addWidget(self.pesquisa, 1)
        topo.addWidget(self.btn_modo)
        topo.addWidget(self.btn_continuar)

        # --- legendas (sempre visíveis, numa linha)
        self.legendas = QWidget()
        ll = QHBoxLayout(self.legendas); ll.setContentsMargins(0, 0, 0, 0)
        self._lb_legendas = []
        for chave, txt in LEGENDAS:
            lb = QLabel(txt)
            self._lb_legendas.append((lb, chave))
            ll.addWidget(lb)
        ll.addStretch()
        self._pintar_legendas()

        # --- dados
        self.lb_nro = QLabel()
        self.lb_conf = QLabel()
        dados = QHBoxLayout(); dados.addWidget(self.lb_nro); dados.addStretch(); dados.addWidget(self.lb_conf)
        faixa = QFrame(); faixa.setFixedHeight(4); faixa.setStyleSheet("background:#009688")

        # --- listas
        # histórico interno de leituras (não aparece: o painel mostra só a última)
        self.lista_leituras = QListWidget(self)
        self.lista_leituras.hide()
        self.lista_produtos = QListWidget()
        self.lista_produtos.setObjectName("produtos")
        self.lista_produtos.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista_produtos.setSpacing(2)
        self.lista_certos = QListWidget()
        self.lista_certos.setObjectName("produtos")
        self.lista_certos.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista_certos.setSpacing(2)
        for lista in (self.lista_produtos, self.lista_certos):
            lista.setWordWrap(True)  # quebra o texto em vez de cortar com barra lateral
            lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            lista.setResizeMode(QListWidget.Adjust)
        self.lb_totais = negrito("")
        # cartão "Última leitura"
        self.lb_ult_cod = QLabel("—"); self.lb_ult_cod.setObjectName("destaque")
        # Sem quebra automática: com quebra o Qt calculava a altura errada e o texto encavalava na
        # "Quantidade" (print de 18/11/2026). Agora: no máximo 2 linhas (produto + resultado), altura reservada.
        self.lb_ult_desc = QLabel("Nenhuma leitura ainda"); self.lb_ult_desc.setWordWrap(False)
        self.lb_ult_desc.setObjectName("texto2")
        self.lb_ult_desc.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.lb_ult_desc.setFixedHeight(self.lb_ult_desc.fontMetrics().lineSpacing() * 2 + 6)
        self.lb_ult_qtde = QLabel(""); self.lb_ult_qtde.setObjectName("enorme")
        self.lb_ult_estado = QLabel(""); self.lb_ult_estado.setObjectName("destaque")

        # --- rodapé
        self.cod_barras = CampoLeitura(config)
        self.cod_barras.setPlaceholderText("Código de Barras")
        self.cod_barras.setMaxLength(50)
        self.btn_enviar = QPushButton("Ler código")
        self.btn_enviar.setMinimumHeight(34)
        self.cod_produto = QLineEdit()
        self.cod_produto.setPlaceholderText("Informar Código")
        self.cod_produto.setMaxLength(20)
        self.btn_lupa = QPushButton("🔍")
        self.btn_lupa.setToolTip("Localizar Produtos")
        self.qtde = QLineEdit()
        self.qtde.setPlaceholderText("Quantidade")
        # vírgula OU ponto (16/12/2026: o validador de número seguia o Windows pt-BR e recusava "0.1")
        self.qtde.setValidator(QRegularExpressionValidator(QRegularExpression(r"-?[0-9]{0,6}([.,][0-9]{0,3})?"), self))
        for w in (self.cod_produto, self.qtde):
            f = w.font(); f.setPointSize(12); w.setFont(f); w.setMinimumHeight(32)
        self.lb_msg = QLabel()
        self.lb_msg.setWordWrap(True)
        self.lb_msg.setMinimumHeight(20)

        l1 = QHBoxLayout(); l1.addWidget(self.cod_barras, 1); l1.addWidget(self.btn_enviar)
        self.linha_manual = QWidget()
        l2 = QHBoxLayout(self.linha_manual); l2.setContentsMargins(0, 0, 0, 0)
        l2.addWidget(self.cod_produto, 2); l2.addWidget(self.btn_lupa); l2.addWidget(self.qtde, 1)

        # ---- montagem no padrão Freedom
        primario(self.btn_continuar)
        primario(self.btn_enviar)
        self.btn_continuar.setText("Enviar conferência  (F9)")
        self.btn_voltar.setText("←  Voltar")
        self.lb_nro.setObjectName("grande")
        self.lb_conf.setObjectName("grande")
        self.lb_rot_nro = rotulo("Nº Pedido")

        cab = QHBoxLayout()
        cab.addWidget(self.btn_voltar)
        cab.addWidget(titulo("Leitura de Produtos"))
        cab.addStretch()
        cab.addWidget(self.btn_modo)
        cab.addWidget(self.btn_continuar)

        cd, ld = card()
        linha_d = QHBoxLayout()
        # cliente do pedido (opção "Cliente" em Configurações) — PRIMEIRO da linha (pedido do usuário)
        self.box_cliente = QWidget()
        cc_ = QVBoxLayout(self.box_cliente); cc_.setContentsMargins(0, 0, 20, 0); cc_.setSpacing(0)
        self.lb_cliente = QLabel(); self.lb_cliente.setObjectName("destaque")
        # 1 linha só (com 2 linhas a faixa ficava alta e o nome cortado no notebook); nome inteiro no tooltip
        self.lb_cliente.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lb_cidade = QLabel(); self.lb_cidade.setObjectName("texto2")
        cc_.addWidget(rotulo("Cliente")); cc_.addWidget(self.lb_cliente); cc_.addWidget(self.lb_cidade)
        self.box_cliente.setMinimumWidth(170); self.box_cliente.setMaximumWidth(500)
        self.box_cliente.hide()
        linha_d.addWidget(self.box_cliente)
        # início e tempo da conferência (pedido do usuário, 18/11/2026)
        self.lb_inicio = QLabel("—"); self.lb_inicio.setObjectName("grande")
        self.lb_tempo = QLabel("—"); self.lb_tempo.setObjectName("grande")
        self.inicio = None
        # total do dia do conferente, ao vivo (pedidos finalizados + este) — pedido do usuário, 25/11/2026
        self.lb_hoje = QLabel("—"); self.lb_hoje.setObjectName("grande")
        self.lb_hoje.setToolTip("Tempo bipando hoje (contando este pedido) e pedidos já finalizados hoje")
        self.lb_hoje_ped = QLabel(); self.lb_hoje_ped.setObjectName("subtitulo")
        self._hoje_base = (0, 0)     # (pedidos finalizados hoje, segundos) ao abrir a conferência
        self._timer_tempo = QTimer(self)
        self._timer_tempo.timeout.connect(self._atualizar_tempo)
        for rot, val in ((self.lb_rot_nro, self.lb_nro), (rotulo("Nº Conferência"), self.lb_conf),
                         (rotulo("Início"), self.lb_inicio), (rotulo("Tempo"), self.lb_tempo),
                         (rotulo("Bipando hoje"), self.lb_hoje)):
            col = QVBoxLayout(); col.setSpacing(0); col.addWidget(rot); col.addWidget(val)
            if val is self.lb_hoje:
                col.addWidget(self.lb_hoje_ped)
            linha_d.addLayout(col); linha_d.addSpacing(22)
        linha_d.addStretch()
        col = QVBoxLayout(); col.setSpacing(4)
        col.addWidget(rotulo("Ordenar Por")); col.addWidget(self.ordenar)
        linha_d.addLayout(col)
        col = QVBoxLayout(); col.setSpacing(4)
        col.addWidget(rotulo("Pesquisa")); col.addWidget(self.pesquisa)
        self.pesquisa.setMinimumWidth(190)
        linha_d.addLayout(col)
        ld.addLayout(linha_d)

        cp, lp = card()
        topo_p = QHBoxLayout()
        self.lb_rot_pend = rotulo("Produtos a conferir")
        topo_p.addWidget(self.lb_rot_pend); topo_p.addStretch(); topo_p.addWidget(self.legendas)
        lp.addLayout(topo_p)
        lp.addWidget(self.lista_produtos, 1)
        lp.addWidget(self.lb_totais)

        self.card_ult, lu = card()
        lu.addWidget(rotulo("Última leitura"))
        lu.addWidget(self.lb_ult_cod)
        lu.addWidget(self.lb_ult_desc)
        lq = QHBoxLayout()
        cq = QVBoxLayout(); cq.setSpacing(0); cq.addWidget(rotulo("Quantidade")); cq.addWidget(self.lb_ult_qtde)
        lq.addLayout(cq); lq.addStretch(); lq.addWidget(self.lb_ult_estado, 0, Qt.AlignBottom)
        lu.addLayout(lq)
        # altura fixa: em tela pequena encolhem as listas de baixo, nunca este cartão
        self.card_ult.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        cc, lc = card()
        self.lb_rot_certos = rotulo("Produtos certos")
        lc.addWidget(self.lb_rot_certos)
        lc.addWidget(self.lista_certos, 1)

        # produtos que passaram da quantidade (lido > pedido) ficam separados, para tirar do volume
        self.lista_passou = QListWidget()
        self.lista_passou.setObjectName("produtos")
        self.lista_passou.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista_passou.setSpacing(2)
        self.lista_passou.setWordWrap(True)
        self.lista_passou.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista_passou.setResizeMode(QListWidget.Adjust)
        cps, lps = card()
        self.lb_rot_passou = rotulo("Tirar do volume")
        lps.addWidget(self.lb_rot_passou)
        lps.addWidget(self.lista_passou, 1)

        lado = QWidget()
        lado.setMaximumWidth(600)   # coluna da direita mais larga = lista de produtos mais estreita
        ll_ = QVBoxLayout(lado); ll_.setContentsMargins(0, 0, 0, 0); ll_.setSpacing(8)
        ll_.addWidget(self.card_ult)
        ll_.addWidget(cc, 1)
        ll_.addWidget(cps, 1)
        # tela pequena (notebook 1280x720, 25/11/2026): as listas podem encolher bem, para a tela de
        # leitura caber inteira sem rolar nem encavalar (crescem normalmente quando há espaço)
        for lista, minimo in ((self.lista_certos, 28), (self.lista_passou, 28), (self.lista_produtos, 80)):
            lista.setMinimumHeight(minimo)

        meio = QHBoxLayout(); meio.setSpacing(8)
        meio.addWidget(cp, 5); meio.addWidget(lado, 4)

        # uma aba por pedido quando são vários juntos (pedido do usuário, 02/12/2026); muda sozinha
        # para o pedido que recebeu o último bipe
        self.abas = QTabBar()
        self.abas.setExpanding(False)
        self.abas.setDocumentMode(True)
        f_ = self.abas.font(); f_.setPointSize(11); f_.setBold(True); self.abas.setFont(f_)
        self.abas.currentChanged.connect(self._trocar_aba)
        self.abas.hide()

        cr, lr = card()
        lr.addWidget(self.lb_msg)
        lr.addLayout(l1)
        lr.addWidget(self.linha_manual)
        # cada atalho também é clicável (pedido do usuário, 18/11/2026)
        atalhos = atalhos_clicaveis(
            [("F1 quantidade + código de barras", self.pedir_qtde_f1), ("F2 trocar modo", self.alternar_modo),
             ("F3 pesquisar produto", self.abrir_lupa), ("F5 atualizar lista", self.atualizar_produtos),
             ("F9 enviar conferência (mostra o resumo)", self.continuar), ("Esc voltar", self.voltar)],
            "duplo clique no produto = Apagar / Tirar do volume")
        lr.addWidget(atalhos)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 4, 12, 6)
        lay.setSpacing(6)
        lay.addLayout(cab)
        lay.addWidget(cd)
        lay.addWidget(self.abas)
        lay.addLayout(meio, 1)
        lay.addWidget(cr)

        for tecla, acao in (("F1", self.pedir_qtde_f1), ("F2", self.alternar_modo), ("F3", self.abrir_lupa),
                            ("F5", self.atualizar_produtos), ("F9", self.continuar),
                            ("Escape", self.voltar)):
            sc = QShortcut(QKeySequence(tecla), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(acao)

        # --- leitor "inteligente": bipe funciona com o foco em qualquer lugar, menos na Pesquisa
        #     (e nos campos de código/quantidade quando está no modo Digitar)
        self._captura = CapturaLeitor(self, self.cod_barras, lambda: (self.pesquisa,) + (
            (self.cod_produto, self.qtde) if getattr(self, "modo_digitar", False) else ()))

        # --- ligações
        self.cod_barras.lido.connect(lambda _c: self.leitura_produto(_c))
        self.cod_barras.invalido.connect(self._codigo_invalido)
        self.btn_enviar.clicked.connect(lambda: self.leitura_produto(None))
        self.cod_produto.returnPressed.connect(self._enter_cod_produto)
        self.qtde.returnPressed.connect(lambda: self.leitura_produto(None))
        self.btn_lupa.clicked.connect(self.abrir_lupa)
        self.btn_modo.clicked.connect(self.alternar_modo)
        self.btn_continuar.clicked.connect(self.continuar)
        self.btn_voltar.clicked.connect(self.voltar)
        self.ordenar.currentIndexChanged.connect(lambda _i: self.atualizar_produtos())
        self.pesquisa.textChanged.connect(lambda _t: self._preencher_produtos())
        for lista in (self.lista_produtos, self.lista_certos, self.lista_passou):
            lista.customContextMenuRequested.connect(lambda pos, l=lista: self._menu_produto(l, pos))
            lista.itemDoubleClicked.connect(lambda it, l=lista: self._menu_produto(l, None, it))

    # ------------------------------------------------------------- abrir / fechar
    def abrir(self, pedidos, continuar):
        """pedidos: um Pedido ou a lista (vários juntos); continuar: bool ou {nº do pedido: bool}."""
        if isinstance(pedidos, Pedido):
            pedidos = [pedidos]
        if not isinstance(continuar, dict):
            continuar = {p.nro: bool(continuar) for p in pedidos}
        self.pedidos = list(pedidos)
        pedido = self.pedidos[0]
        self.pedido = pedido
        self.prods = {p.nro: [] for p in self.pedidos}
        self._t_lista: dict[int, float] = {}       # hora (monotonic) do pedido da última lista recebida
        self._lida_ant: dict[int, dict] = {}       # qtde lida de cada produto na lista anterior
        self._aprendidos: dict[str, str] = {}      # código de barras -> código do produto (vários pedidos)
        self._movendo: set[str] = set()            # produtos sendo passados de um pedido para outro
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
        varios = len(self.pedidos) > 1
        self.lb_rot_nro.setText("Nº PEDIDOS" if varios else ROTULO_NRO.get(pedido.tipo, "Nº").upper())
        nros_txt = " + ".join(str(p.nro) for p in self.pedidos)
        confs_txt = " + ".join(str(p.nroloteconf) for p in self.pedidos)
        # muitos pedidos (3 ou mais): o topo mostra só a quantidade; a lista inteira fica na dica do mouse
        # e nas abas (senão a linha passa da largura do notebook)
        muitos = len(self.pedidos) > 2
        self.lb_nro.setText(f"{len(self.pedidos)} pedidos" if muitos else nros_txt)
        self.lb_conf.setText(f"{len(self.pedidos)} conferências" if muitos else confs_txt)
        self.lb_nro.setToolTip(nros_txt)
        self.lb_conf.setToolTip(confs_txt)
        self.lb_totais.clear()
        self._excessos: dict[int, dict] = {}      # {nº pedido: {codproduto: quanto passou}} da última lista
        self._sons_pendentes: dict[int, int] = {}  # leituras confirmadas esperando a lista (acerto/erro)
        self.abas.blockSignals(True)
        while self.abas.count():
            self.abas.removeTab(0)
        for p in self.pedidos:
            self.abas.addTab(f"Pedido {p.nro}")
        self.abas.setCurrentIndex(0)
        self.abas.blockSignals(False)
        self.abas.setVisible(varios)
        self._fora: dict[str, dict] = {}   # leituras recusadas pelo servidor -> tirar do volume
        self._qtde_f1 = None         # quantidade escolhida no F1 para a próxima leitura do leitor
        for p in self.pedidos:
            p.inicio = inicio_conferencia(p.nroloteconf, continuar.get(p.nro, False))
        self.inicio = min(p.inicio for p in self.pedidos)
        self._carregar_hoje()
        e_hoje = self.inicio.date() == hoje()
        self.lb_inicio.setText(self.inicio.strftime("%H:%M" if e_hoje else "%d/%m %H:%M"))
        self._atualizar_tempo()
        self._timer_tempo.start(1000)
        self._carregar_cliente(pedido)
        self.ordenar.blockSignals(True)
        self.ordenar.setCurrentIndex(1)  # "Descrição", igual ao app
        self.ordenar.blockSignals(False)
        # Pedido do usuário (18/11/2026): todo pedido novo começa SEMPRE em "Código de Barras";
        # para digitar, troca manualmente (F2 / botão "Digitar") a cada pedido.
        self._aplicar_modo(False)
        self.atualizar_produtos()

    def recarregar(self):
        pass  # a tela é preparada em abrir()

    def _carregar_hoje(self):
        """Base do "Bipando hoje": o dia do conferente SEM os pedidos desta conferência."""
        lotes = {p.nroloteconf for p in self.pedidos}
        usuario = self.config.usuario
        self._hoje_base = (0, 0)

        def ok(res):
            r = produtividade.resumo([h for h in res[0] if h.get("nroloteconf") not in lotes])
            self._hoje_base = (r["pedidos"], r["segundos"])
            self._atualizar_tempo()

        rodar(lambda: produtividade.do_dia_melhor(usuario, hoje()), ok, lambda _m: None)

    def lotes_abertos(self) -> list[int]:
        return [p.nroloteconf for p in self.pedidos if p.nroloteconf]

    def liberar_no_servidor(self, esperar: bool = False):
        """Tira a marca "conferindo" de todos os pedidos abertos (sair sem enviar)."""
        api = WMCApi(self.config)
        lotes = self.lotes_abertos()

        def tarefa():
            for n in lotes:
                api.processar_conferindo("F", n)

        if esperar:
            tarefa()
        else:
            rodar(tarefa, lambda _r: None)

    # ------------------------------------------------------------- vários pedidos (02/12/2026)
    def _trocar_aba(self, i: int):
        if 0 <= i < len(self.pedidos):
            self.pedido = self.pedidos[i]
            self.produtos = self.prods.get(self.pedido.nro, [])
            self._preencher_produtos()

    def _mostrar_aba(self, ped: Pedido):
        if len(self.pedidos) > 1 and ped in self.pedidos and self.pedido is not ped:
            self.abas.setCurrentIndex(self.pedidos.index(ped))

    def _rotulos_abas(self):
        for i, ped in enumerate(self.pedidos):
            itens = self.prods.get(ped.nro, [])
            falta = sum(1 for p in itens if _cor_qtde(p) in (COR_FALTA, COR_SEM_LEITURA))
            passou = sum(1 for p in itens if _cor_qtde(p) == COR_PASSOU)
            curto = len(self.pedidos) > 3   # muitos pedidos: aba compacta para caberem mais
            if not itens:
                est, cor = "…", "tx2"
            elif passou:
                est, cor = (f"▲{passou}" if curto else f"▲ {passou} passou"), "erro_tx"
            elif falta:
                est, cor = (f"falta {falta}" if curto else f"{falta} a conferir"), "aviso_tx"
            else:
                est, cor = ("✔" if curto else "✔ completo"), "ok_tx"
            self.abas.setTabText(i, f" {i + 1}º {ped.nro} · {est} " if curto
                                 else f"  {i + 1}º · Pedido {ped.nro}  ·  {est}  ")
            self.abas.setTabToolTip(i, f"Pedido {ped.nro} · conferência {ped.nroloteconf}")
            self.abas.setTabTextColor(i, QColor(E.cor(cor)))

    def _todos_produtos(self) -> list[dict]:
        """Produtos de todos os pedidos (cada código uma vez), para achar o produto de um código lido."""
        vistos, todos = set(), []
        for ped in self.pedidos or [self.pedido]:
            for p in self.prods.get(ped.nro, self.produtos if ped is self.pedido else []):
                cu = str(p.get("codproduto", "")).strip().upper()
                if cu not in vistos:
                    vistos.add(cu)
                    todos.append(p)
        return todos

    def _pedido_de(self, l: Leitura) -> Pedido:
        for ped in self.pedidos:
            if ped.nroloteconf == l.nrolote:
                return ped
        return self.pedido

    def _item(self, ped: Pedido, cu: str) -> dict | None:
        for p in self.prods.get(ped.nro, []):
            if str(p.get("codproduto", "")).strip().upper() == cu:
                return p
        return None

    def _pendente(self, ped: Pedido, cu: str) -> float:
        """Quantidade já mandada a este pedido que a última lista recebida ainda não mostra."""
        t = self._t_lista.get(ped.nro, 0.0)
        tot = 0.0
        for l in self.leituras:
            if l.nrolote != ped.nroloteconf or str(l.codproduto).strip().upper() != cu:
                continue
            if l.enviado == "E" or l.processado == "E":
                continue
            t_ok = getattr(l, "t_ok", None)
            if t_ok is not None and t_ok < t:
                continue   # já veio na lista
            tot += float(l.qtde)
        return tot

    def _falta(self, ped: Pedido, cu: str) -> float:
        p = self._item(ped, cu)
        if p is None:
            return 0.0
        return float(p.get("qtde") or 0) - float(p.get("qtdelida") or 0) - self._pendente(ped, cu)

    def _rotear(self, codproduto: str, qtde: float, excluir: Pedido | None = None) -> list[tuple[Pedido, float]]:
        """Para qual pedido vai a leitura (pedido do usuário, 02/12/2026): sempre o 1º digitado que ainda
        precisa do produto; completou, vai para o próximo. Quantidade maior que a falta é dividida.
        Todos completos: vai para o 1º que tem o produto (aparece "passou" lá)."""
        if len(self.pedidos) <= 1 or qtde <= 0:
            return [(self.pedidos[0] if self.pedidos else self.pedido, qtde)]
        cu = str(codproduto).strip().upper()
        com = [ped for ped in self.pedidos if ped is not excluir and self._item(ped, cu) is not None]
        if not com:
            return [(self.pedidos[0], qtde)]   # não é de nenhum: o servidor recusa -> tirar do volume
        partes, resto = [], qtde
        for ped in com:
            f = self._falta(ped, cu)
            if f <= 1e-9:
                continue
            q = min(f, resto)
            partes.append((ped, q))
            resto -= q
            if resto <= 1e-9:
                break
        if resto > 1e-9:
            if partes and partes[0][0] is com[0]:
                partes[0] = (com[0], partes[0][1] + resto)
            else:
                partes.insert(0, (com[0], resto))
        return partes

    def _enviar_produto(self, codproduto: str, qtde: float, extras: dict | None = None,
                        excluir: Pedido | None = None):
        """Lança pelo código do produto no(s) pedido(s) certo(s)."""
        partes = self._rotear(codproduto, qtde, excluir)
        for ped, q in partes:
            l = self._nova_leitura("", str(codproduto), q, pedido=ped)
            for k, v in (extras or {}).items():
                setattr(l, k, v)
            self._enviar(l)
        if len(partes) > 1:
            self._msg(f"{codproduto}: " + "  +  ".join(f"{fmt_qtde(q)} no pedido {ped.nro}" for ped, q in partes),
                      None)

    def _ler_barras(self, barras: str, qtde: float):
        """Leitura de um código de barras. Se o código é de um produto da lista (aparece na descrição),
        já vai pelo CÓDIGO DO PRODUTO: o cadastro de códigos de barras da WMC tem erros (cabo CBT003 com 0
        a mais; óculos OC0073 sem dígito e sem fator de conversão — e esse erro ZERA a quantidade lida).
        Pedido do usuário em 18/11/2026. Com vários pedidos, o produto vai para o pedido certo."""
        p = self._produto_do_pedido_por_barras(barras)
        cod = str(p.get("codproduto", "")) if p else self._aprendidos.get(barras, "")
        if cod:
            info = f"{cod} - {p.get('descricao', '')}" if p else ""
            self._enviar_produto(cod, qtde, {"codigo_original": barras, "via_produto": True, "produto_info": info})
            return
        # código desconhecido: vai ao 1º pedido; se o servidor recusar, tenta o próximo
        alvo = self.pedidos or [self.pedido]
        l = self._nova_leitura(barras, "", qtde, pedido=alvo[0])
        l.fila_pedidos = list(alvo[1:])
        self._enviar(l)

    def _carregar_cliente(self, pedido: Pedido):
        """Código, nome e cidade do cliente (só pedidos e com a opção ligada em Configurações)."""
        self.lb_cliente.clear(); self.lb_cidade.clear()
        mostrar = bool(getattr(self.config, "clienteNoTopo", True)) and pedido.tipo == 1
        self.box_cliente.setVisible(mostrar)
        if not mostrar:
            return
        self.lb_cliente.setText("Buscando cliente…")
        api = WMCApi(self.config)

        def ok(d: dict):
            if self.pedido is not pedido:
                return   # já trocou de pedido
            cod, nome = d.get("codcliente", ""), d.get("cliente", "")
            self.lb_cliente.setText(" - ".join(x for x in (cod, nome) if x) or "Cliente não informado")
            self.lb_cliente.setToolTip(self.lb_cliente.text())
            pedido.nome_cliente = nome or cod
            cidade = " / ".join(x for x in (d.get("cidade", ""), d.get("uf", "")) if x)
            self.lb_cidade.setText(cidade)

        def falha(m: str):
            if self.pedido is pedido:
                self.lb_cliente.setText("Cliente não disponível")
                self.lb_cidade.setText(m[:80])

        rodar(lambda: api.dados_etiqueta(pedido), ok, falha)
        if len(self.pedidos) > 1:
            self._conferir_clientes()

    def _conferir_clientes(self):
        """Vários pedidos juntos: avisa se algum é de OUTRO cliente."""
        api = WMCApi(self.config)
        pedidos = list(self.pedidos)

        def tarefa():
            return [(p, api.dados_etiqueta(p)) for p in pedidos]

        def ok(res):
            if self.pedidos != pedidos:
                return
            cods = {}
            for p, d in res:
                cods.setdefault(str(d.get("codcliente") or "?"), []).append((p, d))
            if len(cods) > 1:
                linhas = [f"Pedido {p.nro}: {d.get('codcliente', '')} - {d.get('cliente', '')}" for p, d in res]
                som_erro()
                aviso(self, "ATENÇÃO: os pedidos não são do mesmo cliente!\n\n" + "\n".join(linhas))

        rodar(tarefa, ok, lambda _m: None)

    def _atualizar_tempo(self):
        if self.inicio:
            momento = agora()
            self.lb_tempo.setText(fmt_duracao((momento - self.inicio).total_seconds()))
            meia_noite = dt.datetime.combine(momento.date(), dt.time())
            este = (momento - max(self.inicio, meia_noite)).total_seconds()   # só a parte de hoje
            n, seg = self._hoje_base
            self.lb_hoje.setText(fmt_duracao(seg + este))
            self.lb_hoje_ped.setText(f"{n} pedido{'' if n == 1 else 's'} finalizado{'' if n == 1 else 's'}")

    def fechar(self):
        self._ativa.clear()
        self._timer_tempo.stop()

    def voltar(self):
        if confirmar(self, "Confirmação", "Deseja sair sem confirmar a conferência?"):
            self.liberar_no_servidor()
            self.fechar()
            self.sair.emit()

    # ------------------------------------------------------------- modos
    def alternar_modo(self):
        self._aplicar_modo(not self.modo_digitar)

    def _aplicar_modo(self, digitar: bool):
        self.modo_digitar = digitar
        self.linha_manual.setVisible(digitar)
        self.qtde.setVisible(False)   # quantidade só pelo F1 (pedido do usuário, 18/11/2026)
        self.btn_modo.setText("Código de Barras" if digitar else "Digitar")
        self.btn_modo.setToolTip("Trocar para só leitura do código de barras" if digitar
                                 else "Trocar para digitar código e quantidade")
        self.cod_barras.clear(); self.cod_produto.clear(); self.qtde.clear()
        if digitar and self.config.leituraCampoFoco == "P":
            self.cod_produto.setFocus()
        else:
            self.cod_barras.setFocus()

    def _enter_cod_produto(self):
        if self.cod_produto.text().strip():
            self.leitura_produto(None)   # envia direto (quantidade 1, ou a do F1)

    def abrir_lupa(self):
        d = DialogoLocalizarProdutos(self.config, self, self._todos_produtos())
        if d.exec() and d.codigo:
            self.cod_produto.setText(d.codigo)
            self.cod_produto.setFocus()   # Enter envia

    # ------------------------------------------------------------- mensagens
    def _msg(self, texto: str, ok: bool | None = None):
        cor = {True: E.cor("ok_tx"), False: E.cor("erro_tx"), None: E.cor("tx2")}[ok]
        self.lb_msg.setStyleSheet(f"color:{cor}; font-size: 12pt; font-weight: bold")
        self.lb_msg.setText(texto)

    def _codigo_invalido(self, motivo: str):
        self._msg(motivo, False)
        som_erro()

    # ------------------------------------------------------------- leitura
    def _nova_leitura(self, codbarras: str, codproduto: str, qtde: float, tipo: int | None = None,
                      pedido: Pedido | None = None) -> Leitura:
        ped = pedido or self.pedido
        self.config.proxleitura += 1
        self.config.salvar()
        return Leitura(idleitura=self.config.proxleitura, nrolote=ped.nroloteconf,
                       nropedido=ped.nro, codbarras=codbarras, codproduto=codproduto,
                       qtde=qtde, tipo=ped.tipo if tipo is None else tipo)

    def _ler_qtde(self) -> float:
        try:
            q = float(self.qtde.text().replace(",", ".") or 0)
        except ValueError:
            q = 0.0
        return q if q != 0 else 1.0

    def pedir_qtde_f1(self):
        """F1 (pedido do usuário em 18/11/2026): digita a quantidade e a PRÓXIMA leitura do código de
        barras é enviada sozinha com ela. Depois volta para 1. F1 de novo e Cancelar = desiste."""
        texto, ok = QInputDialog.getText(self, "Quantidade (F1)",
                                         "Quantidade para o próximo código de barras:")
        if not ok:
            if self._qtde_f1 is not None:
                self._qtde_f1 = None
                self._msg("Quantidade do F1 cancelada (volta para 1)")
            self.cod_barras.setFocus()
            return
        try:
            q = float(texto.strip().replace(",", "."))
        except ValueError:
            q = 0.0
        if q == 0:
            self._msg(f"Quantidade inválida: {texto.strip() or '(vazia)'}", False)
            som_erro()
            self.cod_barras.setFocus()
            return
        self._qtde_f1 = q
        self.cod_barras.clear()
        if self.modo_digitar:
            self._msg(f"Quantidade {fmt_qtde(q)}: agora digite o código do produto e Enter "
                      "(ou leia o código de barras)", None)
            self.cod_produto.clear()
            self.cod_produto.setFocus()
        else:
            self._msg(f"Quantidade {fmt_qtde(q)}: agora leia o código de barras", None)
            self.cod_barras.setFocus()

    def leitura_produto(self, codigo_lido: str | None):
        """Envio de uma leitura (bipe automático, Enter ou botão)."""
        barras = (codigo_lido if codigo_lido is not None else self.cod_barras.text()).strip()
        if barras and self._qtde_f1 is not None:
            qtde, self._qtde_f1 = self._qtde_f1, None
            self.cod_barras.clear()
            self._ler_barras(barras, qtde)
            (self.cod_produto if self.modo_digitar and self.config.leituraCampoFoco == "P"
             else self.cod_barras).setFocus()
            return
        if not self.modo_digitar:
            self.cod_barras.clear()
            if not barras:
                return
            self._ler_barras(barras, 1.0)
            self.cod_barras.setFocus()
            return

        produto = self.cod_produto.text().strip()
        if not barras and not produto:
            self._msg("Falta informar o código ou leitura do código de barras", False)
            som_erro()
            (self.cod_produto if self.config.leituraCampoFoco == "P" else self.cod_barras).setFocus()
            return
        if barras and produto:
            self._msg("Informe apenas o código de barras ou código do produto", False)
            som_erro()
            self.cod_barras.clear()
            self.cod_produto.setFocus()
            return
        qtde_f1 = self._qtde_f1
        qtde = qtde_f1 if qtde_f1 is not None else 1.0
        if barras:
            self.cod_barras.clear(); self.qtde.clear()
            if qtde_f1 is not None:
                self._qtde_f1 = None
            self._ler_barras(barras, qtde)
            (self.cod_produto if self.config.leituraCampoFoco == "P" else self.cod_barras).setFocus()
            return
        # Código do produto digitado: confere se existe antes de enviar (LocalizarCodProduto).
        api = WMCApi(self.config)
        self._msg("Localizando produto…")

        def ok(r: Retorno):
            if r.cod == 1:
                if qtde_f1 is not None and self._qtde_f1 == qtde_f1:
                    self._qtde_f1 = None   # quantidade do F1 usada; volta para 1
                self.cod_produto.clear(); self.qtde.clear(); self.cod_barras.clear()
                self._enviar_produto(produto, qtde)
                self.cod_produto.setFocus()
            else:
                self._msg(r.msg or "Servidor não respondeu", False)
                som_erro()
                self.cod_produto.setFocus(); self.cod_produto.selectAll()

        rodar(lambda: api.localizar_cod_produto(produto), ok, lambda m: (self._msg(m, False), som_erro()))

    def _enviar(self, l: Leitura):
        bipe_leitura(self.config, l.qtde)
        self.leituras.append(l)
        it = QListWidgetItem()
        self._itens_leitura[l.idleitura] = it
        self.lista_leituras.addItem(it)
        self._pintar_leitura(l)
        self.lista_leituras.scrollToBottom()
        self._msg(f"Enviando {l.codbarras or l.codproduto}…")
        api = WMCApi(self.config)
        ativa = self._ativa

        def ciclo():
            def tentar(chamada) -> Retorno:
                try:
                    return chamada(l)
                except ErroServidor as e:  # sem rede = cod 0, tenta de novo (igual ao app)
                    return Retorno(False, f"O Servidor não respondeu: {e}", cod=0)

            for etapa, chamada in (("enviado", api.efetuar_leitura), ("processado", api.processar_leitura)):
                while True:
                    r = tentar(chamada)
                    l.resultadoconf = r.msg
                    if r.cod == 1:
                        setattr(l, etapa, "C")
                        if etapa == "processado":
                            l.t_ok = time.monotonic()   # a partir daqui a lista do pedido já mostra esta leitura
                        break
                    if r.cod == 0:
                        setattr(l, etapa, "N")
                        if not ativa.is_set():
                            return l
                        time.sleep(1)
                        continue
                    setattr(l, etapa, "E"); break
            return l

        rodar(ciclo, self._leitura_concluida, lambda m: self._msg(m, False))

    def _leitura_concluida(self, l: Leitura):
        self._pintar_leitura(l)
        ped = self._pedido_de(l)
        repor = getattr(l, "repor", None)
        if repor is not None:   # "Tirar o excesso": o estorno zerou; agora lança a quantidade do pedido
            l.repor = None
            mover = getattr(l, "mover", 0) or 0
            if l.enviado == "C" and l.processado == "C":
                if mover > 0 and self._ativa.is_set():
                    # vários pedidos: o que passou neste pedido vai para o próximo que precisa
                    if repor > 0:
                        self._enviar(self._nova_leitura("", str(l.codproduto), repor, pedido=ped))
                    self._enviar_produto(str(l.codproduto), mover, excluir=ped)
                    self._msg(f"{l.codproduto}: {fmt_qtde(mover)} passou no pedido {ped.nro} · "
                              "levado para o próximo pedido", True)
                    return
                if repor > 0 and self._ativa.is_set():
                    self._msg(f"{l.codproduto}: excesso tirado, lançando {fmt_qtde(repor)}…", True)
                    self._enviar(self._nova_leitura("", str(l.codproduto), repor, pedido=ped))
                    return
            else:
                self._msg(f"{l.codproduto}: não foi possível tirar o excesso "
                          f"({l.resultadoconf or 'sem resposta'}). Confira a quantidade lida.", False)
                som_erro()
                if self._ativa.is_set():
                    self.atualizar_produtos()
                return
        if l.enviado == "C" and l.processado == "C":
            quem = f"Pedido {ped.nro} · " if len(self.pedidos) > 1 else ""
            self._msg(f"{quem}{l.codbarras or l.codproduto}: {l.resultadoconf or 'OK'}", True)
            if l.qtde > 0:
                # acerto ou erro só depois da lista nova: se o produto passou da quantidade é erro
                self._sons_pendentes[ped.nro] = self._sons_pendentes.get(ped.nro, 0) + 1
                self._ultima_ok = l
                self._mostrar_aba(ped)
        elif l.enviado == "N" or l.processado == "N":
            self._msg(f"{l.codbarras or l.codproduto}: não enviada", False)
        elif getattr(l, "fila_pedidos", None) and "fator" not in (l.resultadoconf or "").lower() \
                and l.qtde > 0 and self._ativa.is_set():
            # vários pedidos: o código não entrou neste pedido -> tenta o próximo da ordem
            prox = l.fila_pedidos[0]
            nova = self._nova_leitura(l.codbarras, "", l.qtde, pedido=prox)
            nova.fila_pedidos = l.fila_pedidos[1:]
            nova.motivo_anterior = l.resultadoconf
            self._msg(f"{l.codbarras}: não é do pedido {ped.nro} · tentando o pedido {prox.nro}…")
            self._enviar(nova)
            return
        else:
            if getattr(l, "motivo_anterior", "") and "localizad" not in (l.resultadoconf or "").lower():
                l.resultadoconf = l.motivo_anterior   # recusado em todos: vale o motivo do 1º pedido
            # Leitor que manda EAN-13 iniciado em 0 como UPC-A (12 dígitos, sem o 0) ou o contrário:
            # o servidor não acha. Tenta UMA vez a outra forma do mesmo código antes de dar erro
            # (visto em 18/11/2026: lido 735810177481, cadastrado 0735810177481).
            motivo = (l.resultadoconf or "").lower()
            if "fator" in motivo and l.codbarras:
                # Código de barras existe, mas o cadastro na WMC está sem fator de conversão. O servidor
                # chega a ZERAR a quantidade lida do produto (teste real de 18/11/2026, óculos OC0073).
                # Não é produto fora do pedido: não vai para "Tirar do volume".
                aviso_txt = (f"Código {l.codbarras}: sem FATOR DE CONVERSÃO no cadastro da WMC.\n"
                             "Lance pelo código do produto (F2) e confira a quantidade desse produto — "
                             "o servidor pode ter zerado o que já tinha sido lido.\nAvise quem cuida do cadastro.")
                self._msg(aviso_txt.replace("\n", "  "), False)
                som_erro()
                self._identificar_produto(l)
                if self._ativa.is_set():
                    self.atualizar_produtos()
                aviso(self, aviso_txt)
                return
            # Código de barras recusado ("não localizado"). Ordem segura (pedido do usuário, 18/11/2026,
            # vale para TODOS os produtos — o cadastro de códigos da WMC tem vários erros):
            #   1) código na descrição de um produto do pedido -> lança pelo código do produto
            #   2) pesquisa no cadastro (2 formatos) -> produto do pedido -> lança pelo código do produto
            #   3) outro formato do código de barras (0 a mais/a menos, sem o último dígito)
            #   4) não é do pedido -> "Tirar do volume"
            # O formato alternativo fica por último: nos óculos ele deu "fator de conversão" e ZEROU a qtde.
            original = getattr(l, "codigo_original", "") or l.codbarras
            if l.qtde > 0 and l.codbarras and "localizad" in motivo and self._ativa.is_set():
                p_ped = self._produto_do_pedido_por_barras(original)
                if p_ped:
                    self._msg(f"{original}: código de barras não reconhecido pela WMC · "
                              f"lançado pelo código do produto {p_ped.get('codproduto')}", None)
                    self._enviar_produto(str(p_ped.get("codproduto", "")), l.qtde,
                                         {"codigo_original": original, "via_produto": True})
                    return
                if not getattr(l, "via_produto", False) and not getattr(l, "pesquisado", False):
                    self._pesquisar_e_lancar(l, original)   # passos 2, 3 e 4
                    return
            self._recusada(l)
        if self._ativa.is_set():
            self._atualizar_pedido(ped)

    def _recusada(self, l: Leitura):
        """Leitura recusada de vez: som de erro e, se for entrada, vai para "Tirar do volume"."""
        self._msg(f"Código lido: {getattr(l, 'codigo_original', '') or l.codbarras or l.codproduto}  ·  "
                  f"{l.resultadoconf or 'Erro'}", False)
        som_erro()
        if l.qtde > 0:   # o servidor recusou: o produto bipado não entra no pedido -> tirar do volume
            cod = (getattr(l, "codigo_original", "") or l.codbarras or l.codproduto).strip()
            f_ = self._fora.setdefault(cod, {"_fora": True, "codigo": cod, "produto": "", "vezes": 0,
                                             "motivo": l.resultadoconf})
            f_["vezes"] += 1
            self._preencher_produtos()
        self._identificar_produto(l)

    def _pesquisar_e_lancar(self, l: Leitura, original: str):
        l.pesquisado = True
        no_pedido = {str(p.get("codproduto", "")).strip().upper(): p for p in self._todos_produtos()}
        codigos = [original] + [c for c in (_codigo_alternativo(original),) if c]
        api = WMCApi(self.config)
        self._msg(f"{original}: não reconhecido · procurando no cadastro…")

        def buscar():
            achados: dict[str, dict] = {}
            for c in codigos:
                for it in api.localizar_produtos(c):
                    cp = str(it.get("codproduto", "")).strip().upper()
                    if cp:
                        achados[cp] = it
            return achados

        def ok(achados: dict):
            if not self._ativa.is_set():
                return
            do_pedido = [cp for cp in achados if cp in no_pedido]
            if len(do_pedido) == 1:
                cp = do_pedido[0]
                self._msg(f"{original}: achado no cadastro · lançado pelo código do produto {cp}", None)
                self._enviar_produto(str(no_pedido[cp].get("codproduto", cp)), l.qtde,
                                     {"codigo_original": original, "via_produto": True,
                                      "produto_info": f"{cp} - {no_pedido[cp].get('descricao', '')}"})
                return
            # passo 3: outro formato do código de barras (uma vez só)
            alt = _codigo_alternativo(original) if not getattr(l, "codigo_original", "") else ""
            if alt and alt != l.codbarras:
                alvo = self.pedidos or [self.pedido]
                nova = self._nova_leitura(alt, "", l.qtde, pedido=alvo[0])
                nova.fila_pedidos = list(alvo[1:])
                nova.codigo_original = original
                nova.pesquisado = True
                self._msg(f"{original} não localizado · tentando {alt}…")
                self._enviar(nova)
                return
            self._recusada(l)
            self.atualizar_produtos()

        def falha(_m):
            if self._ativa.is_set():
                self._recusada(l)
                self.atualizar_produtos()

        rodar(buscar, ok, falha)

    def _produto_do_pedido_por_barras(self, codigo: str) -> dict | None:
        """Produto da lista do pedido cujo código de barras (no fim da descrição) é o lido, aceitando
        as diferenças de cadastro vistas: 0 na frente e falta do último dígito (verificador)."""
        cod = (codigo or "").strip()
        if not cod.isdigit() or len(cod) < 8:
            return None
        achados = [p for p in self._todos_produtos()
                   if any(_barras_iguais(cod, n) for n in re.findall(r"\d{8,14}", str(p.get("descricao", ""))))]
        return achados[0] if len(achados) == 1 else None   # só se for um único produto, sem dúvida

    def _identificar_produto(self, l: Leitura):
        """Leitura com erro: tenta mostrar qual produto é (na lista do pedido ou na busca de produtos)."""
        codigo = (l.codbarras or l.codproduto).strip()
        if not codigo:
            return
        cu = codigo.upper()
        for p in self._todos_produtos():   # o código de barras costuma vir no fim da descrição
            if str(p.get("codproduto", "")).upper() == cu or cu in str(p.get("descricao", "")).upper():
                self._mostrar_produto_erro(l, f"{p.get('codproduto', '')} - {p.get('descricao', '')}")
                return
        api = WMCApi(self.config)

        def ok(itens):
            if itens:
                p = itens[0]
                self._mostrar_produto_erro(l, f"{p.get('codproduto', '')} - {p.get('produto', '')}"
                                              + ("  (fora deste pedido)" if l.codbarras else ""))
            else:
                self._mostrar_produto_erro(l, "Produto não identificado")

        rodar(lambda: api.localizar_produtos(codigo), ok,
              lambda _m: self._mostrar_produto_erro(l, "Produto não identificado"))

    def _mostrar_produto_erro(self, l: Leitura, produto: str):
        l.produto_info = produto
        f_ = getattr(self, "_fora", {}).get(
            (getattr(l, "codigo_original", "") or l.codbarras or l.codproduto).strip())
        if f_ is not None and not f_.get("produto"):
            f_["produto"] = produto
            self._preencher_produtos()
        if self.leituras and self.leituras[-1] is l:
            self._mostrar_ultima(l)
            self._msg(f"Código lido: {getattr(l, 'codigo_original', '') or l.codbarras or l.codproduto}  ·  {produto}  ·  "
                      f"{l.resultadoconf or 'Erro'}", False)

    def _pintar_leitura(self, l: Leitura):
        it = self._itens_leitura.get(l.idleitura)
        if not it:
            return
        if getattr(l, "via_produto", False):
            rotulo = f"Código de Barras: {l.codigo_original} → Produto {l.codproduto}"
        else:
            rotulo = f"Código de Barras: {l.codbarras}" if l.codbarras else f"Código do Produto: {l.codproduto}"
        it.setText(f"{rotulo}    Quantidade: {fmt_qtde(l.qtde)}\n{l.resultadoconf}")
        if self.leituras and self.leituras[-1] is l:
            self._mostrar_ultima(l)

    def _mostrar_ultima(self, l: Leitura | None, passou: bool = False):
        """Cartão 'Última leitura': código lido, produto, quantidade e situação (cor do cartão)."""
        if l is None:
            self.lb_ult_cod.setText("—")
            self.lb_ult_desc.setText("Nenhuma leitura ainda")
            self.lb_ult_qtde.setText("")
            self.lb_ult_estado.setText("")
            estado = ""
        else:
            if getattr(l, "via_produto", False):
                self.lb_ult_cod.setText(f"{l.codigo_original}  →  {l.codproduto}")
            else:
                self.lb_ult_cod.setText(l.codbarras or l.codproduto)
            info = getattr(l, "produto_info", "")
            self.lb_ult_desc.setText("\n".join(x for x in (info, l.resultadoconf or "Enviando…") if x))
            self.lb_ult_qtde.setText(fmt_qtde(l.qtde))
            if passou:
                estado, txt = "erro", "▲ Passou"
            elif l.enviado == "C" and l.processado == "C":
                estado, txt = "ok", "✔ Lida"
            elif l.enviado == "E" or l.processado == "E":
                estado, txt = "erro", "✖ Erro"
            else:
                estado, txt = "enviando", "… Enviando"
            self.lb_ult_estado.setText(txt)
        self.card_ult.setProperty("estado", estado)
        self.card_ult.style().unpolish(self.card_ult)
        self.card_ult.style().polish(self.card_ult)

    def _pintar_legendas(self):
        for lb, chave in self._lb_legendas:
            lb.setStyleSheet(f"background:{E.cor(chave)}; color:{E.cor('linha_tx')}; padding:1px 8px;"
                             "border-radius:8px; font-weight:bold")

    def aplicar_tema(self):
        """Repinta o que tem cor própria depois de trocar claro/escuro."""
        self._pintar_legendas()
        self._preencher_produtos()
        if self.leituras:
            self._mostrar_ultima(self.leituras[-1])

    # ------------------------------------------------------------- estorno
    def _menu_produto(self, lista, pos, it=None):
        it = it or lista.itemAt(pos)
        if not it:
            return
        p = it.data(Qt.UserRole)
        if not p:
            return
        menu = QMenu(self)
        onde = lista.viewport().mapToGlobal(pos) if pos is not None else self.cursor().pos()
        if p.get("_fora"):   # leitura recusada: só precisa tirar o produto da caixa
            tirei = menu.addAction(f"✔  Já tirei do volume ({p.get('codigo')})")
            if menu.exec(onde) is tirei:
                self._fora.pop(p.get("codigo"), None)
                self._preencher_produtos()
                self._msg(f"{p.get('codigo')} retirado do volume", True)
            return
        exc = _excesso(p)
        tirar = menu.addAction(f"▲  Tirar o excesso ({fmt_qtde(exc)})") if exc > 0 else None
        acao = menu.addAction("🗑  Apagar Leitura")
        escolha = menu.exec(onde)
        cod = str(p.get("codproduto", ""))
        if tirar is not None and escolha is tirar:
            # O servidor WMC IGNORA a quantidade do estorno e zera o produto (visto no log em 18/11/2026:
            # lida 8, estorno -1 -> 0; lida 20, estorno -13 -> 0). Então: mostra quanto tirar, e depois de
            # confirmado zera (estorno de tudo) e lança de novo a quantidade do pedido.
            if not self._aviso_tirar_excesso(p, exc):
                return
            lida = float(p.get("qtdelida") or 0)
            estorno = self._nova_leitura("", cod, -lida, tipo=0, pedido=self.pedido)
            estorno.repor = float(p.get("qtde") or 0)
            self._enviar(estorno)
        elif escolha is acao and float(p.get("qtdelida") or 0) > 0:
            q = float(p.get("qtdelida") or 0)
            self._enviar(self._nova_leitura("", cod, -q, tipo=0, pedido=self.pedido))

    def _aviso_tirar_excesso(self, p: dict, exc: float) -> bool:
        """Anti erro de bipagem: mostra em destaque quanto tirar do volume. Só segue se a pessoa
        clicar em "Já tirei" (o botão padrão é Cancelar, para um Enter/leitura sem querer não confirmar)."""
        cod = str(p.get("codproduto", ""))
        desc = str(p.get("descricao", ""))
        ped, lida = float(p.get("qtde") or 0), float(p.get("qtdelida") or 0)
        cor = E.cor("erro_tx")
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Tirar o excesso")
        caixa.setIcon(QMessageBox.Warning)
        caixa.setTextFormat(Qt.RichText)
        caixa.setText(
            f"<div style='font-size:13pt'>{cod} - {desc}</div>"
            f"<div style='font-size:30pt; font-weight:bold; color:{cor}; margin:10px 0'>"
            f"TIRE {fmt_qtde(exc)} DO VOLUME</div>"
            f"<div style='font-size:12pt'>Pedido: <b>{fmt_qtde(ped)}</b> &nbsp;·&nbsp; "
            f"Lido: <b>{fmt_qtde(lida)}</b> &nbsp;·&nbsp; Deve ficar: <b>{fmt_qtde(ped)}</b></div>"
            "<div style='font-size:11pt; margin-top:8px'>Tire do volume e depois clique em "
            "<b>Já tirei</b>.</div>")
        ja = caixa.addButton(f"Já tirei {fmt_qtde(exc)}", QMessageBox.AcceptRole)
        cancelar = caixa.addButton("Cancelar", QMessageBox.RejectRole)
        caixa.setDefaultButton(cancelar)
        caixa.setEscapeButton(cancelar)
        caixa.exec()
        return caixa.clickedButton() is ja

    # ------------------------------------------------------------- produtos
    def atualizar_produtos(self):
        for ped in self.pedidos or [self.pedido]:
            self._atualizar_pedido(ped)

    def _atualizar_pedido(self, pedido: Pedido):
        api = WMCApi(self.config)
        ordem = self.ordenar.currentData()
        t_req = time.monotonic()

        def falha(m: str):
            self._msg(m, False)
            if self._sons_pendentes.get(pedido.nro, 0) > 0:   # sem lista nova: fica o acerto do servidor
                self._sons_pendentes[pedido.nro] = 0
                som_ok(self.config)

        rodar(lambda: api.localizar_ped_prods(pedido, False, False, ordem),
              lambda itens: self._receber_produtos(itens, pedido, t_req), falha)

    def _receber_produtos(self, itens, pedido: Pedido | None = None, t_req: float = 0.0):
        pedido = pedido or self.pedido
        if pedido not in self.pedidos and self.pedidos:
            return   # resposta de uma conferência que já foi fechada
        if t_req and t_req < self._t_lista.get(pedido.nro, 0.0):
            return   # chegou fora de ordem: já existe lista mais nova
        self._t_lista[pedido.nro] = t_req
        self.prods[pedido.nro] = itens
        varios = len(self.pedidos) > 1
        if varios:
            self._aprender_barras(pedido, itens, t_req)
        if pedido is self.pedido:
            self.produtos = itens
            self._preencher_produtos()
        if varios:
            self._rotulos_abas()
        movidos = self._passar_excesso(pedido, itens) if varios else set()
        # Som da leitura confirmada: erro se algum produto passou (ou passou mais) da quantidade.
        novos = {str(p.get("codproduto", "")): _excesso(p) for p in itens}
        antes = self._excessos.get(pedido.nro)
        self._excessos[pedido.nro] = novos
        if self._sons_pendentes.get(pedido.nro, 0) <= 0:
            return
        self._sons_pendentes[pedido.nro] = 0
        passou = [p for p in itens if antes is not None
                  and str(p.get("codproduto", "")).strip().upper() not in movidos
                  and novos[str(p.get("codproduto", ""))] > antes.get(str(p.get("codproduto", "")), 0) + 1e-9]
        if passou:
            p = passou[0]
            som_erro()
            self._msg(f"▲ PASSOU: {p.get('codproduto', '')} - {p.get('descricao', '')}   ·   "
                      f"Pedido {fmt_qtde(p.get('qtde') or 0)}  ·  Lida {fmt_qtde(p.get('qtdelida') or 0)}", False)
            l = getattr(self, "_ultima_ok", None)
            if l is not None and self.leituras and self.leituras[-1] is l:
                l.produto_info = "▲ Passou da quantidade do pedido"
                self._mostrar_ultima(l, passou=True)
        else:
            som_ok(self.config)

    def _aprender_barras(self, pedido: Pedido, itens: list[dict], t_req: float):
        """Código de barras desconhecido que entrou neste pedido: descobre o produto pela lista (o único
        cuja quantidade lida subiu) e guarda, para os próximos bipes irem direto ao pedido certo."""
        atual = {str(p.get("codproduto", "")).strip().upper(): float(p.get("qtdelida") or 0) for p in itens}
        ant = self._lida_ant.get(pedido.nro)
        self._lida_ant[pedido.nro] = atual
        if ant is None:
            return
        subiu = [c for c, q in atual.items() if q > ant.get(c, 0) + 1e-9]
        novas = [l for l in self.leituras if l.nrolote == pedido.nroloteconf and l.codbarras and not l.codproduto
                 and l.processado == "C" and getattr(l, "t_ok", None) is not None and l.t_ok < t_req
                 and not getattr(l, "aprendida", False)]
        for l in novas:
            l.aprendida = True
        if len(subiu) == 1 and novas and len({l.codbarras for l in novas}) == 1:
            self._aprendidos[novas[0].codbarras] = subiu[0]
            for l in novas:
                l.codproduto = subiu[0]   # passa a contar como pendente/recebida deste produto

    def _passar_excesso(self, pedido: Pedido, itens: list[dict]) -> set[str]:
        """Vários pedidos: produto que PASSOU neste pedido enquanto outro pedido ainda precisa dele é
        levado para o outro (zera, relança a quantidade deste e manda o resto ao próximo). Acontece quando
        o código de barras ainda não era conhecido. Devolve os produtos movidos (não dão som de erro)."""
        self._movendo = {c for c in self._movendo if any(abs(self._pendente(o, c)) > 1e-9 for o in self.pedidos)}
        movidos = set()
        for p in itens:
            exc = _excesso(p)
            cu = str(p.get("codproduto", "")).strip().upper()
            if exc <= 1e-9 or cu in self._movendo or abs(self._pendente(pedido, cu)) > 1e-9:
                continue
            precisa = sum(max(0.0, self._falta(o, cu)) for o in self.pedidos if o is not pedido)
            if precisa <= 1e-9:
                continue
            mover = min(exc, precisa)
            lida = float(p.get("qtdelida") or 0)
            self._movendo.add(cu)
            movidos.add(cu)
            estorno = self._nova_leitura("", str(p.get("codproduto", "")), -lida, tipo=0, pedido=pedido)
            estorno.repor = lida - mover
            estorno.mover = mover
            self._enviar(estorno)
        return movidos

    def _preencher_produtos(self):
        filtro = self.pesquisa.text().strip().upper()
        self.lista_produtos.clear()
        self.lista_certos.clear()
        self.lista_passou.clear()
        cont = {COR_SEM_LEITURA: 0, COR_CERTO: 0, COR_FALTA: 0, COR_PASSOU: 0}
        for i, p in enumerate(self.produtos):
            cor = _cor_qtde(p)
            cont[cor] += 1
            if filtro and not (str(p.get("codproduto", "")).upper() == filtro
                               or filtro in str(p.get("descricao", "")).upper()):
                continue
            # certos e passados vão para os painéis do lado; a principal fica só com o que falta.
            # O servidor manda o produto da última leitura na 1ª posição: ele ganha borda.
            lista = {COR_CERTO: self.lista_certos, COR_PASSOU: self.lista_passou}.get(cor, self.lista_produtos)
            _adicionar_linha(lista, p, destaque=(i == 0 and float(p.get("qtdelida") or 0) > 0),
                             compacto=lista is not self.lista_produtos)
        # leituras recusadas (produto fora do pedido): no topo do "Tirar do volume"
        fora = list(getattr(self, "_fora", {}).values())
        for k, f_ in enumerate(fora):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, f_)
            self.lista_passou.insertItem(k, it)
            w = _linha_produto(f_, compacto=True)
            from PySide6.QtCore import QSize
            it.setSizeHint(QSize(1, w.sizeHint().height()))
            self.lista_passou.setItemWidget(it, w)
        self.lb_rot_pend.setText(
            f"PRODUTOS A CONFERIR · {cont[COR_SEM_LEITURA] + cont[COR_FALTA]}")
        self.lb_rot_certos.setText(f"PRODUTOS CERTOS · {cont[COR_CERTO]}")
        self.lb_rot_passou.setText(f"TIRAR DO VOLUME · {cont[COR_PASSOU] + len(fora)}"
                                   "   (duplo clique = resolver)")
        self.lb_totais.setText(
            f"Produtos: {len(self.produtos)}   |   Certos: {cont[COR_CERTO]}   |   "
            f"Falta: {cont[COR_FALTA]}   |   Passou: {cont[COR_PASSOU]}   |   "
            f"Fora do pedido: {len(fora)}   |   Não conferidos: {cont[COR_SEM_LEITURA]}")

    # ------------------------------------------------------------- finalizar
    def continuar(self):
        pedidos = self.pedidos or [self.pedido]
        varios = len(pedidos) > 1
        todos = []
        for ped in pedidos:
            for p in self.prods.get(ped.nro, []):
                if varios:   # no resumo, cada produto diz de qual pedido é
                    p = dict(p, descricao=f"[Pedido {ped.nro}]  {p.get('descricao', '')}")
                todos.append(p)
        if not self.leituras and not any(float(p.get("qtdelida") or 0) > 0 for p in todos):
            aviso(self, "Nenhuma leitura foi efetuada")
            return
        if any(l.enviado == "N" or l.processado == "N" for l in self.leituras):
            aviso(self, "Verifique as leituras que não foram enviadas")
            return
        if not DialogoResumo(todos, list(getattr(self, "_fora", {}).values()), self).exec():
            return   # voltou para corrigir
        api = WMCApi(self.config)
        self.btn_continuar.setEnabled(False)
        self._msg("Processando conferência…")

        def tarefa():
            r = Retorno(False, "")
            for ped in pedidos:
                r = api.processar_conferencia(ped)
                if r.cod != 1:
                    return ped, r
            return None, r

        def fim(res):
            ped, r = res
            self.btn_continuar.setEnabled(True)
            if ped is None:
                self._msg("")
                self.resultado.emit(self.ordenar.currentData())
            else:
                self._msg((f"Pedido {ped.nro}: " if varios else "") + (r.msg or "Servidor não respondeu"), False)

        def erro(m):
            self.btn_continuar.setEnabled(True)
            self._msg(m, False)

        rodar(tarefa, fim, erro)


# =====================================================================  Resultado
class TelaResultado(QWidget):
    voltar = Signal()     # volta para a leitura
    finalizada = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.pedido = Pedido()
        self.pedidos: list[Pedido] = []
        self._sit: dict[int, str] = {}
        self.ordem = "D"
        self._ativa = False
        self.lb_nro = QLabel()
        self.lb_conf = QLabel()
        self.lb_sit = negrito("Situação: Atualizando")
        faixa = QFrame(); faixa.setFixedHeight(4); faixa.setStyleSheet("background:#009688")
        self.lista = QListWidget()
        btn_voltar = QPushButton("Voltar  (Esc)")
        self.btn_continuar = botao_grande("Continuar  (Enter)")

        lay = QVBoxLayout(self)
        lay.addWidget(titulo("Resultado Conferência"))
        lay.addWidget(negrito("Dados da Conferência"))
        lay.addWidget(self.lb_nro)
        lay.addWidget(self.lb_conf)
        self.lb_tempo = negrito("")          # início e tempo da conferência (só pedidos)
        self.lb_tempo.hide()
        self._inicio = None
        self._timer_tempo = QTimer(self)
        self._timer_tempo.timeout.connect(self._atualizar_tempo)
        lay.addWidget(self.lb_tempo)
        lay.addWidget(self.lb_sit)
        lay.addWidget(faixa)
        lay.addWidget(self.lista, 1)
        linha = QHBoxLayout(); linha.addWidget(btn_voltar); linha.addWidget(self.btn_continuar, 1)
        lay.addLayout(linha)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._consultar_situacao)
        btn_voltar.clicked.connect(self._voltar)
        self.btn_continuar.clicked.connect(self._finalizar)
        # Enter = Continuar, Esc = Voltar (pedido do usuário, 18/11/2026)
        for tecla, acao in (("Return", self._finalizar), ("Enter", self._finalizar),
                            ("Escape", self._voltar)):
            sc = QShortcut(QKeySequence(tecla), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(acao)
        self._finalizando = False

    def abrir(self, pedidos, ordem: str):
        if isinstance(pedidos, Pedido):
            pedidos = [pedidos]
        self.pedidos = list(pedidos)
        pedido = self.pedidos[0]
        self.pedido, self.ordem = pedido, ordem
        self._ativa = True
        self._finalizando = False
        self._sit: dict[int, str] = {}
        # foco nesta tela para o Enter/Esc funcionarem (depois de ela aparecer na pilha)
        QTimer.singleShot(0, self.btn_continuar.setFocus)
        varios = len(self.pedidos) > 1
        rot = "Nº Pedidos" if varios else ROTULO_NRO.get(pedido.tipo, "Nº")
        self.lb_nro.setText(f"{rot}: " + " + ".join(str(p.nro) for p in self.pedidos))
        self.lb_conf.setText("Nº Conferência: " + " + ".join(str(p.nroloteconf) for p in self.pedidos))
        self.lb_sit.setText("Situação: Atualizando")
        inicios = [getattr(p, "inicio", None) for p in self.pedidos]
        self._inicio = min(inicios) if all(inicios) else None
        self.lb_tempo.setVisible(self._inicio is not None)
        self._atualizar_tempo()
        if self._inicio is not None:
            self._timer_tempo.start(1000)
        self.lista.clear()
        self._itens = []
        self._consultar_situacao()
        api = WMCApi(self.config)
        pedidos = list(self.pedidos)
        rodar(lambda: [(p, api.localizar_ped_prods(p, True, True, ordem)) for p in pedidos], self._mostrar,
              lambda m: self.lb_sit.setText(f"Situação: {m}"))

    def recarregar(self):
        pass

    def _consultar_situacao(self):
        if not self._ativa:
            return
        api = WMCApi(self.config)
        faltam = [p for p in self.pedidos if p.nro not in self._sit]

        def tarefa():
            return [(p, api.verificar_situacao_conf(p)) for p in faltam]

        def fim(res):
            if not self._ativa:
                return
            for p, r in res:
                if r.cod == 0:   # ainda processando: consulta de novo em 1 s
                    continue
                if r.cod == 1:
                    self._sit[p.nro] = {"F": "Conferido", "P": "Parcial",
                                        "A": "Não Conferido"}.get(r.msg.strip(), "Atualizando")
                else:
                    self._sit[p.nro] = r.msg or "Servidor não respondeu"
            if len(self.pedidos) == 1:
                txt = self._sit.get(self.pedido.nro, "Atualizando")
            else:
                txt = "  ·  ".join(f"{p.nro} {self._sit.get(p.nro, 'Atualizando')}" for p in self.pedidos)
            self.lb_sit.setText(f"Situação: {txt}")
            if any(p.nro not in self._sit for p in self.pedidos):
                self.timer.start(1000)

        rodar(tarefa, fim, lambda m: self._ativa and self.timer.start(1000))

    def aplicar_tema(self):
        self._mostrar(getattr(self, "_itens", []))

    def _mostrar(self, grupos):
        """grupos: [(Pedido, itens), ...] — um bloco por pedido quando são vários."""
        self._itens = grupos
        self.lista.clear()
        for ped, itens in grupos:
            if len(grupos) > 1:
                cab = QListWidgetItem(f"PEDIDO {ped.nro}")
                cab.setForeground(QBrush(QColor(E.cor("tx"))))
                f = cab.font(); f.setBold(True); f.setPointSize(13); cab.setFont(f)
                cab.setFlags(Qt.NoItemFlags)
                self.lista.addItem(cab)
            self._mostrar_itens(itens)

    def _mostrar_itens(self, itens):
        conferidos = sum(1 for p in itens if str(p.get("conferido")) == "T")
        divergentes = len(itens) - conferidos
        anterior = None
        for p in itens:
            conf = str(p.get("conferido")) == "T"
            if conf != anterior:
                sep = QListWidgetItem(f"Conferidos - {conferidos}" if conf else f"Divergentes - {divergentes}")
                sep.setBackground(QBrush(QColor(E.cor("sf3"))))
                sep.setForeground(QBrush(QColor(E.cor("ok_tx" if conf else "erro_tx"))))
                f = sep.font(); f.setBold(True); sep.setFont(f)
                sep.setFlags(Qt.NoItemFlags)
                self.lista.addItem(sep)
                anterior = conf
            self.lista.addItem(_item_produto(p, prefixo="✔  " if conf else "✖  "))

    def _atualizar_tempo(self):
        if self._inicio is not None:
            e_hoje = self._inicio.date() == hoje()
            self.lb_tempo.setText(
                f"Início: {self._inicio.strftime('%H:%M' if e_hoje else '%d/%m %H:%M')}   ·   "
                f"Tempo de conferência: {fmt_duracao((agora() - self._inicio).total_seconds())}")

    def _parar(self):
        self._ativa = False
        self.timer.stop()
        self._timer_tempo.stop()

    def _voltar(self):
        if self._finalizando:
            return
        self._parar()
        self.voltar.emit()

    def _finalizar(self):
        if self._finalizando:
            return
        # Enter = Sim, Esc = Não (só nesta pergunta; o confirmar() geral não tem padrão)
        caixa = QMessageBox(QMessageBox.Question, "Confirmação",
                            f"Deseja finalizar a conferência? \n{self.lb_sit.text()}", parent=self)
        sim = caixa.addButton("Sim  (Enter)", QMessageBox.YesRole)
        nao = caixa.addButton("Não  (Esc)", QMessageBox.NoRole)
        caixa.setDefaultButton(sim)
        caixa.setEscapeButton(nao)
        caixa.exec()
        if caixa.clickedButton() is not sim:
            self.btn_continuar.setFocus()
            return
        self._finalizando = True
        self._atualizar_tempo()        # congela o tempo total na tela
        self._parar()
        if self._inicio is not None:
            # aba "Meu Dia" (histórico deste PC, reserva quando não há acesso ao banco)
            grupos = dict((p.nro, it) for p, it in (getattr(self, "_itens", []) or []))
            cliente = getattr(self.pedido, "nome_cliente", "")
            for ped in self.pedidos:
                esquecer_inicio(ped.nroloteconf)
                itens = grupos.get(ped.nro, [])
                produtividade.registrar(
                    self.config.usuario, ped.nro, ped.tipo, ped.nroloteconf,
                    getattr(ped, "inicio", None) or self._inicio, agora(), self._sit.get(ped.nro, ""),
                    cliente, len(itens), sum(float(p.get("qtdelida") or 0) for p in itens))
        api = WMCApi(self.config)
        lotes = [p.nroloteconf for p in self.pedidos]
        rodar(lambda: [api.processar_conferindo("F", n) for n in lotes], lambda _r: None)
        self.config.nrolote = self.pedido.nroloteconf
        self.config.salvar()
        # Etiqueta própria da Freedom: uma por volume (Nº do pedido + Volume X / N). Vários pedidos:
        # uma etiqueta só, com os outros números em "Pedidos que vão junto" (pedido do usuário, 02/12/2026)
        from .etiqueta_pedido import DialogoEtiquetas
        DialogoEtiquetas(self.config, ROTULO_NRO.get(self.pedido.tipo, "Nº Pedido"),
                         self.pedido.nro, self, tipo=self.pedido.tipo,
                         finalizada_em=agora(), juntos=[str(p.nro) for p in self.pedidos[1:]]).exec()
        self.finalizada.emit()
