"""Fase 4: Inventário Estoque — operações do servidor WMC, iguais ao app Android
(ver docs/analise-fase4-5.md §1). Todos os parâmetros vão como texto (xsd:string), igual ao app.
"""
from __future__ import annotations

from dataclasses import dataclass

from .api import Retorno, WMCApi, interpretar_retorno
from .soap import campos, ler_json, lista_fields

COD_PEDIR_LOTE = "66"   # resposta da leitura: o produto exige lote (não é "produto não encontrado")


@dataclass
class RespostaLeitura:
    """Resultado de uma leitura/reset do inventário."""
    ok: bool
    msg: str = ""
    item: dict | None = None      # InventarioProdVO atualizado (total acumulado em qtde_conv)
    pedir_lote: bool = False      # cod 66
    codproduto_lote: str = ""     # produto que precisa de lote


def _erro(d) -> tuple[str, str] | None:
    """Se a resposta for {cod, msg}, devolve (cod, msg) como texto."""
    if isinstance(d, dict) and "cod" in d and "msg" in d:
        return str(d.get("cod")).strip(), str(d.get("msg") or "")
    return None


class ErroInventario(Exception):
    pass


def _qtde(qtde) -> str:
    """Quantidade com PONTO: o servidor recusa vírgula ("'0,67' is not a valid floating point value",
    testado 16/12/2026); com ponto aceita fração (0.67 entra como 0,67)."""
    q = str(qtde or "").strip().replace(",", ".")
    return q or "1"


class ApiInventario(WMCApi):

    def _cru(self, operacao: str, params: list[tuple]) -> str:
        return self.soap.chamar(operacao, [("pJSONConfig", self.json_config())] + params)

    # ---------------- abrir
    def localizar_inventario_aberto(self, nro: str) -> list[dict]:
        """Lista de produtos do inventário (com o que já foi contado). Erro -> ErroInventario(msg)."""
        texto = self._cru("LocalizarInventarioAberto", [("pNroInventario", str(nro))])
        if not texto:
            raise ErroInventario("Servidor não respondeu")
        d = ler_json(texto)
        e = _erro(d)
        if e:
            raise ErroInventario(e[1] or f"Erro {e[0]}")
        if not isinstance(d, dict):
            raise ErroInventario("Falha na resposta do servidor")
        return lista_fields(texto)

    def buscar_configuracoes_inventario(self) -> dict:
        """{"inv_finalizar": "T"/"F", "inv_exib_estoque": "T"/"F"}; o que faltar vira "F"."""
        try:
            d = campos(ler_json(self._cru("BuscarConfiguracoesInventario", [])))
        except Exception:  # noqa: BLE001 — o app original travava aqui; tratamos como "F"
            d = {}
        d = d if isinstance(d, dict) else {}
        return {k: str(d.get(k) or "F").strip().upper() for k in ("inv_finalizar", "inv_exib_estoque")}

    # ---------------- leituras
    def _ler(self, texto: str, por_barras: bool, codigo: str) -> RespostaLeitura:
        if not texto:
            return RespostaLeitura(False, "Produto não encontrado")
        d = ler_json(texto)
        e = _erro(d)
        if e:
            cod, msg = e
            if cod == COD_PEDIR_LOTE:
                prod = msg.split("|")[0].strip() if por_barras else codigo
                return RespostaLeitura(False, "Selecione o lote do produto", pedir_lote=True,
                                       codproduto_lote=prod)
            return RespostaLeitura(False, msg or f"Erro {cod}")
        item = campos(d)
        if not isinstance(item, dict) or not item:
            return RespostaLeitura(False, "Produto não encontrado")
        return RespostaLeitura(True, "", item=item)

    def leitura_cod_barras(self, nro_inv: str, codbarras: str, qtde: str, nrolote: int = 0) -> RespostaLeitura:
        texto = self._cru("EfetuarLeituraProdutoInventarioPorCodBarras", [
            ("pCodBarras", codbarras), ("pNroInventario", str(nro_inv)),
            ("pQtde", _qtde(qtde)), ("pNroLote", str(int(nrolote)))])
        return self._ler(texto, True, codbarras)

    def leitura_codigo(self, nro_inv: str, codproduto: str, qtde: str, nrolote: int = 0) -> RespostaLeitura:
        texto = self._cru("EfetuarLeituraProdutoInventarioPorCodigo", [
            ("pCodProduto", codproduto), ("pNroInventario", str(nro_inv)),
            ("pQtde", _qtde(qtde)), ("pNroLote", str(int(nrolote)))])
        return self._ler(texto, False, codproduto)

    def reset_leitura(self, nro_inv: str, codproduto: str, nrolote: int = 0) -> RespostaLeitura:
        """Zera a contagem de um produto (cod 1 = ok)."""
        texto = self._cru("EfetuarResetLeituraProdutoInventario", [
            ("pCodProduto", codproduto), ("pNroInventario", str(nro_inv)), ("pNroLote", str(int(nrolote)))])
        if not texto:
            return RespostaLeitura(False, "Produto não encontrado")
        e = _erro(ler_json(texto))
        if not e:
            return RespostaLeitura(False, "Falha na resposta do servidor")
        return RespostaLeitura(e[0] == "1", e[1])

    # ---------------- finalizar
    def finalizar_leitura_inventario(self, nro_inv: str) -> Retorno:
        texto = self._cru("FinalizarLeituraInventario", [("pNroInventario", str(nro_inv))])
        if not texto:
            return Retorno(False, "Sem retorno do servidor")
        return interpretar_retorno(texto)
