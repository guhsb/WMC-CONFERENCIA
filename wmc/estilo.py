"""Identidade visual do Grupo Freedom (mesma paleta dos apps Freedom), tema claro e escuro."""
import os
import sys

PALETAS = {
    "claro": {
        "bg": "#eef2f7", "sf": "#ffffff", "sf2": "#f6f8fc", "sf3": "#e8edf5", "ln": "#e1e7ef",
        "ln2": "#cdd6e4", "tx": "#0f1b3d", "tx2": "#4b5875", "tx3": "#7b879e",
        "rosa": "#e0457f", "rosa_hover": "#d13a72", "rosa_off": "#eaa3be",
        "ok_tx": "#067a54", "erro_tx": "#a61b1b", "aviso_tx": "#9a5a06",
        # linhas de produto (cores pedidas: cinza / verde / laranja / vermelho)
        "cinza": "#dfe5ee", "verde": "#bfe6d8", "laranja": "#f6d9b0", "vermelho": "#f6c4c4",
        "linha_tx": "#0f1b3d",
    },
    "escuro": {
        "bg": "#0b0d12", "sf": "#12151d", "sf2": "#171b25", "sf3": "#1d2230", "ln": "#232a3a",
        "ln2": "#2c3447", "tx": "#f3f5f9", "tx2": "#a3abbd", "tx3": "#6b7489",
        "rosa": "#e84b8a", "rosa_hover": "#f0609a", "rosa_off": "#6b2a45",
        "ok_tx": "#4fd6a8", "erro_tx": "#ff8a8a", "aviso_tx": "#f0a53a",
        "cinza": "#2a3142", "verde": "#14523f", "laranja": "#5e4012", "vermelho": "#5e2025",
        "linha_tx": "#f3f5f9",
    },
}

tema_atual = "claro"


def cor(nome: str) -> str:
    return PALETAS[tema_atual][nome]


def caminho_asset(nome: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(__file__))  # funciona também no .exe (PyInstaller)
    p = os.path.join(base, "assets", nome)
    if not os.path.exists(p):
        p = os.path.join(base, "wmc", "assets", nome)
    return p


