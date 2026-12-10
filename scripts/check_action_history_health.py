"""Verificação de saúde do histórico de ações (somente leitura).

Uso:
  python scripts/check_action_history_health.py

Requer SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY (ou env do api/.env carregado no ambiente).
"""
from __future__ import annotations

import os
import re
import sys

from dotenv import load_dotenv

load_dotenv("api/.env")

URL = os.getenv("SUPABASE_URL")
KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
if not URL or not KEY:
    print("ERRO: defina SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY")
    sys.exit(2)

from supabase import create_client  # type: ignore

sb = create_client(URL, KEY)

SENSITIVE_PATTERNS = [
    re.compile(r"password", re.I),
    re.compile(r"senha", re.I),
    re.compile(r"pfx", re.I),
    re.compile(r"certificado.*base64", re.I),
    re.compile(r"token", re.I),
    re.compile(r"authorization", re.I),
]

def main() -> int:
    problems = 0

    # 1) total
    total = sb.table("action_history").select("id", count="exact").limit(1).execute()
    print(f"total_registros={total.count}")

    # 2) registros sem gestor_responsavel quando deveria ter (contador)
    q = sb.table("action_history").select("id,actor_role,action_code,created_at").eq("actor_role","contador").is_("gestor_responsavel_id","null").limit(20).execute()
    rows = q.data or []
    print(f"contador_sem_gestor_responsavel={len(rows)}")
    if rows:
        problems += 1
        for r in rows[:5]:
            print("  -", r)

    # 3) detalhes suspeitos
    # amostra recente
    recent = sb.table("action_history").select("id,details,result_reason,action_code").order("created_at", desc=True).limit(200).execute().data or []
    suspeitos = []
    for r in recent:
        blob = str(r.get("details") or "") + " " + str(r.get("result_reason") or "")
        if any(p.search(blob) for p in SENSITIVE_PATTERNS):
            suspeitos.append(r.get("id"))
    print(f"amostra_recente_suspeita={len(suspeitos)}")
    if suspeitos:
        problems += 1
        print("  ids:", suspeitos[:10])

    # 4) ip em eventos do sistema
    sys_ip = sb.table("action_history").select("id,action_code").eq("actor_role","sistema").not_.is_("ip_address","null").limit(10).execute().data or []
    print(f"sistema_com_ip={len(sys_ip)}")
    if sys_ip:
        problems += 1

    # 5) gatilho de imutabilidade (consulta via rpc/sql não disponível aqui) - instrução manual
    print("imutabilidade_trigger=verificar manualmente no banco (migration 0036 aplicada)")
    print("retencao_12_meses=NAO IMPLEMENTADA (pendente)")

    if problems:
        print(f"RESULTADO=ATENCAO problemas={problems}")
        return 1
    print("RESULTADO=OK")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
