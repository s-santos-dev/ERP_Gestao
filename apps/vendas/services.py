"""
Service Layer - Regras de Negócio de Vendas.

Integrações obrigatórias:
- Estoque: apenas via movimentacao_registrar (SAIDA na confirmação, AJUSTE_POSITIVO no cancelamento).
- Financeiro: apenas via categoria_criar, lancamento_criar e lancamento_cancelar.
"""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.estoque.models import MovimentacaoEstoque
from apps.estoque.selectors import movimentacao_listar
from apps.estoque.services import movimentacao_registrar
from apps.financeiro.models import CategoriaFinanceira, Lancamento
from apps.financeiro.selectors import categoria_listar
from apps.financeiro.services import (
    categoria_criar,
    lancamento_cancelar,
    lancamento_criar,
)

from .models import ItemPedidoVenda, PedidoVenda

ZERO = Decimal('0.00')
QUANTUM_DINHEIRO = Decimal('0.01')


def _validar_empresa_e_usuario(empresa, usuario) -> None:
    if empresa is None or not empresa.ativo:
        raise ValidationError('Empresa ativa é obrigatória.')
    if usuario is not None and getattr(usuario, 'empresa_id', None) != empresa.id:
        raise ValidationError('O usuário informado não pertence à empresa informada.')


