"""Empresas/certificados — CRUD via Supabase."""

from __future__ import annotations
import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from postgrest.exceptions import APIError

from app.config import settings
from app.security import get_current_user
from app.services import certificate_vault, cnpj as cnpj_service
from app.services.access import allowed_company_ids
from app.services.certificate_access import authorizable_company_ids
from app.services.document_ownership import mesma_raiz_cnpj
from app.services.supabase_client import get_supabase_admin, maybe_data
from app.services.action_history_service import get_client_ip, record_action
from core.certificado import CertificadoInvalido, carregar

router = APIRouter(prefix="/companies", tags=["companies"])

_CNPJ_DUPLICADO = (
    "Já existe uma empresa cadastrada com este CNPJ. "
    "Edite a empresa existente para atualizar o certificado."
)


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _exige_gestao_certificados(user: dict) -> None:
    """ADM/GESTOR gerenciam empresas e certificados.

    CONTADOR legado (permissions=null) mantém o comportamento anterior. O
    CONTADOR novo, com permissões granulares, só consulta as empresas que lhe
    foram vinculadas; não cria empresa nem vincula/troca certificado.
    """
    role = str(user.get("role") or "").strip().lower()
    if role in {"admin", "gestor"}:
        return
    if role == "contador" and user.get("permissions") is None:
        return
    raise HTTPException(
        status_code=403,
        detail="Ação restrita a administradores e gestores.",
    )


def _api_error_code(exc: APIError) -> str | None:
    code = getattr(exc, "code", None)
    if code:
        return str(code)
    if exc.args and isinstance(exc.args[0], dict):
        code = exc.args[0].get("code")
        return str(code) if code else None
    return None


_EMPRESAS_CACHE: dict[str, tuple[float, list[dict]]] = {}
_EMPRESAS_CACHE_TTL = 60.0


def _empresas_cache_key(user: dict) -> str:
    ids = user.get("allowedCompanyIds")
    if isinstance(ids, list):
        return f"{user.get('id')}:{','.join(sorted(str(i) for i in ids))}"
    return f"{user.get('id')}:all"


def _invalidate_empresas_cache() -> None:
    _EMPRESAS_CACHE.clear()


def _limpar_arquivos_empresa(client, company_id: str) -> None:
    """Remove os arquivos do Storage antes de apagar a empresa do banco."""
    # Clientes fake usados em testes não possuem Storage.
    if not hasattr(client, "storage"):
        return
    try:
        storage = client.storage.from_(settings.storage_bucket)
        offset = 0
        while True:
            objetos = storage.list(
                path=company_id,
                options={"limit": 100, "offset": offset},
            ) or []
            nomes = [str(obj.get("name")) for obj in objetos if obj.get("name")]
            if not nomes:
                break
            storage.remove([f"{company_id}/{nome}" for nome in nomes])
            if len(nomes) < 100:
                break
            offset += 100
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Não foi possível remover os arquivos da empresa. A empresa não foi apagada.",
        ) from exc


def _anotar_certificados(client, rows: list[dict]) -> list[dict]:
    """Indica, por empresa, se o certificado é próprio ou compartilhado.

    Matriz e filial da mesma raiz podem usar o mesmo A1. Sem essa distinção a
    tela mostrava duas empresas como "com certificado" e a remoção falhava na
    empresa que apenas empresta o certificado.
    """
    if not rows:
        return []
    proprios = {
        str(r["company_id"])
        for r in (
            client.from_("company_certificates").select("company_id").execute().data or []
        )
        if r.get("company_id")
    }
    anotadas: list[dict] = []
    for row in rows:
        item = dict(row)
        company_id = str(item.get("id") or "")
        item["certificado_cadastrado"] = company_id in proprios
        item["certificado_compartilhado"] = False
        item["certificado_origem_id"] = None
        item["certificado_origem_nome"] = None
        if company_id and company_id not in proprios:
            try:
                info = certificate_vault.info(company_id)
            except Exception:
                info = None
            if info and info.get("compartilhado"):
                origem_id = str(info.get("compartilhado_de_company_id") or "")
                item["certificado_compartilhado"] = True
                item["certificado_origem_id"] = origem_id or None
                if origem_id:
                    origem = maybe_data(
                        client.from_("companies")
                        .select("nome_exibicao, razao_social, cnpj")
                        .eq("id", origem_id)
                        .maybe_single()
                        .execute()
                    )
                    if origem:
                        item["certificado_origem_nome"] = (
                            origem.get("nome_exibicao") or origem.get("razao_social")
                        )
                        item["certificado_origem_cnpj"] = origem.get("cnpj")
        anotadas.append(item)
    return anotadas


