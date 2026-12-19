from __future__ import annotations

import io
import logging
import tempfile
import zipfile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse

from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services import fechamento_pdf_service
from app.services import fechamento_service as svc
from app.services.supabase_client import get_supabase_admin
from app.config import settings

router = APIRouter(prefix="/fechamento", tags=["fechamento"])
log = logging.getLogger("myxml.fechamento")


def _acesso_empresa(company_id: str, ids_permitidos: list[str] | None) -> None:
    if ids_permitidos is not None and company_id not in ids_permitidos:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


@router.get("/empresas")
def listar_empresas(user: dict = Depends(get_current_user)) -> dict:
    svc.guard_mock()
    client = get_supabase_admin()
    return {"items": svc.listar_empresas_usuario(client, user)}


def _validar_empresas_aptas(client, user: dict, company_ids: list[str]):
    ids_permitidos = allowed_company_ids(user, client)
    user_id = str(user.get("id"))
    empresas_rows = []
    for company_id in company_ids:
        _acesso_empresa(company_id, ids_permitidos)
        apta, ultima = svc.empresa_apta(client, company_id, user_id)
        if not apta:
            empresa = client.from_("companies").select("id, cnpj, razao_social, nome_exibicao").eq("id", company_id).maybe_single().execute().data
            nome = (empresa or {}).get("nome_exibicao") or (empresa or {}).get("razao_social") or company_id
            raise HTTPException(status_code=403, detail=f"A empresa {nome} não está apta. Ative a Busca automática do certificado em Configurações para usar o Fechamento de mês.")
        empresa = client.from_("companies").select("id, cnpj, razao_social, nome_exibicao").eq("id", company_id).maybe_single().execute().data
        if not empresa:
            raise HTTPException(status_code=404, detail="Empresa não encontrada.")
        empresa["ultima_sincronizacao"] = ultima
        empresas_rows.append(empresa)
    return empresas_rows


