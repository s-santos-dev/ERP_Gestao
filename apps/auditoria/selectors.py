"""
Consultas de Auditoria, sempre filtradas por empresa (tenant).
"""

from django.db.models import QuerySet

from .models import LogAuditoria


def auditoria_listar_por_empresa(
    empresa, acao: str = '', model_name: str = ''
) -> QuerySet[LogAuditoria]:
    qs = LogAuditoria.objects.filter(empresa=empresa).select_related('usuario')
    if acao:
        qs = qs.filter(acao=acao)
    if model_name:
        qs = qs.filter(model_name=model_name)
    return qs
