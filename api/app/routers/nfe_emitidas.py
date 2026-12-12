"""NF-e emitida pelo CNPJ — consulta por chave no autorizador da UF.

Nenhuma regra de emissão aqui. As chaves são informadas pelo usuário (texto ou
importação) e cada uma é apenas consultada; o XML é guardado localmente.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import Response
from lxml import etree

from app.config import settings
from app.schemas.license import MessageOut
from app.security import get_current_user
from app.services import nfe_consulta, nfe_emitida_ingest, nfe_emitidas_runner
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin, maybe_data
from lxml import etree as _etree

router = APIRouter(prefix="/nfe/emitidas", tags=["nfe"])

NOTAS = (
    "id, company_id, chave, numero, serie, emitida_em, valor, situacao, "
    "emitente_cnpj, destinatario_cnpj, storage_path"
)
MAX_CHAVES = 100
MAX_CHAVES_PERIODO = 500


def _normalizar_data(valor: str | None, *, fim: bool = False) -> str | None:
    """Valida AAAA-MM-DD e devolve o limite ISO usado no filtro de emitida_em."""
    if not valor:
        return None
    texto = str(valor).strip()
    try:
        datetime.strptime(texto, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="Informe as datas no formato AAAA-MM-DD."
        ) from exc
    return f"{texto}T23:59:59.999999" if fim else f"{texto}T00:00:00"


def _periodo(payload: dict) -> tuple[date, date]:
    """Le e valida data_inicial/data_final do payload da busca por periodo."""
    bruto_ini = payload.get("data_inicial")
    bruto_fim = payload.get("data_final")
    if not bruto_ini or not bruto_fim:
        raise HTTPException(status_code=422, detail="Informe a data inicial e a data final.")
    try:
        inicio = datetime.strptime(str(bruto_ini).strip(), "%Y-%m-%d").date()
        fim = datetime.strptime(str(bruto_fim).strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="Informe as datas no formato AAAA-MM-DD."
        ) from exc
    if inicio > fim:
        raise HTTPException(
            status_code=422, detail="A data inicial nao pode ser maior que a data final."
        )
    return inicio, fim


def _chaves_do_periodo(client, empresa: str, inicio: date, fim: date) -> list[str]:
    """Chaves de NF-e emitidas ja conhecidas dentro do periodo informado."""
    query = (
        client.from_("nfe_emitidas_notes")
        .select("chave")
        .eq("company_id", empresa)
        .gte("emitida_em", f"{inicio.isoformat()}T00:00:00")
        .lte("emitida_em", f"{fim.isoformat()}T23:59:59.999999")
        .order("emitida_em", desc=False)
        .limit(MAX_CHAVES_PERIODO + 1)
    )
    rows = query.execute().data or []
    chaves: list[str] = []
    vistas: set[str] = set()
    for row in rows:
        chave = re.sub(r"\D", "", str(row.get("chave") or ""))
        if len(chave) == 44 and chave not in vistas:
            vistas.add(chave)
            chaves.append(chave)
    return chaves


def _guard() -> None:
    if not settings.nfe_enabled:
        raise HTTPException(status_code=501, detail="Módulo NF-e desabilitado.")
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para consultar NF-e.")


def _acesso(empresa: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and empresa not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


@router.get("/notes")
def listar_notas(
    user: dict = Depends(get_current_user),
    company_id: str | None = Query(default=None),
    data_inicial: str | None = Query(default=None),
    data_final: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    client = get_supabase_admin()
    query = client.from_("nfe_emitidas_notes").select(NOTAS).order("emitida_em", desc=True)
    ids = allowed_company_ids(user, client)
    if ids is not None:
        if not ids:
            return {"items": [], "total": 0}
        query = query.in_("company_id", ids)
    if company_id:
        query = query.eq("company_id", company_id)
    inicio = _normalizar_data(data_inicial)
    fim = _normalizar_data(data_final, fim=True)
    if inicio:
        query = query.gte("emitida_em", inicio)
    if fim:
        query = query.lte("emitida_em", fim)
    itens = query.range(offset, offset + limit - 1).execute().data or []
    return {"items": itens, "total": len(itens)}


@router.get("/notes/{note_id}")
def detalhar_nota(note_id: str, user: dict = Depends(get_current_user)) -> dict:
    client = get_supabase_admin()
    nota = maybe_data(
        client.from_("nfe_emitidas_notes")
        .select(NOTAS)
        .eq("id", note_id)
        .maybe_single()
        .execute()
    )
    if not nota:
        raise HTTPException(status_code=404, detail="NF-e emitida não encontrada.")
    _acesso(str(nota["company_id"]), user, client)
    return nota


def _xml_autorizado(conteudo: bytes) -> None:
    try:
        raiz = etree.fromstring(conteudo)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail="O XML armazenado está inválido.") from exc
    ns = {"nfe": "http://www.portalfiscal.inf.br/nfe"}
    prot = raiz.find(".//nfe:protNFe/nfe:infProt", namespaces=ns)
    if prot is None:
        prot = raiz.find(".//protNFe/infProt")
    if prot is None:
        raise HTTPException(status_code=409, detail="Esta NF-e não possui protocolo de autorização. O DANFE não pode ser gerado.")
    cstat = (prot.findtext("nfe:cStat", namespaces=ns) or prot.findtext("cStat") or "").strip()
    if cstat not in {"100", "150"}:
        raise HTTPException(status_code=409, detail="Esta NF-e não está autorizada. O DANFE não pode ser gerado.")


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


@router.get("/notes/{note_id}/danfe")
def baixar_danfe(
    note_id: str,
    download: bool = Query(default=False),
    user: dict = Depends(get_current_user),
) -> Response:
    """Gera DANFE on-demand a partir do XML local autorizado. Não salva PDF."""
    nota = detalhar_nota(note_id, user)
    caminho = nota.get("storage_path")
    if not caminho:
        raise HTTPException(status_code=404, detail="Esta NF-e não possui XML armazenado para gerar o DANFE.")
    try:
        conteudo = get_supabase_admin().storage.from_(settings.storage_bucket).download(str(caminho))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail="Não foi possível localizar o XML no servidor.") from exc

    _xml_autorizado(conteudo)

    try:
        from brazilfiscalreport.danfe import Danfe

        danfe = Danfe(xml=conteudo)
        pdf = bytes(danfe.output())
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail="Não foi possível gerar o DANFE desta nota.") from exc

    chave = str(nota.get("chave") or note_id).strip() or str(note_id)
    nome = f"DANFE_{chave}.pdf"
    disposicao = "attachment" if download else "inline"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposicao}; filename="{nome}"'},
    )



def _dv_chave(chave43: str) -> str:
    pesos = [2,3,4,5,6,7,8,9] * 6
    soma = sum(int(d) * p for d, p in zip(reversed(chave43), pesos))
    resto = soma % 11
    dv = 0 if resto in (0, 1) else 11 - resto
    return str(dv)


def _check_nfe_xml(conteudo: bytes, company_cnpj: str) -> dict:
    itens = []
    def add(nome, status, detalhe):
        itens.append({"item": nome, "status": status, "detalhe": detalhe})

    try:
        raiz = _etree.fromstring(conteudo)
    except Exception:
        add("XML bem-formado", "erro", "O XML não pôde ser lido.")
        return {"ok": False, "resumo": "erro", "itens": itens}

    add("XML bem-formado", "ok", "XML lido com sucesso.")

    ns = {"nfe": "http://www.portalfiscal.inf.br/nfe"}
    inf = raiz.find('.//nfe:infNFe', namespaces=ns)
    if inf is None:
        inf = raiz.find('.//infNFe')
    chave_id = (inf.get('Id') if inf is not None else '') or ''
    chave = re.sub(r'\D', '', chave_id.replace('NFe', ''))
    if len(chave) == 44 and chave.isdigit():
        dv_ok = _dv_chave(chave[:43]) == chave[-1]
        add("Chave de acesso (44 dígitos + DV)", "ok" if dv_ok else "erro", "Chave válida." if dv_ok else "Dígito verificador da chave inválido.")
    else:
        add("Chave de acesso (44 dígitos + DV)", "erro", "Chave ausente ou com tamanho inválido.")

    if inf is not None and chave:
        add("Chave igual ao Id do XML", "ok" if chave_id == f"NFe{chave}" else "erro", "Id da NF-e confere com a chave." if chave_id == f"NFe{chave}" else "Id da NF-e diferente da chave.")
    else:
        add("Chave igual ao Id do XML", "erro", "Não foi possível comparar o Id da NF-e.")

    prot = raiz.find('.//nfe:protNFe/nfe:infProt', namespaces=ns)
    if prot is None:
        prot = raiz.find('.//protNFe/infProt')
    if prot is None:
        add("Protocolo de autorização", "erro", "XML sem protocolo de autorização (protNFe).")
        add("Status de autorização", "erro", "Sem cStat de autorização.")
    else:
        nprot = (prot.findtext('nfe:nProt', namespaces=ns) or prot.findtext('nProt') or '').strip()
        cstat = (prot.findtext('nfe:cStat', namespaces=ns) or prot.findtext('cStat') or '').strip()
        add("Protocolo de autorização", "ok" if nprot else "erro", f"Protocolo {nprot}." if nprot else "Número de protocolo ausente.")
        add("Status de autorização", "ok" if cstat in {"100","150"} else ("atencao" if cstat else "erro"), f"cStat {cstat or 'ausente'}.")

    emit_cnpj = re.sub(r'\D','', (inf.findtext('.//nfe:emit/nfe:CNPJ', namespaces=ns) if inf is not None else '') or (inf.findtext('.//emit/CNPJ') if inf is not None else '') or '')
    emp_cnpj = re.sub(r'\D','', company_cnpj or '')
    if not emp_cnpj:
        add("CNPJ do emitente x empresa", "atencao", "Empresa sem CNPJ cadastrado para comparação.")
    elif not emit_cnpj:
        add("CNPJ do emitente x empresa", "erro", "CNPJ do emitente não encontrado no XML.")
    elif emit_cnpj == emp_cnpj:
        add("CNPJ do emitente x empresa", "ok", "CNPJ do emitente confere com a empresa.")
    else:
        add("CNPJ do emitente x empresa", "erro", f"Emitente {emit_cnpj} difere da empresa {emp_cnpj}.")

    # totais básicos
    try:
        total = inf.find('.//nfe:total/nfe:ICMSTot/nfe:vNF', namespaces=ns) if inf is not None else None
        if total is None and inf is not None:
            total = inf.find('.//total/ICMSTot/vNF')
        vnf = float((total.text or '0').replace(',', '.')) if total is not None and total.text else None
        if vnf is None:
            add("Totais", "atencao", "Valor total (vNF) não encontrado para conferência.")
        else:
            add("Totais", "ok", f"Valor total vNF={vnf:.2f}.")
    except Exception:
        add("Totais", "atencao", "Não foi possível validar os totais.")

    resumo = "ok"
    if any(i["status"] == "erro" for i in itens):
        resumo = "erro"
    elif any(i["status"] == "atencao" for i in itens):
        resumo = "atencao"
    return {"ok": resumo == "ok", "resumo": resumo, "itens": itens}


@router.get("/notes/{note_id}/check")
def conferir_nota(note_id: str, user: dict = Depends(get_current_user)) -> dict:
    """Conferência local da NF-e emitida (sem chamadas externas)."""
    nota = detalhar_nota(note_id, user)
    client = get_supabase_admin()
    empresa = maybe_data(client.from_("companies").select("cnpj").eq("id", str(nota["company_id"])).maybe_single().execute()) or {}
    caminho = nota.get("storage_path")
    if not caminho:
        return {"ok": False, "resumo": "erro", "itens": [{"item": "XML armazenado", "status": "erro", "detalhe": "Esta NF-e não possui XML armazenado."}]}
    try:
        conteudo = client.storage.from_(settings.storage_bucket).download(str(caminho))
    except Exception:
        return {"ok": False, "resumo": "erro", "itens": [{"item": "XML armazenado", "status": "erro", "detalhe": "Não foi possível localizar o XML no Storage."}]}
    resultado = _check_nfe_xml(conteudo, str(empresa.get("cnpj") or ""))
    resultado["note_id"] = note_id
    resultado["company_id"] = str(nota.get("company_id"))
    resultado["chave"] = str(nota.get("chave") or "")
    return resultado

@router.post("/consultas", status_code=201)
def iniciar_consulta(
    payload: dict,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    empresa = str(payload.get("company_id", ""))
    if not empresa:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso(empresa, user, client)

    bruto = payload.get("chaves")
    if not isinstance(bruto, list):
        raise HTTPException(status_code=422, detail="Informe a lista de chaves.")

    chaves: list[str] = []
    vistas: set[str] = set()
    for item in bruto:
        try:
            chave = nfe_consulta.normalizar_chave(item)
        except nfe_consulta.ConsultaError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if chave not in vistas:
            vistas.add(chave)
            chaves.append(chave)
    if not chaves:
        raise HTTPException(status_code=422, detail="Nenhuma chave válida informada.")
    if len(chaves) > MAX_CHAVES:
        raise HTTPException(
            status_code=422, detail=f"No máximo {MAX_CHAVES} chaves por consulta."
        )

    nfe_emitidas_runner.marcar_interrompidas(empresa)
    em_andamento = (
        client.from_("nfe_emitidas_runs")
        .select("id")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .limit(1)
        .execute()
        .data
    )
    if em_andamento:
        raise HTTPException(
            status_code=409, detail="Já existe uma consulta de NF-e emitida em andamento."
        )

    job = client.from_("nfe_emitidas_runs").insert({
        "company_id": empresa,
        "user_id": user["id"],
        "status": "executando",
        "chaves": chaves,
        "total": len(chaves),
        "log": "Na fila...",
    }).execute()
    if not job.data:
        raise HTTPException(status_code=400, detail="Não foi possível iniciar a consulta.")
    background_tasks.add_task(nfe_emitidas_runner.executar, str(job.data[0]["id"]))
    return job.data[0]


@router.post("/consultas/periodo")
def iniciar_consulta_periodo(
    payload: dict,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    """Busca por periodo sobre as NF-e emitidas ja conhecidas.

    A SEFAZ nao disponibiliza a listagem de NF-e emitidas pelo proprio CNPJ
    (distDFe/cStat 641). O periodo filtra as notas ja importadas/consultadas e
    a execucao reconsulta na SEFAZ apenas as chaves conhecidas do periodo.
    """
    _guard()
    client = get_supabase_admin()
    empresa = str(payload.get("company_id", "")).strip()
    if not empresa:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso(empresa, user, client)

    inicio, fim = _periodo(payload)
    chaves = _chaves_do_periodo(client, empresa, inicio, fim)
    if not chaves:
        return {
            "iniciada": False,
            "total": 0,
            "mensagem": (
                "Nenhuma NF-e emitida foi encontrada no período. "
                "Importe as chaves ou o XML do ERP para este período e tente novamente."
            ),
        }
    if len(chaves) > MAX_CHAVES_PERIODO:
        raise HTTPException(
            status_code=422,
            detail=(
                f"O período tem mais de {MAX_CHAVES_PERIODO} notas. "
                "Reduza o período para atualizar em etapas."
            ),
        )

    nfe_emitidas_runner.marcar_interrompidas(empresa)
    em_andamento = (
        client.from_("nfe_emitidas_runs")
        .select("id")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .limit(1)
        .execute()
        .data
    )
    if em_andamento:
        raise HTTPException(
            status_code=409, detail="Já existe uma consulta de NF-e emitida em andamento."
        )

    job = client.from_("nfe_emitidas_runs").insert({
        "company_id": empresa,
        "user_id": user["id"],
        "status": "executando",
        "modo": "por_periodo",
        "data_inicial": inicio.isoformat(),
        "data_final": fim.isoformat(),
        "chaves": chaves,
        "total": len(chaves),
        "log": "Na fila...",
    }).execute()
    if not job.data:
        raise HTTPException(status_code=400, detail="Não foi possível iniciar a consulta.")
    background_tasks.add_task(nfe_emitidas_runner.executar, str(job.data[0]["id"]))
    return {"iniciada": True, "total": len(chaves), "job": job.data[0]}


@router.get("/consultas/{job_id}")
def status_consulta(job_id: str, user: dict = Depends(get_current_user)) -> dict:
    client = get_supabase_admin()
    job = maybe_data(
        client.from_("nfe_emitidas_runs").select("*").eq("id", job_id).maybe_single().execute()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Consulta não encontrada.")
    _acesso(str(job["company_id"]), user, client)

    if job.get("status") == "executando" and nfe_emitidas_runner.sem_sinal(
        job.get("atualizado_em"), nfe_emitidas_runner.SEGUNDOS_SEM_SINAL
    ):
        nfe_emitidas_runner.marcar_interrompidas(str(job["company_id"]))
        job = maybe_data(
            client.from_("nfe_emitidas_runs")
            .select("*")
            .eq("id", job_id)
            .maybe_single()
            .execute()
        ) or job
    return job


@router.post("/consultas/{job_id}/run", response_model=MessageOut)
def retomar_consulta(
    job_id: str,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    job = status_consulta(job_id, user)
    if job.get("status") == "executando":
        raise HTTPException(status_code=409, detail="Esta consulta já está em andamento.")

    client = get_supabase_admin()
    empresa = str(job["company_id"])
    nfe_emitidas_runner.marcar_interrompidas(empresa)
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
        not nfe_emitidas_runner.sem_sinal(
            linha.get("atualizado_em"), nfe_emitidas_runner.SEGUNDOS_SEM_SINAL
        )
        for linha in outro
    ):
        raise HTTPException(
            status_code=409,
            detail="Já existe uma consulta de NF-e emitida em andamento para esta empresa.",
        )

    client.from_("nfe_emitidas_runs").update({
        "status": "executando",
        "mensagem": None,
        "finished_at": None,
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }).eq("id", job_id).execute()
    background_tasks.add_task(nfe_emitidas_runner.executar, job_id)
    return {"message": "Consulta retomada."}


@router.post("/consultas/{job_id}/cancel", response_model=MessageOut)
def cancelar_consulta(job_id: str, user: dict = Depends(get_current_user)) -> dict:
    job = status_consulta(job_id, user)
    if job.get("status") != "executando":
        return {"message": "Esta consulta já havia terminado."}
    get_supabase_admin().from_("nfe_emitidas_runs").update({
        "status": "falhou",
        "mensagem": "Consulta encerrada. O que já foi baixado está salvo.",
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }).eq("id", job_id).execute()
    return {"message": "Consulta encerrada."}


# ---------------------------------------------------------------------------
# Canal de entrada das chaves de NF-e emitida.
#
# A SEFAZ nao lista as NF-e emitidas pelo proprio CNPJ. Este canal recebe as
# chaves da fonte autoritativa (ERP, exportacao ou script) e agenda a consulta
# por chave que ja existe. Nenhuma nota e emitida, cancelada ou transmitida.
# ---------------------------------------------------------------------------


def _token_do_cabecalho(
    x_integration_token: str | None, authorization: str | None
) -> str:
    if x_integration_token:
        return str(x_integration_token).strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return ""


def _autenticar_integracao(client, token: str) -> dict:
    try:
        return nfe_emitida_ingest.autenticar_token(client, token)
    except nfe_emitida_ingest.IngestError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def _agendar_nova_consulta(background_tasks: BackgroundTasks, resumo: dict) -> dict:
    if resumo.get("run_id"):
        background_tasks.add_task(
            nfe_emitidas_runner.executar, str(resumo["run_id"])
        )
    return resumo


@router.post("/ingest", status_code=201)
def ingerir_chaves_integracao(
    payload: dict,
    background_tasks: BackgroundTasks,
    x_integration_token: str | None = Header(
        default=None, alias="X-Integration-Token"
    ),
    authorization: str | None = Header(default=None),
) -> dict:
    """Recebe chaves/arquivo de uma fonte externa autenticada por token.

    O token e por empresa, revogavel e nao permite emitir nem cancelar notas.
    Aceita ``chaves`` (lista) e/ou ``arquivo_base64`` com ``nome_arquivo``.
    """
    _guard()
    client = get_supabase_admin()
    auth = _autenticar_integracao(
        client, _token_do_cabecalho(x_integration_token, authorization)
    )
    empresa = str(auth["company_id"])

    chaves = payload.get("chaves")
    if chaves is None:
        chaves = []
    if isinstance(chaves, str):
        chaves = nfe_emitida_ingest.extrair_chaves_texto(chaves)
    if not isinstance(chaves, (list, tuple)):
        raise HTTPException(status_code=422, detail="Informe a lista de chaves.")

    nome_arquivo = str(payload.get("nome_arquivo") or "").strip()
    bruto_base64 = str(payload.get("arquivo_base64") or "").strip()
    if bruto_base64:
        try:
            conteudo = nfe_emitida_ingest.decodificar_base64(bruto_base64)
            chaves = list(chaves) + nfe_emitida_ingest.extrair_chaves_arquivo(
                nome_arquivo or "lote.zip", conteudo
            )
        except nfe_emitida_ingest.IngestError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not chaves:
        raise HTTPException(
            status_code=422,
            detail="Nenhuma chave de NF-e foi encontrada no envio.",
        )
    if len(chaves) > nfe_emitida_ingest.MAX_LOTE * 4:
        raise HTTPException(
            status_code=422,
            detail=(
                "Envie no máximo "
                f"{nfe_emitida_ingest.MAX_LOTE * 4} chaves por requisição."
            ),
        )

    nfe_emitidas_runner.marcar_interrompidas(empresa)
    try:
        resumo = nfe_emitida_ingest.ingerir(
            client,
            company_id=empresa,
            chaves=chaves,
            origem="integracao",
            token_id=str(auth["id"]),
            nome_arquivo=nome_arquivo or None,
        )
    except nfe_emitida_ingest.IngestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _agendar_nova_consulta(background_tasks, resumo)


@router.post("/importar-lote", status_code=201)
async def importar_lote_emitidas(
    background_tasks: BackgroundTasks,
    company_id: str = Form(...),
    arquivo: UploadFile = File(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Importa um ZIP/XML/TXT/CSV pelo navegador e consulta as chaves novas."""
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    conteudo = await arquivo.read()
    try:
        chaves = nfe_emitida_ingest.extrair_chaves_arquivo(
            arquivo.filename or "lote.zip", conteudo
        )
    except nfe_emitida_ingest.IngestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not chaves:
        raise HTTPException(
            status_code=422,
            detail=(
                "Nenhuma chave de NF-e modelo 55 foi encontrada no arquivo. "
                "Confira se o ZIP contém XMLs de NF-e ou um TXT/CSV com as chaves."
            ),
        )

    nfe_emitidas_runner.marcar_interrompidas(company_id)
    try:
        resumo = nfe_emitida_ingest.ingerir(
            client,
            company_id=company_id,
            chaves=chaves,
            origem="upload_lote",
            user_id=user.get("id") or None,
            nome_arquivo=arquivo.filename,
        )
    except nfe_emitida_ingest.IngestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _agendar_nova_consulta(background_tasks, resumo)


