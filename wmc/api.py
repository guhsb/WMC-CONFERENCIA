"""Operações do servidor WMC, montadas igual ao app Android (ver docs/analise-fase2.md)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .config import Config
from .soap import ClienteSoap, ErroServidor, campos, ler_json, lista_fields, md5, objeto_delphi

TIPOS = {1: "Pedidos", 2: "Romaneios", 3: "Lotes de Carga"}
ROTULO_NRO = {1: "Nº Pedido", 2: "Nº Romaneio", 3: "Nº Lote de Carga"}


@dataclass
class Retorno:
    ok: bool
    msg: str
    dados: object = None  # resposta já convertida (dict/list/texto)
    bruto: str = ""
    cod: int = -1
    tipo_conf: str = ""


def interpretar_retorno(texto: str) -> Retorno:
    """RetornoWSVO: {"cod": 1, "msg": "...", "tipo_conf": "..."} (cod 1 = sucesso)."""
    dados = ler_json(texto)
    d = campos(dados)
    if isinstance(d, dict) and "cod" in d:
        try:
            cod = int(d.get("cod"))
        except (TypeError, ValueError):
            cod = -1
        return Retorno(cod == 1, str(d.get("msg") or ""), d, texto, cod, str(d.get("tipo_conf") or ""))
    return Retorno(False, f"Resposta não reconhecida:\n{texto[:500]}", dados, texto)


@dataclass
class Pedido:
    """PedidosVO (padrões do construtor do app)."""
    nro: int = 0
    tipo: int = 1
    nroloteconf: int = 0
    tipoconf: str = "C"
    cliente: str = ""
    sitconferencia: str = ""

    def json(self) -> str:
        return objeto_delphi("PedidosVO", {
            "cliente": self.cliente, "id": 1, "nro": self.nro, "nroloteconf": self.nroloteconf,
            "sitconferencia": self.sitconferencia, "tipo": self.tipo, "tipoconf": self.tipoconf,
        })


@dataclass
class Leitura:
    """Conferencias_LeituraVO."""
    idleitura: int
    nrolote: int
    nropedido: int
    codbarras: str = ""
    codproduto: str = ""
    qtde: float = 1.0
    tipo: int = 1
    enviado: str = "N"
    processado: str = "N"
    resultadoconf: str = ""
    extras: dict = field(default_factory=dict)

    def json(self) -> str:
        return objeto_delphi("Conferencias_LeituraVO", {
            "codbarras": self.codbarras, "codproduto": self.codproduto, "enviado": self.enviado,
            "id": 1, "idleitura": self.idleitura, "nroleitura": 0, "nrolote": self.nrolote,
            "nropedido": self.nropedido, "processado": self.processado, "produto": "",
            "qtde": float(self.qtde), "qtde_enviado": 0.0, "qtde_resultado": 0.0,
            "resultadoconf": self.resultadoconf, "status": 0, "tipo": self.tipo,
        })


class WMCApi:
    def __init__(self, config: Config):
        self.config = config
        self.soap = ClienteSoap(config.urlIntegracao, config.timeout)

    def json_config(self, senha: str = "", nrolote: int | None = None) -> str:
        """ConfigVO do app (id e nrolote são números; nrolote = nº da conferência em andamento).
        nrolote: a conferência desta chamada. Com vários pedidos abertos juntos (02/12/2026) cada chamada
        leva o lote do SEU pedido, em vez do config.nrolote (que é um só)."""
        c = self.config
        try:
            nrolote = int(nrolote or c.nrolote or 0)
        except ValueError:
            nrolote = 0
        return objeto_delphi("ConfigVO", {
            "datalogin": c.datalogin,
            "id": 0,
            "impressora": c.impressora,
            "leituraCampoFoco": c.leituraCampoFoco or "P",
            "nrolote": nrolote,
            "padraoLeitura": c.padraoLeitura or "L",
            "senha": c.senhaMD5 if not senha else md5(senha),
            "urlIntegracao": c.urlIntegracao,
            "usuario": c.usuario,
        })

    def _ret(self, operacao, params) -> Retorno:
        return interpretar_retorno(self.soap.chamar(operacao, params))

    # ---------------- acesso
    def status(self) -> Retorno:
        return self._ret("status", {"pJSON": self.json_config()})

    def data_compilacao(self) -> str:
        return self.soap.chamar("DataCompilacao")

    def login(self, senha: str) -> Retorno:
        """cod 1 = ok sem lotes; cod 2 = ok e a empresa usa Lotes de Carga."""
        ret = self._ret("login", {"pJSON": self.json_config(senha)})
        if ret.cod in (1, 2):
            ret.ok = True
            self.config.lotes = ret.cod == 2
            self.config.senhaMD5 = md5(senha)
        return ret

    # ---------------- conferência de pedidos/romaneios/lotes
    def _cp(self, pedido: Pedido) -> dict:
        return {"pJSONConfig": self.json_config(nrolote=pedido.nroloteconf or None), "pJSONPedido": pedido.json()}

    def _com_repeticao(self, operacao: str, p: Pedido) -> Retorno:
        """O servidor às vezes responde Fault "Invalid pointer operation" de forma passageira (ex.: 18/11/2026,
        Reiniciar do 122550 falhou às 14:14:58 e funcionou às 14:16 depois de novo login). Tenta até 3 vezes,
        com 1 s de espera, refazendo o login antes da 2ª nova tentativa."""
        ultimo: ErroServidor | None = None
        for k in range(3):
            try:
                return self._ret(operacao, self._cp(p))
            except ErroServidor as e:
                ultimo = e
                time.sleep(1)
                if k == 1:
                    try:
                        senha = self.config.ler_senha()
                        if senha:
                            self.login(senha)
                    except ErroServidor:
                        pass
        raise ultimo

    def verificar_conferencia(self, p: Pedido) -> Retorno:
        return self._com_repeticao("VerificarConferencia", p)

    def iniciar_conferencia(self, p: Pedido) -> Retorno:
        return self._com_repeticao("IniciarConferencia", p)

    def reiniciar_conferencia(self, p: Pedido) -> Retorno:
        return self._com_repeticao("ReiniciarConferencia", p)

    def localizar_nro_conferencia(self, p: Pedido) -> Retorno:
        return self._com_repeticao("LocalizarNroConferencia", p)

    def processar_conferindo(self, valor: str, nrolote: int | None = None) -> str:
        # O app envia pConferindo duas vezes; mantido igual.
        # O servidor SEMPRE responde Fault "Invalid pointer operation" (visto desde 17/11/2026) e o app do
        # celular ignora a resposta. Aqui também: o erro NÃO pode derrubar quem chamou — era isso que
        # fazia o "Continuar" conferência não abrir (18/11/2026).
        try:
            return self.soap.chamar("ProcessarConferindo", [
                ("pJSONConfig", self.json_config(nrolote=nrolote)), ("pConferindo", valor), ("pConferindo", valor)])
        except ErroServidor:
            return ""

    def localizar_cod_produto(self, codproduto: str) -> Retorno:
        return self._ret("LocalizarCodProduto",
                         {"pJSONConfig": self.json_config(), "pCodProduto": codproduto})

    def efetuar_leitura(self, l: Leitura) -> Retorno:
        return self._ret("EfetuarLeitura",
                         {"pJSONConfig": self.json_config(nrolote=l.nrolote), "pJSONConferencia_Leitura": l.json()})

    def processar_leitura(self, l: Leitura) -> Retorno:
        return self._ret("ProcessarLeitura",
                         {"pJSONConfig": self.json_config(nrolote=l.nrolote), "pJSONConferencia_Leitura": l.json()})

    def localizar_ped_prods(self, p: Pedido, exibir_status: bool, resultado_conf: bool,
                            ordem: str) -> list[dict]:
        params = [("pJSONConfig", self.json_config(nrolote=p.nroloteconf or None)), ("pJSONPedido", p.json()),
                  ("pExibirStatus", exibir_status), ("pResultadoConf", resultado_conf),
                  ("pOrdem", ordem)]
        texto = ""
        for _ in range(3):  # o app tenta até 3 vezes se vier vazio
            texto = self.soap.chamar("LocalizarPed_Prods", params)
            if texto:
                break
        return lista_fields(texto)

    def processar_conferencia(self, p: Pedido) -> Retorno:
        return self._ret("ProcessarConferencia", self._cp(p))

    def verificar_situacao_conf(self, p: Pedido) -> Retorno:
        return self._ret("VerificarSituacaoConf", self._cp(p))

    def localizar_volumes(self, p: Pedido, total_volumes: int) -> list[dict]:
        """Dados das etiquetas de volume (traz codcliente/cliente). O app repete pJSONPedido."""
        texto = self.soap.chamar("LocalizarVolumes", [
            ("pJSONConfig", self.json_config(nrolote=p.nroloteconf or None)), ("pJSONPedido", p.json()),
            ("pJSONPedido", p.json()), ("pTotVolumes", int(total_volumes))])
        d = campos(ler_json(texto))
        if isinstance(d, dict) and "cod" in d:  # erro do servidor {cod, msg}
            raise ErroServidor(str(d.get("msg") or "Erro ao localizar volumes"))
        return lista_fields(texto)

    def dados_etiqueta(self, p: Pedido) -> dict:
        """Dados do pedido para a etiqueta, via LocalizarVolumes:
        {"codcliente", "cliente", "data", "conferente"} (vazios se o servidor não mandar)."""
        itens = self.localizar_volumes(p, 1)
        v = itens[0] if itens else {}
        cod = str(v.get("codcliente") or "").strip()
        return {"codcliente": "" if cod == "0" else cod,
                "cliente": str(v.get("cliente") or "").strip(),
                "cidade": str(v.get("cidade") or "").strip(),
                "uf": str(v.get("uf") or "").strip(),
                "data": str(v.get("data") or "").strip(),
                "conferente": str(v.get("conferente") or "").strip()}

    def localizar_produtos(self, texto: str) -> list[dict]:
        return lista_fields(self.soap.chamar(
            "LocalizarProdutos", {"pJSONConfig": self.json_config(), "pLocalizar": texto}))
