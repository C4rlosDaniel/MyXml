"""NF-e recebida (Ambiente Nacional) — somente consulta/download.

Nenhuma regra de emissão aqui. O XML completo vem de ``consChNFe``; eventos
recebidos são apenas registrados localmente.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response

from app.config import settings
from app.schemas.license import MessageOut
from app.security import get_current_user
from app.services import cnpj as cnpj_service, nfe_distribuicao, nfe_runner, sefaz_throttle
from app.services.access import allowed_company_ids
from app.services.certificate_vault import load as carregar_certificado_cofre
from app.services.supabase_client import get_supabase_admin, maybe_data
from core.certificado import CertificadoInvalido, carregar as ler_certificado

router = APIRouter(prefix="/nfe", tags=["nfe"])

NOTAS = (
  "id, company_id, nsu, chave, numero, serie, emitida_em, valor, situacao, "
  "emitente_cnpj, destinatario_cnpj, storage_path, eventos, documento_nivel, "
  "origem, status_sefaz, motivo_sefaz, protocolo_sefaz, contingencia_tipo, xml_disponivel"
)


def _guard_download() -> None:
    if not settings.nfe_enabled:
        raise HTTPException(status_code=501, detail="Módulo NF-e desabilitado.")
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para buscar NF-e.")


def _acesso(empresa: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and empresa not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


@router.get("/config")
def config_nfe(_user: dict = Depends(get_current_user)) -> dict:
    return {"habilitado": settings.nfe_enabled, "ambiente": settings.nfe_env}


@router.get("/certificate-check")
def verificar_certificado_nfe(
    company_id: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    """Diagnostica o A1 da empresa para NF-e: validade, emissor e ambiente provável.

    Não expõe senha nem arquivo do certificado. Identifica também se o emissor
    aponta para certificado de homologação (AC SEFAZ) ou de produção (ICP-Brasil
    comercial), e testa a comunicação com a SEFAZ no ambiente configurado.
    """
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        pfx, senha = carregar_certificado_cofre(company_id)
        dados = ler_certificado(pfx, senha)
    except (LookupError, CertificadoInvalido, Exception) as exc:  # noqa: BLE001
        return {
            "cadastrado": False,
            "valido": False,
            "pode_consultar": False,
            "mensagem": f"Não foi possível abrir o certificado A1: {exc}",
        }

    emissor = dados.emissor or ""
    provavel_homologacao = "sefaz" in emissor.lower() or "homologa" in emissor.lower()
    ambiente_detectado = "homologacao" if provavel_homologacao else "producao"
    vencido = dados.vencido
    comunica = False
    mensagem_sefaz = ""
    try:
        empresa = maybe_data(
            client.from_("companies")
            .select("cnpj")
            .eq("id", company_id)
            .maybe_single()
            .execute()
        )
        cnpj_empresa = cnpj_service.normalizar((empresa or {}).get("cnpj"))
        cliente = nfe_distribuicao.DistribuicaoClient(company_id, cnpj_empresa)
        resposta = cliente.consultar(0)
        comunica = resposta.cstat in {"137", "138", "589"} or resposta.cstat == ""
        mensagem_sefaz = f"cStat {resposta.cstat}" if resposta.cstat else "resposta recebida"
    except Exception as exc:  # noqa: BLE001
        mensagem_sefaz = str(exc)

    return {
        "cadastrado": True,
        "cnpj": dados.cnpj,
        "titular": dados.titular,
        "emissor": emissor,
        "valido_de": dados.valido_de.isoformat(),
        "valido_ate": dados.valido_ate.isoformat(),
        "dias_para_vencer": dados.dias_para_vencer,
        "vencido": vencido,
        "tem_chave_privada": dados.tem_chave_privada,
        "ambiente_configurado": settings.nfe_env,
        "ambiente_detectado": ambiente_detectado,
        "ambiente_compativel": ambiente_detectado == settings.nfe_env,
        "comunica_com_sefaz": comunica,
        "pode_consultar": (
            not vencido
            and dados.tem_chave_privada
            and comunica
            and ambiente_detectado == settings.nfe_env
        ),
        "pode_consultar_emitidas": not vencido and dados.tem_chave_privada,
        "mensagem_sefaz": mensagem_sefaz,
    }


@router.get("/throttle")
def consultar_throttle(
    company_id: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    """Estado do throttle da NF-e recebida (para o botão 'Consulta completa')."""
    _acesso(company_id, user, get_supabase_admin())
    return sefaz_throttle.estado(company_id, "nfe_recebida")


@router.get("/notes")
def listar_notas(
    user: dict = Depends(get_current_user),
    company_id: str | None = Query(default=None),
    period: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    client = get_supabase_admin()
    query = client.from_("nfe_notes").select(NOTAS).order("emitida_em", desc=True)
    ids = allowed_company_ids(user, client)
    if ids is not None:
        if not ids:
            return {"items": [], "total": 0}
        query = query.in_("company_id", ids)
    if company_id:
        query = query.eq("company_id", company_id)
    if period:
        ano, mes = (int(item) for item in period.split("-"))
        if mes < 1 or mes > 12:
            raise HTTPException(status_code=422, detail="Período inválido.")
        ultimo_dia = monthrange(ano, mes)[1]
        inicio = f"{ano:04d}-{mes:02d}-01T00:00:00"
        fim = f"{ano:04d}-{mes:02d}-{ultimo_dia:02d}T23:59:59.999999"
        # Resumos sem XML podem não trazer a data de emissão. Eles continuam
        # visíveis para que o usuário saiba que a SEFAZ localizou a NF-e.
        query = query.or_(
            f"and(emitida_em.gte.{inicio},emitida_em.lte.{fim}),emitida_em.is.null"
        )
    resposta = query.range(offset, offset + limit - 1).execute()
    itens = resposta.data or []
    return {"items": itens, "total": len(itens)}


@router.get("/notes/{note_id}")
def detalhar_nota(note_id: str, user: dict = Depends(get_current_user)) -> dict:
    client = get_supabase_admin()
    nota = maybe_data(
        client.from_("nfe_notes").select(NOTAS).eq("id", note_id).maybe_single().execute()
    )
    if not nota:
        raise HTTPException(status_code=404, detail="NF-e não encontrada.")
    _acesso(str(nota["company_id"]), user, client)
    return nota


@router.get("/notes/{note_id}/xml")
def baixar_xml(note_id: str, user: dict = Depends(get_current_user)) -> Response:
    nota = detalhar_nota(note_id, user)
    caminho = nota.get("storage_path")
    if not caminho:
        raise HTTPException(status_code=404, detail="Esta NF-e não possui XML armazenado.")
    try:
        conteudo = (
            get_supabase_admin().storage.from_(settings.storage_bucket).download(str(caminho))
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail="Não foi possível localizar o XML.") from exc
    nome = str(caminho).rsplit("/", 1)[-1] or f"NF-e-{note_id}.xml"
    return Response(
        content=conteudo,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.post("/downloads", status_code=201)
def iniciar_busca(
    payload: dict,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    """Agenda a busca por NSU. Reaproveita a trava de um job por empresa."""
    _guard_download()
    client = get_supabase_admin()
    empresa = str(payload.get("company_id", ""))
    if not empresa:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso(empresa, user, client)

    # Entrada única: nenhuma consulta manual passa sem o throttle da SEFAZ.
    try:
        sefaz_throttle.check(empresa, "nfe_recebida")
    except sefaz_throttle.ThrottleBlocked as bloqueio:
        raise HTTPException(status_code=423, detail=str(bloqueio)) from bloqueio

    nfe_runner.marcar_interrompidas(empresa)
    em_andamento = (
        client.from_("nfe_download_runs")
        .select("id")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .limit(1)
        .execute()
        .data
    )
    if em_andamento:
        raise HTTPException(status_code=409, detail="Já existe uma busca NF-e em andamento.")

    nsu_ini = int(payload.get("nsu_ini") or 0)
    nsu_fim = int(payload.get("nsu_fim") or 0)
    if nsu_ini < 0 or nsu_fim < 0:
        raise HTTPException(status_code=422, detail="NSU inválido.")
    if nsu_ini > 10_000_000 or nsu_fim > 10_000_000:
        raise HTTPException(status_code=422, detail="NSU fora do intervalo permitido.")
    if nsu_ini and nsu_fim and nsu_fim < nsu_ini:
        raise HTTPException(
            status_code=422, detail="O NSU final não pode ser menor que o inicial."
        )

    job = client.from_("nfe_download_runs").insert({
        "company_id": empresa,
        "user_id": user["id"],
        "status": "executando",
        "nsu_ini": nsu_ini,
        "nsu_fim": nsu_fim,
        "log": "Na fila...",
    }).execute()
    if not job.data:
        raise HTTPException(status_code=400, detail="Não foi possível iniciar a busca.")
    sefaz_throttle.reserve(empresa, "nfe_recebida")
    background_tasks.add_task(nfe_runner.executar, str(job.data[0]["id"]))
    return job.data[0]


@router.get("/downloads/{job_id}")
def status_busca(job_id: str, user: dict = Depends(get_current_user)) -> dict:
    client = get_supabase_admin()
    job = maybe_data(
        client.from_("nfe_download_runs").select("*").eq("id", job_id).maybe_single().execute()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Execução não encontrada.")
    _acesso(str(job["company_id"]), user, client)

    if job.get("status") == "executando" and nfe_runner.sem_sinal(
        job.get("atualizado_em"), nfe_runner.SEGUNDOS_SEM_SINAL
    ):
        nfe_runner.marcar_interrompidas(str(job["company_id"]))
        job = maybe_data(
            client.from_("nfe_download_runs")
            .select("*")
            .eq("id", job_id)
            .maybe_single()
            .execute()
        ) or job
    return job


@router.post("/downloads/{job_id}/run", response_model=MessageOut)
def retomar_busca(
    job_id: str,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    """Retoma uma busca pausada/falha de onde parou (último NSU salvo)."""
    _guard_download()
    job = status_busca(job_id, user)
    if job.get("status") == "executando":
        raise HTTPException(status_code=409, detail="Esta busca já está em andamento.")

    client = get_supabase_admin()
    empresa = str(job["company_id"])
    nfe_runner.marcar_interrompidas(empresa)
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
        not nfe_runner.sem_sinal(
            linha.get("atualizado_em"), nfe_runner.SEGUNDOS_SEM_SINAL
        )
        for linha in outro
    ):
        raise HTTPException(
            status_code=409, detail="Já existe uma busca NF-e em andamento para esta empresa."
        )

    client.from_("nfe_download_runs").update({
        "status": "executando",
        "mensagem": None,
        "finished_at": None,
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }).eq("id", job_id).execute()
    background_tasks.add_task(nfe_runner.executar, job_id)
    return {"message": "Busca retomada."}


@router.post("/downloads/{job_id}/cancel", response_model=MessageOut)
def cancelar_busca(job_id: str, user: dict = Depends(get_current_user)) -> dict:
    job = status_busca(job_id, user)
    if job.get("status") != "executando":
        return {"message": "Esta execução já havia terminado."}
    mensagem_cancelamento = "Busca encerrada. O que já foi baixado está salvo."
    log_atual = str(job.get("log") or "").strip()
    log_cancelamento = (
        f"{log_atual}\nBusca encerrada pelo usuário: o que já foi baixado está salvo."
        if log_atual
        else "Busca encerrada pelo usuário: o que já foi baixado está salvo."
    )
    get_supabase_admin().from_("nfe_download_runs").update({
        "status": "falhou",
        "mensagem": mensagem_cancelamento,
        "log": log_cancelamento[-4000:],
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }).eq("id", job_id).execute()
    return {"message": "Busca encerrada."}


@router.post("/manifestacao")
def manifestar_nfe(payload: dict, request: Request, user: dict = Depends(get_current_user)) -> dict:
    """Manifestacao do destinatario (acao manual explicita do usuario)."""
    _guard_download()
    company_id = str(payload.get("company_id") or "").strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa nao informada.")
    chave = str(payload.get("chave") or payload.get("document_key") or "").strip()
    tp_evento = str(payload.get("tp_evento") or "").strip()
    justificativa = str(payload.get("justificativa") or "").strip() or None

    client = get_supabase_admin()
    _acesso(company_id, user, client)

    # 210210 pode ser automatico por config/consentimento; demais apenas acao manual explicita.
    if tp_evento not in {"210200", "210210", "210220", "210240"}:
        raise HTTPException(status_code=422, detail="Tipo de manifestacao invalido.")
    if tp_evento == "210240" and not justificativa:
        raise HTTPException(status_code=422, detail="Justificativa e obrigatoria para Operacao nao Realizada.")

    from app.services import manifestacao_service
    res = manifestacao_service.registrar_manifestacao(
        company_id=company_id,
        document_key=chave,
        tp_evento=tp_evento,
        justificativa=justificativa,
        requested_by=str(user.get("id") or "") or None,
        client=client,
        automatico=False,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=str(res.get("reason") or "Falha ao registrar manifestacao."))
    return {"ok": True, "result": res}


@router.post("/pendencias/reconsultar")
def reconsultar_pendencia(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    """Reabre uma pendência encerrada para nova tentativa imediata."""
    _guard_download()
    company_id = str(payload.get("company_id") or "").strip()
    chave = "".join(ch for ch in str(payload.get("chave") or "") if ch.isdigit())
    if not company_id or len(chave) != 44:
        raise HTTPException(status_code=422, detail="Empresa e chave NF-e são obrigatórias.")

    client = get_supabase_admin()
    _acesso(company_id, user, client)
    pendencia = maybe_data(
        client.from_("nfe_pendencias")
        .select("id,status")
        .eq("company_id", company_id)
        .eq("document_type", "nfe_recebida")
        .eq("chave", chave)
        .maybe_single()
        .execute()
    )
    if not pendencia:
        raise HTTPException(status_code=404, detail="Pendência NF-e não encontrada.")

    agora = datetime.now(timezone.utc).isoformat()
    client.from_("nfe_pendencias").update({
        "status": "pendente",
        "tentativas": 0,
        "next_retry_at": agora,
        "resolvido_at": None,
        "encerrada_at": None,
        "ultimo_erro": None,
        "updated_at": agora,
    }).eq("id", pendencia["id"]).execute()
    return {"ok": True, "message": "Pendência reaberta para reconsulta."}


@router.post("/import-xml")
def importar_xml_nfe(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    """Importa XML NF-e (upload manual) com validacao basica. Bloco 6 (base)."""
    _guard_download()
    company_id = str(payload.get("company_id") or "").strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa nao informada.")
    xml_b64 = str(payload.get("xml_base64") or "").strip()
    xml_text = str(payload.get("xml") or "").strip()
    if not xml_b64 and not xml_text:
        raise HTTPException(status_code=422, detail="XML nao informado.")
    import base64
    try:
        xml_bytes = base64.b64decode(xml_b64) if xml_b64 else xml_text.encode('utf-8')
    except Exception:
        raise HTTPException(status_code=422, detail="XML base64 invalido.")
    if len(xml_bytes) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="XML muito grande (max 2MB).")

    client = get_supabase_admin()
    _acesso(company_id, user, client)
    empresa = client.from_("companies").select("id,cnpj").eq("id", company_id).limit(1).execute().data
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa nao encontrada.")
    cnpj_empresa = "".join(ch for ch in str(empresa[0].get("cnpj") or "") if ch.isdigit())

    from app.services import document_papeis, nfe_distribuicao, nfe_validation_service
    import hashlib

    ev = nfe_validation_service.validar_xml_nfe(xml_bytes, esperado_cnpj=cnpj_empresa or None)
    if not ev.ok:
        nfe_validation_service.registrar_quarentena(client, company_id=company_id, chave=ev.chave, motivo=ev.motivo or "invalido", xml_bytes=xml_bytes, origem="upload_manual")
        raise HTTPException(status_code=422, detail=f"XML em quarentena: {ev.motivo}")

    try:
        nota = nfe_distribuicao.interpretar_documento(xml_bytes)
    except Exception as exc:
        nfe_validation_service.registrar_quarentena(client, company_id=company_id, chave=ev.chave, motivo=f"parse: {exc}", xml_bytes=xml_bytes, origem="upload_manual")
        raise HTTPException(status_code=422, detail="XML NF-e invalido para importacao.")

    chave = str(ev.chave or nota.chave or "").strip()
    if len(chave) != 44:
        raise HTTPException(status_code=422, detail="XML sem chave NF-e valida.")

    # Impede importar XML de terceiros na empresa errada. A empresa precisa aparecer
    # como emitente, destinataria, transportadora ou citada no XML.
    papel_info: dict = {}
    try:
        papel_info = document_papeis.classificar_papeis(xml_bytes, cnpj_empresa)
    except Exception:
        papel_info = {}
    if cnpj_empresa and not papel_info.get("papeis"):
        nfe_validation_service.registrar_quarentena(
            client,
            company_id=company_id,
            chave=chave,
            motivo="CNPJ da empresa nao encontrado no XML",
            xml_bytes=xml_bytes,
            origem="upload_manual",
        )
        raise HTTPException(
            status_code=422,
            detail="O XML nao pertence ao CNPJ da empresa selecionada.",
        )

    dest = "".join(ch for ch in str(nota.destinatario_cnpj or "") if ch.isdigit())
    emit = "".join(ch for ch in str(nota.emitente_cnpj or "") if ch.isdigit())
    agora = datetime.now(timezone.utc).isoformat()
    storage_path = f"{company_id}/nfe/upload/{chave}.xml"
    xml_hash = hashlib.sha256(xml_bytes).hexdigest()
    try:
        client.storage.from_(settings.storage_bucket).upload(storage_path, xml_bytes, {"upsert":"true","content-type":"application/xml"})
    except Exception:
        pass

    base = {
        "company_id": company_id,
        "chave": chave,
        "numero": nota.numero,
        "serie": nota.serie,
        "emitida_em": nota.emitida_em,
        "valor": nota.valor,
        "situacao": nota.situacao or "autorizada",
        "emitente_cnpj": nota.emitente_cnpj,
        "destinatario_cnpj": nota.destinatario_cnpj,
        "storage_path": storage_path,
        "xml_hash": xml_hash,
        "origem": "upload_manual",
        "documento_nivel": "completo",
        "updated_at": agora,
    }
    if cnpj_empresa and emit == cnpj_empresa:
        row = dict(base)
        existente = (client.from_("nfe_emitidas_notes").select("id").eq("company_id", company_id).eq("chave", chave).limit(1).execute().data or [])
        if existente:
            client.from_("nfe_emitidas_notes").update(row).eq("id", existente[0]["id"]).execute()
        else:
            row["created_at"] = agora
            client.from_("nfe_emitidas_notes").insert(row).execute()
        tabela = "nfe_emitidas_notes"
        doc_type = "nfe_emitida"
    else:
        row = dict(base)
        row["nsu"] = 0
        existente = (client.from_("nfe_notes").select("id").eq("company_id", company_id).eq("chave", chave).limit(1).execute().data or [])
        if existente:
            row.pop("nsu", None)
            client.from_("nfe_notes").update(row).eq("id", existente[0]["id"]).execute()
        else:
            row["created_at"] = agora
            client.from_("nfe_notes").insert(row).execute()
        tabela = "nfe_notes"
        doc_type = "nfe_recebida"

    # indexacao best-effort (o trigger da tabela de notas ja cria a linha base)
    try:
        index_row = {
            "company_id": company_id,
            "document_type": doc_type,
            "document_key": chave,
            "storage_path": storage_path,
            "valor": nota.valor,
            "origem": "upload_manual",
            "documento_nivel": "completo",
            "updated_at": agora,
        }
        if papel_info.get("papeis"):
            index_row["papeis"] = list(papel_info.get("papeis") or [])
        if papel_info.get("aba"):
            index_row["aba"] = str(papel_info.get("aba"))
        client.from_("document_index").upsert(
            index_row, on_conflict="company_id,document_type,document_key"
        ).execute()
    except Exception:
        pass

    return {
        "ok": True,
        "tabela": tabela,
        "chave": chave,
        "storage_path": storage_path,
        "avisos": list(ev.avisos or []),
    }
