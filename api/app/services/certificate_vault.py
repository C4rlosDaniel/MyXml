"""Cofre de certificados A1 — criptografia simétrica no servidor.

O .pfx e a senha nunca trafegam para o navegador depois do upload.
Em produção, trocar CERT_ENCRYPTION_KEY por chave gerenciada (KMS/Vault).
"""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone

from cryptography.fernet import Fernet

from app.config import settings
from app.services.supabase_client import get_supabase_admin, maybe_data

_DEV_KEY = "MYXML_DEV_ONLY_CHANGE_ME"


def _secret() -> str:
    """Chave do cofre: arquivo montado (KMS/Vault) ou variável de ambiente."""
    if settings.cert_encryption_key_file:
        try:
            with open(settings.cert_encryption_key_file, "r", encoding="utf-8") as handle:
                secret = handle.read().strip()
            if secret:
                return secret
        except OSError as exc:
            raise RuntimeError(f"Não foi possível ler a chave do cofre: {exc}") from exc

    if settings.cert_encryption_key:
        return settings.cert_encryption_key

    if settings.mock_mode:
        return _DEV_KEY

    raise RuntimeError(
        "CERT_ENCRYPTION_KEY (ou CERT_ENCRYPTION_KEY_FILE) é obrigatório fora do modo demo."
    )


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(_secret().encode("utf-8")).digest())
    return Fernet(key)


def encrypt(data: bytes) -> str:
    return _fernet().encrypt(data).decode("utf-8")


def decrypt(token: str) -> bytes:
    return _fernet().decrypt(token.encode("utf-8"))


def fingerprint(pfx_bytes: bytes) -> str:
    """Identificador do certificado (não expõe o arquivo nem a senha)."""
    return hashlib.sha256(pfx_bytes).hexdigest()


def save(
    company_id: str,
    pfx_bytes: bytes,
    password: str,
    cnpj: str,
    razao_social: str,
    valid_until: str | None,
    uploaded_by: str | None = None,
) -> dict:
    client = get_supabase_admin()
    payload = {
        "company_id": company_id,
        "pfx_enc": encrypt(pfx_bytes),
        "senha_enc": encrypt(password.encode("utf-8")),
        "cnpj": cnpj,
        "razao_social": razao_social,
        "valido_ate": valid_until,
        "fingerprint_sha256": fingerprint(pfx_bytes),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if uploaded_by:
        payload["uploaded_by"] = uploaded_by
    try:
        response = client.from_("company_certificates").upsert(payload).execute()
    except Exception as exc:
        # Compatibilidade antes da migration 0048 (coluna uploaded_by ausente).
        if not uploaded_by or "uploaded_by" not in str(exc):
            raise
        payload.pop("uploaded_by", None)
        response = client.from_("company_certificates").upsert(payload).execute()
    if not response.data:
        raise RuntimeError("Não foi possível salvar o certificado no cofre.")
    return maybe_data(response)[0]


def remove(company_id: str) -> bool:
    """Remove somente o certificado armazenado diretamente na empresa."""
    client = get_supabase_admin()
    row = maybe_data(
        client.from_("company_certificates")
        .select("company_id")
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    if not row:
        return False
    client.from_("company_certificates").delete().eq("company_id", company_id).execute()
    remaining = maybe_data(
        client.from_("company_certificates")
        .select("company_id")
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    if remaining:
        raise RuntimeError("O certificado não foi removido do cofre.")
    return True


def transfer_ownership(client, previous_owner: str, new_owner: str) -> list[str]:
    """Transfere certificados de um perfil removido para o ADM."""
    if not previous_owner or not new_owner or previous_owner == new_owner:
        return []
    try:
        rows = (
            client.from_("company_certificates")
            .select("company_id")
            .eq("uploaded_by", previous_owner)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        if "uploaded_by" in str(exc):
            return []
        raise
    company_ids = [str(row["company_id"]) for row in rows if row.get("company_id")]
    if not company_ids:
        return []
    client.from_("company_certificates").update(
        {"uploaded_by": new_owner}
    ).eq("uploaded_by", previous_owner).execute()
    for company_id in company_ids:
        try:
            client.from_("company_members").upsert(
                {"company_id": company_id, "user_id": new_owner, "role": "admin"},
                on_conflict="company_id,user_id",
            ).execute()
        except Exception:
            # O ADM já possui acesso global; a transferência continua válida.
            pass
    return company_ids


def _digitos(valor: object) -> str:
    import re
    return re.sub(r"\D", "", str(valor or ""))


def _cnpj_raiz(company_id: str, client) -> str:
    row = maybe_data(
        client.from_("companies").select("cnpj").eq("id", company_id).maybe_single().execute()
    )
    cnpj = _digitos((row or {}).get("cnpj"))
    return cnpj[:8] if len(cnpj) >= 8 else ""


def _empresas_mesma_raiz(company_id: str, client) -> list[str]:
    """Empresas com a mesma raiz de CNPJ (matriz/filial) podem compartilhar o mesmo A1."""
    raiz = _cnpj_raiz(company_id, client)
    if not raiz:
        return [company_id]
    rows = client.from_("companies").select("id, cnpj").execute().data or []
    ids: list[str] = []
    for row in rows:
        cnpj = _digitos(row.get("cnpj"))
        if len(cnpj) >= 8 and cnpj[:8] == raiz and row.get("id"):
            ids.append(str(row["id"]))
    # prioriza a própria empresa
    if company_id in ids:
        ids.remove(company_id)
        ids.insert(0, company_id)
    elif not ids:
        ids = [company_id]
    return ids


def _load_row(company_id: str, client) -> dict | None:
    # 1) Certificado cadastrado diretamente na empresa.
    row = maybe_data(
        client.from_("company_certificates")
        .select("company_id, pfx_enc, senha_enc, cnpj, razao_social, valido_ate, created_at, updated_at, fingerprint_sha256")
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    if row:
        return row
    # 2) Fallback: certificado de matriz/filial da mesma raiz CNPJ.
    #    O certificado autentica; o CNPJ consultado é o da empresa selecionada.
    for outra_id in _empresas_mesma_raiz(company_id, client):
        if outra_id == company_id:
            continue
        outro = maybe_data(
            client.from_("company_certificates")
            .select("company_id, pfx_enc, senha_enc, cnpj, razao_social, valido_ate, created_at, updated_at, fingerprint_sha256")
            .eq("company_id", outra_id)
            .maybe_single()
            .execute()
        )
        if outro:
            outro["_compartilhado_de_company_id"] = outra_id
            return outro
    return None


def load(company_id: str) -> tuple[bytes, str]:
    """Devolve (pfx_bytes, senha) descriptografados - uso exclusivo da API."""
    client = get_supabase_admin()
    row = _load_row(company_id, client)
    if not row:
        raise LookupError("Nenhum certificado cadastrado para esta empresa.")
    return decrypt(row["pfx_enc"]), decrypt(row["senha_enc"]).decode("utf-8")


def info(company_id: str) -> dict | None:
    client = get_supabase_admin()
    row = _load_row(company_id, client)
    if not row:
        return None
    compartilhado_de = row.pop("_compartilhado_de_company_id", None)
    # não expor blobs criptografados
    row.pop("pfx_enc", None)
    row.pop("senha_enc", None)
    if compartilhado_de:
        row["compartilhado"] = True
        row["compartilhado_de_company_id"] = compartilhado_de
    else:
        row["compartilhado"] = False
    return row
