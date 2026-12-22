from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import AuditavelMixin, BaseModel, TenantManager


def _validar_escala_decimal(
    valor: Decimal, campo: str, max_casas: int, max_digits: int = 14
) -> None:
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


class SaldoEstoque(BaseModel, AuditavelMixin):
    """Saldo consolidado e custo médio por empresa + produto (atualizado via service)."""

    produto = models.ForeignKey(
        'cadastros.Produto',
        on_delete=models.PROTECT,
        related_name='saldos_estoque',
        verbose_name='Produto',
    )
    quantidade_atual = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=Decimal('0.000'),
        validators=[MinValueValidator(Decimal('0.000'))],
        verbose_name='Quantidade Atual',
    )
    custo_medio = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal('0.0000'),
        validators=[MinValueValidator(Decimal('0.0000'))],
        verbose_name='Custo Médio',
    )

    objects = TenantManager()

    class Meta:
        verbose_name = 'Saldo de Estoque'
        verbose_name_plural = 'Saldos de Estoque'
        ordering = ['produto__nome']
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'produto'],
                name='uniq_saldo_estoque_empresa_produto',
            ),
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_saldo_estoque_empresa_obrigatoria',
            ),
            models.CheckConstraint(
                condition=models.Q(quantidade_atual__gte=Decimal('0.000')),
                name='chk_saldo_estoque_nao_negativo',
            ),
            models.CheckConstraint(
                condition=models.Q(custo_medio__gte=Decimal('0.0000')),
                name='chk_saldo_estoque_custo_nao_negativo',
            ),
        ]

    def __str__(self):
        return f'{self.produto} — Saldo: {self.quantidade_atual}'

    @property
    def valor_estoque(self) -> Decimal:
        return (self.quantidade_atual * self.custo_medio).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    @property
    def abaixo_ou_no_minimo(self) -> bool:
        return self.quantidade_atual <= self.produto.estoque_minimo

    def _validar_integridade(self):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        if not self.produto_id:
            raise ValidationError('Produto é obrigatório.')
        if self.produto.empresa_id != self.empresa_id:
            raise ValidationError('O produto não pertence à empresa informada.')
        for campo, max_casas in (('quantidade_atual', 3), ('custo_medio', 4)):
            valor = getattr(self, campo)
            if isinstance(valor, float) or isinstance(valor, bool):
                raise ValidationError(
                    f'O campo "{campo}" deve usar Decimal, nunca float.'
                )
            if valor is None or valor < Decimal('0'):
                raise ValidationError(f'O campo "{campo}" não pode ser negativo.')
            _validar_escala_decimal(valor, campo, max_casas, max_digits=14)
        _validar_usuarios_da_empresa(self)

    def clean(self):
        super().clean()
        self._validar_integridade()

    def save(self, *args, **kwargs):
        self._validar_integridade()
        super().save(*args, **kwargs)


class MovimentacaoEstoque(BaseModel, AuditavelMixin):
    """Registro imutável de entrada, saída ou ajuste de estoque por empresa."""

    TIPO_ENTRADA = 'ENTRADA'
    TIPO_SAIDA = 'SAIDA'
    TIPO_AJUSTE_POSITIVO = 'AJUSTE_POSITIVO'
    TIPO_AJUSTE_NEGATIVO = 'AJUSTE_NEGATIVO'

    TIPO_CHOICES = [
        (TIPO_ENTRADA, 'Entrada'),
        (TIPO_SAIDA, 'Saída'),
        (TIPO_AJUSTE_POSITIVO, 'Ajuste Positivo'),
        (TIPO_AJUSTE_NEGATIVO, 'Ajuste Negativo'),
    ]

    TIPOS_AJUSTE = {TIPO_AJUSTE_POSITIVO, TIPO_AJUSTE_NEGATIVO}

    produto = models.ForeignKey(
        'cadastros.Produto',
        on_delete=models.PROTECT,
        related_name='movimentacoes_estoque',
        verbose_name='Produto',
    )
    tipo = models.CharField(
        max_length=20,
        choices=TIPO_CHOICES,
        verbose_name='Tipo de Movimentação',
    )
    quantidade = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
        verbose_name='Quantidade',
    )
    custo_unitario = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.0000'))],
        verbose_name='Custo Unitário',
    )
    motivo = models.TextField(blank=True, verbose_name='Motivo / Observação')
    referencia = models.CharField(max_length=100, blank=True, verbose_name='Referência')

    objects = TenantManager()

    class Meta:
        verbose_name = 'Movimentação de Estoque'
        verbose_name_plural = 'Movimentações de Estoque'
        ordering = ['-criado_em']
        indexes = [
            models.Index(fields=['empresa', '-criado_em']),
            models.Index(fields=['empresa', 'produto', '-criado_em']),
            models.Index(fields=['empresa', 'tipo']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_mov_estoque_empresa_obrigatoria',
            ),
            models.CheckConstraint(
                condition=models.Q(quantidade__gt=Decimal('0.000')),
                name='chk_mov_estoque_quantidade_positiva',
            ),
            models.CheckConstraint(
                condition=models.Q(custo_unitario__isnull=True)
                | models.Q(custo_unitario__gte=Decimal('0.0000')),
                name='chk_mov_estoque_custo_nao_negativo',
            ),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} — {self.produto} ({self.quantidade})'

    def _validar_integridade(self):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        if not self.produto_id:
            raise ValidationError('Produto é obrigatório.')
        if self.produto.empresa_id != self.empresa_id:
            raise ValidationError('O produto não pertence à empresa informada.')
        if self.tipo not in dict(self.TIPO_CHOICES):
            raise ValidationError('Tipo de movimentação inválido.')

        if isinstance(self.quantidade, float) or isinstance(self.quantidade, bool):
            raise ValidationError('Quantidade deve usar Decimal, nunca float.')
        if self.quantidade is None or self.quantidade <= Decimal('0'):
            raise ValidationError('Quantidade deve ser maior que zero.')
        _validar_escala_decimal(self.quantidade, 'quantidade', 3, max_digits=14)

        if self.custo_unitario is not None:
            if isinstance(self.custo_unitario, float) or isinstance(
                self.custo_unitario, bool
            ):
                raise ValidationError('Custo unitário deve usar Decimal, nunca float.')
            if self.custo_unitario < Decimal('0'):
                raise ValidationError('Custo unitário não pode ser negativo.')
            _validar_escala_decimal(self.custo_unitario, 'custo_unitario', 4, max_digits=14)

        if self.tipo == self.TIPO_ENTRADA and self.custo_unitario is None:
            raise ValidationError('Custo unitário é obrigatório em entradas.')

        if self.tipo in self.TIPOS_AJUSTE and not (self.motivo or '').strip():
            raise ValidationError('Motivo é obrigatório em ajustes de estoque.')
        _validar_usuarios_da_empresa(self)

    def clean(self):
        super().clean()
        if not self._state.adding:
            raise ValidationError(
                'Movimentações de estoque são imutáveis. Registre uma nova movimentação de ajuste.'
            )
        self._validar_integridade()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError(
                'Movimentações de estoque são imutáveis. Registre uma nova movimentação de ajuste.'
            )
        self._validar_integridade()
        super().save(*args, **kwargs)