@router.post("/resumo")
def resumo(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    svc.guard_mock()
    client = get_supabase_admin()
    dados = svc.validar_payload(payload)
    empresas_rows = _validar_empresas_aptas(client, user, dados["empresas"])

    fora_retencao = dados["fora_retencao"]
    incluir_pdf = bool(dados["incluir_pdf"]) and not fora_retencao

    calc = svc.calcular_resumo_e_partes(client, empresas_rows, dados["inicio"], dados["fim"], dados["tipos"])
    resumo_empresas = calc["empresas"]
    total_docs = calc["total"]
    total_com_arquivos = calc["total_com_arquivos"]
    total_pdf = total_com_arquivos if incluir_pdf else 0

    if total_docs > svc.MAX_LINHAS_RELATORIO:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {total_docs} documentos. O limite é {svc.MAX_LINHAS_RELATORIO}. Selecione menos empresas ou um período menor.")
    if incluir_pdf and total_pdf > svc.MAX_DOCS_COM_PDF:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {total_pdf} documentos com PDF. O limite é {svc.MAX_DOCS_COM_PDF}. Selecione menos empresas ou desmarque 'Incluir DANFEs em PDF'.")
    if not fora_retencao and total_com_arquivos > svc.MAX_DOCS:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {total_com_arquivos} documentos com arquivo. O limite é {svc.MAX_DOCS}. Selecione menos empresas ou tipos.")

    return {
        "ano": dados["ano"],
        "mes": dados["mes"],
        "fora_retencao": fora_retencao,
        "incluir_pdf": incluir_pdf,
        "incluir_relatorio_pdf": bool(dados["incluir_relatorio_pdf"]),
        "empresas": resumo_empresas,
        "partes": calc["partes"],
        "tamanho_parte": svc.TAMANHO_PARTE,
        "total": total_docs,
        "total_com_arquivos": total_com_arquivos,
        "total_somente_metadados": total_docs - total_com_arquivos,
        "aviso_retencao": "Este mês passou de 100 dias. Os arquivos XML/PDF não estão mais disponíveis; o download trará somente o relatório com os metadados." if fora_retencao else None,
    }


def _dir_empresa(empresa: dict) -> str:
    company_id = str(empresa.get("id"))
    cnpj = str(empresa.get("cnpj") or "")
    empresa_nome = svc.safe_name(empresa.get("nome_exibicao") or empresa.get("razao_social") or company_id)
    return f"{svc.norm_cnpj(cnpj) or company_id} - {empresa_nome}"


@router.post("/download")
def download(payload: dict, user: dict = Depends(get_current_user)):
    svc.guard_mock()
    client = get_supabase_admin()
    dados = svc.validar_payload(payload)
    empresas_rows = _validar_empresas_aptas(client, user, dados["empresas"])

    fora_retencao = dados["fora_retencao"]
    incluir_pdf = bool(dados["incluir_pdf"]) and not fora_retencao
    parte = dados.get("parte")

    if parte:
        docs_parte = svc.selecionar_partes_grupo(
            client,
            empresas_rows,
            dados["inicio"],
            dados["fim"],
            parte["tipo"],
            parte["categoria"],
            parte["numero"],
        )
        if not docs_parte:
            raise HTTPException(status_code=422, detail="Parte não encontrada para o período selecionado.")
        total_docs = len(docs_parte)
        total_com_arquivos = sum(
            1 for _empresa, row in docs_parte
            if row.get("xml_disponivel") and row.get("storage_path")
        )
    else:
        docs_parte = []
        calc = svc.calcular_resumo_e_partes(client, empresas_rows, dados["inicio"], dados["fim"], dados["tipos"])
        total_docs = calc["total"]
        total_com_arquivos = calc["total_com_arquivos"]

    if total_docs > svc.MAX_LINHAS_RELATORIO:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {total_docs} documentos. O limite é {svc.MAX_LINHAS_RELATORIO}. Selecione menos empresas ou um período menor.")
    if incluir_pdf and total_com_arquivos > svc.MAX_DOCS_COM_PDF:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {total_com_arquivos} documentos com PDF. O limite é {svc.MAX_DOCS_COM_PDF}. Selecione menos empresas ou desmarque 'Incluir DANFEs em PDF'.")
    if not fora_retencao and total_com_arquivos > svc.MAX_DOCS:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {total_com_arquivos} documentos com arquivo. O limite é {svc.MAX_DOCS}. Selecione menos empresas ou tipos.")

    nome_zip = svc.montar_nome_zip(dados["ano"], dados["mes"], empresas_rows, parte)

    def gerar_ok():
        spool = tempfile.SpooledTemporaryFile(max_size=5 * 1024 * 1024)
        try:
            relatorio: list[dict[str, object]] = []
            storage = client.storage.from_(settings.storage_bucket)
            with zipfile.ZipFile(spool, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                def processar(empresa: dict, tipo: str, categoria: str, row: dict) -> None:
                    cnpj = str(empresa.get("cnpj") or "")
                    empresa_nome = str(empresa.get("nome_exibicao") or empresa.get("razao_social") or "")
                    base_dir = (
                        f"{dados['ano']:04d}-{dados['mes']:02d}/{_dir_empresa(empresa)}/"
                        f"{svc.TIPO_LABEL[tipo]}/{svc.CAT_LABEL[categoria]}"
                    )
                    arquivo_status = svc.status_arquivo(row)
                    pdf_status = "Não solicitado"
                    nome = svc.nome_arquivo_doc(row)
                    tem_xml = bool(row.get("xml_disponivel") and row.get("storage_path"))
                    xml_bytes = None

                    if (not fora_retencao) and tem_xml:
                        try:
                            xml_bytes = svc.baixar_xml(storage, str(row.get("storage_path")))
                            zf.writestr(f"{base_dir}/xml/{nome}.xml", xml_bytes)
                            arquivo_status = "XML disponível"
                        except Exception:
                            xml_bytes = None
                            arquivo_status = "XML ausente"

                    if incluir_pdf:
                        if xml_bytes:
                            try:
                                pdf_bytes = svc.gerar_pdf_bytes(xml_bytes, str(row.get("document_type")))
                                zf.writestr(f"{base_dir}/pdf/{nome}.pdf", pdf_bytes)
                                pdf_status = "Incluído"
                                del pdf_bytes
                            except Exception:
                                pdf_status = "Falhou"
                        else:
                            pdf_status = "Indisponível (sem XML)"

                    relatorio.append({
                        "tipo": tipo,
                        "categoria": categoria,
                        "empresa": empresa_nome,
                        "cnpj_empresa": cnpj,
                        "arquivo": arquivo_status,
                        "pdf": pdf_status,
                        "row": row,
                    })
                    del xml_bytes

                if parte:
                    for empresa, row in docs_parte:
                        processar(empresa, parte["tipo"], parte["categoria"], row)
                else:
                    for empresa in empresas_rows:
                        company_id = str(empresa["id"])
                        cnpj = str(empresa.get("cnpj") or "")
                        for item in dados["tipos"]:
                            tipo = item["tipo"]
                            categoria = item["categoria"]
                            for row in svc.iter_documentos(client, company_id, cnpj, dados["inicio"], dados["fim"], tipo, categoria):
                                processar(empresa, tipo, categoria, row)

                zf.writestr(
                    f"{dados['ano']:04d}-{dados['mes']:02d}/_relatorio_fechamento.xlsx",
                    svc.montar_relatorio_xlsx(relatorio),
                )
                if dados["incluir_relatorio_pdf"]:
                    try:
                        pdf_relatorio = fechamento_pdf_service.montar_relatorio_pdf(
                            ano=dados["ano"],
                            mes=dados["mes"],
                            itens=relatorio,
                            fora_retencao=fora_retencao,
                            limite_detalhe=svc.MAX_LINHAS_PDF,
                        )
                        zf.writestr(
                            f"{dados['ano']:04d}-{dados['mes']:02d}/_relatorio_fechamento.pdf",
                            pdf_relatorio,
                        )
                        del pdf_relatorio
                    except Exception:
                        log.exception(
                            "fechamento_relatorio_pdf_falhou user=%s ano=%s mes=%s",
                            user.get("id"), dados["ano"], dados["mes"],
                        )

            spool.seek(0)
            while True:
                chunk = spool.read(1024 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                spool.close()
            except Exception:
                pass

    log.info("fechamento_download user=%s ano=%s mes=%s empresas=%s tipos=%s parte=%s incluir_pdf=%s incluir_relatorio_pdf=%s fora_retencao=%s total_docs=%s", user.get("id"), dados["ano"], dados["mes"], len(empresas_rows), len(dados["tipos"]), parte, incluir_pdf, dados["incluir_relatorio_pdf"], fora_retencao, total_docs)

    headers = {"Content-Disposition": f'attachment; filename="{nome_zip}"'}
    return StreamingResponse(gerar_ok(), media_type="application/zip", headers=headers)


def _coletar_itens_relatorio(client, empresas_rows: list[dict], dados: dict) -> list[dict[str, object]]:
    itens: list[dict[str, object]] = []
    for empresa in empresas_rows:
        company_id = str(empresa["id"])
        cnpj = str(empresa.get("cnpj") or "")
        empresa_nome = str(empresa.get("nome_exibicao") or empresa.get("razao_social") or "")
        for item in dados["tipos"]:
            tipo = item["tipo"]
            categoria = item["categoria"]
            for row in svc.iter_documentos(client, company_id, cnpj, dados["inicio"], dados["fim"], tipo, categoria):
                itens.append({
                    "tipo": tipo,
                    "categoria": categoria,
                    "empresa": empresa_nome,
                    "cnpj_empresa": cnpj,
                    "arquivo": svc.status_arquivo(row),
                    "pdf": "Não solicitado",
                    "row": row,
                })
    return itens


@router.post("/relatorio-pdf")
def relatorio_pdf(payload: dict, user: dict = Depends(get_current_user)):
    svc.guard_mock()
    client = get_supabase_admin()
    dados = svc.validar_payload(payload)
    empresas_rows = _validar_empresas_aptas(client, user, dados["empresas"])

    itens = _coletar_itens_relatorio(client, empresas_rows, dados)
    if len(itens) > svc.MAX_LINHAS_RELATORIO:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {len(itens)} documentos. O limite é {svc.MAX_LINHAS_RELATORIO}. Selecione menos empresas ou um período menor.")

    try:
        pdf_bytes = fechamento_pdf_service.montar_relatorio_pdf(
            ano=dados["ano"],
            mes=dados["mes"],
            itens=itens,
            fora_retencao=dados["fora_retencao"],
            limite_detalhe=svc.MAX_LINHAS_PDF,
        )
    except Exception:
        log.exception("fechamento_relatorio_pdf_falhou user=%s ano=%s mes=%s", user.get("id"), dados["ano"], dados["mes"])
        raise HTTPException(status_code=500, detail="Não foi possível gerar o relatório PDF do fechamento.")

    nome_pdf = f"relatorio_fechamento_{dados['ano']:04d}-{dados['mes']:02d}.pdf"
    log.info("fechamento_relatorio_pdf user=%s ano=%s mes=%s empresas=%s tipos=%s fora_retencao=%s total_docs=%s", user.get("id"), dados["ano"], dados["mes"], len(empresas_rows), len(dados["tipos"]), dados["fora_retencao"], len(itens))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nome_pdf}"'},
    )


@router.post("/relatorio-excel")
def relatorio_excel(payload: dict, user: dict = Depends(get_current_user)):
    svc.guard_mock()
    client = get_supabase_admin()
    dados = svc.validar_payload(payload)
    empresas_rows = _validar_empresas_aptas(client, user, dados["empresas"])

    itens = _coletar_itens_relatorio(client, empresas_rows, dados)
    if len(itens) > svc.MAX_LINHAS_RELATORIO:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {len(itens)} documentos. O limite é {svc.MAX_LINHAS_RELATORIO}. Selecione menos empresas ou um período menor.")

    try:
        xlsx_bytes = svc.montar_relatorio_xlsx(itens)
    except Exception:
        log.exception("fechamento_relatorio_excel_falhou user=%s ano=%s mes=%s", user.get("id"), dados["ano"], dados["mes"])
        raise HTTPException(status_code=500, detail="Não foi possível gerar o relatório Excel do fechamento.")

    nome_xlsx = f"relatorio_fechamento_{dados['ano']:04d}-{dados['mes']:02d}.xlsx"
    log.info("fechamento_relatorio_excel user=%s ano=%s mes=%s empresas=%s tipos=%s fora_retencao=%s total_docs=%s", user.get("id"), dados["ano"], dados["mes"], len(empresas_rows), len(dados["tipos"]), dados["fora_retencao"], len(itens))
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome_xlsx}"'},
    )


