"""
Modelos do módulo de Vendas (Pedidos de Venda e Itens).

Decisões de modelagem:
- Produto repetido no mesmo pedido é rejeitado via UniqueConstraint(pedido, produto)
  e validação no service, mantendo preço unitário e desconto inequívocos por linha.
- Dinheiro e quantidade usam exclusivamente Decimal; float e bool são rejeitados.
- valor_total e subtotal são sempre calculados, nunca digitados manualmente.
"""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import AuditavelMixin, BaseModel, TenantManager

ZERO = Decimal('0.00')
QUANTUM_DINHEIRO = Decimal('0.01')


def _validar_decimal_campo(
    valor,
    campo: str,
    max_casas: int,
    *,
    permitir_zero: bool = True,
    max_digits: int = 12,
) -> None:
    if isinstance(valor, (float, bool)) or not isinstance(valor, Decimal):
        raise ValidationError(
            f'O campo "{campo}" deve usar Decimal, nunca float ou bool.'
        )
    if not valor.is_finite():
        raise ValidationError(f'Valor inválido para "{campo}".')
    if permitir_zero and valor < Decimal('0'):
        raise ValidationError(f'O campo "{campo}" não pode ser negativo.')
    if not permitir_zero and valor <= Decimal('0'):
        raise ValidationError(f'O campo "{campo}" deve ser maior que zero.')
    teto_exclusivo = Decimal(10) ** (max_digits - max_casas)
    if valor >= teto_exclusivo:
        raise ValidationError(
            f'O campo "{campo}" excede o limite de {max_digits} dígitos.'
        )
    expoente = valor.normalize().as_tuple().exponent
    if isinstance(expoente, int) and expoente < -max_casas:
        raise ValidationError(
            f'O campo "{campo}" aceita no máximo {max_casas} casas decimais.'
        )


def _validar_usuarios_da_empresa(instance) -> None:
    for campo in ('criado_por', 'atualizado_por'):
        if getattr(instance, f'{campo}_id', None) is not None:
            usuario = getattr(instance, campo)
            if usuario.empresa_id != instance.empresa_id:
                raise ValidationError(
                    'O usuário informado não pertence à empresa informada.'
                )


class PedidoVenda(BaseModel, AuditavelMixin):
    """Pedido de venda isolado por empresa (tenant)."""

    STATUS_RASCUNHO = 'rascunho'
    STATUS_CONFIRMADO = 'confirmado'
    STATUS_CANCELADO = 'cancelado'
    STATUS_CHOICES = [
        (STATUS_RASCUNHO, 'Rascunho'),
        (STATUS_CONFIRMADO, 'Confirmado'),
        (STATUS_CANCELADO, 'Cancelado'),
    ]

    cliente = models.ForeignKey(
        'cadastros.Cliente',
        on_delete=models.PROTECT,
        related_name='pedidos_venda',
        verbose_name='Cliente',
    )
    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default=STATUS_RASCUNHO,
        verbose_name='Status',
    )
    data_pedido = models.DateField(default=date.today, verbose_name='Data do Pedido')
    desconto = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
        verbose_name='Desconto Total',
    )
    valor_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
        verbose_name='Valor Total',
    )
    observacoes = models.TextField(blank=True, verbose_name='Observações')
    lancamento_receber = models.OneToOneField(
        'financeiro.Lancamento',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='pedido_venda',
        verbose_name='Conta a Receber',
    )
    confirmado_em = models.DateTimeField(
        null=True, blank=True, verbose_name='Confirmado em'
    )
    cancelado_em = models.DateTimeField(
        null=True, blank=True, verbose_name='Cancelado em'
    )

    objects = TenantManager()

    class Meta:
        verbose_name = 'Pedido de Venda'
        verbose_name_plural = 'Pedidos de Venda'
        ordering = ['-data_pedido', '-criado_em']
        indexes = [
            models.Index(fields=['empresa', 'status']),
            models.Index(fields=['empresa', '-data_pedido']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_pedidovenda_empresa_obrigatoria',
            ),
            models.CheckConstraint(
                condition=models.Q(desconto__gte=ZERO),
                name='chk_pedidovenda_desconto_nao_negativo',
            ),
            models.CheckConstraint(
                condition=models.Q(valor_total__gte=ZERO),
                name='chk_pedidovenda_total_nao_negativo',
            ),
        ]

    @property
    def codigo(self) -> str:
        """Identificador curto apenas para exibição (não usar como chave de busca)."""
        return f'PV-{str(self.id)[:8].upper()}'

    @property
    def referencia_unica(self) -> str:
        """Chave única baseada no UUID completo para integração com estoque e financeiro."""
        return f'PV-{self.id}'

    def __str__(self):
        return f'{self.codigo} - {self.cliente}'

    def _validar_integridade(self):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        if not self.cliente_id:
            raise ValidationError('Cliente é obrigatório.')
        if self.cliente.empresa_id != self.empresa_id:
            raise ValidationError('O cliente não pertence à empresa informada.')
        if (
            self.lancamento_receber_id
            and self.lancamento_receber.empresa_id != self.empresa_id
        ):
            raise ValidationError('O lançamento financeiro pertence a outra empresa.')
        if self.status not in dict(self.STATUS_CHOICES):
            raise ValidationError('Status de pedido inválido.')
        _validar_decimal_campo(self.desconto, 'desconto', 2, permitir_zero=True)
        _validar_decimal_campo(self.valor_total, 'valor_total', 2, permitir_zero=True)
        _validar_usuarios_da_empresa(self)

    def clean(self):
        super().clean()
        self._validar_integridade()

    def save(self, *args, **kwargs):
        self._validar_integridade()
        super().save(*args, **kwargs)