def _para_decimal(
    valor,
    campo: str,
    *,
    permitir_zero: bool = True,
    max_casas: int = 2,
    max_digits: int = 12,
) -> Decimal:
    if isinstance(valor, bool) or isinstance(valor, float):
        raise ValidationError(
            f'O campo "{campo}" deve usar Decimal (string, int ou Decimal), nunca float ou bool.'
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

    teto_exclusivo = Decimal(10) ** (max_digits - max_casas)
    if resultado >= teto_exclusivo:
        raise ValidationError(
            f'O campo "{campo}" excede o limite de {max_digits} dígitos.'
        )

    expoente = resultado.normalize().as_tuple().exponent
    if isinstance(expoente, int) and expoente < -max_casas:
        raise ValidationError(
            f'O campo "{campo}" aceita no máximo {max_casas} casas decimais.'
        )
    try:
        return resultado.quantize(Decimal(10) ** -max_casas)
    except InvalidOperation as exc:
        raise ValidationError(
            f'Valor decimal fora do limite para "{campo}": "{valor}".'
        ) from exc


def _obter_pedido_travado(empresa, pedido_id) -> PedidoVenda:
    pedido = (
        PedidoVenda.objects.para_empresa(empresa)
        .select_for_update()
        .filter(pk=pedido_id, ativo=True)
        .first()
    )
    if pedido is None:
        raise ValidationError('Pedido de venda não encontrado.')
    return pedido


def _recalcular_total(pedido: PedidoVenda, usuario=None) -> Decimal:
    soma_itens = sum((item.subtotal for item in pedido.itens.filter(ativo=True)), ZERO)
    if soma_itens >= Decimal(10) ** 10:
        raise ValidationError('Valor total do pedido excede o limite de 12 dígitos.')
    soma_itens = soma_itens.quantize(QUANTUM_DINHEIRO, rounding=ROUND_HALF_UP)
    total = max(ZERO, (soma_itens - pedido.desconto).quantize(QUANTUM_DINHEIRO, rounding=ROUND_HALF_UP))
    pedido.valor_total = total
    if usuario is not None:
        pedido.atualizado_por = usuario
    pedido.save()
    return soma_itens


def _obter_ou_criar_categoria_vendas(empresa, categoria, usuario) -> CategoriaFinanceira:
    if categoria is not None:
        if categoria.empresa_id != empresa.id:
            raise ValidationError('A categoria financeira pertence a outra empresa.')
        if not categoria.ativo or categoria.tipo != CategoriaFinanceira.TIPO_RECEITA:
            raise ValidationError('A categoria deve ser ativa e do tipo receita.')
        return categoria

    existente = (
        categoria_listar(empresa, tipo=CategoriaFinanceira.TIPO_RECEITA)
        .filter(nome='Vendas')
        .first()
    )
    if existente is not None:
        return existente
    return categoria_criar(
        empresa=empresa,
        nome='Vendas',
        tipo=CategoriaFinanceira.TIPO_RECEITA,
        descricao='Receitas geradas automaticamente por pedidos de venda.',
        usuario=usuario,
    )


def pedido_criar(
    *,
    empresa,
    cliente,
    data_pedido: date | None = None,
    desconto=ZERO,
    observacoes: str = '',
    usuario=None,
) -> PedidoVenda:
    _validar_empresa_e_usuario(empresa, usuario)
    if cliente is None:
        raise ValidationError('Cliente é obrigatório.')
    if cliente.empresa_id != empresa.id:
        raise ValidationError('O cliente não pertence à empresa informada.')
    if not cliente.ativo:
        raise ValidationError('Não é possível criar pedido para cliente inativo.')

    desconto_dec = _para_decimal(desconto, 'desconto', permitir_zero=True, max_casas=2)
    return PedidoVenda.objects.create(
        empresa=empresa,
        cliente=cliente,
        status=PedidoVenda.STATUS_RASCUNHO,
        data_pedido=data_pedido or date.today(),
        desconto=desconto_dec,
        valor_total=ZERO,
        observacoes=(observacoes or '').strip(),
        criado_por=usuario,
        atualizado_por=usuario,
    )


def item_adicionar(
    *,
    empresa,
    pedido_id,
    produto,
    quantidade,
    preco_unitario=None,
    desconto=ZERO,
    usuario=None,
) -> ItemPedidoVenda:
    """Adiciona item ao pedido em rascunho; produto repetido no mesmo pedido é rejeitado."""
    _validar_empresa_e_usuario(empresa, usuario)
    if produto is None:
        raise ValidationError('Produto é obrigatório.')
    if produto.empresa_id != empresa.id:
        raise ValidationError('O produto não pertence à empresa informada.')
    if not produto.ativo:
        raise ValidationError('Não é possível adicionar produto inativo ao pedido.')

    qtd = _para_decimal(
        quantidade, 'quantidade', permitir_zero=False, max_casas=3, max_digits=14
    )
    preco_bruto = produto.preco_venda if preco_unitario is None else preco_unitario
    preco = _para_decimal(
        preco_bruto, 'preco_unitario', permitir_zero=True, max_casas=2, max_digits=12
    )
    desc = _para_decimal(
        desconto, 'desconto', permitir_zero=True, max_casas=2, max_digits=12
    )

    with transaction.atomic():
        pedido = _obter_pedido_travado(empresa, pedido_id)
        if pedido.status != PedidoVenda.STATUS_RASCUNHO:
            raise ValidationError(
                'Somente pedidos em rascunho podem ter itens adicionados.'
            )
        if pedido.itens.filter(produto=produto, ativo=True).exists():
            raise ValidationError(
                f'O produto "{produto.nome}" já está neste pedido. '
                'Remova o item existente para alterar quantidade ou preço.'
            )

        item = ItemPedidoVenda.objects.create(
            empresa=empresa,
            pedido=pedido,
            produto=produto,
            quantidade=qtd,
            preco_unitario=preco,
            desconto=desc,
            criado_por=usuario,
            atualizado_por=usuario,
        )
        _recalcular_total(pedido, usuario=usuario)
        return item


def item_remover(*, empresa, pedido_id, item_id, usuario=None) -> PedidoVenda:
    _validar_empresa_e_usuario(empresa, usuario)
    with transaction.atomic():
        pedido = _obter_pedido_travado(empresa, pedido_id)
        if pedido.status != PedidoVenda.STATUS_RASCUNHO:
            raise ValidationError(
                'Somente pedidos em rascunho podem ter itens removidos.'
            )
        item = (
            ItemPedidoVenda.objects.para_empresa(empresa)
            .filter(pk=item_id, pedido=pedido, ativo=True)
            .first()
        )
        if item is None:
            raise ValidationError('Item não encontrado neste pedido.')
        item.delete()
        _recalcular_total(pedido, usuario=usuario)
        return pedido


def pedido_confirmar(
    *,
    empresa,
    pedido_id,
    data_vencimento: date | None = None,
    dias_vencimento: int = 30,
    categoria: CategoriaFinanceira | None = None,
    usuario=None,
) -> PedidoVenda:
    """
    Confirma o pedido atomicamente:
    1. Baixa estoque de cada item via movimentacao_registrar (SAIDA, sem custo_unitario).
    2. Gera conta a receber via lancamento_criar (vencimento padrão = 30 dias; 0 = à vista).
    Qualquer falha (ex.: estoque insuficiente) desfaz tudo e mantém o pedido em rascunho.
    """
    _validar_empresa_e_usuario(empresa, usuario)
    if isinstance(dias_vencimento, bool) or not isinstance(dias_vencimento, int) or dias_vencimento < 0:
        raise ValidationError('Dias para vencimento deve ser um inteiro maior ou igual a zero.')

    with transaction.atomic():
        pedido = _obter_pedido_travado(empresa, pedido_id)
        if pedido.status != PedidoVenda.STATUS_RASCUNHO:
            raise ValidationError(
                f'Somente pedidos em rascunho podem ser confirmados (status atual: {pedido.get_status_display()}).'
            )
        if not pedido.cliente.ativo:
            raise ValidationError('O cliente deste pedido está inativo.')

        itens = list(
            pedido.itens.filter(ativo=True)
            .select_related('produto')
            .order_by('produto_id')
        )
        if not itens:
            raise ValidationError('Adicione ao menos um item antes de confirmar o pedido.')

        soma_itens = sum((item.subtotal for item in itens), ZERO)
        if soma_itens >= Decimal(10) ** 10:
            raise ValidationError(
                'O valor total do pedido excede o limite de 12 dígitos.'
            )
        soma_itens = soma_itens.quantize(QUANTUM_DINHEIRO, rounding=ROUND_HALF_UP)
        if pedido.desconto > soma_itens:
            raise ValidationError(
                'O desconto total não pode ser maior que a soma dos itens.'
            )
        valor_final = (soma_itens - pedido.desconto).quantize(
            QUANTUM_DINHEIRO, rounding=ROUND_HALF_UP
        )
        if valor_final <= ZERO:
            raise ValidationError(
                'O valor total do pedido deve ser maior que zero para gerar a conta a receber.'
            )

        vencimento = (
            data_vencimento
            if data_vencimento is not None
            else pedido.data_pedido + timedelta(days=dias_vencimento)
        )
        if vencimento < pedido.data_pedido:
            raise ValidationError(
                'A data de vencimento não pode ser anterior à data do pedido.'
            )

        codigo = pedido.codigo
        ref_unica = pedido.referencia_unica
        for item in itens:
            movimentacao_registrar(
                empresa=empresa,
                produto=item.produto,
                tipo=MovimentacaoEstoque.TIPO_SAIDA,
                quantidade=item.quantidade,
                motivo=f'Venda {codigo}',
                referencia=ref_unica,
                usuario=usuario,
            )

        cat_receita = _obter_ou_criar_categoria_vendas(empresa, categoria, usuario)
        lancamento = lancamento_criar(
            empresa=empresa,
            tipo=Lancamento.TIPO_RECEBER,
            usuario=usuario,
            valor=valor_final,
            descricao=f'Venda {codigo} - {pedido.cliente}',
            categoria=cat_receita,
            data_emissao=pedido.data_pedido,
            data_vencimento=vencimento,
            cliente=pedido.cliente,
            documento=ref_unica,
            observacoes=pedido.observacoes,
        )

        pedido.valor_total = valor_final
        pedido.status = PedidoVenda.STATUS_CONFIRMADO
        pedido.lancamento_receber = lancamento
        pedido.confirmado_em = timezone.now()
        pedido.atualizado_por = usuario
        pedido.save()
        return pedido


def pedido_cancelar(
    *, empresa, pedido_id, motivo: str = '', usuario=None
) -> PedidoVenda:
    """
    Cancela um pedido:
    - Rascunho: cancela direto.
    - Confirmado: exige que a conta a receber ainda não tenha baixa; cancela o lançamento
      via lancamento_cancelar e estorna cada item via movimentacao_registrar (AJUSTE_POSITIVO),
      tudo atomicamente.
    """
    _validar_empresa_e_usuario(empresa, usuario)
    motivo_limpo = (motivo or '').strip()

    with transaction.atomic():
        pedido = _obter_pedido_travado(empresa, pedido_id)
        if pedido.status == PedidoVenda.STATUS_CANCELADO:
            raise ValidationError('Este pedido já está cancelado.')

        if pedido.status == PedidoVenda.STATUS_CONFIRMADO:
            codigo = pedido.codigo
            ref_unica = pedido.referencia_unica
            motivo_estorno = (
                f'Estorno cancelamento {codigo}: {motivo_limpo}'
                if motivo_limpo
                else f'Estorno cancelamento {codigo}'
            )

            if pedido.lancamento_receber_id is not None:
                lancamento = (
                    Lancamento.objects.para_empresa(empresa)
                    .select_for_update()
                    .filter(pk=pedido.lancamento_receber_id, ativo=True)
                    .first()
                )
                if lancamento is None:
                    raise ValidationError('Lançamento financeiro vinculado não encontrado.')
                # Se já foi cancelado manualmente no financeiro, trata etapa como cumprida.
                if lancamento.status != Lancamento.STATUS_CANCELADA:
                    lancamento_cancelar(
                        empresa=empresa,
                        lancamento_id=lancamento.pk,
                        motivo=motivo_estorno,
                        usuario=usuario,
                    )

            itens = list(
                pedido.itens.filter(ativo=True)
                .select_related('produto')
                .order_by('produto_id')
            )
            for item in itens:
                mov_saida = (
                    movimentacao_listar(
                        empresa,
                        produto_id=item.produto_id,
                        tipo=MovimentacaoEstoque.TIPO_SAIDA,
                    )
                    .filter(referencia=ref_unica)
                    .first()
                )
                custo_estorno = (
                    mov_saida.custo_unitario
                    if mov_saida
                    and mov_saida.custo_unitario is not None
                    and mov_saida.custo_unitario > Decimal('0.0000')
                    else None
                )
                movimentacao_registrar(
                    empresa=empresa,
                    produto=item.produto,
                    tipo=MovimentacaoEstoque.TIPO_AJUSTE_POSITIVO,
                    quantidade=item.quantidade,
                    custo_unitario=custo_estorno,
                    motivo=motivo_estorno,
                    referencia=ref_unica,
                    usuario=usuario,
                    permitir_produto_inativo=True,
                )

        pedido.status = PedidoVenda.STATUS_CANCELADO
        pedido.cancelado_em = timezone.now()
        if motivo_limpo:
            prefixo = f'{pedido.observacoes}\n' if pedido.observacoes else ''
            pedido.observacoes = f'{prefixo}Cancelado: {motivo_limpo}'
        pedido.atualizado_por = usuario
        pedido.save()
        return pedido
