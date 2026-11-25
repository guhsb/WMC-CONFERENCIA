import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from wmc import estilo
from wmc.config import Config
from wmc.telas import JanelaPrincipal


def main():
    # versão nova já baixada do GitHub? troca o .exe e abre a nova (wmc/atualizador.py)
    from wmc import atualizador
    if atualizador.aplicar_pendente():
        return
    app = QApplication(sys.argv)
    app.setApplicationName("WMC Conferência")
    app.setStyle("Fusion")  # não herda cores do tema do Windows (evita texto escuro em fundo escuro)
    estilo.aplicar(app, Config.carregar().tema)
    app.setWindowIcon(QIcon(estilo.caminho_asset("icone.ico")))   # ícone verde do app WMC
    janela = JanelaPrincipal()
    janela.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
