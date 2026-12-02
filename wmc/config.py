"""Configurações salvas em %APPDATA%\\WMC Conferencia\\config.json.

A senha NÃO vai para o JSON: fica no Gerenciador de Credenciais do Windows (keyring).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields

try:
    import keyring
except ImportError:  # sem keyring a senha simplesmente não é lembrada
    keyring = None

PASTA_DADOS = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "WMC Conferencia")
ARQUIVO_CONFIG = os.path.join(PASTA_DADOS, "config.json")
PASTA_LOGS = os.path.join(PASTA_DADOS, "logs")
SERVICO_CREDENCIAL = "WMC Conferencia"


@dataclass
class Config:
    # Campos do TConfigVO do app Android
    urlIntegracao: str = ""
    impressora: str = ""
    padraoLeitura: str = "L"     # L = Leitora, M = Manual
    leituraCampoFoco: str = "P"  # P = Cód. Produtos, B = Cód. Barras
    usuario: str = ""
    datalogin: str = ""
    nrolote: int = 0             # nº da conferência em andamento
    # Extras da versão Windows
    timeout: int = 30
    pausaFimLeituraMs: int = 100
    intervaloTeclasMs: int = 30
    tamanhosEnvioImediato: str = "8,13,14"
    tipoConferencia: int = 1     # 1 Pedidos, 2 Romaneios, 3 Lotes de Carga (PREF_TIPO do app)
    lotes: bool = False          # login cod 2 = empresa usa Lotes de Carga
    proxleitura: int = 0         # contador global de leituras (Proxima_LeituraVO do app)
    tema: str = "claro"          # "claro" ou "escuro"
    somBipe: bool = True         # som de acerto quando o servidor confirma a leitura
    somAcerto: str = ""          # "" = Padrão; senão nome do WAV em assets/sons/acerto (25/11/2026)
    somErro: str = ""            # "" = Padrão; senão nome do WAV em assets/sons/erro
    # Cliente (código, nome, cidade) no topo da conferência de pedidos. Vem do LocalizarVolumes
    # (operação das etiquetas); testado no servidor real em 18/11/2026 a pedido do usuário.
    # (nome novo de propósito: o antigo "mostrarCliente" ficou gravado como false em 18/11 e é ignorado)
    clienteNoTopo: bool = True
    etiquetaLarguraMm: int = 100  # etiqueta própria (uma por volume)
    etiquetaAlturaMm: int = 50

    # Só em memória (não vai para o arquivo): MD5 da senha do login atual.
    senhaMD5 = ""

    @classmethod
    def carregar(cls) -> "Config":
        try:
            with open(ARQUIVO_CONFIG, encoding="utf-8") as f:
                dados = json.load(f)
        except (OSError, ValueError):
            return cls()
        validos = {f.name: f.type for f in fields(cls)}
        limpos = {k: v for k, v in dados.items() if k in validos}
        for k in ("nrolote", "proxleitura", "tipoConferencia"):
            try:
                limpos[k] = int(limpos.get(k) or 0)
            except (TypeError, ValueError):
                limpos.pop(k, None)
        if limpos.get("padraoLeitura") not in ("L", "M"):
            limpos.pop("padraoLeitura", None)
        if limpos.get("leituraCampoFoco") not in ("P", "B"):
            limpos.pop("leituraCampoFoco", None)
        c = cls(**limpos)
        if c.tipoConferencia not in (1, 2, 3):
            c.tipoConferencia = 1
        return c

    def salvar(self) -> None:
        os.makedirs(PASTA_DADOS, exist_ok=True)
        with open(ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)

    # ---- senha protegida ----
    def ler_senha(self) -> str:
        if not keyring or not self.usuario:
            return ""
        try:
            return keyring.get_password(SERVICO_CREDENCIAL, self.usuario) or ""
        except Exception:
            return ""

    def esquecer_login(self) -> None:
        """"Sair" (pedido do usuário, 25/11/2026): apaga a senha guardada e o usuário, para o próximo
        conferente achar o login em branco."""
        if keyring and self.usuario:
            try:
                keyring.delete_password(SERVICO_CREDENCIAL, self.usuario)
            except Exception:
                pass
        self.usuario = ""
        self.senhaMD5 = ""
        self.salvar()

    def gravar_senha(self, senha: str) -> None:
        if not keyring or not self.usuario:
            return
        try:
            keyring.set_password(SERVICO_CREDENCIAL, self.usuario, senha)
        except Exception:
            pass
