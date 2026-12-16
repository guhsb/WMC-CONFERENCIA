"""Leitura direta (SÓ LEITURA) do banco do WMC, para o "Meu Dia" (pedido do usuário, 02/12/2026).

Igual ao Emissor GNRE: o próprio programa abre o túnel SSH (sem PuTTY, sem Python no PC).
Diferença: o .exe da conferência é publicado num GitHub PÚBLICO, então NADA de senha, servidor ou
caminho do banco fica no código. Tudo vem de uma "chave de acesso" (texto WMCB1:...) colada UMA vez
por PC em Configurações e guardada no cofre do Windows (keyring). A chave é gerada no PC do fiscal
por docs/gerar_chave_banco.py (lê os .env de %USERPROFILE%\\.freedom).
"""
from __future__ import annotations

import base64
import json
import socket
import sys
import threading

try:
    import keyring
except ImportError:
    keyring = None

SERVICO = "WMC Conferencia - banco"
CONTA = "acesso"
PREFIXO = "WMCB1:"
CAMPOS = ("ssh_host", "ssh_porta", "ssh_usuario", "ssh_senha", "ssh_digital", "destino",
          "fb_database", "fb_usuario", "fb_senha")
OBRIGATORIOS = ("ssh_host", "ssh_usuario", "ssh_senha", "destino", "fb_database", "fb_usuario", "fb_senha")


class ErroBanco(Exception):
    pass


# ------------------------------------------------------------------ chave de acesso
def decodificar(texto: str) -> dict:
    t = "".join((texto or "").split())
    if not t.startswith(PREFIXO):
        raise ErroBanco("Chave inválida: deve começar com " + PREFIXO)
    try:
        d = json.loads(base64.urlsafe_b64decode(t[len(PREFIXO):] + "==").decode("utf-8"))
    except Exception:
        raise ErroBanco("Chave inválida (copie o texto inteiro, sem cortar).")
    faltam = [k for k in OBRIGATORIOS if not str(d.get(k) or "").strip()]
    if faltam:
        raise ErroBanco("Chave incompleta: falta " + ", ".join(faltam))
    return {k: str(d.get(k) or "").strip() for k in CAMPOS}


def codificar(d: dict) -> str:
    dados = json.dumps({k: str(d.get(k) or "") for k in CAMPOS}, separators=(",", ":"))
    return PREFIXO + base64.urlsafe_b64encode(dados.encode("utf-8")).decode().rstrip("=")


def ler_acesso() -> dict | None:
    if not keyring:
        return None
    try:
        t = keyring.get_password(SERVICO, CONTA)
        return decodificar(t) if t else None
    except Exception:
        return None


def configurado() -> bool:
    return ler_acesso() is not None


def gravar_chave(texto: str) -> dict:
    d = decodificar(texto)
    if not keyring:
        raise ErroBanco("Cofre de senhas do Windows indisponível.")
    keyring.set_password(SERVICO, CONTA, codificar(d))
    fechar()
    return d


def apagar_chave():
    fechar()
    if keyring:
        try:
            keyring.delete_password(SERVICO, CONTA)
        except Exception:
            pass


# ------------------------------------------------------------------ conexão
_trava = threading.Lock()
_tunel = None


def fechar():
    global _tunel
    t, _tunel = _tunel, None
    if t is not None:
        try:
            t.fechar()
        except Exception:
            pass


def _conectar(a: dict):
    """Conexão nova pelo túnel (o túnel fica aberto enquanto o programa estiver aberto)."""
    global _tunel
    import firebirdsql
    from .tunel import Tunel
    if _tunel is None or not _tunel.cli.get_transport() or not _tunel.cli.get_transport().is_active():
        fechar()
        dh, dp = a["destino"].rsplit(":", 1)
        try:
            _tunel = Tunel(a["ssh_host"], a.get("ssh_porta") or "22", a["ssh_usuario"], a["ssh_senha"],
                           dh, dp, a.get("ssh_digital", ""))
        except Exception as e:
            raise ErroBanco(f"Não consegui abrir o túnel até o servidor: {e}")
    # firebirdsql manda sys.argv[0] ao servidor; com acento ("Área de Trabalho") o Firebird recusa
    argv0 = sys.argv[0]
    sys.argv[0] = "WMCConferencia.exe"
    try:
        return firebirdsql.connect(
            host="127.0.0.1", port=_tunel.porta, database=a["fb_database"],
            user=a["fb_usuario"], password=a["fb_senha"], charset="WIN1252",
            isolation_level=firebirdsql.ISOLATION_LEVEL_READ_COMMITED_RO, timeout=30)
    finally:
        sys.argv[0] = argv0


def consultar(sql: str, params: tuple = ()) -> list[tuple]:
    """Roda um SELECT e devolve as linhas. Tenta 2 vezes (a 2ª com túnel novo). Use fora da tela (rodar)."""
    a = ler_acesso()
    if not a:
        raise ErroBanco("Acesso ao banco não configurado (Configurações › Banco de dados).")
    with _trava:
        ultimo = None
        for k in range(2):
            con = None
            try:
                con = _conectar(a)
                cur = con.cursor()
                cur.execute(sql, params)
                return cur.fetchall()
            except ErroBanco:
                raise
            except (OSError, socket.error, Exception) as e:  # noqa: BLE001
                ultimo = e
                fechar()
            finally:
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass
        raise ErroBanco(f"Erro ao consultar o banco: {ultimo}")


def testar() -> str:
    linhas = consultar("select count(*) from conferencias where data = current_date")
    return f"Banco OK · {linhas[0][0]} conferências hoje"
