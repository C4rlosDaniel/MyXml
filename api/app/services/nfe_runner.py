"""Busca de NF-e recebida no Ambiente Nacional em background (somente download).

Mesmo padrão do download de NFC-e e da busca de NFS-e: cada documento é salvo
na hora (Storage + banco), o último NSU é gravado após cada item e a execução
pode ser retomada de onde parou. Uma falha isolada não apaga o que já foi salvo.

A Distribuição DFe entrega resumos (``resNFe``); o XML completo é buscado por
``consChNFe`` — uma consulta, sem enviar manifestação nem qualquer evento.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.services import cnpj as cnpj_service, document_enrichment, document_papeis, nfe_distribuicao, sefaz_throttle
from app.services.document_index_schema import tem_colunas_filtros, tem_colunas_papeis
from app.services.document_ownership import nfe_recebida_pertence
from app.services.supabase_client import get_supabase_admin, maybe_data

logger = logging.getLogger("myxml.nfe")

TAMANHO_LOTE = 100
MAX_NSU_POR_EXECUCAO = 100
ORCAMENTO_SEGUNDOS = 9 * 60
INTERVALO_CANCELAMENTO = 5.0
INTERVALO_HEARTBEAT = 20.0
SEGUNDOS_SEM_SINAL = 180


class TempoEsgotado(Exception):
    """A etapa atingiu o tempo máximo; a próxima continua de onde parou."""


class ExecucaoCancelada(Exception):
    """O usuário encerrou a busca."""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _referencia_agora() -> datetime:
    return datetime.now(timezone.utc)


def _fora_da_janela_emissao(emitida_em: str | None, max_dias: int) -> bool:
    """True quando a data de emissão antecede a janela configurada (0 desativa)."""
    if max_dias <= 0 or not emitida_em:
        return False
    try:
        emitida = datetime.fromisoformat(str(emitida_em).replace("Z", "+00:00"))
    except ValueError:
        return False
    if emitida.tzinfo is None:
        emitida = emitida.replace(tzinfo=timezone.utc)
    return (_referencia_agora() - emitida) > timedelta(days=max_dias)


def _registrar_pendencia(client, *, company_id: str, chave: str, document_type: str = "nfe_recebida", origem: str | None = None, motivo: str | None = None) -> None:
    if not chave:
        return
    row = {
        "company_id": company_id,
        "document_type": document_type,
        "chave": chave,
        "origem": origem,
        "motivo": (motivo or "")[:500] or None,
        "ultimo_erro": (motivo or "")[:500] or None,
        "status": "pendente",
        "next_retry_at": (
            datetime.now(timezone.utc) + timedelta(hours=1)
        ).isoformat(),
        "updated_at": _agora(),
    }
    try:
        client.from_("nfe_pendencias").upsert(row, on_conflict="company_id,document_type,chave").execute()
    except Exception:
        pass


def _resolver_pendencia(client, *, company_id: str, chave: str, document_type: str = "nfe_recebida") -> None:
    if not chave:
        return
    try:
        client.from_("nfe_pendencias").update({"resolvido_at": _agora(), "updated_at": _agora()}).eq("company_id", company_id).eq("document_type", document_type).eq("chave", chave).execute()
    except Exception:
        pass


def _atualizar(job_id: str, **campos: object) -> None:
    campos.setdefault("atualizado_em", _agora())
    get_supabase_admin().from_("nfe_download_runs").update(campos).eq("id", job_id).execute()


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
    """Marca buscas 'executando' que pararam de dar sinal como 'interrompido'."""
    client = get_supabase_admin()
    consulta = (
        client.from_("nfe_download_runs")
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
        client.from_("nfe_download_runs").update({
            "status": "interrompido",
            "mensagem": "A busca anterior foi interrompida. Inicie novamente para "
            "continuar de onde parou.",
            "finished_at": _agora(),
            "atualizado_em": _agora(),
        }).eq("id", linha["id"]).eq("status", "executando").execute()
    return len(antigos)


def calcular_intervalo(
    ultimo_nsu: int,
    nsu_ini: int,
    nsu_fim: int,
    maximo: int = MAX_NSU_POR_EXECUCAO,
) -> tuple[int, int]:
    """Intervalo de NSUs desta execução, sem repetir o que já foi baixado.

    A primeira chamada do ``distDFe`` precisa usar ``ultNSU=0``. Enviar NSU 1
    para uma empresa sem cursor inicial faz a SEFAZ responder cStat 656
    (``Deve ser utilizado o ultNSU nas solicitações subsequentes``). Depois
    que o cursor existe, a próxima consulta começa em ``ultimo_nsu + 1``.
    """
    ultimo = int(ultimo_nsu or 0)
    solicitado = int(nsu_ini or 0)
    inicio = max(ultimo if ultimo == 0 else ultimo + 1, solicitado, 0)
    fim = int(nsu_fim or 0) or (inicio + TAMANHO_LOTE - 1)
    if fim < inicio:
        return inicio, inicio - 1
    if fim - inicio + 1 > maximo:
        fim = inicio + maximo - 1
    return inicio, fim


def formatar_data(valor: str | None) -> str:
    if not valor:
        return ""
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00")).strftime("%d/%m/%y")
    except ValueError:
        return str(valor)[:10]


def _salvar_estado(client, empresa: str, nsu: int, *, ambiente: str | None = None, max_nsu: int | None = None, ultimo_cstat: str | None = None, ultimo_erro: str | None = None) -> None:
    ambiente = (ambiente or settings.nfe_env or "producao").strip().lower()
    payload = {
        "company_id": empresa,
        "ultimo_nsu": nsu,
        "ambiente": ambiente,
        "updated_at": _agora(),
        "ultima_execucao_at": _agora(),
    }
    if max_nsu is not None:
        payload["max_nsu"] = int(max_nsu)
    if ultimo_cstat is not None:
        payload["ultimo_cstat"] = str(ultimo_cstat)
    if ultimo_erro is not None:
        payload["ultimo_erro"] = str(ultimo_erro)[:500]
    try:
        client.from_("nfe_sync_state").upsert(payload, on_conflict="company_id,ambiente").execute()
    except Exception:
        try:
            client.from_("nfe_sync_state").upsert(payload, on_conflict="company_id").execute()
        except Exception:
            payload.pop("ambiente", None); payload.pop("max_nsu", None); payload.pop("ultima_execucao_at", None); payload.pop("ultimo_cstat", None); payload.pop("ultimo_erro", None)
            client.from_("nfe_sync_state").upsert(payload, on_conflict="company_id").execute()


def _atualizar_sync_state(
    client,
    *,
    company_id: str,
    status: str,
    run_id: str | None,
    resultado: dict | None = None,
) -> None:
    now = _agora()
    row = {
        "company_id": company_id,
        "document_type": "nfe_recebida",
        "last_full_sync_at": now,
        "last_full_sync_status": status,
        "last_full_sync_run_id": run_id,
        "last_full_sync_result": resultado,
        "updated_at": now,
    }
    try:
        client.from_("document_sync_state").upsert(
            row, on_conflict="company_id,document_type"
        ).execute()
    except Exception:
        logger.warning("NF-e recebida: falha ao atualizar document_sync_state company=%s", company_id)


def _dormir(segundos: float, cancelado) -> None:
    limite = time.monotonic() + segundos
    while True:
        if cancelado():
            raise ExecucaoCancelada()
        restante = limite - time.monotonic()
        if restante <= 0:
            return
        time.sleep(min(restante, 1.0))


def _consultar(
    cliente: nfe_distribuicao.DistribuicaoClient,
    nsu: int,
    cancelado,
    empresa: str | None = None,
):
    """Duas tentativas para falhas transitórias; toda chamada passa pelo throttle."""
    ultimo_erro: nfe_distribuicao.DistribuicaoError | None = None
    for tentativa in range(1, 3):
        if cancelado():
            raise ExecucaoCancelada()
        if empresa:
            try:
                sefaz_throttle.check(empresa, "nfe_recebida")
            except sefaz_throttle.ThrottleBlocked as bloqueio:
                # Bloqueio local: não é resposta da SEFAZ, não altera o estado.
                raise nfe_distribuicao.DistribuicaoError(
                    str(bloqueio), "656"
                ) from bloqueio
            sefaz_throttle.reserve(empresa, "nfe_recebida")
        try:
            resposta = cliente.consultar(nsu)
            if empresa:
                sefaz_throttle.registrar_resposta(
                    empresa, "nfe_recebida", getattr(resposta, "cstat", None)
                )
            return resposta
        except nfe_distribuicao.DistribuicaoError as exc:
            if empresa:
                sefaz_throttle.registrar_resposta(empresa, "nfe_recebida", exc.cstat)
            ultimo_erro = exc
            if exc.cstat in nfe_distribuicao.PERMANENTES:
                raise
            if tentativa < 2:
                _dormir(2.0 * tentativa, cancelado)
    assert ultimo_erro is not None
    raise ultimo_erro


def _buscar_xml(
    cliente: nfe_distribuicao.DistribuicaoClient,
    chave: str,
    cancelado,
    empresa: str | None = None,
) -> bytes:
    """consChNFe é somente leitura; duas tentativas e o mesmo throttle."""
    ultimo_erro: nfe_distribuicao.DistribuicaoError | None = None
    for tentativa in range(1, 3):
        if cancelado():
            raise ExecucaoCancelada()
        if empresa:
            try:
                sefaz_throttle.check(empresa, "nfe_recebida")
            except sefaz_throttle.ThrottleBlocked as bloqueio:
                raise nfe_distribuicao.DistribuicaoError(str(bloqueio), "656") from bloqueio
            sefaz_throttle.reserve(empresa, "nfe_recebida")
        try:
            conteudo = cliente.consultar_chave(chave)
            if empresa:
                sefaz_throttle.registrar_resposta(empresa, "nfe_recebida", "200")
            return conteudo
        except nfe_distribuicao.DistribuicaoError as exc:
            if empresa:
                sefaz_throttle.registrar_resposta(empresa, "nfe_recebida", exc.cstat)
            ultimo_erro = exc
            if exc.cstat in nfe_distribuicao.PERMANENTES:
                raise
            if tentativa < 2:
                _dormir(2.0 * tentativa, cancelado)
    assert ultimo_erro is not None
    raise ultimo_erro


def _processar_evento(client, empresa: str, doc: nfe_distribuicao.DocZip) -> bool:
    """Registra localmente eventos recebidos (nunca transmite nada)."""
    chave = nfe_distribuicao.extrair_chave(doc.xml)
    if not chave:
        logger.info("evento NSU %s sem chave de acesso", doc.nsu)
        return False

    existentes = (
        client.from_("nfe_notes")
        .select("id, eventos")
        .eq("company_id", empresa)
        .eq("chave", chave)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not existentes:
        logger.info("evento NSU %s sem nota correspondente (%s)", doc.nsu, chave)
        return False

    nota = existentes[0]
    texto = doc.xml.decode("utf-8", errors="ignore").strip()
    atuais = nota.get("eventos") or ""
    if texto and texto not in atuais:
        atuais = "\n".join(parte for parte in [atuais, texto] if parte)
    campos: dict[str, object] = {"eventos": atuais, "updated_at": _agora()}
    if (
        b"cancelamento" in doc.xml.lower()
        or b"101101" in doc.xml
        or "CANCELAMENTO" in getattr(doc, "schema", "").upper()
    ):
        campos["situacao"] = "cancelada"

    caminho = f"{empresa}/nfe/eventos/{chave}-{doc.nsu}.xml"
    try:
        client.storage.from_(settings.storage_bucket).upload(
            caminho, doc.xml, {"upsert": "true", "content-type": "application/xml"}
        )
    except Exception as exc:  # noqa: BLE001 - o evento já está no banco
        logger.warning("evento NSU %s não foi guardado no Storage: %s", doc.nsu, exc)

    client.from_("nfe_notes").update(campos).eq("id", nota["id"]).execute()
    # Bloco 4: registra evento em nfe_eventos (idempotente)
    try:
        import re as _re
        xmlt = doc.xml.decode("utf-8", errors="ignore")
        tp = (_re.search(r"<tpEvento>(\d+)</tpEvento>", xmlt) or [None, ""])[1]
        seq = (_re.search(r"<nSeqEvento>(\d+)</nSeqEvento>", xmlt) or [None, "1"])[1]
        cstat = (_re.search(r"<cStat>(\d+)</cStat>", xmlt) or [None, None])[1]
        nprot = (_re.search(r"<nProt>(\d+)</nProt>", xmlt) or [None, None])[1]
        dhev = (_re.search(r"<dhEvento>([^<]+)</dhEvento>", xmlt) or [None, None])[1]
        xmot = (_re.search(r"<xMotivo>([^<]+)</xMotivo>", xmlt) or [None, None])[1]
        row = {
            "company_id": empresa,
            "chave": chave,
            "tp_evento": str(tp or "desconhecido"),
            "n_seq_evento": int(seq or 1),
            "dh_evento": dhev,
            "protocolo": nprot,
            "cstat": cstat,
            "xmotivo": xmot,
            "origem": "sefaz_distdfe",
            "xml_storage_path": caminho,
            "updated_at": _agora(),
        }
        client.from_("nfe_eventos").upsert(row, on_conflict="company_id,chave,tp_evento,n_seq_evento").execute()
    except Exception:
        pass
    return True


def executar(job_id: str, *, aplicar_janela_emissao: bool = True) -> None:
    client = get_supabase_admin()
    job = maybe_data(
        client.from_("nfe_download_runs")
        .select("*")
        .eq("id", job_id)
        .maybe_single()
        .execute()
    )
    if not job or job.get("status") != "executando":
        return

    linhas: list[str] = []

    def falhar(mensagem: str) -> None:
        linha_falha = f"Falha: {mensagem}"
        if not linhas or linhas[-1] != linha_falha:
            linhas.append(linha_falha)
        _atualizar(
            job_id,
            status="falhou",
            mensagem=mensagem,
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )
        logger.error("job NF-e %s falhou: %s", job_id, mensagem)

    if not settings.nfe_enabled:
        falhar("Módulo NF-e desabilitado.")
        return

    empresa = str(job["company_id"])
    outro = (
        client.from_("nfe_download_runs")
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
        falhar("Já existe uma busca NF-e em andamento para esta empresa.")
        return

    inicio_execucao = time.monotonic()
    ultima_verificacao = 0.0
    ultimo_heartbeat = 0.0
    cancelado_cache = False
    progresso_atual = 5
    baixadas = 0
    ja_existiam = 0
    erros = 0
    ignoradas_pertencimento = 0
    ignoradas_janela = 0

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
            client.from_("nfe_download_runs")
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

    def atualizar_progresso(atual: int, inicio: int, fim: int) -> None:
        nonlocal progresso_atual
        if _cancelado():
            raise ExecucaoCancelada()
        total = max(fim - inicio + 1, 1)
        percentual = 10 + int((min(max(atual - inicio, 0), total) / total) * 85)
        if percentual >= progresso_atual + 4 or percentual >= 99:
            progresso_atual = min(percentual, 99)
            _atualizar(
                job_id,
                progresso=progresso_atual,
                baixadas=baixadas,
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
            log="Consultando a SEFAZ (NF-e recebida)...",
        )

        empresa_row = maybe_data(
            client.from_("companies")
            .select("cnpj")
            .eq("id", empresa)
            .maybe_single()
            .execute()
        )
        cnpj = cnpj_service.normalizar((empresa_row or {}).get("cnpj"))
        if not cnpj_service.valido(cnpj):
            # Erro terminal de cadastro: NAO consultar a SEFAZ e NAO tocar o NSU.
            logger.warning(
                "job NF-e %s: CNPJ invalido (%s) para empresa %s",
                job_id, cnpj_service.motivo_invalido(cnpj), empresa,
            )
            falhar(
                "O CNPJ cadastrado para esta empresa é inválido "
                f"({cnpj_service.motivo_invalido(cnpj)}). "
                "Corrija em Empresas e tente novamente."
            )
            return

        estado = maybe_data(
            client.from_("nfe_sync_state")
            .select("ultimo_nsu")
            .eq("company_id", empresa)
            .maybe_single()
            .execute()
        )
        ultimo = int(estado["ultimo_nsu"]) if estado else 0
        nsu_fim_solicitado = int(job.get("nsu_fim") or 0)
        inicio, fim = calcular_intervalo(
            ultimo, int(job.get("nsu_ini") or 0), nsu_fim_solicitado
        )
        if fim < inicio:
            _atualizar(
                job_id,
                status="concluido",
                progresso=100,
                mensagem="Nenhum NSU novo para buscar.",
                log="\n".join(linhas),
                finished_at=_agora(),
            )
            return

        log(f"  Buscando NSU {inicio} a {fim} (ambiente {settings.nfe_env}).")
        # A busca automática mantém o fluxo histórico sem corte de idade; a janela
        # de emissão é aplicada somente às buscas manuais.
        janela_dias = (
            max(int(settings.nfe_max_age_days or 0), 0)
            if aplicar_janela_emissao
            else 0
        )
        if janela_dias > 0:
            log(
                f"  Janela de emissão: últimos {janela_dias} dias "
                "(documentos mais antigos avançam o NSU sem baixar o XML completo)."
            )
        if nsu_fim_solicitado and nsu_fim_solicitado > fim:
            log(f"  Limite de {MAX_NSU_POR_EXECUCAO} NSUs por busca; paramos no {fim}.")

        try:
            cliente = nfe_distribuicao.DistribuicaoClient(empresa, cnpj)
        except Exception:  # noqa: BLE001 - certificado/configuração
            logger.exception("job NF-e %s: falha ao abrir o certificado", job_id)
            falhar(
                "Não foi possível abrir o certificado A1 da empresa. "
                "Confira o certificado e tente novamente."
            )
            return

        ultimo_ok = ultimo
        parou_em: int | None = None
        classificacao_erro = ""
        nsu = inicio

        def _pular_por_janela(item_nsu: int, emitida_em: str | None) -> bool:
            nonlocal ultimo_ok, nsu, processados, ignoradas_janela
            if not _fora_da_janela_emissao(emitida_em, janela_dias):
                return False
            ignoradas_janela += 1
            data = formatar_data(emitida_em)
            quando = f"do dia {data}" if data else "sem data de emissão"
            log(
                f"[{item_nsu}] documento {quando} fora da janela de {janela_dias} dias; "
                "ignorado sem consultar/armazenar o XML completo"
            )
            # Avança o cursor para não ficar preso no documento antigo.
            ultimo_ok = item_nsu
            _salvar_estado(client, empresa, item_nsu)
            nsu = item_nsu + 1
            processados += 1
            atualizar_progresso(nsu, inicio, fim)
            return True

        while nsu <= fim:
            if _cancelado():
                raise ExecucaoCancelada()

            try:
                resposta = _consultar(cliente, nsu, _cancelado, empresa)
            except nfe_distribuicao.DistribuicaoError as exc:
                erros += 1
                cstat = exc.cstat or "?"
                log(f"[{nsu}] erro (cStat {cstat}): {exc}")
                if cstat == "656":
                    classificacao_erro = "limite_sefaz"
                    log("# A SEFAZ pediu uma pausa maior. Aguarde antes de tentar de novo.")
                elif cstat in nfe_distribuicao.PERMANENTES:
                    classificacao_erro = "rejeicao_cadastro"
                    log("# Rejeição da SEFAZ: corrija o cadastro/certificado antes de tentar.")
                else:
                    classificacao_erro = "transitorio"
                parou_em = nsu
                break

            if resposta.vazia:
                if str(resposta.cstat) == "138":
                    # 138 sem docZip e anomalia: repetir o mesmo NSU gera 656 (consumo indevido).
                    erros += 1
                    nsu_ajustado = int(resposta.ultimo_nsu or 0)
                    if nsu_ajustado <= nsu:
                        log(
                            f"[{nsu}] resposta 138 sem documentos interpretaveis e sem ultNSU; "
                            "interrompendo para nao repetir a consulta"
                        )
                        parou_em = nsu
                        break
                    log(
                        f"[{nsu}] resposta 138 sem documentos interpretaveis; "
                        f"avancando para o NSU {nsu_ajustado} para nao repetir a consulta"
                    )
                    if nsu_ajustado > ultimo_ok:
                        ultimo_ok = nsu_ajustado
                        _salvar_estado(
                            client,
                            empresa,
                            ultimo_ok,
                            max_nsu=resposta.max_nsu,
                            ultimo_cstat=resposta.cstat,
                        )
                    nsu = nsu_ajustado + 1
                    continue
                log(f"[{nsu}] sem documentos novos")
                # Persiste o ultNSU informado para a proxima execucao partir do ponto certo.
                _salvar_estado(
                    client,
                    empresa,
                    max(ultimo_ok, int(resposta.ultimo_nsu or 0)),
                    max_nsu=resposta.max_nsu,
                    ultimo_cstat=resposta.cstat,
                )
                break

            processados = 0
            for doc in resposta.documentos:
                if _cancelado():
                    raise ExecucaoCancelada()

                item_nsu = int(doc.nsu or 0)
                if item_nsu <= 0:
                    erros += 1
                    log(f"[{nsu}] documento sem NSU valido; interrompendo para nao perder dados")
                    parou_em = nsu
                    break
                if item_nsu < nsu:
                    log(f"[{item_nsu}] NSU ja processado; ignorando")
                    continue
                # Nao descartar por "fim": o NSU do CNPJ pode ser muito maior que o teto local
                # (ex.: empresa com historico longo). O lote da SEFAZ e que manda no intervalo.

                mensagem_log = ""

                if doc.eh_evento:
                    if _processar_evento(client, empresa, doc):
                        mensagem_log = f"[{item_nsu}] evento registrado"
                    else:
                        mensagem_log = f"[{item_nsu}] evento sem nota correspondente"

                elif not (doc.eh_resumo or doc.eh_nfe):
                    mensagem_log = f"[{item_nsu}] documento ignorado"

                else:
                    chave = nfe_distribuicao.extrair_chave(doc.xml)
                    xml = doc.xml
                    documento_nivel = "completo"
                    origem = "sefaz_distdfe"

                    pendencia_motivo = None
                    if doc.eh_resumo:
                        if not chave:
                            erros += 1
                            log(f"[{item_nsu}] resumo sem chave de acesso")
                            # Nao interrompe lote: avanca NSU para nao travar a fila.
                            ultimo_ok = item_nsu
                            _salvar_estado(client, empresa, item_nsu)
                            nsu = item_nsu + 1
                            processados += 1
                            atualizar_progresso(nsu, inicio, fim)
                            continue
                        try:
                            emitida_resumo = nfe_distribuicao.interpretar_documento(doc.xml).emitida_em
                        except nfe_distribuicao.DistribuicaoError:
                            emitida_resumo = None
                        if _pular_por_janela(item_nsu, emitida_resumo):
                            continue
                        try:
                            xml = _buscar_xml(cliente, chave, _cancelado, empresa)
                            documento_nivel = "completo"
                        except nfe_distribuicao.DistribuicaoError as exc:
                            # Falha de consChNFe: segue com resumo, mas so registra pendencia/log
                            # depois de confirmar que o documento pertence a empresa.
                            xml = doc.xml
                            documento_nivel = "resumo"
                            pendencia_motivo = str(exc)
                    else:
                        documento_nivel = "completo"

                    try:
                        dados = nfe_distribuicao.interpretar_documento(xml)
                    except nfe_distribuicao.DistribuicaoError as exc:
                        erros += 1
                        log(f"[{item_nsu}] XML invalido: {exc}")
                        from app.services import nfe_validation_service
                        nfe_validation_service.registrar_quarentena(client, company_id=empresa, xml_bytes=xml, motivo=str(exc), origem="distdfe_parse", chave=chave)
                        # Nao interrompe lote por item invalido; avanca NSU.
                        ultimo_ok = item_nsu
                        _salvar_estado(client, empresa, item_nsu)
                        nsu = item_nsu + 1
                        processados += 1
                        atualizar_progresso(nsu, inicio, fim)
                        continue

                    # Cobre XMLs completos entregues diretamente e resumos sem dhEmi
                    # cujo XML completo tenha data antiga.
                    if _pular_por_janela(item_nsu, dados.emitida_em):
                        continue

                    # resNFe é um documento oficial de metadados, não possui
                    # infNFe/protocolo completo e não deve ir para quarentena.
                    # A validação estrutural completa continua valendo para o XML.
                    from app.services import nfe_validation_service
                    if documento_nivel == "completo":
                        vr = nfe_validation_service.validar_xml_nfe(xml)
                        if not vr.ok:
                            erros += 1
                            log(f"[{item_nsu}] XML em quarentena: {vr.motivo}")
                            nfe_validation_service.registrar_quarentena(client, company_id=empresa, xml_bytes=xml, motivo=vr.motivo or 'invalid', origem="distdfe", chave=vr.chave or chave)
                            ultimo_ok = item_nsu
                            _salvar_estado(client, empresa, item_nsu)
                            nsu = item_nsu + 1
                            processados += 1
                            atualizar_progresso(nsu, inicio, fim)
                            continue
                        chave = vr.chave or chave

                    papel_info = document_papeis.classificar_papeis(xml, cnpj)
                    papeis_da_empresa = list(papel_info.get("papeis") or [])
                    pertence = nfe_recebida_pertence(dados, xml, cnpj, papeis_da_empresa)
                    # O Ambiente Nacional já filtrou o resNFe pelo CNPJ do
                    # certificado. O resumo pode não conter o destinatário.
                    # Alguns resNFe não trazem o destinatário; nesse caso o
                    # próprio distDFe autenticado é a evidência de interesse.
                    # Se o resumo trouxer CNPJ explícito de terceiro, porém,
                    # não devemos criar uma nota para a empresa errada.
                    resumo_texto = xml.decode("utf-8", errors="ignore")
                    resumo_cnpjs = [
                        re.sub(r"\D", "", valor)
                        for valor in re.findall(
                            r"<(?:[\w.-]+:)?(?:CNPJ|CNPJDest|CNPJEmitente|CNPJDestinatario)\b[^>]*>([^<]+)",
                            resumo_texto,
                            flags=re.IGNORECASE,
                        )
                    ]
                    if documento_nivel == "resumo" and not pertence and (
                        not resumo_cnpjs or cnpj in resumo_cnpjs
                    ):
                        pertence = True
                    if not pertence:
                        ignoradas_pertencimento += 1
                        mensagem_log = f"[{item_nsu}] documento ignorado por não pertencer ao CNPJ da empresa"
                        log(mensagem_log)
                        ultimo_ok = item_nsu
                        _salvar_estado(client, empresa, item_nsu)
                        nsu = item_nsu + 1
                        processados += 1
                        atualizar_progresso(nsu, inicio, fim)
                        continue

                    chave = dados.chave or chave or f"NSU-{item_nsu}"

                    if pendencia_motivo:
                        erros += 1
                        log(f"[{item_nsu}] XML completo indisponivel ({pendencia_motivo}); resumo salvo para complementar depois.")
                        _registrar_pendencia(client, company_id=empresa, chave=chave, document_type="nfe_recebida", origem="distdfe_resumo", motivo=pendencia_motivo)
                    caminho = None
                    if documento_nivel == "completo":
                        caminho = f"{empresa}/nfe/{item_nsu}.xml"
                        try:
                            client.storage.from_(settings.storage_bucket).upload(
                                caminho,
                                xml,
                                {"upsert": "true", "content-type": "application/xml"},
                            )
                        except Exception as exc:  # noqa: BLE001 - Storage e infraestrutura
                            erros += 1
                            logger.warning("job NF-e %s: Storage falhou no NSU %s: %s", job_id, item_nsu, exc)
                            log(f"[{item_nsu}] nao foi possivel guardar o XML; NSU nao avancado para retomar com seguranca")
                            classificacao_erro = "transitorio"
                            parou_em = item_nsu
                            break

                    import hashlib
                    xml_hash = hashlib.sha256(xml).hexdigest() if documento_nivel == "completo" else None
                    linha = {
                        "company_id": empresa,
                        "nsu": item_nsu,
                        "chave": chave,
                        "numero": dados.numero,
                        "serie": dados.serie,
                        "emitida_em": dados.emitida_em,
                        "valor": dados.valor,
                        "situacao": dados.situacao,
                        "emitente_cnpj": dados.emitente_cnpj,
                        "destinatario_cnpj": dados.destinatario_cnpj,
                        "storage_path": caminho,
                        "documento_nivel": documento_nivel,
                        "origem": origem,
                        "xml_hash": xml_hash,
                        "status_sefaz": dados.status_sefaz,
                        "motivo_sefaz": dados.motivo_sefaz,
                        "protocolo_sefaz": dados.protocolo_sefaz,
                        "contingencia_tipo": dados.contingencia_tipo,
                        "xml_disponivel": documento_nivel == "completo",
                        "updated_at": _agora(),
                    }
                    por_nsu = maybe_data(
                        client.from_("nfe_notes")
                        .select("id, situacao")
                        .eq("company_id", empresa)
                        .eq("nsu", item_nsu)
                        .maybe_single()
                        .execute()
                    )
                    por_chave = None
                    if not por_nsu:
                        por_chave = maybe_data(
                            client.from_("nfe_notes")
                            .select("id, situacao")
                            .eq("company_id", empresa)
                            .eq("chave", chave)
                            .maybe_single()
                            .execute()
                        )
                    existente = por_nsu or por_chave

                    def _upsert_nfe_note(payload: dict[str, object], existente_row: dict | None) -> None:
                        try:
                            if existente_row:
                                client.from_("nfe_notes").update(payload).eq("id", existente_row["id"]).execute()
                            else:
                                client.from_("nfe_notes").insert(payload).execute()
                        except Exception:
                            payload2 = dict(payload)
                            for _k in ("documento_nivel", "origem", "xml_hash", "status_sefaz", "motivo_sefaz", "protocolo_sefaz", "contingencia_tipo", "xml_disponivel"):
                                payload2.pop(_k, None)
                            if not payload2:
                                raise
                            if existente_row:
                                client.from_("nfe_notes").update(payload2).eq("id", existente_row["id"]).execute()
                            else:
                                client.from_("nfe_notes").insert(payload2).execute()

                    if existente:
                        if existente.get("situacao") == "cancelada":
                            linha["situacao"] = "cancelada"
                        linha.pop("nsu", None)  # nao muda o NSU original da nota
                        _upsert_nfe_note(linha, existente)
                        ja_existiam += 1
                    else:
                        _upsert_nfe_note(linha, None)
                        baixadas += 1

                    # Se a NF-e for emitida pela própria empresa, registra também como emitida conhecida.
                    try:
                        if dados.emitente_cnpj and cnpj and dados.emitente_cnpj == cnpj and chave:
                            emitida_row = {
                                "company_id": empresa,
                                "chave": chave,
                                "numero": dados.numero,
                                "serie": dados.serie,
                                "emitida_em": dados.emitida_em,
                                "valor": dados.valor,
                                "situacao": linha.get("situacao") or dados.situacao,
                                "emitente_cnpj": dados.emitente_cnpj,
                                "destinatario_cnpj": dados.destinatario_cnpj,
                                "storage_path": caminho,
                                "updated_at": _agora(),
                            }
                            ex_emit = maybe_data(
                                client.from_("nfe_emitidas_notes").select("id").eq("company_id", empresa).eq("chave", chave).maybe_single().execute()
                            )
                            if ex_emit:
                                client.from_("nfe_emitidas_notes").update(emitida_row).eq("id", ex_emit["id"]).execute()
                            else:
                                client.from_("nfe_emitidas_notes").insert(emitida_row).execute()
                    except Exception:
                        logger.warning("job NF-e %s: falha ao espelhar emitida chave=%s", job_id, chave)

                    # Ciencia automatica (Manifestacao do Destinatario 210210) - best effort.
                    # So registra quando ha consentimento/config habilitada para a empresa.
                    # Nao transmite para SEFAZ se manifestacao global estiver desligada (dry-run/auditoria).
                    try:
                        if "destinatario" in (papeis_da_empresa or []) and chave and len(str(chave)) == 44:
                            from app.services import manifestacao_service
                            cfg_rows = (
                                client.from_("document_sync_configs")
                                .select("owner_user_id,manifestacao_ciencia_auto,enabled")
                                .eq("company_id", empresa)
                                .eq("enabled", True)
                                .eq("manifestacao_ciencia_auto", True)
                                .limit(1)
                                .execute()
                                .data
                                or []
                            )
                            if cfg_rows:
                                manifestacao_service.registrar_ciencia_automatica(
                                    company_id=empresa,
                                    document_key=chave,
                                    requested_by=str(cfg_rows[0].get("owner_user_id") or "") or None,
                                    client=client,
                                )
                    except Exception:
                        logger.warning("job NF-e %s: falha ao registrar ciencia automatica chave=%s", job_id, chave)

                    # Enriquecimento do indice (best-effort). Nao rebaixa documento_nivel.
                    try:
                        idx_patch = {
                            "emitente_nome": dados.emitente_nome or None,
                            "destinatario_nome": dados.destinatario_nome or None,
                            "cfops": dados.cfops or [],
                            "finalidade": dados.finalidade or None,
                            "origem": origem,
                            "documento_nivel": documento_nivel,
                            "updated_at": _agora(),
                        }
                        if tem_colunas_papeis(client) and papel_info.get("papeis"):
                            idx_patch["papeis"] = list(papel_info.get("papeis") or [])
                        if tem_colunas_papeis(client) and papel_info.get("aba"):
                            idx_patch["aba"] = str(papel_info.get("aba"))
                        if tem_colunas_filtros(client):
                            enriquecido = document_enrichment.enriquecer_nfe(xml, cnpj)
                            enriquecido.pop("situacao", None)  # situação vem de nfe_notes
                            idx_patch.update(enriquecido)
                        if documento_nivel == "resumo":
                            atual = maybe_data(
                                client.from_("document_index")
                                .select("documento_nivel")
                                .eq("company_id", empresa)
                                .eq("document_type", "nfe_recebida")
                                .eq("document_key", chave)
                                .maybe_single()
                                .execute()
                            )
                            if atual and atual.get("documento_nivel") == "completo":
                                idx_patch.pop("documento_nivel", None)
                        if not idx_patch.get("cfops"):
                            idx_patch.pop("cfops", None)
                        idx_patch = {k: v for k, v in idx_patch.items() if v is not None}
                        if idx_patch:
                            client.from_("document_index").update(idx_patch).eq(
                                "company_id", empresa
                            ).eq("document_type", "nfe_recebida").eq(
                                "document_key", chave
                            ).execute()
                    except Exception as exc:  # noqa: BLE001 - enriquecimento best-effort
                        logger.warning("job NF-e %s: falha ao enriquecer indice NSU %s: %s", job_id, item_nsu, exc)

                    if documento_nivel == "completo":
                        _resolver_pendencia(client, company_id=empresa, chave=chave, document_type="nfe_recebida")

                    data = formatar_data(dados.emitida_em)
                    sufixo = " (metadados; XML indisponível)" if documento_nivel == "resumo" else ""
                    verbo = "baixada" if documento_nivel == "completo" else "localizada"
                    mensagem_log = (
                        f"[{item_nsu}] {verbo} do dia {data}{sufixo}" if data else f"[{item_nsu}] {verbo}{sufixo}"
                    )

                # Só avança o último NSU depois que o item foi aplicado.
                ultimo_ok = item_nsu
                _salvar_estado(client, empresa, item_nsu)
                nsu = item_nsu + 1
                processados += 1
                log(mensagem_log)
                atualizar_progresso(nsu, inicio, fim)

            if parou_em is not None:
                break
            proximo_nsu = max(ultimo_ok, int(resposta.ultimo_nsu or 0))
            if proximo_nsu >= nsu:
                nsu = proximo_nsu + 1
            elif processados == 0:
                erros += 1
                log(f"[{nsu}] resposta sem itens processados; encerrando para evitar repeticao")
                break

        status_final = "concluido" if erros == 0 else "com_erros"
        mensagem = f"{baixadas} nota(s) nova(s) até o NSU {ultimo_ok}."
        if ignoradas_pertencimento:
            mensagem += f" {ignoradas_pertencimento} documento(s) ignorado(s) por não pertencer(em) ao CNPJ."
        if ignoradas_janela:
            mensagem += (
                f" {ignoradas_janela} documento(s) ignorado(s) por estarem fora da janela de "
                f"{janela_dias} dias de emissão."
            )
        if erros > 0 and parou_em is None:
            mensagem += f" Houve {erros} item(ns) com erro, mas o NSU avançou até {ultimo_ok}; a próxima busca continua do próximo NSU."
        if parou_em is not None:
            if classificacao_erro == "rejeicao_cadastro":
                mensagem += (
                    " A SEFAZ rejeitou os dados cadastrados. "
                    "Corrija o cadastro/certificado em Empresas e tente novamente."
                )
            elif classificacao_erro == "limite_sefaz":
                mensagem += (
                    f" A busca parou no NSU {parou_em} por limite da SEFAZ; "
                    "aguarde a liberação e tente novamente."
                )
            else:
                mensagem += (
                    f" A busca parou no NSU {parou_em}; inicie novamente para continuar."
                )
        # Item com erro (quarentena, resumo pendente etc.) encerra a fila com alerta:
        # a barra só chega a 100% quando o loop percorreu toda a fila sem parar em falha.
        progresso_final = 100 if parou_em is None else progresso_atual
        _atualizar_sync_state(
            client,
            company_id=empresa,
            status=status_final,
            run_id=job_id,
            resultado={"baixadas": baixadas, "ja_existiam": ja_existiam, "erros": erros, "nsu": ultimo_ok, "mensagem": mensagem[:300]},
        )
        _atualizar(
            job_id,
            status=status_final,
            progresso=progresso_final,
            baixadas=baixadas,
            ja_existiam=ja_existiam,
            erros=erros,
            mensagem=mensagem,
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )
    except TempoEsgotado:
        try:
            _atualizar_sync_state(
                client,
                company_id=empresa,
                status="interrompido",
                run_id=job_id,
                resultado={"baixadas": baixadas, "ja_existiam": ja_existiam, "erros": erros, "nsu": ultimo_ok, "mensagem": "Tempo esgotado; continua de onde parou."},
            )
        except Exception:
            pass
        _atualizar(
            job_id,
            status="interrompido",
            progresso=progresso_atual,
            baixadas=baixadas,
            ja_existiam=ja_existiam,
            erros=erros,
            mensagem="O tempo desta etapa terminou. A busca continua de onde parou.",
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )
        logger.info("job NF-e %s pausado para continuar", job_id)
    except ExecucaoCancelada:
        logger.info("job NF-e %s encerrado pelo usuário", job_id)
    except Exception as exc:  # noqa: BLE001 - traduz falha para o usuario
        logger.exception("job NF-e %s falhou", job_id)
        detalhe = f"{type(exc).__name__}: {str(exc).strip()}"[:300]
        mensagem = "Não foi possível concluir a busca."
        if baixadas:
            mensagem += f" {baixadas} nota(s) já baixada(s) foram preservadas."
        mensagem += " Tente novamente em instantes."
        linha_falha = f"Falha inesperada: {detalhe}"
        if not linhas or linhas[-1] != linha_falha:
            linhas.append(linha_falha)
        try:
            _atualizar_sync_state(
                client,
                company_id=empresa,
                status="falhou",
                run_id=job_id,
                resultado={"baixadas": baixadas, "ja_existiam": ja_existiam, "erros": erros, "nsu": ultimo_ok},
            )
        except Exception:
            pass
        _atualizar(
            job_id,
            status="falhou",
            progresso=progresso_atual,
            baixadas=baixadas,
            ja_existiam=ja_existiam,
            erros=erros,
            mensagem=mensagem,
            log="\n".join(linhas[-150:]),
            finished_at=_agora(),
        )

