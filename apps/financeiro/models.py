"""
Modelos do módulo Financeiro.

Decisão de modelagem: em vez de dois modelos (ContaPagar/ContaReceber) usamos um
único ``Lancamento`` com ``tipo`` (pagar/receber). As regras (saldo, baixa,
vencimento, fluxo de caixa) são idênticas; duplicar modelos geraria duplicação
de serviços, selectors, views e testes. ``fornecedor`` só vale para contas a
pagar e ``cliente`` só para contas a receber (validado no modelo).

Dinheiro é sempre Decimal; float é rejeitado explicitamente (como em Produto).
"""

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import AuditavelMixin, BaseModel, TenantManager

ZERO = Decimal('0.00')


def _validar_decimal(campo: str, valor, minimo_exclusivo: bool = False):
    """Rejeita float/None e valores fora do intervalo permitido."""
    if isinstance(valor, float) or isinstance(valor, bool):
        raise ValidationError(
            {campo: 'Use Decimal, nunca float, para valores monetários.'}
        )
    if valor is None:
        raise ValidationError({campo: 'Valor é obrigatório.'})
    if minimo_exclusivo and valor <= ZERO:
        raise ValidationError({campo: 'Valor deve ser maior que zero.'})
    if not minimo_exclusivo and valor < ZERO:
        raise ValidationError({campo: 'Valor não pode ser negativo.'})


class CategoriaFinanceira(BaseModel, AuditavelMixin):
    """Categoria de receita ou despesa, isolada por empresa (tenant)."""

    TIPO_RECEITA = 'receita'
    TIPO_DESPESA = 'despesa'
    TIPO_CHOICES = [
        (TIPO_RECEITA, 'Receita'),
        (TIPO_DESPESA, 'Despesa'),
    ]

    nome = models.CharField(max_length=120, verbose_name='Nome')
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES, verbose_name='Tipo')
    descricao = models.TextField(blank=True, verbose_name='Descrição')

    objects = TenantManager()

    class Meta:
        verbose_name = 'Categoria Financeira'
        verbose_name_plural = 'Categorias Financeiras'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'nome', 'tipo'],
                name='uniq_categoriafin_empresa_nome_tipo',
            ),
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_categoriafin_empresa_obrigatoria',
            ),
        ]

    def __str__(self):
        return f'{self.nome} ({self.get_tipo_display()})'

    def clean(self):
        super().clean()
        if not self.empresa_id:
            raise ValidationError({'empresa': 'Empresa é obrigatória.'})
        self.nome = (self.nome or '').strip()
        if not self.nome:
            raise ValidationError({'nome': 'Nome é obrigatório.'})

    def save(self, *args, **kwargs):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        self.nome = (self.nome or '').strip()
        if not self.nome:
            raise ValidationError('Nome é obrigatório.')
        super().save(*args, **kwargs)


