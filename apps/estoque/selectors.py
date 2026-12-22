"""
Repository Pattern - Consultas de Estoque.
Toda consulta exige empresa e filtra estritamente pelo tenant.
"""

from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q, QuerySet

from .models import MovimentacaoEstoque, SaldoEstoque

TIPOS_VALIDOS = {codigo for codigo, _ in MovimentacaoEstoque.TIPO_CHOICES}


def saldo_listar(empresa, busca: str = '') -> QuerySet[SaldoEstoque]:
    qs = (
        SaldoEstoque.objects.para_empresa(empresa)
        .filter(ativo=True, produto__ativo=True)
        .select_related('produto')
    )
    termo = (busca or '').strip()
    if termo:
        qs = qs.filter(
            Q(produto__codigo__icontains=termo) | Q(produto__nome__icontains=termo)
        )
    return qs


def saldo_obter_por_produto(empresa, produto) -> SaldoEstoque | None:
    if produto is None or getattr(produto, 'empresa_id', None) != empresa.id:
        return None
    return (
        SaldoEstoque.objects.para_empresa(empresa)
        .filter(produto=produto, ativo=True)
        .select_related('produto')
        .first()
    )


def saldo_resumo(empresa) -> dict:
    saldos = list(saldo_listar(empresa))
    total_produtos_com_saldo = sum(
        1 for s in saldos if s.quantidade_atual > Decimal('0.000')
    )
    valor_total_estoque = sum(
        (s.valor_estoque for s in saldos), Decimal('0.00')
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    abaixo_ou_no_minimo = sum(1 for s in saldos if s.abaixo_ou_no_minimo)
    return {
        'total_produtos_com_saldo': total_produtos_com_saldo,
        'valor_total_estoque': valor_total_estoque,
        'abaixo_ou_no_minimo': abaixo_ou_no_minimo,
    }


def movimentacao_listar(
    empresa, produto_id=None, tipo: str = ''
) -> QuerySet[MovimentacaoEstoque]:
    qs = MovimentacaoEstoque.objects.para_empresa(empresa).select_related(
        'produto', 'criado_por'
    )
    if produto_id:
        qs = qs.filter(produto_id=produto_id)
    tipo_limpo = (tipo or '').strip().upper()
    if tipo_limpo and tipo_limpo in TIPOS_VALIDOS:
        qs = qs.filter(tipo=tipo_limpo)
    return qs
