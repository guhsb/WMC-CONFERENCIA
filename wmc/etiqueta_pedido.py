"""Etiqueta própria da Freedom: uma por volume, com Nº do pedido e "Volume X / N".

Imprime em qualquer impressora instalada no Windows (térmica ou comum) via driver,
ou salva em PDF para conferir.
"""
from __future__ import annotations

import datetime as dt
import json
import os

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPageLayout, QPageSize, QPainter, QPen, QPixmap
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout,
)

from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QComboBox, QLineEdit, QListWidget

from .api import Pedido, WMCApi
from .config import PASTA_DADOS, Config
from .estilo import caminho_asset

ARQ_HISTORICO = os.path.join(PASTA_DADOS, "etiquetas.json")
MAX_HISTORICO = 300


def carregar_historico() -> list[dict]:
    """Etiquetas impressas/salvas, da mais nova para a mais antiga."""
    try:
        with open(ARQ_HISTORICO, encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, list) else []
    except (OSError, ValueError):
        return []


def registrar_historico(item: dict):
    hist = [item] + carregar_historico()
    try:
        os.makedirs(PASTA_DADOS, exist_ok=True)
        tmp = ARQ_HISTORICO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(hist[:MAX_HISTORICO], f, ensure_ascii=False, indent=1)
        os.replace(tmp, ARQ_HISTORICO)
    except OSError:
        pass   # histórico é só conveniência: não impede a impressão
from .ui_base import aviso, card, primario, rodar, rotulo, titulo
from .hora import agora, hoje


