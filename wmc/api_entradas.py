"""Fase 3: operações da Conferência de Entradas e dos Lotes (desdobramento).

Montadas igual ao app Android (ver docs/analise-fase3.md, seções 1, 2 e 9):
- operações "RetWS" -> interface IWMCConfEntrada, URL .../soap/IWMCConfEntrada;
- operações de resposta crua (LocalizarConferencia_Entr, LocalizarConfer_Entr_Prods, ListarFator, ListarLotes)
  -> namespace IWMCConfEntrada, mas URL fixa .../soap/IWMCAndroidConf (é o que o app faz e funciona);
- LocalizarCodProduto continua na interface antiga (herdado de WMCApi).
"""
from __future__ import annotations

from dataclasses import dataclass

from .api import Retorno, WMCApi, interpretar_retorno
from .soap import ErroServidor, ler_json, lista_fields, objeto_delphi

ENTRADA = "IWMCConfEntrada"
ANDROID = "IWMCAndroidConf"


def _int(v, padrao: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return padrao


@dataclass
class ConferenciaEntrada:
    """Conferencias_EntradaVO (padrões do construtor do app)."""
    chaveacesso: str = ""
    nroconf: int = 0
    nroloteconf: int = 0
    fornecedor: str = ""
    nrodocumento: str = ""
    situacao: str = ""
    controlaloteprods: str = "F"
    tipoconf: str = "C"

    def json(self) -> str:
        return objeto_delphi("Conferencias_EntradaVO", {
            "chaveacesso": self.chaveacesso, "controlaloteprods": self.controlaloteprods,
            "fornecedor": self.fornecedor, "nroconf": self.nroconf, "nrodocumento": self.nrodocumento,
            "nroloteconf": self.nroloteconf, "situacao": self.situacao, "tipoconf": self.tipoconf,
        })

    @classmethod
    def de_dict(cls, d: dict) -> "ConferenciaEntrada":
        """Campos ausentes ou null ficam com o padrão (igual ao Gson)."""
        c = cls()
        if not isinstance(d, dict):
            return c
        for nome in ("chaveacesso", "fornecedor", "nrodocumento", "situacao", "controlaloteprods", "tipoconf"):
            if d.get(nome) is not None:
                setattr(c, nome, str(d[nome]))
        for nome in ("nroconf", "nroloteconf"):
            if d.get(nome) is not None:
                setattr(c, nome, _int(d[nome]))
        return c


@dataclass
class LeituraEntrada:
    """Confer_Entr_LeituraVO."""
    idleitura: int
    nroconf: int
    nrolote: int                  # = conferência.nroloteconf
    codbarras: str = ""
    codproduto: str = ""
    qtde: float = 1.0
    qtde_enviado: float | None = None
    unidade: str = ""
    enviado: str = "N"
    processado: str = "N"
    resultadoconf: str = ""

    @property
    def qtde_exibir(self) -> float:
        return self.qtde if self.qtde_enviado is None else self.qtde_enviado

    def json(self) -> str:
        return objeto_delphi("Confer_Entr_LeituraVO", {
            "codbarras": self.codbarras, "codproduto": self.codproduto, "enviado": self.enviado,
            "id": 1, "idleitura": self.idleitura, "nro": 0, "nroconf": self.nroconf,
            "nrolote": self.nrolote, "processado": self.processado, "produto": "",
            "qtde": float(self.qtde), "qtde_enviado": float(self.qtde_exibir), "qtde_resultado": 0.0,
            "resultadoconf": self.resultadoconf, "status": 0, "unidade": self.unidade,
        })


class ApiEntradas(WMCApi):
    # ------------------------------------------------------------ base
    def _ret_e(self, operacao: str, params) -> Retorno:
        """Modo RetWS: URL .../soap/IWMCConfEntrada."""
        return interpretar_retorno(self.soap.chamar(operacao, params, interface=ENTRADA))

    def _crua(self, operacao: str, params, tentativas: int = 1) -> str:
        """Modo cru: namespace IWMCConfEntrada, URL .../soap/IWMCAndroidConf.
        Igual ao app: erro de rede = resposta "" e tenta de novo (até `tentativas`)."""
        texto = ""
        for _ in range(tentativas):
            try:
                texto = self.soap.chamar(operacao, params, interface=ENTRADA, caminho=ANDROID)
            except ErroServidor:
                texto = ""
            if texto:
                break
        return texto

    # ------------------------------------------------------------ conferência
    def iniciar_conferencia_entr(self, c: ConferenciaEntrada) -> Retorno:
        return self._ret_e("IniciarConferencia_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConferencia_Entr": c.json()})

    def localizar_conferencia_entr(self, c: ConferenciaEntrada) -> ConferenciaEntrada | None:
        """None = resposta vazia/inválida."""
        texto = self._crua("LocalizarConferencia_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConferencias_Entrada": c.json()})
        dados = ler_json(texto)
        if not isinstance(dados, dict) or not isinstance(dados.get("fields"), dict):
            return None
        return ConferenciaEntrada.de_dict(dados["fields"])

    def localizar_confer_entr_prods(self, c: ConferenciaEntrada, resultado_conf: bool) -> list[dict] | None:
        """None = servidor não respondeu (a tela mantém a lista)."""
        texto = self._crua("LocalizarConfer_Entr_Prods", [
            ("pJSONConfig", self.json_config()), ("pJSONConferencias_Entrada", c.json()),
            ("pResultadoConf", bool(resultado_conf))], tentativas=3)
        if not texto:
            return None
        return lista_fields(texto)

    def listar_fator(self, codproduto: str) -> list[str]:
        texto = self._crua("ListarFator", {"pJSONConfig": self.json_config(), "pCodProduto": codproduto})
        return [str(x.get("un") or "") for x in lista_fields(texto) if isinstance(x, dict) and x.get("un")]

    def efetuar_leitura_entr(self, l: LeituraEntrada) -> Retorno:
        return self._ret_e("EfetuarLeitura_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConfer_Entr_Leitura": l.json()})

    def processar_leitura_entr(self, l: LeituraEntrada) -> Retorno:
        return self._ret_e("ProcessarLeitura_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConfer_Entr_Leitura": l.json()})

    def processar_conferencia_entr(self, c: ConferenciaEntrada) -> Retorno:
        return self._ret_e("ProcessarConferencia_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConferencias_Entrada": c.json()})

    def verificar_situacao_conf_entr(self, c: ConferenciaEntrada) -> Retorno:
        return self._ret_e("VerificarSituacaoConf_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConferencias_Entr": c.json()})

    def verificar_status_conf_entr(self, c: ConferenciaEntrada) -> Retorno:
        return self._ret_e("VerificarStatusConf_Entr",
                           {"pJSONConfig": self.json_config(), "pJSONConferencias_Entr": c.json()})

    def limpa_conf_entrada(self, nroconf: int) -> str:
        """Resposta ignorada pelo app."""
        return self.soap.chamar("LimpaConfEntrada",
                                {"pJSONConfig": self.json_config(), "pNroConf": str(nroconf)},
                                interface=ENTRADA)

    # ------------------------------------------------------------ lotes
    @staticmethod
    def montar_filtros(texto_lote: str, somente_desdobrados: bool, somente_validos: bool,
                       codproduto: str) -> str:
        """pFiltros (trecho de SQL) igual ao app; aspas simples duplicadas para não quebrar a consulta."""
        f = "\n and L.LOTE like '%" + (texto_lote or "").replace("'", "''") + "%' "
        if somente_desdobrados:
            f += "\n and coalesce(M.QTDE, 0) > 0 \n and M.CODPRODUTO = " + str(codproduto)
        if somente_validos:
            f += "\n and L.DATA_VALIDADE >= CURRENT_DATE"
        return f

    def listar_lotes(self, nroconf: int, nroloteconf: int, codproduto: str, filtros: str) -> list[dict] | None:
        """None = servidor não respondeu. `qtde` null vira 0."""
        texto = self._crua("ListarLotes", [
            ("pJSONConfig", self.json_config()), ("pNroConf", str(nroconf)),
            ("pNroLoteConf", str(nroloteconf)), ("pCodProduto", codproduto), ("pFiltros", filtros)],
            tentativas=3)
        if not texto:
            return None
        lotes = []
        for x in lista_fields(texto):
            if isinstance(x, dict):
                x = dict(x)
                try:
                    x["qtde"] = float(x.get("qtde") or 0)
                except (TypeError, ValueError):
                    x["qtde"] = 0.0
                lotes.append(x)
        return lotes

    def edita_lote(self, nrolote: int, nome_lote: str, nroconf: int, nroloteconf: int, codproduto: str,
                   data_validade: str, qtde_texto: str) -> Retorno:
        """Sucesso = cod 100. pQtde vai duas vezes, igual ao app."""
        r = self._ret_e("EditaLote", [
            ("pJSONConfig", self.json_config()), ("pNroLote", str(nrolote)), ("pNomeLote", nome_lote),
            ("pNroConf", str(nroconf)), ("pNroLoteConf", str(nroloteconf)), ("pCodProduto", codproduto),
            ("pDataValidade", data_validade), ("pQtde", qtde_texto), ("pQtde", qtde_texto)])
        r.ok = r.cod == 100
        return r

    def desvincula_lote(self, nrolote: int, nroconf: int, nroloteconf: int, codproduto: str) -> Retorno:
        """Sucesso = cod 100. pCodProduto vai duas vezes, igual ao app."""
        r = self._ret_e("DesvinculaLote", [
            ("pJSONConfig", self.json_config()), ("pNroLote", str(nrolote)), ("pNroConf", str(nroconf)),
            ("pNroLoteConf", str(nroloteconf)), ("pCodProduto", codproduto), ("pCodProduto", codproduto)])
        r.ok = r.cod == 100
        return r
