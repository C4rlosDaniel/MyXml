"""Camada única de controle de frequência das consultas à SEFAZ.

Regras oficiais (NT 2014.002 v1.40, itens 3.4 e 3.11.4; SAE-NFC-e v1.0.0):
- cStat 137 / ultNSU == maxNSU: aguardar no mínimo 1 hora antes de nova distribuição;
- cStat 656: CNPJ bloqueado por 1 hora, com backoff e jitter crescentes;
- consChNFe/consNSU: até 20 consultas por hora por CNPJ.

O estado é por CNPJ da empresa consultada (company_id + tipo), nunca por certificado.
Nenhuma chamada à SEFAZ deve acontecer sem passar por check()/reserve().
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.services.supabase_client import get_supabase_admin, maybe_data
from app.services import system_settings

INTERVALO_OFICIAL = timedelta(hours=1)
MARGEM_SEGURANCA = timedelta(minutes=5)
BACKOFF_BASE = timedelta(minutes=5)
BACKOFF_MAX = timedelta(minutes=60)
JITTER_MAX_SEGUNDOS = 60
REPETICOES_656_PARA_PAUSAR = 3
TIPOS = {"nfce", "nfe_recebida", "nfe_emitida", "nfse"}


class ThrottleBlocked(Exception):
    """A consulta não é permitida antes de ``liberado_em``."""

    def __init__(self, liberado_em: datetime, motivo: str) -> None:
        self.liberado_em = liberado_em
        self.motivo = motivo
        super().__init__(f"Próxima consulta liberada às {_hora_local(liberado_em)}")


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _hora_local(valor: datetime) -> str:
    try:
        from zoneinfo import ZoneInfo

        return valor.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%H:%M")
    except Exception:  # pragma: no cover - fallback determinístico
        return valor.strftime("%H:%M")


def _enabled() -> bool:
    if settings.sefaz_throttle_enabled:
        return True
    try:
        return bool(system_settings.get_automation().get("sefaz_throttle_enabled"))
    except Exception:
        return False

def proxima_liberacao(
    cstat: str | None,
    consecutivos_656: int,
    agora: datetime | None = None,
    jitter_segundos: float | None = None,
) -> datetime:
    """Calcula o próximo instante permitido após um cStat."""
    agora = agora or _agora()
    if cstat == "137":
        base = INTERVALO_OFICIAL + MARGEM_SEGURANCA
    elif cstat == "656":
        expoente = max(consecutivos_656 - 1, 0)
        backoff = min(BACKOFF_BASE * (2**expoente), BACKOFF_MAX)
        base = INTERVALO_OFICIAL + MARGEM_SEGURANCA + backoff
    else:
        return agora
    jitter = (
        random.uniform(0, JITTER_MAX_SEGUNDOS)
        if jitter_segundos is None
        else jitter_segundos
    )
    return agora + base + timedelta(seconds=jitter)


def _linha(company_id: str, document_type: str, client=None) -> dict:
    client = client or get_supabase_admin()
    dados = maybe_data(
        client.from_("sefaz_throttle_state")
        .select("*")
        .eq("company_id", company_id)
        .eq("document_type", document_type)
        .maybe_single()
        .execute()
    )
    if isinstance(dados, list):
        return dict(dados[0]) if dados else {}
    return dict(dados or {})


def _gravar(company_id: str, document_type: str, campos: dict, client=None) -> None:
    client = client or get_supabase_admin()
    Payload = {"company_id": company_id, "document_type": document_type, **campos}
    client.from_("sefaz_throttle_state").upsert(Payload, on_conflict="company_id,document_type").execute()


def estado(company_id: str, document_type: str, client=None) -> dict:
    """Estado atual para a UI (inclui a hora local de liberação)."""
    if not _enabled():
        return {
            "liberado_em": None,
            "liberado_as": None,
            "bloqueado": False,
            "ultimo_cstat": None,
            "consecutive_656": 0,
            "motivo": None,
            "pausado": False,
        }
    try:
        linha = _linha(company_id, document_type, client)
    except Exception:
        # Migration 0025 pode não estar aplicada; não quebrar a UI.
        linha = {}
    liberado = linha.get("next_allowed_at")
    try:
        dt = datetime.fromisoformat(str(liberado).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        dt = None
    return {
        "liberado_em": dt.isoformat() if dt else None,
        "liberado_as": _hora_local(dt) if dt else None,
        "bloqueado": bool(dt and dt > _agora()),
        "ultimo_cstat": linha.get("last_cstat"),
        "consecutive_656": int(linha.get("consecutive_656") or 0),
        "motivo": linha.get("pause_reason"),
        "pausado": bool(linha.get("paused")),
    }


def check(company_id: str, document_type: str, agora: datetime | None = None, client=None) -> None:
    """Bloqueia a consulta se a janela ainda não foi liberada."""
    if not _enabled():
        return
    if document_type not in TIPOS:
        raise ValueError("Tipo de documento inválido para throttle.")
    linha = _linha(company_id, document_type, client)
    valor = linha.get("next_allowed_at")
    if not valor:
        return
    try:
        liberado = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return
    if liberado.tzinfo is None:
        liberado = liberado.replace(tzinfo=timezone.utc)
    if (agora or _agora()) < liberado:
        raise ThrottleBlocked(liberado, str(linha.get("pause_reason") or linha.get("last_cstat") or "janela bloqueada"))


def reserve(company_id: str, document_type: str, client=None) -> None:
    """Marca o início de uma tentativa."""
    if not _enabled():
        return
    _gravar(company_id, document_type, {"last_attempt_at": _agora().isoformat()}, client)


def registrar_resposta(
    company_id: str,
    document_type: str,
    cstat: str | None,
    *,
    agora: datetime | None = None,
    jitter_segundos: float | None = None,
    client=None,
) -> dict:
    """Atualiza o estado em toda resposta da SEFAZ."""
    if not _enabled():
        return {}
    agora = agora or _agora()
    anterior = _linha(company_id, document_type, client)
    consecutivos = int(anterior.get("consecutive_656") or 0)
    if cstat == "656":
        consecutivos += 1
    else:
        consecutivos = 0
    liberado = proxima_liberacao(cstat, consecutivos, agora, jitter_segundos)
    # Um retorno bem-sucedido (137/138/200) tira o CNPJ da pausa automaticamente.
    pausado = cstat == "656" and consecutivos >= REPETICOES_656_PARA_PAUSAR
    motivo = (
        "SEFAZ bloqueou o CNPJ várias vezes consecutivas (656); agendamento pausado."
        if pausado
        else (str(cstat) if cstat else None)
    )
    _gravar(company_id, document_type, {
        "last_cstat": cstat,
        "consecutive_656": consecutivos,
        "last_attempt_at": agora.isoformat(),
        "next_allowed_at": liberado.isoformat(),
        "paused": pausado,
        "pause_reason": motivo,
    }, client)
    return estado(company_id, document_type, client)