@router.get("/integracao")
def status_integracao(
    company_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    """Mostra o token ativo (sem revelar o segredo) e a última ingestão."""
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)

    tokens = (
        client.from_("nfe_emitida_ingest_tokens")
        .select("id, token_prefix, label, created_at, last_used_at, revoked_at")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .limit(10)
        .execute()
        .data
        or []
    )
    ativo = next((linha for linha in tokens if not linha.get("revoked_at")), None)

    ultima = None
    try:
        ultima = (
            client.from_("nfe_emitida_ingest_runs")
            .select(
                "id, origem, nome_arquivo, total_recebidas, total_validas, "
                "total_novas, total_duplicadas, total_rejeitadas, mensagem, created_at"
            )
            .eq("company_id", company_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
            .data
            or [None]
        )[0]
    except Exception:
        ultima = None

    return {
        "token": ativo,
        "ultima_ingestao": ultima,
        "endpoint": "/nfe/emitidas/ingest",
    }


@router.post("/integracao/token", status_code=201)
def gerar_token_integracao(
    payload: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    """Cria (ou rotaciona) o token de integração da empresa.

    O segredo aparece uma única vez na resposta; o banco guarda apenas o hash.
    """
    _guard()
    cliente = get_supabase_admin()
    empresa = str(payload.get("company_id") or "").strip()
    if not empresa:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso(empresa, user, cliente)

    agora = datetime.now(timezone.utc).isoformat()
    try:
        cliente.from_("nfe_emitida_ingest_tokens").update(
            {"revoked_at": agora}
        ).eq("company_id", empresa).is_("revoked_at", None).execute()
    except Exception:
        pass

    token, prefixo, token_hash = nfe_emitida_ingest.gerar_token()
    registro = (
        cliente.from_("nfe_emitida_ingest_tokens")
        .insert({
            "company_id": empresa,
            "created_by": user.get("id") or None,
            "label": str(payload.get("label") or "").strip()[:120] or None,
            "token_prefix": prefixo,
            "token_hash": token_hash,
        })
        .execute()
        .data
    )
    if not registro:
        raise HTTPException(
            status_code=400, detail="Não foi possível gerar o token de integração."
        )
    return {
        "id": str(registro[0]["id"]),
        "token": token,
        "prefixo": prefixo,
        "aviso": (
            "Copie o token agora. Ele não será exibido novamente; "
            "se perder, gere outro."
        ),
    }


@router.delete("/integracao/token", response_model=MessageOut)
def revogar_token_integracao(
    company_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    cliente = get_supabase_admin()
    _acesso(company_id, user, cliente)
    cliente.from_("nfe_emitida_ingest_tokens").update({
        "revoked_at": datetime.now(timezone.utc).isoformat()
    }).eq("company_id", company_id).is_("revoked_at", None).execute()
    return {"message": "Token de integração revogado."}


@router.get("/ingest/runs/{run_id}")
def status_ingestao_integracao(
    run_id: str,
    x_integration_token: str | None = Header(
        default=None, alias="X-Integration-Token"
    ),
    authorization: str | None = Header(default=None),
) -> dict:
    """Permite que o coletor acompanhe a consulta criada pelo token."""
    _guard()
    client = get_supabase_admin()
    auth = _autenticar_integracao(
        client, _token_do_cabecalho(x_integration_token, authorization)
    )
    job = maybe_data(
        client.from_("nfe_emitidas_runs")
        .select("*")
        .eq("id", run_id)
        .maybe_single()
        .execute()
    )
    if not job or str(job.get("company_id")) != str(auth["company_id"]):
        raise HTTPException(status_code=404, detail="Consulta não encontrada.")
    return job


@router.post("/ingest/runs/{run_id}/run", response_model=MessageOut)
def retomar_ingestao_integracao(
    run_id: str,
    background_tasks: BackgroundTasks,
    x_integration_token: str | None = Header(
        default=None, alias="X-Integration-Token"
    ),
    authorization: str | None = Header(default=None),
) -> dict:
    """Retoma uma consulta pausada, autenticado pelo token da empresa."""
    _guard()
    client = get_supabase_admin()
    auth = _autenticar_integracao(
        client, _token_do_cabecalho(x_integration_token, authorization)
    )
    job = maybe_data(
        client.from_("nfe_emitidas_runs")
        .select("id, company_id, status")
        .eq("id", run_id)
        .maybe_single()
        .execute()
    )
    if not job or str(job.get("company_id")) != str(auth["company_id"]):
        raise HTTPException(status_code=404, detail="Consulta não encontrada.")
    if job.get("status") == "executando":
        raise HTTPException(status_code=409, detail="Esta consulta já está em andamento.")

    client.from_("nfe_emitidas_runs").update({
        "status": "executando",
        "mensagem": None,
        "finished_at": None,
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }).eq("id", run_id).execute()
    background_tasks.add_task(nfe_emitidas_runner.executar, run_id)
    return {"message": "Consulta retomada."}
