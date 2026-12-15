"""Diagnóstico OPERACIONAL das respostas de IA rejeitadas pela política (não há endpoint HTTP para isso).

Uso: DATABASE_URL=... python -m scripts.ai_rejected [list | show <id> | purge]
Requer acesso direto ao banco; recomenda-se conceder SELECT nesta tabela apenas ao papel de operação.
"""

from __future__ import annotations

import json
import os
import sys

from sqlalchemy import create_engine, text


def main(argv: list[str]) -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL não definida", file=sys.stderr)
        return 2
    cmd = argv[0] if argv else "list"
    eng = create_engine(url)
    with eng.begin() as c:
        if cmd == "purge":
            n = c.execute(text("DELETE FROM ai_rejected_outputs WHERE expires_at <= now()")).rowcount
            print(f"{n} registro(s) expirado(s) apagado(s)")
        elif cmd == "show" and len(argv) > 1:
            one = c.execute(text("SELECT * FROM ai_rejected_outputs WHERE id = :i"), {"i": int(argv[1])}).mappings().one_or_none()
            print(json.dumps(dict(one), default=str, ensure_ascii=False, indent=2) if one else "não encontrado")
        else:
            for r in c.execute(text(
                "SELECT r.id, r.analysis_id, a.provider, a.model, r.stored_at, r.expires_at, r.violations "
                "FROM ai_rejected_outputs r JOIN ai_analyses a ON a.id = r.analysis_id ORDER BY r.id"
            )).all():
                print(r.id, r.analysis_id, r.provider, r.model, r.stored_at.isoformat(), "expira", r.expires_at.isoformat(),
                      json.dumps(r.violations, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
