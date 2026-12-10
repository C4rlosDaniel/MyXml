"""Permissões granulares do perfil CONTADOR.

`profiles.permissions`:
  - None  -> usuário legado: mantém o comportamento anterior (acesso completo).
  - objeto -> somente os módulos marcados como true são liberados.

O GESTOR e o ADMIN têm acesso a todos os módulos, mas o GESTOR só gerencia os
contadores que ele mesmo criou (regra aplicada em profile_service).
"""

from __future__ import annotations

from typing import Any

PERMISSION_MODULES: dict[str, dict[str, str]] = {
    "geral": {
        "dashboard": "Visão geral",
        "historico": "Histórico de Ações",
    },
    "consulta": {
        "documentos_nfe": "Consulta NF-e",
        "documentos_nfce": "Consulta NFC-e",
        "documentos_nfse": "Consulta NFS-e",
        "notas": "Busca global",
    },
    "download": {
        "baixar_nfce": "Baixar NFC-e",
        "baixar_nfe_recebida": "Baixar NF-e recebida",
        "baixar_nfe_emitida": "Baixar NF-e emitida",
        "baixar_nfse": "Baixar NFS-e",
    },
    "operacao": {
        "fechamento": "Fechamento de mês",
        "sped": "SPED Fiscal",
        "empresas": "Empresas e certificados",
        "configuracoes": "Configurações",
    },
}

ALL_PERMISSION_KEYS: tuple[str, ...] = tuple(
    key for group in PERMISSION_MODULES.values() for key in group
)

# Tipos de documento -> módulo de consulta.
_DOCUMENT_MODULES: dict[str, set[str]] = {
    "nfe": {"documentos_nfe"},
    "nfe_recebida": {"documentos_nfe"},
    "nfe_emitida": {"documentos_nfe"},
    "nfce": {"documentos_nfce"},
    "nfse": {"documentos_nfse"},
}

# Tipos de documento -> módulo de download correspondente.
_DOWNLOAD_MODULES: dict[str, set[str]] = {
    "nfe_recebida": {"baixar_nfe_recebida"},
    "nfe_emitida": {"baixar_nfe_emitida"},
    "nfce": {"baixar_nfce"},
    "nfse": {"baixar_nfse"},
}


