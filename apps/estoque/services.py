"""
Service Layer - Regras de Negócio de Estoque.
Atualização de saldo e custo médio ocorre exclusivamente aqui, em transação atômica.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import MovimentacaoEstoque, SaldoEstoque

QUANTUM_QTD = Decimal('0.001')
QUANTUM_CUSTO = Decimal('0.0001')
TIPOS_VALIDOS = {codigo for codigo, _ in MovimentacaoEstoque.TIPO_CHOICES}


def _para_decimal(valor, campo: str, *, permitir_zero: bool = True) -> Decimal:
    if isinstance(valor, bool) or isinstance(valor, float):
        raise ValidationError(
            f'O campo "{campo}" deve usar Decimal (string, int ou Decimal), nunca float.'
        )
    if isinstance(valor, Decimal):
        resultado = valor
    elif isinstance(valor, int):
        resultado = Decimal(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(' ', '')
        if not texto:
            raise ValidationError(f'O campo "{campo}" não pode ficar vazio.')
        if ',' in texto and '.' in texto:
            if texto.rfind(',') > texto.rfind('.'):
                texto = texto.replace('.', '').replace(',', '.')
            else:
                texto = texto.replace(',', '')
        elif ',' in texto:
            texto = texto.replace(',', '.')
        try:
            resultado = Decimal(texto)
        except InvalidOperation as exc:
            raise ValidationError(
                f'Valor decimal inválido para "{campo}": "{valor}".'
            ) from exc
    else:
        raise ValidationError(f'Valor inválido para "{campo}".')

    if not resultado.is_finite():
        raise ValidationError(f'Valor inválido para "{campo}".')
    if permitir_zero and resultado < Decimal('0'):
        raise ValidationError(f'O campo "{campo}" não pode ser negativo.')
    if not permitir_zero and resultado <= Decimal('0'):
        raise ValidationError(f'O campo "{campo}" deve ser maior que zero.')
    return resultado


def _calcular_custo_medio(
    qtd_atual: Decimal,
    custo_atual: Decimal,
    qtd_entrada: Decimal,
    custo_entrada: Decimal,
) -> Decimal:
    novo_saldo = qtd_atual + qtd_entrada
    if novo_saldo <= Decimal('0'):
        return Decimal('0.0000')
    total_valor = (qtd_atual * custo_atual) + (qtd_entrada * custo_entrada)
    return (total_valor / novo_saldo).quantize(QUANTUM_CUSTO, rounding=ROUND_HALF_UP)


def movimentacao_registrar(
    *,
    empresa,
    produto,
    tipo: str,
    quantidade,
    custo_unitario=None,
    motivo: str = '',
    referencia: str = '',
    usuario=None,
) -> MovimentacaoEstoque:
    """Registra uma movimentação e atualiza saldo/custo médio atomicamente."""
    if empresa is None or not empresa.ativo:
        raise ValidationError('Empresa ativa é obrigatória.')
    if produto is None:
        raise ValidationError('Produto é obrigatório.')
    if produto.empresa_id != empresa.id:
        raise ValidationError('O produto não pertence à empresa informada.')
    if not produto.ativo:
        raise ValidationError('Não é possível movimentar um produto inativo.')

    tipo_limpo = (tipo or '').strip().upper()
    if tipo_limpo not in TIPOS_VALIDOS:
        raise ValidationError(f'Tipo de movimentação inválido: "{tipo}".')

    qtd = _para_decimal(quantidade, 'quantidade', permitir_zero=False)
    motivo_limpo = (motivo or '').strip()
    referencia_limpa = (referencia or '').strip()

    if tipo_limpo in MovimentacaoEstoque.TIPOS_AJUSTE and not motivo_limpo:
        raise ValidationError('Motivo é obrigatório em ajustes de estoque.')

    custo_dec = None
    if custo_unitario is not None and not (
        isinstance(custo_unitario, str) and not custo_unitario.strip()
    ):
        custo_dec = _para_decimal(custo_unitario, 'custo_unitario', permitir_zero=True)

    if tipo_limpo == MovimentacaoEstoque.TIPO_ENTRADA and custo_dec is None:
        raise ValidationError('Custo unitário é obrigatório em entradas.')

    with transaction.atomic():
        saldo = (
            SaldoEstoque.objects.para_empresa(empresa)
            .select_for_update()
            .filter(produto=produto)
            .first()
        )

        if tipo_limpo in {
            MovimentacaoEstoque.TIPO_SAIDA,
            MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO,
        }:
            qtd_disponivel = saldo.quantidade_atual if saldo else Decimal('0.000')
            if qtd > qtd_disponivel:
                raise ValidationError(
                    f'Saldo insuficiente para "{produto.nome}". '
                    f'Disponível: {qtd_disponivel}, solicitado: {qtd}.'
                )
            saldo.quantidade_atual = (qtd_disponivel - qtd).quantize(
                QUANTUM_QTD, rounding=ROUND_HALF_UP
            )
            saldo.atualizado_por = usuario
            custo_mov = custo_dec if custo_dec is not None else saldo.custo_medio
            saldo.save()

        elif tipo_limpo == MovimentacaoEstoque.TIPO_ENTRADA:
            if saldo is None:
                saldo = SaldoEstoque(
                    empresa=empresa,
                    produto=produto,
                    quantidade_atual=Decimal('0.000'),
                    custo_medio=Decimal('0.0000'),
                    criado_por=usuario,
                    atualizado_por=usuario,
                )
            novo_custo_medio = _calcular_custo_medio(
                saldo.quantidade_atual,
                saldo.custo_medio,
                qtd,
                custo_dec,
            )
            saldo.quantidade_atual = (saldo.quantidade_atual + qtd).quantize(
                QUANTUM_QTD, rounding=ROUND_HALF_UP
            )
            saldo.custo_medio = novo_custo_medio
            saldo.atualizado_por = usuario
            custo_mov = custo_dec
            saldo.save()

        else:  # AJUSTE_POSITIVO
            if saldo is None:
                saldo = SaldoEstoque(
                    empresa=empresa,
                    produto=produto,
                    quantidade_atual=Decimal('0.000'),
                    custo_medio=Decimal('0.0000'),
                    criado_por=usuario,
                    atualizado_por=usuario,
                )
            if custo_dec is not None:
                saldo.custo_medio = _calcular_custo_medio(
                    saldo.quantidade_atual,
                    saldo.custo_medio,
                    qtd,
                    custo_dec,
                )
                custo_mov = custo_dec
            else:
                custo_mov = saldo.custo_medio
            saldo.quantidade_atual = (saldo.quantidade_atual + qtd).quantize(
                QUANTUM_QTD, rounding=ROUND_HALF_UP
            )
            saldo.atualizado_por = usuario
            saldo.save()

        return MovimentacaoEstoque.objects.create(
            empresa=empresa,
            produto=produto,
            tipo=tipo_limpo,
            quantidade=qtd,
            custo_unitario=custo_mov,
            motivo=motivo_limpo,
            referencia=referencia_limpa,
            criado_por=usuario,
            atualizado_por=usuario,
        )
