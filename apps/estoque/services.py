"""
Service Layer - Regras de Negócio de Estoque.
Atualização de saldo e custo médio ocorre exclusivamente aqui, em transação atômica.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import MovimentacaoEstoque, SaldoEstoque

QUANTUM_QTD = Decimal('0.001')
QUANTUM_CUSTO = Decimal('0.0001')
TIPOS_VALIDOS = {codigo for codigo, _ in MovimentacaoEstoque.TIPO_CHOICES}


def _para_decimal(
    valor,
    campo: str,
    *,
    permitir_zero: bool = True,
    max_casas: int | None = None,
    max_digits: int | None = None,
) -> Decimal:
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

    if max_digits is not None:
        casas = max_casas or 0
        teto_exclusivo = Decimal(10) ** (max_digits - casas)
        if resultado >= teto_exclusivo:
            raise ValidationError(
                f'O campo "{campo}" excede o limite de {max_digits} dígitos.'
            )

    if max_casas is not None:
        expoente = resultado.normalize().as_tuple().exponent
        if isinstance(expoente, int) and expoente < -max_casas:
            raise ValidationError(
                f'O campo "{campo}" aceita no máximo {max_casas} casas decimais.'
            )
        try:
            resultado = resultado.quantize(Decimal(10) ** -max_casas)
        except InvalidOperation as exc:
            raise ValidationError(
                f'Valor decimal fora do limite para "{campo}": "{valor}".'
            ) from exc

    return resultado


def _obter_ou_criar_saldo_travado(empresa, produto, usuario) -> SaldoEstoque:
    """
    Obtém SaldoEstoque com select_for_update ou cria com proteção contra corrida
    na UniqueConstraint(empresa, produto) usando savepoint.
    """
    saldo = (
        SaldoEstoque.objects.para_empresa(empresa)
        .select_for_update()
        .filter(produto=produto)
        .first()
    )
    if saldo is not None:
        return saldo
    try:
        with transaction.atomic():
            return SaldoEstoque.objects.create(
                empresa=empresa,
                produto=produto,
                quantidade_atual=Decimal('0.000'),
                custo_medio=Decimal('0.0000'),
                criado_por=usuario,
                atualizado_por=usuario,
            )
    except IntegrityError:
        return (
            SaldoEstoque.objects.para_empresa(empresa)
            .select_for_update()
            .get(produto=produto)
        )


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
    permitir_produto_inativo: bool = False,
) -> MovimentacaoEstoque:
    """
    Registra uma movimentação e atualiza saldo/custo médio atomicamente.

    Regras de contrato:
    - Escala e teto decimal exatos: quantidade (14 dígitos, máx. 3 casas) e
      custo_unitario (14 dígitos, máx. 4 casas).
    - Usuario (quando informado) deve pertencer à mesma empresa.
    - Saldo inativo (ativo=False) é reativado (ativo=True) ao receber movimentação válida,
      para que estoque movimentado nunca fique invisível nas listagens.
    - Produto inativo é rejeitado, exceto em estorno referenciado (AJUSTE_POSITIVO
      com referencia preenchida e permitir_produto_inativo=True).
    - SAIDA e AJUSTE_NEGATIVO ignoram custo_unitario informado e gravam sempre o custo médio vigente (CMV).
    - AJUSTE_POSITIVO com saldo e custo médio zerados exige custo_unitario > 0.
    """
    if empresa is None or not empresa.ativo:
        raise ValidationError('Empresa ativa é obrigatória.')
    if produto is None:
        raise ValidationError('Produto é obrigatório.')
    if produto.empresa_id != empresa.id:
        raise ValidationError('O produto não pertence à empresa informada.')
    if usuario is not None and getattr(usuario, 'empresa_id', None) != empresa.id:
        raise ValidationError('O usuário informado não pertence à empresa informada.')

    tipo_limpo = (tipo or '').strip().upper()
    if tipo_limpo not in TIPOS_VALIDOS:
        raise ValidationError(f'Tipo de movimentação inválido: "{tipo}".')

    referencia_limpa = (referencia or '').strip()
    if not produto.ativo and not (
        permitir_produto_inativo is True
        and tipo_limpo == MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO
        and bool(referencia_limpa)
    ):
        raise ValidationError('Não é possível movimentar um produto inativo.')

    qtd = _para_decimal(
        quantidade, 'quantidade', permitir_zero=False, max_casas=3, max_digits=14
    )
    motivo_limpo = (motivo or '').strip()

    if tipo_limpo in MovimentacaoEstoque.TIPOS_AJUSTE and not motivo_limpo:
        raise ValidationError('Motivo é obrigatório em ajustes de estoque.')

    custo_dec = None
    if custo_unitario is not None and not (
        isinstance(custo_unitario, str) and not custo_unitario.strip()
    ):
        custo_dec = _para_decimal(
            custo_unitario,
            'custo_unitario',
            permitir_zero=True,
            max_casas=4,
            max_digits=14,
        )

    if tipo_limpo == MovimentacaoEstoque.TIPO_ENTRADA and custo_dec is None:
        raise ValidationError('Custo unitário é obrigatório em entradas.')

    with transaction.atomic():
        if tipo_limpo in {
            MovimentacaoEstoque.TIPO_SAIDA,
            MovimentacaoEstoque.TIPO_AJUSTE_NEGATIVO,
        }:
            saldo = (
                SaldoEstoque.objects.para_empresa(empresa)
                .select_for_update()
                .filter(produto=produto)
                .first()
            )
            qtd_disponivel = saldo.quantidade_atual if saldo else Decimal('0.000')
            if qtd > qtd_disponivel:
                raise ValidationError(
                    f'Saldo insuficiente para "{produto.nome}". '
                    f'Disponível: {qtd_disponivel}, solicitado: {qtd}.'
                )
            saldo.quantidade_atual = (qtd_disponivel - qtd).quantize(
                QUANTUM_QTD, rounding=ROUND_HALF_UP
            )
            saldo.ativo = True
            saldo.atualizado_por = usuario
            # SAIDA e AJUSTE_NEGATIVO gravam sempre o custo médio vigente (CMV).
            custo_mov = saldo.custo_medio
            saldo.save()

        elif tipo_limpo == MovimentacaoEstoque.TIPO_ENTRADA:
            saldo = _obter_ou_criar_saldo_travado(empresa, produto, usuario)
            novo_custo_medio = _calcular_custo_medio(
                saldo.quantidade_atual,
                saldo.custo_medio,
                qtd,
                custo_dec,
            )
            nova_qtd = (saldo.quantidade_atual + qtd).quantize(
                QUANTUM_QTD, rounding=ROUND_HALF_UP
            )
            if nova_qtd >= Decimal(10) ** 11:
                raise ValidationError(
                    'O saldo resultante excede o limite de 14 dígitos.'
                )
            saldo.quantidade_atual = nova_qtd
            saldo.custo_medio = novo_custo_medio
            saldo.ativo = True
            saldo.atualizado_por = usuario
            custo_mov = custo_dec
            saldo.save()

        else:  # AJUSTE_POSITIVO
            saldo = (
                SaldoEstoque.objects.para_empresa(empresa)
                .select_for_update()
                .filter(produto=produto)
                .first()
            )
            qtd_atual = saldo.quantidade_atual if saldo else Decimal('0.000')
            custo_atual = saldo.custo_medio if saldo else Decimal('0.0000')
            if (
                qtd_atual == Decimal('0.000')
                and custo_atual == Decimal('0.0000')
                and (custo_dec is None or custo_dec <= Decimal('0.0000'))
            ):
                raise ValidationError(
                    'Custo unitário maior que zero é obrigatório em ajuste positivo '
                    'quando não há saldo nem custo médio vigente.'
                )

            if saldo is None:
                saldo = _obter_ou_criar_saldo_travado(empresa, produto, usuario)
                if (
                    saldo.quantidade_atual == Decimal('0.000')
                    and saldo.custo_medio == Decimal('0.0000')
                    and (custo_dec is None or custo_dec <= Decimal('0.0000'))
                ):
                    raise ValidationError(
                        'Custo unitário maior que zero é obrigatório em ajuste positivo '
                        'quando não há saldo nem custo médio vigente.'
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
            nova_qtd = (saldo.quantidade_atual + qtd).quantize(
                QUANTUM_QTD, rounding=ROUND_HALF_UP
            )
            if nova_qtd >= Decimal(10) ** 11:
                raise ValidationError(
                    'O saldo resultante excede o limite de 14 dígitos.'
                )
            saldo.quantidade_atual = nova_qtd
            saldo.ativo = True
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
