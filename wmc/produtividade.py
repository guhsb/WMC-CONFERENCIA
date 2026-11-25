"""Produtividade do conferente (pedido do usuário, 25/11/2026): quantos pedidos a pessoa conferiu no dia,
quanto tempo cada um levou e quanto tempo ela passou bipando no total.

Guardado NESTE PC em %APPDATA%\\WMC Conferencia\\historico_conferencias.json (o servidor WMC não informa
quem conferiu nem o tempo). Uma linha por conferência FINALIZADA; guarda os últimos 120 dias.
Tempo = da abertura da conferência (inicios_conferencia.json) até o "Sim" do finalizar.
"""
from __future__ import annotations

import datetime as dt
import json
import os

from .config import PASTA_DADOS
from .hora import agora

ARQ_HISTORICO = os.path.join(PASTA_DADOS, "historico_conferencias.json")
DIAS_GUARDADOS = 120


def _ler_data(txt) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(txt))
    except ValueError:
        return None


def carregar() -> list[dict]:
    try:
        with open(ARQ_HISTORICO, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def registrar(usuario: str, nro: int, tipo: int, nroloteconf: int, inicio: dt.datetime,
              fim: dt.datetime, situacao: str = "", cliente: str = "", produtos: int = 0,
              unidades: float = 0.0) -> None:
    """Grava uma conferência finalizada. Nunca levanta erro (não pode atrapalhar o finalizar)."""
    try:
        hist = carregar()
        # a mesma conferência finalizada de novo (ex.: Voltar e finalizar outra vez) substitui a anterior
        hist = [h for h in hist if not (h.get("nroloteconf") == nroloteconf and h.get("usuario") == usuario)]
        hist.append({
            "usuario": usuario, "nro": nro, "tipo": tipo, "nroloteconf": nroloteconf,
            "cliente": cliente, "situacao": situacao,
            "inicio": inicio.replace(microsecond=0).isoformat(),
            "fim": fim.replace(microsecond=0).isoformat(),
            "segundos": max(0, int((fim - inicio).total_seconds())),
            "produtos": int(produtos), "unidades": float(unidades),
        })
        limite = agora() - dt.timedelta(days=DIAS_GUARDADOS)
        hist = [h for h in hist if (_ler_data(h.get("fim")) or limite) >= limite]
        os.makedirs(PASTA_DADOS, exist_ok=True)
        tmp = ARQ_HISTORICO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, indent=1)
        os.replace(tmp, ARQ_HISTORICO)
    except Exception:  # noqa: BLE001
        pass


def do_dia(usuario: str, dia: dt.date) -> list[dict]:
    """Conferências do usuário finalizadas no dia (mais recente primeiro)."""
    u = (usuario or "").strip().upper()
    itens = [h for h in carregar()
             if str(h.get("usuario", "")).strip().upper() == u
             and (_ler_data(h.get("fim")) or dt.datetime.min).date() == dia]
    itens.sort(key=lambda h: str(h.get("fim", "")), reverse=True)
    return itens


def resumo(itens: list[dict]) -> dict:
    """Totais de uma lista de conferências: quantidade, tempo bipando, média, mais rápida/lenta."""
    segs = [int(h.get("segundos") or 0) for h in itens]
    total = sum(segs)
    return {
        "pedidos": len(itens), "segundos": total,
        "media": total / len(segs) if segs else 0,
        "mais_rapido": min(segs) if segs else 0, "mais_lento": max(segs) if segs else 0,
        "unidades": sum(float(h.get("unidades") or 0) for h in itens),
        "primeiro": min((str(h.get("inicio", "")) for h in itens), default=""),
    }
