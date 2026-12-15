"""Risk Engine (etapa 8.1): dimensionamento, limites e portão pré-operação.

Regras de arquitetura (verificadas em tests/test_risk_isolation.py):
- determinístico e puro: só biblioteca padrão (decimal, dataclasses, datetime, zoneinfo, math);
- NUNCA importa IA (`app.ai`, `anthropic`, `openai`), banco, rede, API, serviços, configuração, motor ou guardas;
- não executa nem envia ordens: devolve apenas uma `Decision` auditável (permitido/bloqueado + motivos);
- nenhum valor de mercado embutido: capital, percentuais, janelas, limites e especificação do contrato são parâmetros.
"""

from app.risk.breakers import ClosedTrade, daily_loss_status, drawdown_status, revenge_status
from app.risk.errors import RiskConfigError, RiskInputError
from app.risk.gate import Block, Check, Decision, evaluate
from app.risk.params import ContractSpec, RiskParams
from app.risk.sizing import OrderPlan, Sizing, size_position, validate_plan

__all__ = [
    "Block", "Check", "ClosedTrade", "ContractSpec", "Decision", "OrderPlan", "RiskConfigError",
    "RiskInputError", "RiskParams", "Sizing", "daily_loss_status", "drawdown_status", "evaluate",
    "revenge_status", "size_position", "validate_plan",
]