def normalize_permissions(value: Any) -> dict[str, bool] | None:
    """Aceita apenas chaves conhecidas e valores booleanos.

    None continua sendo None (legado). Um objeto vazio significa "sem acesso".
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Permissões inválidas.")
    return {key: bool(value.get(key)) for key in ALL_PERMISSION_KEYS}


def has_permission(profile: dict[str, Any], module: str) -> bool:
    if profile.get("role") in {"admin", "gestor"}:
        return True
    permissions = profile.get("permissions")
    if permissions is None:
        # Contador legado: mantém o acesso anterior.
        return True
    return bool(permissions.get(module))


def _modules_for_document_type(path: str, tipo: str | None) -> set[str] | None:
    if path.startswith("/documents/tags"):
        path = "/tags"
    if path.startswith("/documents"):
        if not tipo:
            return {module for modules in _DOCUMENT_MODULES.values() for module in modules}
        return set(_DOCUMENT_MODULES.get(tipo, set()))
    if path.startswith(("/tags", "/jobs")):
        if not tipo:
            consulta = {module for modules in _DOCUMENT_MODULES.values() for module in modules}
            downloads = {module for modules in _DOWNLOAD_MODULES.values() for module in modules}
            return consulta | downloads | {"notas"}
        return _DOCUMENT_MODULES.get(tipo, set()) | _DOWNLOAD_MODULES.get(tipo, set())
    return None


def modules_for_request(path: str, document_type: str | None = None) -> set[str] | None:
    """Mapeia o caminho da API para os módulos que podem autorizá-lo.

    Retorna None quando o endpoint não é controlado por permissão granular.
    """
    if path.startswith(("/auth", "/health")):
        return None
    if path == "/licenses/me":
        return None
    if path.startswith("/profiles"):
        return None  # controlado por papel (admin/gestor) no router
    if path.startswith("/licenses"):
        return None  # controlado por admin_required
    if path.startswith("/downloads"):
        return {"baixar_nfce"}
    if path.startswith("/nfe/emitidas"):
        return {"baixar_nfe_emitida"}
    if path.startswith("/nfe"):
        return {"baixar_nfe_recebida"}
    if path.startswith("/nfse"):
        return {"baixar_nfse"}
    if path.startswith("/notes"):
        return {"notas"}
    if path.startswith("/fechamento"):
        return {"fechamento"}
    if path.startswith("/sped"):
        return {"sped"}
    if path.startswith("/companies"):
        return {"empresas"}
    if path.startswith(("/sync", "/retention", "/admin/retention")):
        return {"configuracoes"}
    if path.startswith("/history"):
        return {"historico"}
    if path in {"/documents", "/documents/"}:
        tipo = (document_type or "").lower()
        if not tipo:
            return {"notas"}
        return _DOCUMENT_MODULES.get(tipo, set()) | {"notas"}
    document_modules = _modules_for_document_type(path, (document_type or "").lower() or None)
    if document_modules is not None:
        return document_modules
    return None


def required_modules_for_request(
    path: str, document_types: list[str]
) -> list[set[str]] | None:
    """Módulos exigidos por requisição.

    Para operações sobre vários tipos de documento, cada tipo precisa estar
    liberado (por isso a lista de conjuntos e a checagem ``all``).
    """
    if path.startswith(("/tags", "/jobs", "/documents/tags")):
        types = [t for t in (str(t).lower() for t in document_types) if t]
        consulta = {module for modules in _DOCUMENT_MODULES.values() for module in modules}
        downloads = {module for modules in _DOWNLOAD_MODULES.values() for module in modules}
        if not types:
            return [consulta | downloads | {"notas"}]
        return [
            _DOCUMENT_MODULES.get(tipo, set()) | _DOWNLOAD_MODULES.get(tipo, set()) | {"notas"}
            for tipo in types
        ]
    if path in {"/documents", "/documents/"}:
        types = [t for t in (str(t).lower() for t in document_types) if t]
        if not types:
            # Busca global: o endpoint legado consulta todos os tipos.
            return [{"notas"}]
        return [set(_DOCUMENT_MODULES.get(tipo, set())) | {"notas"} for tipo in types]
    if path.startswith(("/documents/xml/", "/documents/danfe/")):
        types = [t for t in (str(t).lower() for t in document_types) if t]
        consulta = {module for modules in _DOCUMENT_MODULES.values() for module in modules}
        if not types:
            return [consulta | {"notas"}]
        return [set(_DOCUMENT_MODULES.get(tipo, set())) | {"notas"} for tipo in types]
    if path.startswith("/documents"):
        types = [t for t in (str(t).lower() for t in document_types) if t]
        if not types:
            # Sem tipo explícito a API consulta/exporta todos os tipos; exige todos.
            return [
                {module}
                for module in sorted(
                    {module for modules in _DOCUMENT_MODULES.values() for module in modules}
                )
            ]
        return [set(_DOCUMENT_MODULES.get(tipo, set())) for tipo in types]
    modules = modules_for_request(path, document_types[0] if document_types else None)
    return [modules] if modules else None


def is_allowed(profile: dict[str, Any], paths: set[str] | None) -> bool:
    if paths is None:
        return True
    if profile.get("role") in {"admin", "gestor"}:
        return True
    permissions = profile.get("permissions")
    if permissions is None:
        return True
    return any(bool(permissions.get(module)) for module in paths)


def is_allowed_all(profile: dict[str, Any], required: list[set[str]] | None) -> bool:
    if not required:
        return True
    if profile.get("role") in {"admin", "gestor"}:
        return True
    permissions = profile.get("permissions")
    if permissions is None:
        return True
    return all(any(bool(permissions.get(module)) for module in modules) for modules in required)
