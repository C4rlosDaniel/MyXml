"""Consulta de NF-e emitidas em background (somente leitura).

Cada chave é consultada no autorizador da UF e salva na hora (Storage + banco).
O índice da última chave processada é gravado após cada item, então uma busca
pode ser retomada exatamente de onde parou. Nenhum evento é transmitido.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone

from app.config import settings
from app.services import document_enrichment, document_papeis, nfe_consulta, nfe_distribuicao
from app.services.document_index_schema import tem_colunas_filtros, tem_colunas_papeis
from app.services.supabase_client import get_supabase_admin, maybe_data

logger = logging.getLogger("myxml.nfe.emitidas")

MAX_CHAVES_POR_EXECUCAO = 100
ORCAMENTO_SEGUNDOS = 9 * 60
INTERVALO_CANCELAMENTO = 5.0
INTERVALO_HEARTBEAT = 20.0
SEGUNDOS_SEM_SINAL = 180


class TempoEsgotado(Exception):
    """A etapa terminou; a próxima continua do índice salvo."""


class ExecucaoCancelada(Exception):
    """O usuário encerrou a consulta."""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atualizar(job_id: str, **campos: object) -> None:
    campos.setdefault("atualizado_em", _agora())
    get_supabase_admin().from_("nfe_emitidas_runs").update(campos).eq("id", job_id).execute()


def sem_sinal(valor: object, segundos: int) -> bool:
    if not valor:
        return True
    try:
        quando = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return True
    if quando.tzinfo is None:
        quando = quando.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - quando).total_seconds() > segundos


def marcar_interrompidas(
    company_id: str | None = None, segundos: int = SEGUNDOS_SEM_SINAL
) -> int:
    client = get_supabase_admin()
    consulta = (
        client.from_("nfe_emitidas_runs")
        .select("id, atualizado_em")
        .eq("status", "executando")
    )
    if company_id:
        consulta = consulta.eq("company_id", company_id)
    antigos = [
        linha
        for linha in (consulta.execute().data or [])
        if sem_sinal(linha.get("atualizado_em"), segundos)
    ]
    for linha in antigos:
        client.from_("nfe_emitidas_runs").update({
            "status": "interrompido",
            "mensagem": "A consulta anterior foi interrompida. Inicie novamente para continuar.",
            "finished_at": _agora(),
            "atualizado_em": _agora(),
        }).eq("id", linha["id"]).eq("status", "executando").execute()
    return len(antigos)


def _dormir(segundos: float, cancelado) -> None:
    limite = time.monotonic() + segundos
    while True:
        if cancelado():
            raise ExecucaoCancelada()
        restante = limite - time.monotonic()
        if restante <= 0:
            return
        time.sleep(min(restante, 1.0))


def _consultar(cliente: nfe_consulta.ConsultaProtocoloClient, chave: str, cancelado) -> bytes:
    """Duas tentativas; rejeições definitivas não repetem."""
    ultimo_erro: nfe_consulta.ConsultaError | None = None
    for tentativa in range(1, 3):
        if cancelado():
            raise ExecucaoCancelada()
        try:
            return cliente.consultar(chave)
        except nfe_consulta.ConsultaError as exc:
            ultimo_erro = exc
            if exc.cstat in nfe_consulta.PERMANENTES:
                raise
            if tentativa < 2:
                _dormir(2.0 * tentativa, cancelado)
    assert ultimo_erro is not None
    raise ultimo_erro


def executar(job_id: str) -> None:
    client = get_supabase_admin()
    job = maybe_data(
        client.from_("nfe_emitidas_runs")
        .select("*")
        .eq("id", job_id)
        .maybe_single()
        .execute()
    )
    if not job or job.get("status") != "executando":
        return

    def falhar(mensagem: str) -> None:
        _atualizar(job_id, status="falhou", mensagem=mensagem, finished_at=_agora())
        logger.error("job NF-e emitida %s falhou: %s", job_id, mensagem)

    if not settings.nfe_enabled:
        falhar("Módulo NF-e desabilitado.")
        return

    empresa = str(job["company_id"])
    outro = (
        client.from_("nfe_emitidas_runs")
        .select("id, atualizado_em")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .neq("id", job_id)
        .execute()
        .data
        or []
    )
    if any(
        not sem_sinal(linha.get("atualizado_em"), SEGUNDOS_SEM_SINAL) for linha in outro
    ):
        falhar("Já existe uma consulta de NF-e emitida em andamento para esta empresa.")
        return

    inicio_execucao = time.monotonic()
    ultima_verificacao = 0.0
    ultimo_heartbeat = 0.0
    cancelado_cache = False
    progresso_atual = 5
    consultadas = 0
    ja_existiam = 0
    erros = 0
    ignoradas_pertencimento = 0
    linhas: list[str] = []

    def _cancelado() -> bool:
        nonlocal ultima_verificacao, ultimo_heartbeat, cancelado_cache

        if time.monotonic() - inicio_execucao > ORCAMENTO_SEGUNDOS:
            raise TempoEsgotado()

        agora = time.monotonic()
        if agora - ultimo_heartbeat > INTERVALO_HEARTBEAT:
            _atualizar(job_id)
            ultimo_heartbeat = agora
        if agora - ultima_verificacao < INTERVALO_CANCELAMENTO:
            return cancelado_cache

        atual = maybe_data(
            client.from_("nfe_emitidas_runs")
            .select("status")
            .eq("id", job_id)
            .maybe_single()
            .execute()
        )
        ultima_verificacao = agora
        cancelado_cache = not atual or atual.get("status") != "executando"
        return cancelado_cache

    def log(mensagem: str) -> None:
        if _cancelado():
            raise ExecucaoCancelada()
        linhas.append(mensagem)
        if len(linhas) % 5 == 0:
            _atualizar(job_id, log="\n".join(linhas[-150:]))

    def atualizar_progresso(indice: int, total: int) -> None:
        nonlocal progresso_atual
        if _cancelado():
            raise ExecucaoCancelada()
        total = max(total, 1)
        percentual = 10 + int((min(max(indice, 0), total) / total) * 85)
        if percentual >= progresso_atual + 4 or percentual >= 99:
            progresso_atual = min(percentual, 99)
            _atualizar(
                job_id,
                progresso=progresso_atual,
                consultadas=consultadas,
                ja_existiam=ja_existiam,
                erros=erros,
            )

    try:
        _atualizar(
            job_id,
            status="executando",
            progresso=5,
            mensagem=None,
            finished_at=None,
            log="Consultando o autorizador da SEFAZ (NF-e emitida)...",
        )

        empresa_row = maybe_data(
            client.from_("companies")
            .select("cnpj")
            .eq("id", empresa)
            .maybe_single()
            .execute()
        )
        cnpj = re.sub(r"\D", "", str((empresa_row or {}).get("cnpj") or ""))
        if len(cnpj) != 14:
            falhar("CNPJ da empresa não configurado. Atualize o cadastro para consultar NF-e.")
            return

        chaves = list(job.get("chaves") or [])
        total = int(job.get("total") or len(chaves))
        indice = max(int(job.get("indice") or 0), 0)
        if indice >= total:
            _atualizar(
                job_id,
                status="concluido",
                progresso=100,
                mensagem="Todas as chaves já foram consultadas.",
                log="\n".join(linhas),
                finished_at=_agora(),
            )
            return

        if total > MAX_CHAVES_POR_EXECUCAO:
            log(
                f"  {total} chaves recebidas; consultando até a de número "
                f"{MAX_CHAVES_POR_EXECUCAO} nesta etapa."
            )

        try:
            cliente = nfe_consulta.ConsultaProtocoloClient(empresa)
        except Exception:  # noqa: BLE001 - certificado/configuração
            logger.exception("job NF-e emitida %s: falha ao abrir o certificado", job_id)
            falhar(
                "Não foi possível abrir o certificado A1 da empresa. "
                "Confira o certificado e tente novamente."
            )
            return

        parar_no_indice: int | None = None
        while indice < total:
            if _cancelado():
                raise ExecucaoCancelada()

            chave = str(chaves[indice] or "")
            numero_item = indice + 1
            try:
                chave = nfe_consulta.normalizar_chave(chave)
            except nfe_consulta.ConsultaError as exc:
                erros += 1
                log(f"[{numero_item}/{total}] chave inválida: {exc}")
                indice += 1
                _atualizar(
                    job_id,
                    indice=indice,
                    erros=erros,
                    progresso=min(99, 10 + int((indice / total) * 85)),
                )
                continue

            try:
                xml = _consultar(cliente, chave, _cancelado)
            except nfe_consulta.ConsultaError as exc:
                erros += 1
                log(f"[{numero_item}/{total}] {exc}")
                if exc.cstat in nfe_consulta.PERMANENTES:
                    # Não vale repetir: segue para a próxima chave.
                    indice += 1
                    _atualizar(job_id, indice=indice, erros=erros)
                    continue
                parar_no_indice = indice
                break

            try:
                dados = nfe_distribuicao.interpretar_documento(xml)
            except nfe_distribuicao.DistribuicaoError as exc:
                erros += 1
                log(f"[{numero_item}/{total}] XML inválido: {exc}")
                indice += 1
                _atualizar(job_id, indice=indice, erros=erros)
                continue

            if re.sub(r"\D", "", dados.emitente_cnpj or "") != cnpj:
                ignoradas_pertencimento += 1
                log(
                    f"[{numero_item}/{total}] documento ignorado por não pertencer ao CNPJ da empresa"
                )
                indice += 1
                _atualizar(
                    job_id,
                    indice=indice,
                    erros=erros,
                    progresso=min(99, 10 + int((indice / total) * 85)),
                )
                continue

            chave = dados.chave or chave
            caminho = f"{empresa}/nfe/emitidas/{chave}.xml"
            try:
                client.storage.from_(settings.storage_bucket).upload(
                    caminho,
                    xml,
                    {"upsert": "true", "content-type": "application/xml"},
                )
            except Exception as exc:  # noqa: BLE001 - Storage é infraestrutura
                erros += 1
                logger.warning(
                    "job NF-e emitida %s: Storage falhou na chave %s: %s",
                    job_id,
                    chave,
                    exc,
                )
                log(f"[{numero_item}/{total}] não foi possível guardar o XML")
                parar_no_indice = indice
                break

            linha = {
                "company_id": empresa,
                "chave": chave,
                "numero": dados.numero,
                "serie": dados.serie,
                "emitida_em": dados.emitida_em,
                "valor": dados.valor,
                "situacao": dados.situacao,
                "emitente_cnpj": dados.emitente_cnpj,
                "destinatario_cnpj": dados.destinatario_cnpj,
                "storage_path": caminho,
                "updated_at": _agora(),
            }
            existente = maybe_data(
                client.from_("nfe_emitidas_notes")
                .select("id, situacao")
                .eq("company_id", empresa)
                .eq("chave", chave)
                .maybe_single()
                .execute()
            )
            if existente:
                if existente.get("situacao") == "cancelada":
                    linha["situacao"] = "cancelada"
                client.from_("nfe_emitidas_notes").update(linha).eq(
                    "id", existente["id"]
                ).execute()
                ja_existiam += 1
            else:
                client.from_("nfe_emitidas_notes").insert(linha).execute()
                consultadas += 1

            # Enriquecimento do indice (best-effort).
            try:
                papel_info = document_papeis.classificar_papeis(xml, cnpj)
                idx_patch = {
                    "emitente_nome": getattr(dados, "emitente_nome", "") or None,
                    "destinatario_nome": getattr(dados, "destinatario_nome", "") or None,
                    "cfops": getattr(dados, "cfops", []) or [],
                    "finalidade": getattr(dados, "finalidade", "") or None,
                    "origem": "sefaz_consulta_chave",
                    "documento_nivel": "completo",
                    "updated_at": _agora(),
                }
                if tem_colunas_papeis(client) and papel_info.get("papeis"):
                    idx_patch["papeis"] = list(papel_info.get("papeis") or [])
                if tem_colunas_papeis(client) and papel_info.get("aba"):
                    idx_patch["aba"] = str(papel_info.get("aba"))
                if tem_colunas_filtros(client):
                    enriquecido = document_enrichment.enriquecer_nfe(xml, cnpj)
                    enriquecido.pop("situacao", None)  # situação vem de nfe_emitidas_notes
                    idx_patch.update(enriquecido)
                if not idx_patch.get("cfops"):
                    idx_patch.pop("cfops", None)
                idx_patch = {k: v for k, v in idx_patch.items() if v is not None}
                if idx_patch:
                    client.from_("document_index").update(idx_patch).eq("company_id", empresa).eq("document_type", "nfe_emitida").eq("document_key", chave).execute()
            except Exception:
                pass

            indice += 1
            _atualizar(
                job_id,
                indice=indice,
                consultadas=consultadas,
                ja_existiam=ja_existiam,
                erros=erros,
            )
            log(f"[{numero_item}/{total}] consultada")
            atualizar_progresso(indice, total)

        status_final = "concluido" if erros == 0 else "com_erros"
        mensagem = f"{consultadas} nota(s) consultada(s) até a chave {indice} de {total}."
        if ignoradas_pertencimento:
            mensagem += f" {ignoradas_pertencimento} documento(s) ignorado(s) por não pertencer(em) ao CNPJ."
        if parar_no_indice is not None:
            mensagem += " A consulta parou nesta chave; use 'Retomar' para continuar."
        _atualizar(
            job_id,
            status=status_final,
            progresso=100,
            consultadas=consultadas,
            ja_existiam=ja_existiam,
            erros=erros,
            mensagem=mensagem,
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )
    except TempoEsgotado:
        _atualizar(
            job_id,
            status="interrompido",
            progresso=progresso_atual,
            consultadas=consultadas,
            ja_existiam=ja_existiam,
            erros=erros,
            mensagem="O tempo desta etapa terminou. A consulta continua de onde parou.",
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )
        logger.info("job NF-e emitida %s pausado para continuar", job_id)
    except ExecucaoCancelada:
        logger.info("job NF-e emitida %s encerrado pelo usuário", job_id)
    except Exception:  # noqa: BLE001 - traduz falha para o usuário
        logger.exception("job NF-e emitida %s falhou", job_id)
        _atualizar(
            job_id,
            status="falhou",
            progresso=progresso_atual,
            consultadas=consultadas,
            ja_existiam=ja_existiam,
            erros=erros,
            mensagem="Não foi possível concluir a consulta. Tente novamente em instantes.",
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )
