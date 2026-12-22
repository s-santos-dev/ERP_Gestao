"""
Repository Pattern - Consultas de Vendas.
Toda consulta exige empresa e filtra estritamente pelo tenant.
"""

from django.db.models import QuerySet

from .models import PedidoVenda

STATUS_VALIDOS = {codigo for codigo, _ in PedidoVenda.STATUS_CHOICES}


def pedido_listar(
    empresa, status: str = '', cliente_id=None
) -> QuerySet[PedidoVenda]:
    qs = (
        PedidoVenda.objects.para_empresa(empresa)
        .filter(ativo=True)
        .select_related('cliente', 'lancamento_receber')
    )
    status_limpo = (status or '').strip().lower()
    if status_limpo and status_limpo in STATUS_VALIDOS:
        qs = qs.filter(status=status_limpo)
    if cliente_id:
        qs = qs.filter(cliente_id=cliente_id)
    return qs


def pedido_obter_por_id(empresa, pedido_id) -> PedidoVenda | None:
    return (
        PedidoVenda.objects.para_empresa(empresa)
        .filter(pk=pedido_id, ativo=True)
        .select_related('cliente', 'lancamento_receber')
        .prefetch_related('itens__produto')
        .first()
    )
