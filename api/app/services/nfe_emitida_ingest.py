"""Ingestao de chaves de NF-e emitida (integracao e upload em lote).

A SEFAZ nao entrega ao emitente a listagem das notas que ele mesmo emitiu
(distDFe/cStat 641). Por isso o MyXml recebe as chaves de uma fonte
autoritativa e, para cada chave nova, consulta o autorizador da UF.

Este modulo nao emite, cancela ou transmite nada. Ele apenas valida a chave
(44 digitos, modelo 55, DV e CNPJ do emitente) e agenda a consulta que ja
existe no runner de NF-e emitida.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import logging
import re
import secrets
import zipfile
from datetime import datetime, timezone

from lxml import etree

from app.services.supabase_client import maybe_data

logger = logging.getLogger("myxml.nfe.emitida.ingest")

MAX_LOTE = 500
MAX_ARQUIVO_BYTES = 20 * 1024 * 1024
MAX_ZIP_DESCOMPACTADO = 80 * 1024 * 1024
MAX_ZIP_ARQUIVOS = 3000
MAX_DETALHES = 80


class IngestError(ValueError):
    """Arquivo, token ou lote invalido para ingestao."""


def agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_token(token: str) -> str:
    """O banco guarda apenas o hash; o token em texto aparece uma unica vez."""
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def gerar_token() -> tuple[str, str, str]:
    """Devolve (token, prefixo exibivel, hash)."""
    token = secrets.token_urlsafe(32)
    return token, token[:10], hash_token(token)


def _digitos(valor: object) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _dv_chave(chave43: str) -> str:
    pesos = [2, 3, 4, 5, 6, 7, 8, 9] * 6
    soma = sum(int(digito) * peso for digito, peso in zip(reversed(chave43), pesos))
    resto = soma % 11
    return "0" if resto in (0, 1) else str(11 - resto)


def _motivo_invalida(chave: str, cnpj_empresa: str) -> str | None:
    """Valida o que da para validar sem falar com a SEFAZ."""
    if len(chave) != 44:
        return "Chave de acesso invalida (esperados 44 digitos)."
    if not chave.isdigit():
        return "A chave deve conter apenas numeros."
    if chave[20:22] != "55":
        return "O documento nao e NF-e modelo 55."
    emitente = chave[6:20]
    if not cnpj_empresa:
        return "Empresa sem CNPJ configurado."
    if emitente != cnpj_empresa:
        return "O CNPJ do emitente da chave e diferente do CNPJ da empresa."
    if _dv_chave(chave[:43]) != chave[43]:
        return "Digito verificador da chave invalido."
    return None


def extrair_chaves_texto(texto: str) -> list[str]:
    """Aceita CSV/TXT com uma chave por linha, pontuada ou nao."""
    achadas: list[str] = []
    for linha in str(texto or "").splitlines():
        digitos = _digitos(linha)
        if len(digitos) == 44:
            achadas.append(digitos)
    # Fallback para arquivos sem quebra de linha ou com chaves no meio do texto.
    achadas.extend(re.findall(r"\d{44}", str(texto or "")))
    return list(dict.fromkeys(achadas))


def extrair_chaves_xml(conteudo: bytes) -> list[str]:
    try:
        raiz = etree.fromstring(conteudo)
    except Exception:
        return []
    chaves: list[str] = []
    for elemento in raiz.xpath(".//*[local-name()='infNFe']"):
        digitos = _digitos(elemento.get("Id"))
        if len(digitos) == 44:
            chaves.append(digitos)
    for elemento in raiz.xpath(".//*[local-name()='chNFe']"):
        digitos = _digitos(elemento.text)
        if len(digitos) == 44:
            chaves.append(digitos)
    return list(dict.fromkeys(chaves))


def _sufixo(nome: str) -> str:
    return str(nome or "").lower().rsplit(".", 1)[-1] if "." in str(nome or "") else ""


def extrair_chaves_arquivo(nome: str, conteudo: bytes) -> list[str]:
    """Extrai chaves de ZIP, XML, TXT ou CSV, sem gravar o arquivo."""
    if not conteudo:
        raise IngestError("O arquivo enviado esta vazio.")
    if len(conteudo) > MAX_ARQUIVO_BYTES:
        raise IngestError("O arquivo passa de 20 MB. Divida o lote em partes.")

    tipo = _sufixo(nome)
    if tipo == "zip":
        return _extrair_chaves_zip(conteudo)
    if tipo == "xml":
        return extrair_chaves_xml(conteudo)
    if tipo in {"txt", "csv", ""}:
        return extrair_chaves_texto(conteudo.decode("utf-8", errors="ignore"))
    raise IngestError("Formato nao suportado. Envie ZIP, XML, TXT ou CSV.")


def _extrair_chaves_zip(conteudo: bytes) -> list[str]:
    try:
        arquivo = zipfile.ZipFile(io.BytesIO(conteudo))
    except zipfile.BadZipFile as exc:
        raise IngestError("O arquivo ZIP esta corrompido.") from exc

    chaves: list[str] = []
    total_descompactado = 0
    with arquivo:
        infos = [info for info in arquivo.infolist() if not info.is_dir()]
        if len(infos) > MAX_ZIP_ARQUIVOS:
            raise IngestError(f"O ZIP tem mais de {MAX_ZIP_ARQUIVOS} arquivos.")
        for info in infos:
            total_descompactado += int(info.file_size or 0)
            if total_descompactado > MAX_ZIP_DESCOMPACTADO:
                raise IngestError("O conteudo do ZIP passa de 80 MB. Divida o lote.")
            if info.flag_bits & 0x1:
                raise IngestError("O ZIP esta protegido por senha. Envie um ZIP sem senha.")
            nome_interno = info.filename
            tipo = _sufixo(nome_interno)
            if tipo == "xml":
                chaves.extend(extrair_chaves_xml(arquivo.read(info)))
            elif tipo in {"txt", "csv"}:
                texto = arquivo.read(info).decode("utf-8", errors="ignore")
                chaves.extend(extrair_chaves_texto(texto))
    return list(dict.fromkeys(chaves))


def decodificar_base64(texto: str) -> bytes:
    bruto = str(texto or "").strip()
    if not bruto:
        return b""
    if bruto.startswith("data:") and "," in bruto:
        bruto = bruto.split(",", 1)[1]
    try:
        return base64.b64decode(bruto, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise IngestError("O conteudo base64 do arquivo e invalido.") from exc


def autenticar_token(client, token: str | None) -> dict:
    """Localiza o token ativo e devolve empresa/token. Nao expoe o hash."""
    valor = str(token or "").strip()
    if not valor:
        raise IngestError("Token de integracao ausente.")
    registro = maybe_data(
        client.from_("nfe_emitida_ingest_tokens")
        .select("id, company_id, token_prefix, revoked_at")
        .eq("token_hash", hash_token(valor))
        .maybe_single()
        .execute()
    )
    if not registro or registro.get("revoked_at"):
        raise IngestError("Token de integracao invalido ou revogado.")
    client.from_("nfe_emitida_ingest_tokens").update(
        {"last_used_at": agora()}
    ).eq("id", registro["id"]).execute()
    return registro


def _consultar_cnpj(client, company_id: str) -> str:
    empresa = maybe_data(
        client.from_("companies")
        .select("cnpj")
        .eq("id", company_id)
        .maybe_single()
        .execute()
    ) or {}
    return _digitos(empresa.get("cnpj"))


def _chaves_existentes(client, company_id: str, chaves: list[str]) -> set[str]:
    if not chaves:
        return set()
    existentes: set[str] = set()
    # O PostgREST recebe os filtros na URL. Em lotes grandes, consultamos em
    # blocos para nao estourar o tamanho maximo da requisicao.
    for inicio in range(0, len(chaves), 200):
        bloco = chaves[inicio : inicio + 200]
        linhas = (
            client.from_("nfe_emitidas_notes")
            .select("chave")
            .eq("company_id", company_id)
            .in_("chave", bloco)
            .execute()
            .data
            or []
        )
        existentes.update(
            _digitos(linha.get("chave")) for linha in linhas if linha.get("chave")
        )
    return existentes


def _mensagem(resumo: dict) -> str:
    partes: list[str] = []
    if resumo["novas"]:
        partes.append(
            f"{resumo['novas']} chave(s) nova(s) enviada(s) para consulta na SEFAZ."
        )
    else:
        partes.append("Nenhuma chave nova: as chaves enviadas ja estavam no sistema.")
    if resumo["duplicadas"]:
        partes.append(f"{resumo['duplicadas']} duplicada(s) ignorada(s).")
    if resumo["rejeitadas"]:
        partes.append(f"{resumo['rejeitadas']} rejeitada(s) pela validacao.")
    if resumo["restantes"]:
        partes.append(
            f"{resumo['restantes']} chave(s) ficaram para o proximo lote "
            f"(limite de {MAX_LOTE} por envio)."
        )
    if resumo.get("em_andamento"):
        partes.append("Ja existe uma consulta em andamento para esta empresa.")
    return " ".join(partes)


def ingerir(
    client,
    *,
    company_id: str,
    chaves,
    origem: str,
    token_id: str | None = None,
    user_id: str | None = None,
    nome_arquivo: str | None = None,
) -> dict:
    """Valida, deduplica e cria uma execucao com as chaves novas.

    Retorna um resumo com contadores e, quando houver chaves novas, o
    ``run_id`` da execucao criada. O chamador e quem agenda o runner.
    """
    if not company_id:
        raise IngestError("Empresa nao informada.")

    if isinstance(chaves, str):
        lista = extrair_chaves_texto(chaves)
    elif isinstance(chaves, (list, tuple, set)):
        lista = list(chaves)
    else:
        raise IngestError("Informe a lista de chaves.")

    cnpj_empresa = _consultar_cnpj(client, company_id)
    unicas: list[str] = []
    vistas: set[str] = set()
    rejeitadas: list[dict] = []
    repeticoes = 0

    for bruto in lista:
        chave = _digitos(bruto)
        motivo = _motivo_invalida(chave, cnpj_empresa)
        if motivo:
            if len(rejeitadas) < MAX_DETALHES:
                rejeitadas.append({"chave": chave[:44] or str(bruto)[:44], "motivo": motivo})
            continue
        if chave in vistas:
            repeticoes += 1
            continue
        vistas.add(chave)
        unicas.append(chave)

    existentes = _chaves_existentes(client, company_id, unicas)
    novas = [chave for chave in unicas if chave not in existentes]
    conhecidas = len(unicas) - len(novas)

    restantes = max(len(novas) - MAX_LOTE, 0)
    novas_do_lote = novas[:MAX_LOTE]

    resumo = {
        "ok": True,
        "recebidas": len(lista),
        "validas": len(unicas),
        "novas": len(novas_do_lote),
        "duplicadas": conhecidas + repeticoes,
        "rejeitadas": len(lista) - len(unicas) - repeticoes,
        "restantes": restantes,
        "em_andamento": False,
        "run_id": None,
        "detalhes": rejeitadas,
    }

    if novas_do_lote:
        em_andamento = (
            client.from_("nfe_emitidas_runs")
            .select("id")
            .eq("company_id", company_id)
            .eq("status", "executando")
            .limit(1)
            .execute()
            .data
            or []
        )
        if em_andamento:
            resumo["ok"] = False
            resumo["em_andamento"] = True
            resumo["novas"] = 0
            resumo["restantes"] = len(novas)
            resumo["mensagem"] = _mensagem(resumo)
            return resumo

        run = (
            client.from_("nfe_emitidas_runs")
            .insert({
                "company_id": company_id,
                "user_id": user_id,
                "status": "executando",
                "modo": "por_chaves",
                "origem": origem,
                "token_id": token_id,
                "chaves": novas_do_lote,
                "total": len(novas_do_lote),
                "log": f"Ingestao ({origem}): {len(novas_do_lote)} chave(s) nova(s).",
            })
            .execute()
            .data
        )
        if not run:
            resumo["ok"] = False
            resumo["mensagem"] = "Nao foi possivel criar a consulta de NF-e emitida."
            return resumo
        resumo["run_id"] = str(run[0]["id"])
        resumo["job"] = run[0]

    resumo["mensagem"] = _mensagem(resumo)

    # Trilha de auditoria da ingestao (best-effort para nao perder a consulta
    # caso a migration ainda nao tenha sido aplicada em algum ambiente).
    try:
        client.from_("nfe_emitida_ingest_runs").insert({
            "company_id": company_id,
            "token_id": token_id,
            "user_id": user_id,
            "origem": origem,
            "nome_arquivo": (nome_arquivo or "")[:255] or None,
            "total_recebidas": resumo["recebidas"],
            "total_validas": resumo["validas"],
            "total_novas": resumo["novas"],
            "total_duplicadas": resumo["duplicadas"],
            "total_rejeitadas": resumo["rejeitadas"],
            "detalhes": rejeitadas,
            "mensagem": resumo["mensagem"],
        }).execute()
    except Exception as exc:  # noqa: BLE001 - auditoria nao bloqueia a captura
        logger.warning("nao foi possivel gravar a auditoria da ingestao: %s", exc)

    return resumo