class Lancamento(BaseModel, AuditavelMixin):
    """Conta a pagar ou a receber, isolada por empresa (tenant)."""

    TIPO_PAGAR = 'pagar'
    TIPO_RECEBER = 'receber'
    TIPO_CHOICES = [
        (TIPO_PAGAR, 'Conta a Pagar'),
        (TIPO_RECEBER, 'Conta a Receber'),
    ]

    STATUS_ABERTA = 'aberta'
    STATUS_PARCIAL = 'parcial'
    STATUS_PAGA = 'paga'  # "paga" (pagar) ou "recebida" (receber)
    STATUS_CANCELADA = 'cancelada'
    STATUS_CHOICES = [
        (STATUS_ABERTA, 'Aberta'),
        (STATUS_PARCIAL, 'Parcial'),
        (STATUS_PAGA, 'Paga/Recebida'),
        (STATUS_CANCELADA, 'Cancelada'),
    ]
    STATUS_EM_ABERTO = (STATUS_ABERTA, STATUS_PARCIAL)

    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES, verbose_name='Tipo')
    descricao = models.CharField(max_length=255, verbose_name='Descrição')
    categoria = models.ForeignKey(
        CategoriaFinanceira,
        on_delete=models.PROTECT,
        related_name='lancamentos',
        verbose_name='Categoria',
    )
    valor = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name='Valor',
    )
    valor_baixado = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
        verbose_name='Valor Baixado',
    )
    data_emissao = models.DateField(verbose_name='Data de Emissão')
    data_vencimento = models.DateField(verbose_name='Data de Vencimento')
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_ABERTA,
        verbose_name='Status',
    )
    fornecedor = models.ForeignKey(
        'cadastros.Fornecedor',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='lancamentos',
        verbose_name='Fornecedor',
    )
    cliente = models.ForeignKey(
        'cadastros.Cliente',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='lancamentos',
        verbose_name='Cliente',
    )
    documento = models.CharField(max_length=60, blank=True, verbose_name='Documento')
    observacoes = models.TextField(blank=True, verbose_name='Observações')

    objects = TenantManager()

    class Meta:
        verbose_name = 'Lançamento'
        verbose_name_plural = 'Lançamentos'
        ordering = ['data_vencimento', 'descricao']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_lancamento_empresa_obrigatoria',
            ),
            models.CheckConstraint(
                condition=models.Q(valor__gt=0),
                name='chk_lancamento_valor_positivo',
            ),
            models.CheckConstraint(
                condition=models.Q(valor_baixado__gte=0),
                name='chk_lancamento_baixado_nao_negativo',
            ),
        ]
        indexes = [
            models.Index(fields=['empresa', 'tipo', 'status']),
            models.Index(fields=['empresa', 'data_vencimento']),
        ]

    def __str__(self):
        return f'{self.descricao} ({self.valor})'

    # --- Propriedades calculadas ---
    @property
    def saldo(self) -> Decimal:
        return self.valor - self.valor_baixado

    @property
    def vencida(self) -> bool:
        """Em aberto/parcial com vencimento anterior a hoje (sem cron)."""
        return (
            self.status in self.STATUS_EM_ABERTO
            and self.data_vencimento < date.today()
        )

    @property
    def status_rotulo(self) -> str:
        if self.status == self.STATUS_PAGA:
            return 'Recebida' if self.tipo == self.TIPO_RECEBER else 'Paga'
        return self.get_status_display()

    # --- Validação ---
    def _validar(self):
        erros = {}
        if not self.empresa_id:
            erros['empresa'] = 'Empresa é obrigatória.'
        else:
            _validar_decimal('valor', self.valor, minimo_exclusivo=True)
            _validar_decimal('valor_baixado', self.valor_baixado)
            if self.valor_baixado > self.valor:
                erros['valor_baixado'] = 'Valor baixado não pode exceder o valor.'
            if self.status == self.STATUS_CANCELADA and self.valor_baixado > ZERO:
                erros['status'] = (
                    'Não é permitido cancelar lançamento que já possui baixa registrada.'
                )
            if self.categoria_id and self.categoria.empresa_id != self.empresa_id:
                erros['categoria'] = 'Categoria pertence a outra empresa.'
            elif self.categoria_id:
                esperado = (
                    CategoriaFinanceira.TIPO_DESPESA
                    if self.tipo == self.TIPO_PAGAR
                    else CategoriaFinanceira.TIPO_RECEITA
                )
                if self.categoria.tipo != esperado:
                    erros['categoria'] = (
                        f'Categoria deve ser do tipo {esperado} para este lançamento.'
                    )
            if self.fornecedor_id:
                if self.tipo != self.TIPO_PAGAR:
                    erros['fornecedor'] = 'Fornecedor só se aplica a contas a pagar.'
                elif self.fornecedor.empresa_id != self.empresa_id:
                    erros['fornecedor'] = 'Fornecedor pertence a outra empresa.'
            if self.cliente_id:
                if self.tipo != self.TIPO_RECEBER:
                    erros['cliente'] = 'Cliente só se aplica a contas a receber.'
                elif self.cliente.empresa_id != self.empresa_id:
                    erros['cliente'] = 'Cliente pertence a outra empresa.'
            if (
                self.data_emissao
                and self.data_vencimento
                and self.data_vencimento < self.data_emissao
            ):
                erros['data_vencimento'] = 'Vencimento não pode ser anterior à emissão.'
        if erros:
            raise ValidationError(erros)

    def clean(self):
        super().clean()
        self._validar()

    def save(self, *args, **kwargs):
        # Float é rejeitado antes de qualquer coerção (ValidationError por campo).
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        self._validar()
        super().save(*args, **kwargs)


class BaixaFinanceira(BaseModel, AuditavelMixin):
    """Pagamento/recebimento (parcial ou total) de um lançamento."""

    FORMA_CHOICES = [
        ('dinheiro', 'Dinheiro'),
        ('pix', 'PIX'),
        ('boleto', 'Boleto'),
        ('cartao_credito', 'Cartão de Crédito'),
        ('cartao_debito', 'Cartão de Débito'),
        ('transferencia', 'Transferência'),
        ('cheque', 'Cheque'),
        ('outro', 'Outro'),
    ]

    lancamento = models.ForeignKey(
        Lancamento,
        on_delete=models.PROTECT,
        related_name='baixas',
        verbose_name='Lançamento',
    )
    valor = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name='Valor',
    )
    data_baixa = models.DateField(verbose_name='Data da Baixa')
    forma_pagamento = models.CharField(
        max_length=20,
        choices=FORMA_CHOICES,
        default='outro',
        verbose_name='Forma de Pagamento',
    )
    observacoes = models.TextField(blank=True, verbose_name='Observações')

    objects = TenantManager()

    class Meta:
        verbose_name = 'Baixa Financeira'
        verbose_name_plural = 'Baixas Financeiras'
        ordering = ['-data_baixa', '-criado_em']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_baixafin_empresa_obrigatoria',
            ),
            models.CheckConstraint(
                condition=models.Q(valor__gt=0),
                name='chk_baixafin_valor_positivo',
            ),
        ]
        indexes = [models.Index(fields=['empresa', 'data_baixa'])]

    def __str__(self):
        return f'Baixa {self.valor} em {self.data_baixa}'

    def _validar(self):
        if not self.empresa_id:
            raise ValidationError({'empresa': 'Empresa é obrigatória.'})
        _validar_decimal('valor', self.valor, minimo_exclusivo=True)
        if self.lancamento_id and self.lancamento.empresa_id != self.empresa_id:
            raise ValidationError(
                {'lancamento': 'Lançamento pertence a outra empresa.'}
            )

    def clean(self):
        super().clean()
        self._validar()

    def save(self, *args, **kwargs):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        self._validar()
        super().save(*args, **kwargs)