@router.get("")
def listar_empresas(
    scope: str = Query("all"),
    user: dict = Depends(get_current_user),
) -> list[dict]:
    _guard()
    if scope not in {"all", "authorizable"}:
        raise HTTPException(status_code=422, detail="Escopo de empresas inválido.")
    client = get_supabase_admin()

    if scope == "authorizable":
        # Empresas cujo certificado o usuário cadastrou ou recebeu
        # compartilhado pelo dono ("Certificados liberados em perfis").
        ids = sorted(authorizable_company_ids(user, client))
        if not ids:
            return []
        rows = (
            client.from_("companies")
            .select("*")
            .in_("id", ids)
            .order("razao_social")
            .execute()
            .data
            or []
        )
        return _anotar_certificados(client, rows)

    key = _empresas_cache_key(user)
    agora = time.monotonic()
    cached = _EMPRESAS_CACHE.get(key)
    if cached and (agora - cached[0]) < _EMPRESAS_CACHE_TTL:
        return _anotar_certificados(client, cached[1])
    query = client.from_("companies").select("*").order("razao_social")
    ids = allowed_company_ids(user, client)
    if ids is not None:
        if not ids:
            return []
        query = query.in_("id", ids)
    data = query.execute().data or []
    _EMPRESAS_CACHE[key] = (agora, data)
    return _anotar_certificados(client, data)


@router.post("")
def cadastrar_empresa(payload: dict, request: Request = None, user: dict = Depends(get_current_user)) -> dict:
    """Cria a empresa e vincula o usuário autenticado como membro.

    TODO: receber o .pfx e a senha, validar no servidor (cryptography) e salvar
    o certificado criptografado no cofre/Storage — nunca no navegador.
    """
    _guard()
    _exige_gestao_certificados(user)
    client = get_supabase_admin()
    cnpj = cnpj_service.normalizar(payload.get("cnpj"))
    razao = str(payload.get("razao_social", "")).strip()
    if not cnpj or not razao:
        raise HTTPException(status_code=422, detail="CNPJ e razão social são obrigatórios.")
    if not cnpj_service.valido(cnpj):
        raise HTTPException(
            status_code=422,
            detail=f"CNPJ inválido: {cnpj_service.motivo_invalido(cnpj)}.",
        )

    existing = maybe_data(
        client.from_("companies").select("id").eq("cnpj", cnpj).maybe_single().execute()
    )
    if existing:
        raise HTTPException(status_code=409, detail=_CNPJ_DUPLICADO)

    try:
        response = client.from_("companies").insert({
            "cnpj": cnpj,
            "razao_social": razao,
            "nome_exibicao": payload.get("nome_exibicao"),
            "cert_validade": payload.get("cert_validade") or None,
        }).execute()
    except APIError as exc:
        if _api_error_code(exc) == "23505":
            raise HTTPException(status_code=409, detail=_CNPJ_DUPLICADO) from exc
        raise

    if not response.data:
        raise HTTPException(status_code=400, detail="Não foi possível cadastrar a empresa.")

    company = response.data[0]
    client.from_("company_members").insert({
        "company_id": company["id"],
        "user_id": user["id"],
        "role": (
            "admin"
            if user.get("role") == "admin"
            else "gestor"
            if user.get("role") == "gestor"
            else "contador"
        ),
    }).execute()
    try:
        record_action(client, actor=user, action_code="EMPRESA_CADASTRADA", action_label=f"Cadastrou a empresa {company.get('nome_exibicao') or company.get('razao_social') or cnpj}", module="empresas", result="sucesso", origin="manual", target_type="empresa", target_id=str(company.get('id')), target_name=company.get('nome_exibicao') or company.get('razao_social'), company_id=str(company.get('id')), company_name=company.get('nome_exibicao') or company.get('razao_social'), details={"cnpj": cnpj}, request=request)
    except Exception:
        pass
    return company