def _preparar(printer: QPrinter, config: Config):
    tam = QPageSize(QSizeF(config.etiquetaLarguraMm, config.etiquetaAlturaMm),
                    QPageSize.Millimeter, "Etiqueta", QPageSize.ExactMatch)
    orient = QPageLayout.Landscape if config.etiquetaLarguraMm > config.etiquetaAlturaMm \
        else QPageLayout.Portrait
    printer.setPageLayout(QPageLayout(tam, QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    printer.setFullPage(True)
    return orient


def desenhar(printer: QPrinter, rotulo_nro: str, nro: int, total: int, conferente: str,
             cliente: str = "", juntos: list[str] | None = None, data_hora: str = "",
             destino: str = ""):
    """Desenha 'total' etiquetas (uma por página), em preto e branco.
    juntos: números de outros pedidos que vão na mesma carga (ex.: ["12346", "12347"])."""
    # pedidos que vão junto: só os números ("+ 12346 · 12347"); quebra em 2 linhas se forem muitos
    nros = [str(j).strip() for j in (juntos or []) if str(j).strip()]
    if not nros:
        linhas = []
    elif len(nros) <= 4:
        linhas = ["+ " + "  ·  ".join(nros)]
    else:
        meio = (len(nros) + 1) // 2
        linhas = ["+ " + "  ·  ".join(nros[:meio]), "+ " + "  ·  ".join(nros[meio:])]
    # com essas linhas, o número principal diminui um pouco para tudo caber acima da divisória
    if not linhas:
        num_px, num_y, num_h, cli_px, faixa_y = 0.30, 0.17, 0.36, 0.22, 0.56
    elif len(linhas) == 1:
        num_px, num_y, num_h, cli_px, faixa_y = 0.23, 0.20, 0.24, 0.18, 0.45
    else:
        num_px, num_y, num_h, cli_px, faixa_y = 0.19, 0.21, 0.20, 0.16, 0.42
    p = QPainter()
    if not p.begin(printer):
        raise RuntimeError("Não foi possível abrir a impressora.")
    try:
        r = QRectF(printer.pageLayout().paintRectPixels(printer.resolution()))
        w, h = r.width(), r.height()
        m = w * 0.05
        quando = data_hora or agora().strftime("%d/%m/%Y %H:%M")
        for i in range(1, total + 1):
            if i > 1:
                printer.newPage()
            p.setPen(QPen(Qt.black, max(2, w * 0.006)))
            p.drawRoundedRect(QRectF(m / 2, m / 2, w - m, h - m), w * 0.02, w * 0.02)
            # rótulo + número do pedido (grande)
            p.setPen(Qt.black)
            f = QFont("Segoe UI"); f.setBold(True)
            f.setPixelSize(int(h * 0.09)); p.setFont(f)
            p.drawText(QRectF(m, m, w - 2 * m, h * 0.12), Qt.AlignLeft | Qt.AlignVCenter,
                       rotulo_nro.upper())
            f.setPixelSize(int(h * num_px)); p.setFont(f)
            p.drawText(QRectF(m, h * num_y, w * 0.62 - m, h * num_h), Qt.AlignLeft | Qt.AlignVCenter, str(nro))
            # código do cliente (coluna da direita)
            if cliente:
                f.setPixelSize(int(h * 0.09)); p.setFont(f)
                p.drawText(QRectF(w * 0.60, m, w * 0.40 - m, h * 0.12),
                           Qt.AlignRight | Qt.AlignVCenter, "CLIENTE")
                f.setPixelSize(int(h * cli_px)); p.setFont(f)
                p.drawText(QRectF(w * 0.45, h * num_y, w * 0.55 - m, h * num_h),
                           Qt.AlignRight | Qt.AlignVCenter, cliente)
            # pedidos que vão junto (só os números)
            if linhas:
                alt_linha = (0.56 - faixa_y) / len(linhas)
                tam = min(0.075, alt_linha * 0.9)
                f.setPixelSize(int(h * tam))
                larg = max(QFontMetrics(f).horizontalAdvance(t) for t in linhas)
                while larg > w - 2 * m and tam > 0.045:  # diminui a letra até caber
                    tam -= 0.004
                    f.setPixelSize(int(h * tam))
                    larg = max(QFontMetrics(f).horizontalAdvance(t) for t in linhas)
                p.setFont(f)
                for k, t in enumerate(linhas):
                    t = QFontMetrics(f).elidedText(t, Qt.ElideRight, int(w - 2 * m))
                    p.drawText(QRectF(m, h * (faixa_y + k * alt_linha), w - 2 * m, h * alt_linha),
                               Qt.AlignLeft | Qt.AlignVCenter, t)
            # linha
            p.drawLine(int(m), int(h * 0.57), int(w - m), int(h * 0.57))
            # volume X / N
            f.setPixelSize(int(h * 0.09)); p.setFont(f)
            p.drawText(QRectF(m, h * 0.60, w * 0.4, h * 0.12), Qt.AlignLeft | Qt.AlignVCenter, "VOLUME")
            f.setPixelSize(int(h * 0.22)); p.setFont(f)
            p.drawText(QRectF(m, h * 0.68, w * 0.6, h * 0.26), Qt.AlignLeft | Qt.AlignVCenter, f"{i} / {total}")
            # destino (cidade / UF) em destaque, à direita, acima da data e conferente
            if destino:
                larg_max = w * 0.62 - m
                tam = 0.10
                f.setBold(True); f.setPixelSize(int(h * tam))
                while QFontMetrics(f).horizontalAdvance(destino) > larg_max and tam > 0.055:
                    tam -= 0.004
                    f.setPixelSize(int(h * tam))
                p.setFont(f)
                txt = QFontMetrics(f).elidedText(destino, Qt.ElideRight, int(larg_max))
                p.drawText(QRectF(w * 0.38, h * 0.59, larg_max, h * 0.14),
                           Qt.AlignRight | Qt.AlignVCenter, txt)
                rod_y, rod_h = 0.74, 0.20
            else:
                rod_y, rod_h = 0.68, 0.26
            # rodapé: data e conferente
            f.setBold(False); f.setPixelSize(int(h * 0.065)); p.setFont(f)
            p.drawText(QRectF(w * 0.45, h * rod_y, w * 0.55 - m, h * rod_h),
                       Qt.AlignRight | Qt.AlignVCenter, f"{quando}\nConf.: {conferente}")
    finally:
        p.end()


def imprimir(config: Config, rotulo_nro: str, nro: int, total: int, pai=None, cliente: str = "",
             juntos: list[str] | None = None, conferente: str = "", data_hora: str = "",
             destino: str = "") -> bool:
    printer = QPrinter(QPrinter.HighResolution)
    if config.impressora and config.impressora in QPrinterInfo.availablePrinterNames():
        printer.setPrinterName(config.impressora)
        _preparar(printer, config)
    else:
        _preparar(printer, config)
        dlg = QPrintDialog(printer, pai)
        dlg.setWindowTitle("Escolha a impressora das etiquetas")
        if dlg.exec() != QDialog.Accepted:
            return False
        _preparar(printer, config)
    printer.setDocName(f"Etiquetas {rotulo_nro} {nro}")
    desenhar(printer, rotulo_nro, nro, total, conferente or config.usuario, cliente, juntos, data_hora,
             destino)
    return True


def salvar_pdf(config: Config, rotulo_nro: str, nro: int, total: int, caminho: str, cliente: str = "",
               juntos: list[str] | None = None, conferente: str = "", data_hora: str = "",
               destino: str = ""):
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(caminho)
    _preparar(printer, config)
    desenhar(printer, rotulo_nro, nro, total, conferente or config.usuario, cliente, juntos, data_hora,
             destino)


def formatar_destino(cidade: str, uf: str) -> str:
    """'Criciúma', 'SC' -> 'CRICIÚMA - SC'."""
    return " - ".join(x.strip().upper() for x in (cidade or "", uf or "") if x and x.strip())


def _formatar_data(texto: str, finalizada_em: dt.datetime) -> str:
    """Data que vem do servidor -> 'dd/mm/aaaa hh:mm'. Se vier só a data e for o mesmo dia da
    finalização, usa a hora da finalização. Formato desconhecido: devolve como veio."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M:%S"):
        try:
            return dt.datetime.strptime(texto[:19], fmt).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            pass
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            d = dt.datetime.strptime(texto[:10], fmt).date()
            if d == finalizada_em.date():
                return finalizada_em.strftime("%d/%m/%Y %H:%M")
            return d.strftime("%d/%m/%Y")
        except ValueError:
            pass
    return texto


class CampoNumero(QLineEdit):
    """Campo só de números inteiros (mais legível que QSpinBox com o estilo Freedom)."""

    def __init__(self, minimo: int, maximo: int, valor: int):
        super().__init__(str(valor))
        self.minimo, self.maximo = minimo, maximo
        self.setValidator(QIntValidator(minimo, maximo, self))

    def value(self) -> int:
        try:
            return max(self.minimo, min(self.maximo, int(self.text())))
        except ValueError:
            return self.minimo

    def setValue(self, v: int):
        self.setText(str(max(self.minimo, min(self.maximo, v))))

    def lineEdit(self):
        return self


class DialogoEtiquetas(QDialog):
    """Pergunta a quantidade de volumes e imprime (ou salva PDF)."""

    def __init__(self, config: Config, rotulo_nro: str, nro: int, pai=None, tipo: int = 1,
                 finalizada_em: dt.datetime | None = None, travar: bool = True,
                 inicial: dict | None = None, origem: str = "Conferência", juntos: list | None = None):
        """travar: código do cliente e Cidade/UF vêm do pedido e NÃO podem ser trocados (pedido do
        usuário, 18/11/2026) — só destravam se o servidor não encontrar o dado.
        inicial: dados de uma etiqueta do histórico (para imprimir de novo; não busca no servidor)."""
        super().__init__(pai)
        self.config, self.rotulo_nro, self.nro = config, rotulo_nro, nro
        self.tipo, self.origem, self.travar = tipo, origem, travar
        self.finalizada_em = finalizada_em or agora()
        # código do cliente, data/hora e conferente: buscados no servidor (LocalizarVolumes);
        # enquanto não chegam (ou se não vierem): hora da finalização e usuário logado.
        self.cliente = QLineEdit()
        self.cliente.setPlaceholderText("Buscando…")
        self.destino = QLineEdit()   # cidade / UF do pedido (vem do servidor)
        self.destino.setPlaceholderText("Buscando…")
        self.data_conf = QLineEdit(self.finalizada_em.strftime("%d/%m/%Y %H:%M"))
        self.conferente = QLineEdit(config.usuario)
        for wdg in (self.cliente, self.destino, self.data_conf, self.conferente):
            wdg.setMinimumHeight(44)
        if travar:
            for wdg in (self.cliente, self.destino):
                wdg.setReadOnly(True)
                wdg.setFocusPolicy(Qt.NoFocus)
                wdg.setToolTip("Vem do pedido — não pode ser alterado")
        api = WMCApi(config)
        pedido = Pedido(nro=nro, tipo=tipo)

        def destravar_vazios():
            # sem o dado do servidor não há o que proteger: libera para digitar
            for wdg in (self.cliente, self.destino):
                if not wdg.text():
                    wdg.setReadOnly(False)
                    wdg.setFocusPolicy(Qt.StrongFocus)
                    wdg.setToolTip("")

        def achou(r: dict):
            try:  # a janela pode ter sido fechada antes da resposta
                self.cliente.setPlaceholderText("Não encontrado · digite o código")
                if r.get("codcliente") and not self.cliente.text():
                    self.cliente.setText(str(r["codcliente"]))
                self.destino.setPlaceholderText("Não encontrado · digite Cidade - UF")
                dest = formatar_destino(r.get("cidade", ""), r.get("uf", ""))
                if dest and not self.destino.text():
                    self.destino.setText(dest)
                data = _formatar_data(r.get("data", ""), self.finalizada_em)
                if data:
                    self.data_conf.setText(data)
                if r.get("conferente"):
                    self.conferente.setText(r["conferente"])
                destravar_vazios()
            except RuntimeError:
                pass

        def falhou(_m):
            try:
                self.cliente.setPlaceholderText("Não encontrado · digite o código")
                self.destino.setPlaceholderText("Não encontrado · digite Cidade - UF")
                destravar_vazios()
            except RuntimeError:
                pass

        if inicial:
            self.cliente.setText(str(inicial.get("cliente", "")))
            self.destino.setText(str(inicial.get("destino", "")))
            self.data_conf.setText(str(inicial.get("data_conf", "")) or self.data_conf.text())
            self.conferente.setText(str(inicial.get("conferente", "")) or self.conferente.text())
            for wdg in (self.cliente, self.destino):
                wdg.setPlaceholderText("")
            if travar:
                destravar_vazios()
        else:
            rodar(lambda: api.dados_etiqueta(pedido), achou, falhou)
        self.setWindowTitle("Imprimir Etiquetas")
        self.setMinimumWidth(460)
        self.volumes = CampoNumero(1, 999, 1)
        self.volumes.setStyleSheet("font-size: 20pt; font-weight: 800;")
        self.volumes.setMinimumHeight(54)
        info = QLabel(f"{rotulo_nro}: <b>{nro}</b> · etiqueta {config.etiquetaLarguraMm} × "
                      f"{config.etiquetaAlturaMm} mm · impressora: "
                      f"<b>{config.impressora or 'escolher na hora'}</b>")
        info.setWordWrap(True)
        info.setObjectName("texto2")
        b_imp = primario(QPushButton("Imprimir"))
        b_pdf = QPushButton("Salvar PDF")
        b_pular = QPushButton("Pular")
        for b in (b_imp, b_pdf, b_pular):
            b.setMinimumHeight(44)
            b.setAutoDefault(False)  # Enter nos campos não dispara Imprimir sem querer

        c, cl = card()
        cl.addWidget(rotulo("Quantidade de Volumes"))
        self.volumes.setAlignment(Qt.AlignCenter)
        b_menos, b_mais = QPushButton("−"), QPushButton("+")
        for b in (b_menos, b_mais):
            b.setFixedSize(54, 54)
            b.setAutoDefault(False)
            b.setStyleSheet("font-size: 20pt; font-weight: 800; padding: 0;")
        b_menos.clicked.connect(lambda: self.volumes.setValue(self.volumes.value() - 1))
        b_mais.clicked.connect(lambda: self.volumes.setValue(self.volumes.value() + 1))
        lv = QHBoxLayout(); lv.addWidget(b_menos); lv.addWidget(self.volumes, 1); lv.addWidget(b_mais)
        cl.addLayout(lv)
        lc = QHBoxLayout()
        cad = "  🔒" if travar else ""
        for rot, campo, est in (("Código do cliente", self.cliente, 1), ("Cidade / UF", self.destino, 2)):
            col = QVBoxLayout(); col.setSpacing(4); col.addWidget(rotulo(rot + cad)); col.addWidget(campo)
            lc.addLayout(col, est)
        cl.addLayout(lc)
        ld = QHBoxLayout()
        for rot, campo in (("Data e hora da conferência", self.data_conf), ("Conferente", self.conferente)):
            col = QVBoxLayout(); col.setSpacing(4); col.addWidget(rotulo(rot)); col.addWidget(campo)
            ld.addLayout(col)
        cl.addLayout(ld)

        # outros pedidos que vão na mesma carga (bonificação, comodato, venda...) — só o número
        cl.addWidget(rotulo("Pedidos que vão junto (opcional)"))
        self.junto_nro = QLineEdit()
        self.junto_nro.setPlaceholderText("Nº do pedido e Enter")
        self.junto_nro.setValidator(QIntValidator(1, 2_000_000_000, self))
        b_add = QPushButton("+ Adicionar")
        for wdg in (self.junto_nro, b_add):
            wdg.setMinimumHeight(40)
        b_add.setAutoDefault(False)
        lj = QHBoxLayout(); lj.addWidget(self.junto_nro, 1); lj.addWidget(b_add)
        cl.addLayout(lj)
        self.lista_juntos = QListWidget()
        self.lista_juntos.setMaximumHeight(96)
        self.lista_juntos.setToolTip("Duplo clique para remover")
        self.lista_juntos.hide()
        cl.addWidget(self.lista_juntos)
        b_add.clicked.connect(self._add_junto)
        self.junto_nro.returnPressed.connect(self._add_junto)
        self.lista_juntos.itemDoubleClicked.connect(self._remover_junto)
        cl.addWidget(info)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(titulo("Etiquetas do pedido"))
        lay.addWidget(c)
        bt = QHBoxLayout(); bt.addWidget(b_pular); bt.addStretch(); bt.addWidget(b_pdf); bt.addWidget(b_imp)
        lay.addLayout(bt)

        b_imp.clicked.connect(self._imprimir)
        b_pdf.clicked.connect(self._pdf)
        b_pular.clicked.connect(self.reject)
        if origem != "Conferência":
            b_pular.setText("Cancelar")
        if inicial:   # imprimir de novo: mesmos volumes e pedidos que vão junto
            self.volumes.setValue(int(inicial.get("volumes") or 1))
            juntos = inicial.get("juntos") or []
        for j in juntos or []:   # conferência de vários pedidos: os outros já vêm aqui
            self.lista_juntos.addItem(str(j))
        self.lista_juntos.setVisible(self.lista_juntos.count() > 0)
        self.volumes.lineEdit().returnPressed.connect(self._imprimir)
        self.volumes.setFocus()
        self.volumes.selectAll()

    def _registrar(self, acao: str):
        registrar_historico({
            "feita_em": agora().strftime("%d/%m/%Y %H:%M"),
            "rotulo": self.rotulo_nro, "nro": self.nro, "tipo": self.tipo,
            "volumes": self.volumes.value(), "cliente": self.cliente.text().strip(),
            "destino": self.destino.text().strip(), "juntos": self.juntos(),
            "conferente": self.conferente.text().strip(), "data_conf": self.data_conf.text().strip(),
            "origem": self.origem, "travar": self.travar, "acao": acao,
        })

    def _add_junto(self):
        texto = self.junto_nro.text().strip()
        if not texto or texto == str(self.nro):
            self.junto_nro.clear()
            return
        if not self.lista_juntos.findItems(texto, Qt.MatchExactly):
            self.lista_juntos.addItem(texto)
        self.lista_juntos.show()
        self.junto_nro.clear()
        self.junto_nro.setFocus()

    def _remover_junto(self, it):
        self.lista_juntos.takeItem(self.lista_juntos.row(it))
        self.lista_juntos.setVisible(self.lista_juntos.count() > 0)

    def juntos(self) -> list[str]:
        return [self.lista_juntos.item(i).text() for i in range(self.lista_juntos.count())]

    def _imprimir(self):
        try:
            if imprimir(self.config, self.rotulo_nro, self.nro, self.volumes.value(), self,
                        self.cliente.text().strip(), self.juntos(),
                        self.conferente.text().strip(), self.data_conf.text().strip(),
                        self.destino.text().strip()):
                self._registrar("Impressa")
                self.accept()
        except Exception as e:  # noqa: BLE001
            aviso(self, f"Erro ao imprimir: {e}")

    def _pdf(self):
        nome = f"Etiquetas_{self.nro}_{agora():%Y%m%d_%H%M}.pdf"
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar etiquetas em PDF", nome, "PDF (*.pdf)")
        if caminho:
            salvar_pdf(self.config, self.rotulo_nro, self.nro, self.volumes.value(), caminho,
                       self.cliente.text().strip(), self.juntos(),
                       self.conferente.text().strip(), self.data_conf.text().strip(),
                       self.destino.text().strip())
            self._registrar("PDF")
            aviso(self, f"PDF salvo em:\n{caminho}")