@router.post("/relatorios")
def relatorios(payload: dict, user: dict = Depends(get_current_user)):
    """Gera um ZIP com os dois relatórios (Excel mais leve primeiro, depois PDF)."""
    svc.guard_mock()
    client = get_supabase_admin()
    dados = svc.validar_payload(payload)
    empresas_rows = _validar_empresas_aptas(client, user, dados["empresas"])

    itens = _coletar_itens_relatorio(client, empresas_rows, dados)
    if len(itens) > svc.MAX_LINHAS_RELATORIO:
        raise HTTPException(status_code=422, detail=f"Este fechamento tem {len(itens)} documentos. O limite é {svc.MAX_LINHAS_RELATORIO}. Selecione menos empresas ou um período menor.")

    try:
        xlsx_bytes = svc.montar_relatorio_xlsx(itens)
    except Exception:
        log.exception("fechamento_relatorios_excel_falhou user=%s ano=%s mes=%s", user.get("id"), dados["ano"], dados["mes"])
        raise HTTPException(status_code=500, detail="Não foi possível gerar o relatório Excel do fechamento.")

    try:
        pdf_bytes = fechamento_pdf_service.montar_relatorio_pdf(
            ano=dados["ano"],
            mes=dados["mes"],
            itens=itens,
            fora_retencao=dados["fora_retencao"],
            limite_detalhe=svc.MAX_LINHAS_PDF,
        )
    except Exception:
        log.exception("fechamento_relatorios_pdf_falhou user=%s ano=%s mes=%s", user.get("id"), dados["ano"], dados["mes"])
        raise HTTPException(status_code=500, detail="Não foi possível gerar o relatório PDF do fechamento.")

    base_nome = f"relatorio_fechamento_{dados['ano']:04d}-{dados['mes']:02d}"
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{base_nome}.xlsx", xlsx_bytes)
        zf.writestr(f"{base_nome}.pdf", pdf_bytes)
    nome_zip = f"relatorios_fechamento_{dados['ano']:04d}-{dados['mes']:02d}.zip"
    log.info("fechamento_relatorios user=%s ano=%s mes=%s empresas=%s tipos=%s fora_retencao=%s total_docs=%s", user.get("id"), dados["ano"], dados["mes"], len(empresas_rows), len(dados["tipos"]), dados["fora_retencao"], len(itens))
    return Response(
        content=bio.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{nome_zip}"'},
    )
