"""
Consultas do Financeiro. Toda consulta exige empresa e filtra pelo tenant.
"""

from datetime import date
from decimal import Decimal

from django.db.models import QuerySet, Sum

from .models import BaixaFinanceira, CategoriaFinanceira, Lancamento

ZERO = Decimal('0.00')


def categoria_listar(empresa, tipo: str | None = None) -> QuerySet[CategoriaFinanceira]:
    qs = CategoriaFinanceira.objects.para_empresa(empresa).filter(ativo=True)
    if tipo:
        qs = qs.filter(tipo=tipo)
    return qs


def categoria_obter_por_id(empresa, categoria_id) -> CategoriaFinanceira | None:
    return (
        CategoriaFinanceira.objects.para_empresa(empresa)
        .filter(pk=categoria_id, ativo=True)
        .first()
    )


def lancamento_listar(
    empresa, tipo: str, status: str | None = None
) -> QuerySet[Lancamento]:
    qs = (
        Lancamento.objects.para_empresa(empresa)
        .filter(tipo=tipo, ativo=True)
        .select_related('categoria', 'fornecedor', 'cliente')
    )
    if status:
        qs = qs.filter(status=status)
    return qs


def lancamento_obter_por_id(empresa, lancamento_id) -> Lancamento | None:
    return (
        Lancamento.objects.para_empresa(empresa)
        .filter(pk=lancamento_id, ativo=True)
        .select_related('categoria')
        .first()
    )


def lancamentos_vencidos(
    empresa, tipo: str | None = None, hoje: date | None = None
) -> QuerySet[Lancamento]:
    """Contas abertas/parciais com vencimento anterior a hoje (sem cron)."""
    hoje = hoje or date.today()
    qs = Lancamento.objects.para_empresa(empresa).filter(
        ativo=True,
        status__in=Lancamento.STATUS_EM_ABERTO,
        data_vencimento__lt=hoje,
    )
    if tipo:
        qs = qs.filter(tipo=tipo)
    return qs


def _soma(qs, campo: str = 'valor') -> Decimal:
    return qs.aggregate(total=Sum(campo))['total'] or ZERO


def fluxo_caixa(empresa, inicio: date, fim: date) -> dict:
    """
    Fluxo de caixa previsto x realizado no período [inicio, fim].

    previsto  = soma do valor dos lançamentos (não cancelados) por vencimento.
    realizado = soma das baixas por data da baixa.
    Receitas = contas a receber; despesas = contas a pagar. Tudo em Decimal.
    """
    previstos = Lancamento.objects.para_empresa(empresa).filter(
        ativo=True,
        data_vencimento__range=(inicio, fim),
    ).exclude(status=Lancamento.STATUS_CANCELADA)
    baixas = BaixaFinanceira.objects.para_empresa(empresa).filter(
        ativo=True,
        data_baixa__range=(inicio, fim),
    )
    resultado = {'inicio': inicio, 'fim': fim}
    for chave, tipo in (
        ('receitas', Lancamento.TIPO_RECEBER),
        ('despesas', Lancamento.TIPO_PAGAR),
    ):
        resultado[chave] = {
            'previsto': _soma(previstos.filter(tipo=tipo)),
            'realizado': _soma(baixas.filter(lancamento__tipo=tipo)),
        }
    for campo in ('previsto', 'realizado'):
        resultado[f'saldo_{campo}'] = (
            resultado['receitas'][campo] - resultado['despesas'][campo]
        )
    return resultado
