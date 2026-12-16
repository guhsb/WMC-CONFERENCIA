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


def _tempo_unido(itens: list[dict]) -> int:
    """Segundos em que a pessoa esteve conferindo, SEM contar duas vezes o tempo em que conferiu vários
    pedidos juntos (02/12/2026: 3 pedidos do mesmo cliente abertos ao mesmo tempo)."""
    faixas = sorted((a, b) for a, b in ((_ler_data(h.get("inicio")), _ler_data(h.get("fim"))) for h in itens)
                    if a and b and b > a)
    total, ini, fim = 0, None, None
    for a, b in faixas:
        if fim is None or a > fim:
            if fim is not None:
                total += (fim - ini).total_seconds()
            ini, fim = a, b
        else:
            fim = max(fim, b)
    if fim is not None:
        total += (fim - ini).total_seconds()
    return int(total)


# ------------------------------------------------------------------ dados do banco (02/12/2026)
SQL_DIA = """
select c.nrolote, c.data, c.hora, c.datafin, c.horafin, c.situacao, p.nropedido, trim(cl.nome),
       (select sum(l.qtde_resultado) from conferenciasleitura l where l.nrolote = c.nrolote),
       (select count(distinct coalesce(l.codproduto_resultado, l.codproduto))
          from conferenciasleitura l where l.nrolote = c.nrolote)
  from conferencias c
  join usuarios u on u.codusuario = c.codusuario
  left join pedidos p on p.nroloteconf = c.nrolote
  left join clientes cl on cl.codcliente = p.codcliente
 where upper(trim(u.login)) = ? and c.data = ? and c.situacao in ('F', 'A')
"""


def do_dia_banco(usuario: str, dia: dt.date) -> list[dict]:
    """Conferências do usuário no dia, direto do banco do WMC (inclui as feitas no celular e em outros
    PCs). Só do PRÓPRIO login (pedido do usuário: cada um vê só a sua). Em andamento vem com fim = agora."""
    from . import banco
    u = (usuario or "").strip().upper()
    if not u:
        return []
    itens = []
    for (lote, d_ini, h_ini, d_fim, h_fim, sit, nro, cliente, unid, prods) in banco.consultar(SQL_DIA, (u, dia)):
        ini = dt.datetime.combine(d_ini, h_ini) if d_ini and h_ini else None
        if ini is None:
            continue
        andamento = sit != "F" or not (d_fim and h_fim)
        fim = agora().replace(tzinfo=None) if andamento else dt.datetime.combine(d_fim, h_fim)
        fim = max(fim, ini)
        itens.append({
            "usuario": u, "nro": int(nro or lote), "tipo": 1, "nroloteconf": int(lote),
            "cliente": cliente or "", "situacao": "Em andamento" if andamento else "Finalizada",
            "andamento": andamento,
            "inicio": ini.replace(microsecond=0).isoformat(), "fim": fim.replace(microsecond=0).isoformat(),
            "segundos": max(0, int((fim - ini).total_seconds())),
            "produtos": int(prods or 0), "unidades": float(unid or 0),
        })
    itens.sort(key=lambda h: h["inicio"], reverse=True)
    return itens


def do_dia_melhor(usuario: str, dia: dt.date) -> tuple[list[dict], str, str]:
    """(itens, origem, aviso). Usa o banco quando o acesso está configurado; senão (ou se falhar) o
    histórico deste PC. Rodar fora da tela (demora 1 a 4 s)."""
    from . import banco
    if banco.configurado():
        try:
            return do_dia_banco(usuario, dia), "banco", ""
        except Exception as e:  # noqa: BLE001
            return do_dia(usuario, dia), "local", f"Banco indisponível ({e}); mostrando o histórico deste PC."
    return do_dia(usuario, dia), "local", ""


def resumo(itens: list[dict]) -> dict:
    """Totais: pedidos FINALIZADOS, tempo conferindo (sem contar 2x o tempo de pedidos juntos), média,
    mais rápida/lenta. Conferências em andamento entram no tempo, não na contagem."""
    fin = [h for h in itens if not h.get("andamento")]
    segs = [int(h.get("segundos") or 0) for h in fin]
    total = _tempo_unido(itens)
    return {
        "pedidos": len(fin), "segundos": total,
        "media": _tempo_unido(fin) / len(segs) if segs else 0,
        "mais_rapido": min(segs) if segs else 0, "mais_lento": max(segs) if segs else 0,
        "unidades": sum(float(h.get("unidades") or 0) for h in itens),
        "primeiro": min((str(h.get("inicio", "")) for h in itens), default=""),
    }
