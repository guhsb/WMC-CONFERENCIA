"""Camada SOAP 1.1 para o servidor WMC (Delphi/ISAPI).

Toda chamada é registrada (XML bruto de ida e volta) em
%APPDATA%\\WMC Conferencia\\logs\\soap-AAAA-MM-DD.log, para comparar com o app Android.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import requests

from .config import PASTA_LOGS
from .hora import agora, hoje

INTERFACES = {
    "IWMCAndroidConf": "urn:WMCAndroidIntf-IWMCAndroidConf",
    "IWMCConfEntrada": "urn:WMCConfEntradaIntf-IWMCConfEntrada",
}


class ErroServidor(Exception):
    """Falha de rede, HTTP ou SOAP Fault."""


def extrair_host(url_integracao: str) -> str:
    """Igual ao app: pega o 3º trecho ao separar por '/' (host:porta).
    Também aceita o endereço digitado sem 'http://'."""
    url = (url_integracao or "").strip()
    partes = url.split("/")
    if "//" in url and len(partes) > 2:
        return partes[2]
    return partes[0]


def montar_url(url_integracao: str, interface: str = "IWMCAndroidConf") -> str:
    host = extrair_host(url_integracao)
    if not host:
        raise ErroServidor("Url Integração não configurada.")
    return f"http://{host}/isapi/WMCAndroidConf.dll/soap/{interface}"


def md5(texto: str) -> str:
    # Igual ao utils/MD5.hash do app: hexadecimal em MAIÚSCULAS (termina com toUpperCase).
    return hashlib.md5(texto.encode("utf-8")).hexdigest().upper()


def objeto_delphi(classe: str, campos: dict, id_: int = 1) -> str:
    """Monta o JSON no estilo Delphi, igual às classes WS*VO do app:
    {"type":"UJsonClasses.<ClasseJava>","id":1,"fields":{...}}  (ex.: ClasseJava = "ConfigVO").
    Confirmado com o servidor real: precisa ser compacto (sem espaços)."""
    return json.dumps(
        {"type": f"UJsonClasses.{classe}", "id": id_, "fields": campos},
        ensure_ascii=False, separators=(",", ":"),
    )


def ler_json(texto: str):
    """Converte a resposta em JSON; se não for JSON, devolve o texto como veio."""
    try:
        return json.loads(texto)
    except (TypeError, ValueError):
        return texto


def campos(obj):
    """Tira o envelope Delphi ({"fields": {...}}) quando existir."""
    if isinstance(obj, dict) and isinstance(obj.get("fields"), dict):
        return obj["fields"]
    return obj


def lista_fields(texto: str) -> list[dict]:
    """Resposta tipo {"fields":{"FList":[{"fields":{...}}, ...]}} -> [{...}, ...]."""
    f = campos(ler_json(texto))
    if isinstance(f, dict):
        f = f.get("FList", [])
    return [campos(x) for x in f] if isinstance(f, list) else []


def _mascarar_senha(texto: str) -> str:
    return re.sub(r'("senha"\s*:\s*")([^"]{4})[^"]*(")', r"\1\2****\3", texto)


def _log(texto: str) -> None:
    try:
        os.makedirs(PASTA_LOGS, exist_ok=True)
        arq = os.path.join(PASTA_LOGS, f"soap-{hoje():%Y-%m-%d}.log")
        with open(arq, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
    except OSError:
        pass


class ClienteSoap:
    def __init__(self, url_integracao: str, timeout: int = 30):
        self.url_integracao = url_integracao
        self.timeout = timeout

    def chamar(self, operacao: str, parametros: dict | list[tuple] | None = None,
               interface: str = "IWMCAndroidConf", caminho: str | None = None) -> str:
        """parametros: dict ou lista de (nome, valor) — a lista permite repetir nome, como o app faz.
        Valores bool vão como xsd:boolean (true/false), int como xsd:int; o resto como xsd:string.
        caminho: trecho final da URL quando difere da interface (o app de Entradas faz isso nas
        operações de resposta crua: namespace IWMCConfEntrada, URL .../soap/IWMCAndroidConf)."""
        ns = INTERFACES[interface]
        url = montar_url(self.url_integracao, caminho or interface)
        soap_action = f"{ns}#{operacao}"
        itens = parametros.items() if isinstance(parametros, dict) else (parametros or [])
        partes = []
        for nome, valor in itens:
            if isinstance(valor, bool):
                partes.append(f'<{nome} xsi:type="xsd:boolean">{"true" if valor else "false"}</{nome}>')
            elif isinstance(valor, int):
                partes.append(f'<{nome} xsi:type="xsd:int">{valor}</{nome}>')
            else:
                partes.append(f'<{nome} xsi:type="xsd:string">{escape(str(valor))}</{nome}>')
        params_xml = "".join(partes)
        envelope = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<SOAP-ENV:Envelope'
            ' xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/"'
            ' xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
            ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
            ' xmlns:SOAP-ENC="http://schemas.xmlsoap.org/soap/encoding/">'
            '<SOAP-ENV:Body SOAP-ENV:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f'<NS1:{operacao} xmlns:NS1="{ns}">{params_xml}</NS1:{operacao}>'
            "</SOAP-ENV:Body></SOAP-ENV:Envelope>"
        )
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{soap_action}"',
            "Connection": "close",
        }

        inicio = time.perf_counter()
        _log(f"\n===== {agora():%Y-%m-%d %H:%M:%S} >>> {operacao}\n"
             f"URL: {url}\nSOAPAction: {soap_action}\n{_mascarar_senha(envelope)}")
        try:
            resp = requests.post(url, data=envelope.encode("utf-8"), headers=headers,
                                 timeout=self.timeout)
        except requests.RequestException as e:
            _log(f"<<< ERRO DE REDE: {e}")
            raise ErroServidor(f"Não foi possível falar com o servidor:\n{e}") from e

        ms = int((time.perf_counter() - inicio) * 1000)
        texto_resp = resp.content.decode(resp.encoding or "utf-8", errors="replace")
        _log(f"<<< HTTP {resp.status_code} ({ms} ms)\n{texto_resp}")
        return self._interpretar(resp.status_code, resp.content, texto_resp)

    @staticmethod
    def _interpretar(status: int, conteudo: bytes, texto: str) -> str:
        try:
            raiz = ET.fromstring(conteudo)
        except ET.ParseError:
            raise ErroServidor(f"Resposta inesperada do servidor (HTTP {status}):\n{texto[:500]}")

        def local(tag: str) -> str:
            return tag.rsplit("}", 1)[-1]

        corpo = next((el for el in raiz.iter() if local(el.tag) == "Body"), None)
        if corpo is None or len(corpo) == 0:
            raise ErroServidor(f"Resposta SOAP sem corpo (HTTP {status}).")
        primeiro = corpo[0]
        if local(primeiro.tag) == "Fault":
            msg = next((el.text for el in primeiro.iter() if local(el.tag) == "faultstring"), None)
            raise ErroServidor(f"Erro do servidor: {msg or texto[:500]}")
        if status >= 400:
            raise ErroServidor(f"HTTP {status}: {texto[:500]}")
        if len(primeiro) == 0:  # resposta sem elemento <return>
            return primeiro.text or ""
        return primeiro[0].text or ""