def gerar_estilo(tema: str) -> str:
    c = PALETAS[tema]
    return f"""
* {{ font-family: Roboto, "Segoe UI", sans-serif; }}
QWidget {{ font-size: 10pt; color: {c['tx']}; }}
QMainWindow, QStackedWidget > QWidget, QDialog, QMessageBox, QInputDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QScrollArea, QWidget#fundoRolagem {{ background: {c['bg']}; border: none; }}

QFrame#card {{ background: {c['sf']}; border: 1px solid {c['ln']}; border-radius: 12px; }}
QFrame#card[estado="ok"] {{ background: {c['verde']}; border: 2px solid {c['ok_tx']}; }}
QFrame#card[estado="erro"] {{ background: {c['vermelho']}; border: 2px solid {c['erro_tx']}; }}
QFrame#card[estado="enviando"] {{ background: {c['laranja']}; border: 2px solid {c['aviso_tx']}; }}
QFrame#barraTopo {{ background: {c['bg']}; }}
QFrame#marca {{ background: #ffffff; border-radius: 22px; border: 1px solid {c['ln']}; }}
QLabel#tituloPagina, QLabel#tituloTela {{ font-size: 14pt; font-weight: 700; color: {c['tx']}; }}
QLabel#subtitulo, QLabel#atalhos {{ font-size: 8.5pt; color: {c['tx3']}; }}
QLabel#rotulo {{ font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {c['tx3']}; }}
QLabel#valor {{ font-size: 12pt; font-weight: 700; color: {c['tx']}; }}
QLabel#grande {{ font-size: 17pt; font-weight: 800; color: {c['tx']}; }}
QLabel#enorme {{ font-size: 24pt; font-weight: 800; color: {c['tx']}; }}
QLabel#destaque {{ font-size: 11.5pt; font-weight: 700; color: {c['tx']}; }}
QLabel#texto2 {{ color: {c['tx2']}; }}

QLineEdit, QComboBox, QSpinBox {{
    background: {c['sf2']}; border: 1px solid {c['ln2']}; border-radius: 10px; padding: 4px 8px;
    color: {c['tx']}; selection-background-color: {c['rosa']}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 2px solid {c['rosa']}; background: {c['sf']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox QAbstractItemView {{ background: {c['sf']}; color: {c['tx']};
    selection-background-color: {c['sf3']}; selection-color: {c['tx']}; border: 1px solid {c['ln2']}; }}

/* menus (ex.: "Apagar Leitura") e caixas de mensagem sempre legíveis */
QMenu {{ background: {c['sf']}; color: {c['tx']}; border: 1px solid {c['ln2']}; border-radius: 10px;
    padding: 6px; font-size: 11.5pt; }}
QMenu::item {{ padding: 9px 22px; border-radius: 8px; color: {c['tx']}; }}
QMenu::item:selected {{ background: {c['rosa']}; color: white; }}
QMessageBox QLabel {{ font-size: 11pt; color: {c['tx']}; }}

QPushButton {{
    background: {c['sf']}; color: {c['tx']}; border: 1px solid {c['ln2']}; border-radius: 10px;
    padding: 5px 14px; font-weight: 600; }}
QPushButton:hover {{ background: {c['sf2']}; border-color: {c['tx3']}; }}
QPushButton:pressed {{ background: {c['sf3']}; }}
QPushButton:disabled {{ color: {c['tx3']}; background: {c['sf3']}; }}
QPushButton[tipo="primario"] {{ background: {c['rosa']}; color: white; border: none; font-weight: 700; }}
QPushButton[tipo="primario"]:hover {{ background: {c['rosa_hover']}; }}
QPushButton[tipo="primario"]:disabled {{ background: {c['rosa_off']}; }}
QPushButton[tipo="discreto"] {{ background: transparent; border: none; color: {c['tx2']}; }}
QPushButton[tipo="discreto"]:hover {{ color: {c['rosa']}; }}

QFrame#pilula {{ background: {c['sf']}; border-radius: 22px; border: 1px solid {c['ln']}; }}
QPushButton[tipo="aba"] {{
    background: transparent; border: none; border-radius: 17px; padding: 8px 18px;
    color: {c['tx2']}; font-weight: 600; font-size: 10.5pt; }}
QPushButton[tipo="aba"]:hover {{ color: {c['tx']}; background: {c['sf3']}; }}
QPushButton[tipo="aba"]:checked {{ background: {c['tx']}; color: {c['bg']}; }}
QPushButton[tipo="icone"] {{
    background: transparent; border: none; border-radius: 17px; min-width: 34px; max-width: 34px;
    min-height: 34px; max-height: 34px; padding: 0; font-size: 13pt; color: {c['tx2']}; }}
QPushButton[tipo="icone"]:hover {{ background: {c['sf3']}; color: {c['tx']}; }}
QLabel#avatar {{ background: {c['rosa']}; color: white; border-radius: 17px; font-weight: 800;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; qproperty-alignment: AlignCenter; }}
QLabel#usuNome {{ font-size: 10pt; font-weight: 700; }}
QLabel#usuSub {{ font-size: 8.5pt; color: {c['tx3']}; }}

QListWidget {{ background: {c['sf']}; color: {c['tx']}; border: 1px solid {c['ln']}; border-radius: 10px;
    padding: 2px; outline: 0; }}
QListWidget#produtos {{ font-size: 10.5pt; }}
QTableWidget {{ background: {c['sf']}; alternate-background-color: {c['sf2']}; color: {c['tx']};
    border: 1px solid {c['ln']}; border-radius: 10px; gridline-color: {c['ln']}; outline: 0;
    font-size: 10.5pt; selection-background-color: {c['sf3']}; selection-color: {c['tx']}; }}
QTableWidget::item {{ padding: 4px 8px; border: none; }}
QTableWidget::item:selected {{ background: {c['sf3']}; color: {c['tx']}; }}
QHeaderView::section {{ background: {c['sf2']}; color: {c['tx3']}; border: none;
    border-bottom: 1px solid {c['ln2']}; padding: 6px 8px; font-size: 8.5pt; font-weight: 700; }}
QTableCornerButton::section {{ background: {c['sf2']}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['ln2']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: {c['tx']}; color: {c['bg']}; border: none; padding: 6px; border-radius: 6px; }}
"""


def aplicar(app, tema: str) -> None:
    global tema_atual
    tema_atual = tema if tema in PALETAS else "claro"
    app.setStyleSheet(gerar_estilo(tema_atual))


ESTILO = gerar_estilo("claro")  # compatibilidade
