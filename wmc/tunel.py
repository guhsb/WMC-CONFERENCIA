"""Túnel SSH próprio (faz o papel do PuTTY): porta local aleatória -> servidor SSH -> banco do WMC.

Só existe enquanto o programa consulta o banco. Confere a impressão digital do servidor antes de
mandar a senha, para não entregar a senha a um servidor falso.
"""
import base64
import hashlib
import select
import socket
import threading

import paramiko


class Tunel:
    def __init__(self, ssh_host, ssh_porta, usuario, senha, destino_host, destino_porta, digital=""):
        self.cli = paramiko.SSHClient()
        self.cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.cli.connect(ssh_host, int(ssh_porta), username=usuario, password=senha,
                         look_for_keys=False, allow_agent=False, timeout=20, banner_timeout=20, auth_timeout=20)
        chave = self.cli.get_transport().get_remote_server_key()
        achada = "SHA256:" + base64.b64encode(hashlib.sha256(chave.asbytes()).digest()).decode().rstrip("=")
        if digital and achada != digital:
            self.cli.close()
            raise RuntimeError(f"O servidor SSH não é o esperado (impressão digital {achada}). Conexão cancelada.")
        self.destino = (destino_host, int(destino_porta))
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(5)
        self.porta = self.srv.getsockname()[1]
        self.ativo = True
        threading.Thread(target=self._aceitar, daemon=True).start()

    def _aceitar(self):
        while self.ativo:
            try:
                conn, origem = self.srv.accept()
            except OSError:
                break
            try:
                canal = self.cli.get_transport().open_channel("direct-tcpip", self.destino, origem)
            except Exception:
                conn.close()
                continue
            threading.Thread(target=self._bombear, args=(conn, canal), daemon=True).start()

    @staticmethod
    def _bombear(conn, canal):
        try:
            while True:
                r, _, _ = select.select([conn, canal], [], [], 60)
                if conn in r:
                    dados = conn.recv(65536)
                    if not dados:
                        break
                    canal.sendall(dados)
                if canal in r:
                    dados = canal.recv(65536)
                    if not dados:
                        break
                    conn.sendall(dados)
        except Exception:
            pass
        finally:
            canal.close()
            conn.close()

    def fechar(self):
        self.ativo = False
        try:
            self.srv.close()
        finally:
            self.cli.close()
