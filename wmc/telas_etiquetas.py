"""Aba Etiquetas (fora da conferência): etiquetas feitas recentemente + fazer uma nova.

- Lista o histórico (etiquetas impressas ou salvas em PDF, da conferência ou avulsas).
- "Imprimir de novo": abre a mesma etiqueta (cliente e Cidade/UF continuam travados se vieram da conferência).
- "Nova etiqueta": digita o Nº do pedido; cliente e Cidade/UF são buscados no servidor.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .config import Config
from .etiqueta_pedido import DialogoEtiquetas, carregar_historico
from .ui_base import aviso, card, primario, rotulo, titulo

COLUNAS = ["Feita em", "Pedido", "Cliente", "Cidade / UF", "Volumes", "Origem"]


class TelaEtiquetas(QWidget):
    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self._hist: list[dict] = []

        # ---- nova etiqueta
        self.nro = QLineEdit()
        self.nro.setPlaceholderText("Nº do pedido")
        self.nro.setValidator(QIntValidator(1, 2_000_000_000, self))
        self.nro.setMinimumHeight(40)
        f = self.nro.font(); f.setPointSize(13); self.nro.setFont(f)
        b_nova = primario(QPushButton("Nova etiqueta  (Enter)"))
        b_nova.setMinimumHeight(40)
        cn, ln = card()
        ln.addWidget(rotulo("Nova etiqueta"))
        l1 = QHBoxLayout(); l1.addWidget(self.nro, 1); l1.addWidget(b_nova)
        ln.addLayout(l1)

        # ---- feitas recentemente
        self.filtro = QLineEdit()
        self.filtro.setPlaceholderText("Pesquisar pedido, cliente ou cidade")
        self.filtro.setClearButtonEnabled(True)
        self.filtro.setMinimumWidth(280)
        self.tabela = QTableWidget(0, len(COLUNAS))
        self.tabela.setHorizontalHeaderLabels(COLUNAS)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tabela.setAlternatingRowColors(True)
        cab = self.tabela.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.ResizeToContents)
        cab.setSectionResizeMode(3, QHeaderView.Stretch)
        self.lb_vazio = QLabel("Nenhuma etiqueta feita ainda.")
        self.lb_vazio.setObjectName("texto2")
        self.lb_vazio.setAlignment(Qt.AlignCenter)
        b_de_novo = primario(QPushButton("Imprimir de novo"))
        b_de_novo.setMinimumHeight(40)

        cr, lr = card()
        topo = QHBoxLayout()
        topo.addWidget(rotulo("Feitas recentemente")); topo.addStretch(); topo.addWidget(self.filtro)
        lr.addLayout(topo)
        lr.addWidget(self.tabela, 1)
        lr.addWidget(self.lb_vazio)
        lb = QHBoxLayout()
        dica = QLabel("Duplo clique ou Enter na lista = imprimir de novo")
        dica.setObjectName("atalhos")
        lb.addWidget(dica); lb.addStretch(); lb.addWidget(b_de_novo)
        lr.addLayout(lb)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 8)
        lay.setSpacing(8)
        lay.addWidget(titulo("Etiquetas"))
        lay.addWidget(cn)
        lay.addWidget(cr, 1)

        b_nova.clicked.connect(self._nova)
        self.nro.returnPressed.connect(self._nova)
        b_de_novo.clicked.connect(self._de_novo)
        self.tabela.itemDoubleClicked.connect(lambda _it: self._de_novo())
        for tecla in ("Return", "Enter"):
            sc = QShortcut(QKeySequence(tecla), self.tabela)
            sc.setContext(Qt.WidgetShortcut)
            sc.activated.connect(self._de_novo)
        self.filtro.textChanged.connect(lambda _t: self._preencher())

    # ---- dados
    def recarregar(self):
        self._hist = carregar_historico()
        self._preencher()
        self.nro.setFocus()

    def _preencher(self):
        termo = self.filtro.text().strip().upper()
        self.tabela.setRowCount(0)
        for item in self._hist:
            valores = [str(item.get("feita_em", "")), str(item.get("nro", "")),
                       str(item.get("cliente", "")), str(item.get("destino", "")),
                       str(item.get("volumes", "")),
                       str(item.get("origem", "")) + (" · PDF" if item.get("acao") == "PDF" else "")]
            if termo and not any(termo in v.upper() for v in valores[1:4]):
                continue
            r = self.tabela.rowCount()
            self.tabela.insertRow(r)
            for c, v in enumerate(valores):
                cel = QTableWidgetItem(v)
                if c in (1, 4):
                    cel.setTextAlignment(Qt.AlignCenter)
                if c == 0:
                    cel.setData(Qt.UserRole, item)
                self.tabela.setItem(r, c, cel)
        vazio = self.tabela.rowCount() == 0
        self.lb_vazio.setText("Nada encontrado." if self._hist else "Nenhuma etiqueta feita ainda.")
        self.lb_vazio.setVisible(vazio)
        if not vazio:
            self.tabela.selectRow(0)

    # ---- ações
    def _nova(self):
        texto = self.nro.text().strip()
        if not texto:
            self.nro.setFocus()
            return
        DialogoEtiquetas(self.config, "Nº Pedido", int(texto), self, tipo=1,
                         travar=False, origem="Avulsa").exec()
        self.nro.clear()
        self.recarregar()

    def _de_novo(self):
        linha = self.tabela.currentRow()
        if linha < 0:
            aviso(self, "Escolha uma etiqueta da lista.")
            return
        item = self.tabela.item(linha, 0).data(Qt.UserRole) or {}
        try:
            nro = int(item.get("nro"))
        except (TypeError, ValueError):
            aviso(self, "Etiqueta sem número de pedido.")
            return
        DialogoEtiquetas(self.config, item.get("rotulo") or "Nº Pedido", nro, self,
                         tipo=int(item.get("tipo") or 1), travar=bool(item.get("travar", False)),
                         inicial=item, origem="Reimpressão").exec()
        self.recarregar()
