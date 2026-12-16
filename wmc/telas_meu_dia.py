"""Aba "Meu Dia": o próprio conferente vê quantos pedidos conferiu, quanto tempo cada um levou e
quanto tempo passou bipando no dia (pedido do usuário, 25/11/2026). Dados em produtividade.py.
Desde 02/12/2026 vem do BANCO do WMC (todas as conferências do login, de qualquer PC ou celular), só do
próprio conferente; sem o acesso ao banco configurado, usa o histórico deste PC."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDateEdit, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .api import ROTULO_NRO
from .config import Config
from .hora import hoje
from .produtividade import do_dia_melhor, resumo
from .telas_conferencia import fmt_duracao
from .ui_base import card, fmt_qtde, rodar, rotulo, titulo

COLUNAS = ["Pedido", "Cliente", "Início", "Fim", "Tempo", "Situação", "Unidades"]


def _hora(txt: str) -> str:
    try:
        return dt.datetime.fromisoformat(txt).strftime("%H:%M")
    except (TypeError, ValueError):
        return ""


def _tempo_longo(seg: float) -> str:
    """1h 05min / 12min 30s — mais fácil de ler nos cartões do que 1:05:00."""
    seg = max(0, int(seg))
    h, r = divmod(seg, 3600)
    m, s = divmod(r, 60)
    if h:
        return f"{h}h {m:02d}min"
    if m:
        return f"{m}min {s:02d}s"
    return f"{s}s"


class TelaMeuDia(QWidget):
    def __init__(self, config: Config):
        super().__init__()
        self.config = config

        self.data = QDateEdit()
        self.data.setCalendarPopup(True)
        self.data.setDisplayFormat("dd/MM/yyyy")
        self.data.setMinimumHeight(36)
        b_ant = QPushButton("◀"); b_ant.setToolTip("Dia anterior")
        b_prox = QPushButton("▶"); b_prox.setToolTip("Próximo dia")
        b_hoje = QPushButton("Hoje")
        b_atual = QPushButton("⟳ Atualizar"); b_atual.setToolTip("Buscar de novo")
        for b in (b_ant, b_prox, b_hoje, b_atual):
            b.setMinimumHeight(36); b.setCursor(Qt.PointingHandCursor)
        self.lb_quem = QLabel(); self.lb_quem.setObjectName("texto2")

        topo = QHBoxLayout()
        topo.addWidget(titulo("Meu Dia")); topo.addSpacing(12); topo.addWidget(self.lb_quem)
        topo.addStretch()
        topo.addWidget(b_ant); topo.addWidget(self.data); topo.addWidget(b_prox); topo.addWidget(b_hoje)
        topo.addWidget(b_atual)

        # ---- cartões de números
        self.v_pedidos = QLabel("0"); self.v_tempo = QLabel("—")
        self.v_media = QLabel("—"); self.v_faixa = QLabel("—")
        cartoes = QHBoxLayout(); cartoes.setSpacing(10)
        for rot, val, dica in (("Pedidos conferidos", self.v_pedidos, "finalizados no dia"),
                               ("Tempo bipando", self.v_tempo, "soma do tempo de todos os pedidos"),
                               ("Média por pedido", self.v_media, ""),
                               ("Mais rápido · mais demorado", self.v_faixa, "")):
            c, l = card()
            l.setContentsMargins(16, 12, 16, 12)
            val.setObjectName("enorme")
            l.addWidget(rotulo(rot)); l.addWidget(val)
            lb_d = QLabel(dica); lb_d.setObjectName("subtitulo")
            l.addWidget(lb_d)
            if val is self.v_media:
                self.lb_media_dica = lb_d
            cartoes.addWidget(c, 1)

        # ---- lista de pedidos do dia
        self.tabela = QTableWidget(0, len(COLUNAS))
        self.tabela.setHorizontalHeaderLabels(COLUNAS)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tabela.setAlternatingRowColors(True)
        cab = self.tabela.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.Stretch)
        self.lb_vazio = QLabel()
        self.lb_vazio.setObjectName("texto2")
        self.lb_vazio.setAlignment(Qt.AlignCenter)
        cl, ll = card()
        ll.addWidget(rotulo("Pedidos conferidos no dia"))
        ll.addWidget(self.tabela, 1)
        ll.addWidget(self.lb_vazio)
        obs = QLabel()
        obs.setObjectName("atalhos"); obs.setWordWrap(True)
        self.lb_obs = obs
        ll.addWidget(obs)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 8)
        lay.setSpacing(8)
        lay.addLayout(topo)
        lay.addLayout(cartoes)
        lay.addWidget(cl, 1)

        b_ant.clicked.connect(lambda: self.data.setDate(self.data.date().addDays(-1)))
        b_prox.clicked.connect(lambda: self.data.setDate(self.data.date().addDays(1)))
        b_hoje.clicked.connect(self._ir_hoje)
        b_atual.clicked.connect(self._preencher)
        self._pedido_seq = 0
        self.data.dateChanged.connect(lambda _d: self._preencher())

    def _ir_hoje(self):
        d = hoje()
        self.data.setDate(QDate(d.year, d.month, d.day))

    def recarregar(self):
        self.lb_quem.setText(f"Conferente: {self.config.usuario}")
        d = hoje()
        self.data.setMaximumDate(QDate(d.year, d.month, d.day))
        if self.data.date() != QDate(d.year, d.month, d.day):
            self._ir_hoje()          # dispara _preencher
        else:
            self._preencher()

    def _preencher(self):
        qd = self.data.date()
        dia = dt.date(qd.year(), qd.month(), qd.day())
        usuario = self.config.usuario
        self._pedido_seq += 1
        seq = self._pedido_seq
        self.lb_obs.setText("Buscando suas conferências…")

        def ok(res):
            if seq == self._pedido_seq:   # ignora respostas de uma busca antiga (trocou de dia)
                self._mostrar(dia, *res)

        rodar(lambda: do_dia_melhor(usuario, dia), ok, lambda m: self.lb_obs.setText(m))

    def _mostrar(self, dia: dt.date, itens: list[dict], origem: str, aviso_: str):
        if origem == "banco":
            obs = ("Dados do banco do WMC: todas as SUAS conferências (deste PC, de outros PCs e do celular). "
                   "Tempo = da abertura até a finalização; pedidos conferidos juntos contam o tempo uma vez só.")
        else:
            obs = ("Conta só conferências FINALIZADAS neste computador (acesso ao banco não configurado). "
                   "Tempo = da abertura do pedido até o “Sim” do finalizar.")
        self.lb_obs.setText((aviso_ + "  ·  " if aviso_ else "") + obs)
        r = resumo(itens)
        self.v_pedidos.setText(str(r["pedidos"]))
        self.v_tempo.setText(_tempo_longo(r["segundos"]) if itens else "—")
        self.v_media.setText(_tempo_longo(r["media"]) if itens else "—")
        self.lb_media_dica.setText(f"{fmt_qtde(r['unidades'])} unidades conferidas" if itens else "")
        self.v_faixa.setText(f"{_tempo_longo(r['mais_rapido'])} · {_tempo_longo(r['mais_lento'])}"
                             if itens else "—")

        self.tabela.setRowCount(0)
        for h in itens:
            tipo = int(h.get("tipo") or 1)
            nro = str(h.get("nro", ""))
            if tipo != 1:  # romaneio / lote de carga: deixa claro o que é
                nro = f"{nro} ({ROTULO_NRO.get(tipo, '').replace('Nº ', '')})"
            fim = "…" if h.get("andamento") else _hora(h.get("fim"))
            valores = [nro, str(h.get("cliente") or ""), _hora(h.get("inicio")), fim,
                       fmt_duracao(h.get("segundos") or 0), str(h.get("situacao") or ""),
                       fmt_qtde(h.get("unidades") or 0)]
            lin = self.tabela.rowCount()
            self.tabela.insertRow(lin)
            for c, v in enumerate(valores):
                cel = QTableWidgetItem(v)
                if c != 1:
                    cel.setTextAlignment(Qt.AlignCenter)
                self.tabela.setItem(lin, c, cel)
        vazio = not itens
        self.lb_vazio.setText("Nenhum pedido conferido " + ("hoje ainda." if dia == hoje() else "neste dia."))
        self.lb_vazio.setVisible(vazio)
        self.tabela.setVisible(not vazio)