@router.post("/certificate/preview")
async def preview_certificate(
    arquivo: UploadFile = File(...),
    senha: str = Form(...),
    _user: dict = Depends(get_current_user),
) -> dict:
    """Lê o .pfx e devolve os dados sem gravar nada (usado no cadastro)."""
    _guard()
    content = await arquivo.read()
    try:
        dados = carregar(content, senha)
    except CertificadoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "cnpj": dados.cnpj,
        "razaoSocial": dados.razao_social,
        "validade": dados.valido_ate.isoformat(),
        "titular": dados.titular,
    }


def _checar_limite_certificados(client, company_id: str, user: dict) -> None:
    # Limite definido pelo admin na licença do usuário (empresas com certificado cadastrado).
    if user.get("role") == "admin":
        return
    lic = maybe_data(
        client.from_("licenses").select("max_certificados_empresas").eq("user_id", user["id"]).maybe_single().execute()
    )
    limite = (lic or {}).get("max_certificados_empresas")
    if limite is None:
        return
    try:
        limite = int(limite)
    except Exception:
        return
    # re-upload na mesma empresa não consome nova cota
    ja_tem = maybe_data(
        client.from_("company_certificates").select("company_id").eq("company_id", company_id).maybe_single().execute()
    )
    if ja_tem:
        return
    membros = client.from_("company_members").select("company_id").eq("user_id", user["id"]).execute().data or []
    company_ids = [str(r.get("company_id")) for r in membros if r.get("company_id")]
    if not company_ids:
        return
    certs = client.from_("company_certificates").select("company_id").in_("company_id", company_ids).execute().data or []
    usados = len({str(r.get("company_id")) for r in certs if r.get("company_id")})
    if usados >= limite:
        raise HTTPException(
            status_code=403,
            detail=f"Limite atingido: sua licença permite cadastrar certificado em até {limite} empresa(s).",
        )


