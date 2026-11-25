"""Hora oficial do programa: SEMPRE horário de Brasília (UTC-3), seja qual for o fuso do Windows do PC.

Pedido do usuário (18/11/2026). O Brasil não tem horário de verão desde 2019, então UTC-3 fixo é o
horário de Brasília o ano todo (não depende do banco de fusos do Windows nem do pacote tzdata no .exe).
Devolve data/hora "sem fuso" (naive), já convertida, para comparar com as datas guardadas.
"""
import datetime as dt

BRASILIA = dt.timezone(dt.timedelta(hours=-3), "Brasília")


def agora() -> dt.datetime:
    """Data e hora atuais em Brasília."""
    return dt.datetime.now(dt.timezone.utc).astimezone(BRASILIA).replace(tzinfo=None)


def hoje() -> dt.date:
    """Data de hoje em Brasília."""
    return agora().date()
