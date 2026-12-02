import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from wmc import estilo
from wmc.config import Config
from wmc.telas import JanelaPrincipal


def main():
    app = QApplication(sys.argv)
    # só um aberto por vez: se já tem um, ele vem para a frente e este fecha (wmc/instancia.py)
    from wmc import instancia
    unica = instancia.garantir_unica(sys.argv)
    if unica is None:
        return
    # versão nova já baixada do GitHub? troca o .exe e abre a nova (wmc/atualizador.py)
    from wmc import atualizador
    if atualizador.aplicar_pendente():
        return
    app.setApplicationName("WMC Conferência")
    app.setStyle("Fusion")  # não herda cores do tema do Windows (evita texto escuro em fundo escuro)
    estilo.aplicar(app, Config.carregar().tema)
    app.setWindowIcon(QIcon(estilo.caminho_asset("icone.ico")))   # ícone verde do app WMC
    janela = JanelaPrincipal()
    janela.showMaximized()
    unica.pedir_mostrar.connect(lambda: instancia.trazer_para_frente(janela))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