@router.post("/{company_id}/certificate")
async def enviar_certificado(
    company_id: str,
    arquivo: UploadFile = File(...),
    senha: str = Form(...),
    user: dict = Depends(get_current_user),
    request: Request = None,
) -> dict:
    """Valida o .pfx no servidor e guarda pfx+senha criptografados no cofre."""
    _guard()
    _exige_gestao_certificados(user)
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    exists = maybe_data(
        client.from_("companies").select("id").eq("id", company_id).maybe_single().execute()
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    _exige_gerencia_certificado_existente(company_id, user, client)

    _checar_limite_certificados(client, company_id, user)

    ja_existia = certificate_vault.info(company_id) is not None
    content = await arquivo.read()
    try:
        dados = carregar(content, senha)
    except CertificadoInvalido as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cnpj_cert = cnpj_service.normalizar(dados.cnpj)
    if not cnpj_service.valido(cnpj_cert):
        raise HTTPException(
            status_code=400,
            detail=f"CNPJ do certificado inválido: {cnpj_service.motivo_invalido(cnpj_cert)}.",
        )
    atual = maybe_data(
        client.from_("companies")
        .select("cnpj, razao_social")
        .eq("id", company_id)
        .maybe_single()
        .execute()
    )
    cnpj_cadastrado = cnpj_service.normalizar((atual or {}).get("cnpj"))
    if cnpj_cadastrado and not mesma_raiz_cnpj(cnpj_cadastrado, cnpj_cert):
        raise HTTPException(
            status_code=400,
            detail=(
                "O CNPJ do certificado não pertence à mesma raiz da empresa. "
                "Matriz e filiais da mesma raiz podem compartilhar o certificado."
            ),
        )
    if not cnpj_service.valido(cnpj_cadastrado):
        raise HTTPException(
            status_code=400,
            detail=(
                "O CNPJ cadastrado nesta empresa é inválido "
                f"({cnpj_service.motivo_invalido(cnpj_cadastrado)}). "
                "Corrija em Empresas antes de continuar."
            ),
        )

    validade = dados.valido_ate.isoformat()
    certificate_vault.save(
        company_id,
        content,
        senha,
        dados.cnpj,
        dados.razao_social,
        validade,
        uploaded_by=str(user.get("id") or "") or None,
    )
    # Certificado só autentica. Nunca alterar CNPJ/razão social da empresa
    # nem definir o CNPJ consultado a partir dos dados internos do A1.
    client.from_("companies").update({
        "cert_validade": validade,
    }).eq("id", company_id).execute()

    try:
        nome_emp = str((atual or {}).get("razao_social") or (cnpj_cadastrado or cnpj_cert))
        record_action(client, actor=user, action_code=("CERT_REENVIADO" if ja_existia else "CERT_CADASTRADO"), action_label=f"{'Reenviou' if ja_existia else 'Cadastrou'} certificado da empresa {nome_emp}", module="certificados", result="sucesso", origin="manual", target_type="certificado", target_id=str(company_id), target_name=nome_emp, company_id=str(company_id), company_name=nome_emp, details={"validade": validade, "cnpj": cnpj_cadastrado or cnpj_cert}, request=request)
    except Exception:
        pass
    return {
        "cnpj": cnpj_cadastrado or cnpj_cert,
        "razaoSocial": str((atual or {}).get("razao_social") or ""),
        "validade": validade,
        "titular": dados.titular,
    }


@router.get("/{company_id}/certificate")
def status_certificado(company_id: str, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    _exige_gerencia_certificado_existente(company_id, user, client, allow_admin=True)
    dados = certificate_vault.info(company_id)
    if not dados:
        return {"cadastrado": False}
    # normaliza nomes para o frontend (banco usa valido_ate)
    if dados.get("valido_ate") and not dados.get("validade"):
        dados["validade"] = dados["valido_ate"]
    if dados.get("razao_social") and not dados.get("razaoSocial"):
        dados["razaoSocial"] = dados["razao_social"]
    return {"cadastrado": True, **dados}


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    """Admin vê tudo; contador só empresa da qual é membro."""
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _exige_gerencia_certificado_existente(
    company_id: str,
    user: dict,
    client,
    *,
    allow_admin: bool = False,
) -> None:
    """Se a empresa já tem certificado, só o dono ou quem ele compartilhou gerencia.

    Empresas ainda sem certificado continuam podendo receber o primeiro upload
    pelos perfis com permissão de gestão.
    """
    # O ADM administra o cadastro da plataforma. A autorização para executar
    # sincronizações continua sendo controlada separadamente por
    # certificate_access.
    if allow_admin and str(user.get("role") or "").lower() == "admin":
        return
    row = maybe_data(
        client.from_("company_certificates")
        .select("company_id")
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    if not row or not row.get("company_id"):
        return
    if str(company_id) not in authorizable_company_ids(user, client):
        raise HTTPException(
            status_code=403,
            detail=(
                "Somente o perfil que cadastrou o certificado ou os perfis com quem "
                "ele foi compartilhado podem gerenciar esta empresa."
            ),
        )


@router.delete("/{company_id}/certificate")
def excluir_certificado(
    company_id: str,
    user: dict = Depends(get_current_user),
    request: Request = None,
) -> dict:
    """Remove somente o certificado da empresa, sem apagar a empresa."""
    _guard()
    _exige_gestao_certificados(user)
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    empresa = maybe_data(
        client.from_("companies")
        .select("id,razao_social,nome_exibicao,cnpj")
        .eq("id", company_id)
        .maybe_single()
        .execute()
    )
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    _exige_gerencia_certificado_existente(company_id, user, client, allow_admin=True)

    # Matriz/filial podem compartilhar o mesmo A1. Nesse caso o certificado
    # pertence a outra empresa e só pode ser removido lá, senão a exclusão
    # atingiria também a empresa de origem.
    info = certificate_vault.info(company_id)
    if info and info.get("compartilhado"):
        origem_id = str(info.get("compartilhado_de_company_id") or "")
        origem = maybe_data(
            client.from_("companies")
            .select("nome_exibicao, razao_social")
            .eq("id", origem_id)
            .maybe_single()
            .execute()
        ) if origem_id else None
        nome_origem = (origem or {}).get("nome_exibicao") or (origem or {}).get("razao_social")
        raise HTTPException(
            status_code=409,
            detail=(
                f"Este certificado foi cadastrado em {nome_origem or 'outra empresa da mesma raiz de CNPJ'} "
                "e é compartilhado com esta empresa. Remova o certificado na empresa de origem."
            ),
        )
    if not info:
        raise HTTPException(status_code=404, detail="Nenhum certificado cadastrado para esta empresa.")

    try:
        removed = certificate_vault.remove(company_id)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Não foi possível remover o certificado do cofre. Nenhum dado foi alterado.",
        ) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Nenhum certificado cadastrado para esta empresa.")

    client.from_("companies").update({"cert_validade": None}).eq("id", company_id).execute()
    client.from_("profile_certificates").delete().eq("company_id", company_id).execute()
    try:
        client.from_("document_sync_schedules").update(
            {
                "enabled": False,
                "pause_reason": "Certificado removido pelo responsável.",
            }
        ).eq("company_id", company_id).execute()
    except Exception:
        # A remoção do certificado já foi confirmada; instalações antigas sem
        # a tabela de agendas não devem transformar isso em falso erro.
        pass
    _invalidate_empresas_cache()
    try:
        record_action(
            client,
            actor=user,
            action_code="CERT_EXCLUIDO",
            action_label=f"Removeu o certificado da empresa {empresa.get('nome_exibicao') or empresa.get('razao_social') or company_id}",
            module="certificados",
            result="sucesso",
            origin="manual",
            target_type="certificado",
            target_id=str(company_id),
            target_name=empresa.get("nome_exibicao") or empresa.get("razao_social"),
            company_id=str(company_id),
            company_name=empresa.get("nome_exibicao") or empresa.get("razao_social"),
            details={"cnpj": empresa.get("cnpj")},
            request=request,
        )
    except Exception:
        pass
    return {"message": "Certificado removido. A empresa foi mantida."}


@router.patch("/{company_id}")
def atualizar_empresa(
    company_id: str,
    payload: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    _exige_gestao_certificados(user)
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    _exige_gerencia_certificado_existente(company_id, user, client)
    allowed = {k: v for k, v in payload.items() if k in {"cnpj", "razao_social", "nome_exibicao", "cert_validade"}}
    if not allowed:
        raise HTTPException(status_code=422, detail="Nenhum campo válido informado.")
    if "cnpj" in allowed:
        cnpj = cnpj_service.normalizar(allowed["cnpj"])
        if not cnpj_service.valido(cnpj):
            raise HTTPException(
                status_code=422,
                detail=f"CNPJ inválido: {cnpj_service.motivo_invalido(cnpj)}.",
            )
        allowed["cnpj"] = cnpj
    try:
        response = client.from_("companies").update(allowed).eq("id", company_id).execute()
    except APIError as exc:
        if _api_error_code(exc) == "23505":
            raise HTTPException(status_code=409, detail=_CNPJ_DUPLICADO) from exc
        raise
    if not response.data:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return response.data[0]


@router.delete("/{company_id}")
def excluir_empresa(company_id: str, user: dict = Depends(get_current_user), request: Request = None) -> dict:
    _guard()
    _invalidate_empresas_cache()
    _exige_gestao_certificados(user)
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    _exige_gerencia_certificado_existente(company_id, user, client, allow_admin=True)
    existe = maybe_data(
        client.from_("companies").select("id,razao_social,nome_exibicao,cnpj").eq("id", company_id).maybe_single().execute()
    )
    if not existe:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    _limpar_arquivos_empresa(client, company_id)
    # O PostgREST pode devolver data vazio mesmo apagando a linha. A existência
    # já foi confirmada acima, então não transformamos isso em 404 falso.
    try:
        client.from_("companies").delete().eq("id", company_id).execute()
    except Exception as exc:
        # Sem tratamento, um erro do banco volta sem cabeçalhos CORS e o
        # navegador mostra "Não foi possível conectar ao servidor".
        raise HTTPException(
            status_code=503,
            detail="Não foi possível excluir a empresa agora. Tente novamente em instantes.",
        ) from exc
    try:
        record_action(client, actor=user, action_code="EMPRESA_EXCLUIDA", action_label=f"Excluiu a empresa {existe.get('nome_exibicao') or existe.get('razao_social') or company_id}", module="empresas", result="sucesso", origin="manual", target_type="empresa", target_id=str(company_id), target_name=existe.get('nome_exibicao') or existe.get('razao_social'), details={"cnpj": existe.get('cnpj')}, request=request)
    except Exception:
        pass
    return {"message": "Empresa removida."}
