"""
Service Layer - Regras de negócio do Financeiro (criação e baixas).
"""

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import BaixaFinanceira, CategoriaFinanceira, Lancamento

FORMAS_VALIDAS = {codigo for codigo, _ in BaixaFinanceira.FORMA_CHOICES}


def _exigir_empresa(empresa):
    if empresa is None:
        raise ValidationError('Empresa é obrigatória.')


def _exigir_decimal(valor, campo: str) -> Decimal:
    if isinstance(valor, (float, bool)) or not isinstance(valor, (Decimal, int)):
        raise ValidationError(
            f'O campo "{campo}" deve ser Decimal (ou int), nunca float.'
        )
    return Decimal(valor)


def categoria_criar(
    *, empresa, nome: str, tipo: str, descricao: str = '', usuario=None
) -> CategoriaFinanceira:
    _exigir_empresa(empresa)
    if CategoriaFinanceira.objects.para_empresa(empresa).filter(
        nome=(nome or '').strip(), tipo=tipo
    ).exists():
        raise ValidationError('Já existe uma categoria com este nome e tipo.')
    return CategoriaFinanceira.objects.create(
        empresa=empresa,
        nome=nome,
        tipo=tipo,
        descricao=descricao,
        criado_por=usuario,
        atualizado_por=usuario,
    )


def lancamento_criar(
    *, empresa, tipo: str, usuario=None, valor, **campos
) -> Lancamento:
    """Cria conta a pagar/receber; o modelo valida tenant da categoria/pessoa."""
    _exigir_empresa(empresa)
    if tipo not in (Lancamento.TIPO_PAGAR, Lancamento.TIPO_RECEBER):
        raise ValidationError('Tipo de lançamento inválido.')
    permitidos = {
        'descricao', 'categoria', 'data_emissao', 'data_vencimento',
        'fornecedor', 'cliente', 'documento', 'observacoes',
    }
    extras = set(campos) - permitidos
    if extras:
        raise ValidationError(f'Campos não permitidos: {", ".join(sorted(extras))}.')
    valor = _exigir_decimal(valor, 'valor')
    return Lancamento.objects.create(
        empresa=empresa,
        tipo=tipo,
        valor=valor,
        criado_por=usuario,
        atualizado_por=usuario,
        **campos,
    )


def lancamento_baixar(
    *,
    empresa,
    lancamento_id,
    valor,
    data_baixa: date | None = None,
    forma_pagamento: str = 'outro',
    observacoes: str = '',
    usuario=None,
) -> BaixaFinanceira:
    """
    Registra baixa parcial/total de forma atômica.

    A linha do lançamento é bloqueada (select_for_update) e filtrada pela
    empresa, impedindo baixa cruzada entre tenants e corrida entre baixas.
    """
    _exigir_empresa(empresa)
    valor = _exigir_decimal(valor, 'valor')
    if valor <= Decimal('0'):
        raise ValidationError('O valor da baixa deve ser maior que zero.')
    if forma_pagamento not in FORMAS_VALIDAS:
        raise ValidationError('Forma de pagamento inválida.')

    with transaction.atomic():
        lancamento = (
            Lancamento.objects.para_empresa(empresa)
            .select_for_update()
            .filter(pk=lancamento_id, ativo=True)
            .first()
        )
        if lancamento is None:
            raise ValidationError('Lançamento não encontrado.')
        if lancamento.status not in Lancamento.STATUS_EM_ABERTO:
            raise ValidationError(
                'Somente lançamentos abertos ou parciais podem receber baixa.'
            )
        if valor > lancamento.saldo:
            raise ValidationError(
                f'Valor da baixa ({valor}) excede o saldo ({lancamento.saldo}).'
            )

        baixa = BaixaFinanceira.objects.create(
            empresa=empresa,
            lancamento=lancamento,
            valor=valor,
            data_baixa=data_baixa or date.today(),
            forma_pagamento=forma_pagamento,
            observacoes=observacoes,
            criado_por=usuario,
            atualizado_por=usuario,
        )
        lancamento.valor_baixado += valor
        lancamento.status = (
            Lancamento.STATUS_PAGA
            if lancamento.valor_baixado >= lancamento.valor
            else Lancamento.STATUS_PARCIAL
        )
        lancamento.atualizado_por = usuario
        lancamento.save()
    return baixa


def lancamento_cancelar(
    *, empresa, lancamento_id, motivo: str = '', usuario=None
) -> Lancamento:
    """
    Cancela um lançamento aberto e sem baixas de forma atômica.

    A linha é bloqueada (select_for_update) e filtrada por empresa para
    impedir cancelamento cruzado entre tenants ou corrida com uma baixa.
    """
    _exigir_empresa(empresa)
    if usuario is not None and getattr(usuario, 'empresa_id', None) != empresa.id:
        raise ValidationError('O usuário informado não pertence à empresa informada.')

    motivo_limpo = (motivo or '').strip()

    with transaction.atomic():
        lancamento = (
            Lancamento.objects.para_empresa(empresa)
            .select_for_update()
            .filter(pk=lancamento_id, ativo=True)
            .first()
        )
        if lancamento is None:
            raise ValidationError('Lançamento não encontrado.')
        if lancamento.status == Lancamento.STATUS_CANCELADA:
            raise ValidationError('Lançamento já está cancelado.')
        if (
            lancamento.valor_baixado > Decimal('0.00')
            or lancamento.baixas.filter(ativo=True).exists()
        ):
            raise ValidationError(
                'Não é possível cancelar lançamento que já possui baixa registrada.'
            )
        if lancamento.status != Lancamento.STATUS_ABERTA:
            raise ValidationError(
                'Somente lançamentos abertos e sem baixas podem ser cancelados.'
            )

        lancamento.status = Lancamento.STATUS_CANCELADA
        if motivo_limpo:
            prefixo = f'{lancamento.observacoes}\n' if lancamento.observacoes else ''
            lancamento.observacoes = f'{prefixo}Cancelado: {motivo_limpo}'
        lancamento.atualizado_por = usuario
        lancamento.save()
    return lancamento
