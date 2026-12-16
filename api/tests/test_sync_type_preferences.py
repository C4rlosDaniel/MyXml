from app.services import sync_orchestration


def test_preferencias_filtram_tipos_desativados_e_desconhecidos() -> None:
    preferencias = sync_orchestration.normalize_type_preferences([
        {"type": "nfce", "enabled": True, "position": 0},
        {"type": "nfe_recebida", "enabled": False, "position": 1},
        {"type": "tipo_invalido", "enabled": True, "position": 2},
    ])

    assert sync_orchestration.enabled_types(preferencias) == ["nfce"]