class ItemPedidoVenda(BaseModel, AuditavelMixin):
    """Item de pedido de venda; produto único por pedido e subtotal calculado."""

    pedido = models.ForeignKey(
        PedidoVenda,
        on_delete=models.CASCADE,
        related_name='itens',
        verbose_name='Pedido',
    )
    produto = models.ForeignKey(
        'cadastros.Produto',
        on_delete=models.PROTECT,
        related_name='itens_pedido_venda',
        verbose_name='Produto',
    )
    quantidade = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
        verbose_name='Quantidade',
    )
    preco_unitario = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(ZERO)],
        verbose_name='Preço Unitário',
    )
    desconto = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
        verbose_name='Desconto',
    )
    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
        verbose_name='Subtotal',
    )

    objects = TenantManager()

    class Meta:
        verbose_name = 'Item do Pedido de Venda'
        verbose_name_plural = 'Itens do Pedido de Venda'
        ordering = ['criado_em']
        constraints = [
            models.UniqueConstraint(
                fields=['pedido', 'produto'],
                name='uniq_itempedido_pedido_produto',
            ),
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_itempedido_empresa_obrigatoria',
            ),
            models.CheckConstraint(
                condition=models.Q(quantidade__gt=Decimal('0.000')),
                name='chk_itempedido_quantidade_positiva',
            ),
            models.CheckConstraint(
                condition=models.Q(preco_unitario__gte=ZERO),
                name='chk_itempedido_preco_nao_negativo',
            ),
            models.CheckConstraint(
                condition=models.Q(desconto__gte=ZERO),
                name='chk_itempedido_desconto_nao_negativo',
            ),
            models.CheckConstraint(
                condition=models.Q(subtotal__gte=ZERO),
                name='chk_itempedido_subtotal_nao_negativo',
            ),
        ]

    def __str__(self):
        return f'{self.produto} ({self.quantidade} x {self.preco_unitario})'

    def _validar_e_calcular(self):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        if not self.pedido_id:
            raise ValidationError('Pedido é obrigatório.')
        if not self.produto_id:
            raise ValidationError('Produto é obrigatório.')
        if self.pedido.empresa_id != self.empresa_id:
            raise ValidationError('O pedido não pertence à empresa informada.')
        if self.produto.empresa_id != self.empresa_id:
            raise ValidationError('O produto não pertence à empresa informada.')
        _validar_decimal_campo(
            self.quantidade, 'quantidade', 3, permitir_zero=False, max_digits=14
        )
        _validar_decimal_campo(
            self.preco_unitario, 'preco_unitario', 2, permitir_zero=True, max_digits=12
        )
        _validar_decimal_campo(
            self.desconto, 'desconto', 2, permitir_zero=True, max_digits=12
        )
        _validar_usuarios_da_empresa(self)

        bruto = self.quantidade * self.preco_unitario
        if bruto >= Decimal(10) ** 10:
            raise ValidationError('Subtotal do item excede o limite de 12 dígitos.')
        bruto = bruto.quantize(QUANTUM_DINHEIRO, rounding=ROUND_HALF_UP)
        if self.desconto > bruto:
            raise ValidationError('Desconto do item não pode exceder o valor bruto.')
        self.subtotal = (bruto - self.desconto).quantize(
            QUANTUM_DINHEIRO, rounding=ROUND_HALF_UP
        )

    def clean(self):
        super().clean()
        self._validar_e_calcular()

    def save(self, *args, **kwargs):
        self._validar_e_calcular()
        super().save(*args, **kwargs)
