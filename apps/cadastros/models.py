from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import (
    AuditavelMixin,
    BaseModel,
    ContatoMixin,
    EnderecoMixin,
    TenantManager,
)
from apps.core.utils import limpar_e_validar_documento


class PessoaCadastro(BaseModel, AuditavelMixin, EnderecoMixin, ContatoMixin):
    """Base abstrata para cadastros de pessoas (clientes e fornecedores)."""

    TIPO_PF = 'PF'
    TIPO_PJ = 'PJ'
    TIPO_PESSOA_CHOICES = [
        (TIPO_PF, 'Pessoa Física'),
        (TIPO_PJ, 'Pessoa Jurídica'),
    ]

    nome = models.CharField(max_length=255, verbose_name='Nome / Razão Social')
    nome_fantasia = models.CharField(
        max_length=255, blank=True, verbose_name='Nome Fantasia'
    )
    tipo_pessoa = models.CharField(
        max_length=2,
        choices=TIPO_PESSOA_CHOICES,
        default=TIPO_PJ,
        verbose_name='Tipo de Pessoa',
    )
    cpf_cnpj = models.CharField(max_length=18, verbose_name='CPF / CNPJ')
    inscricao_estadual = models.CharField(
        max_length=20, blank=True, verbose_name='Inscrição Estadual'
    )
    observacoes = models.TextField(blank=True, verbose_name='Observações')

    objects = TenantManager()

    class Meta:
        abstract = True

    def __str__(self):
        return self.nome_fantasia or self.nome

    def clean(self):
        super().clean()
        if not self.empresa_id:
            raise ValidationError({'empresa': 'Empresa é obrigatória.'})
        try:
            self.cpf_cnpj = limpar_e_validar_documento(self.cpf_cnpj, self.tipo_pessoa)
        except ValueError as exc:
            raise ValidationError({'cpf_cnpj': str(exc)}) from exc

    def save(self, *args, **kwargs):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        try:
            self.cpf_cnpj = limpar_e_validar_documento(self.cpf_cnpj, self.tipo_pessoa)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        super().save(*args, **kwargs)


class Cliente(PessoaCadastro):
    """Cadastro de clientes isolado por empresa (tenant)."""

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'cpf_cnpj'],
                name='uniq_cliente_empresa_cpf_cnpj',
            ),
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_cliente_empresa_obrigatoria',
            ),
        ]


class Fornecedor(PessoaCadastro):
    """Cadastro de fornecedores isolado por empresa (tenant)."""

    class Meta:
        verbose_name = 'Fornecedor'
        verbose_name_plural = 'Fornecedores'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'cpf_cnpj'],
                name='uniq_fornecedor_empresa_cpf_cnpj',
            ),
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_fornecedor_empresa_obrigatoria',
            ),
        ]


class Produto(BaseModel, AuditavelMixin):
    """Cadastro de produtos isolado por empresa (tenant), valores em Decimal."""

    UNIDADE_CHOICES = [
        ('UN', 'Unidade'),
        ('PC', 'Peça'),
        ('CX', 'Caixa'),
        ('PCT', 'Pacote'),
        ('KG', 'Quilograma'),
        ('G', 'Grama'),
        ('L', 'Litro'),
        ('ML', 'Mililitro'),
        ('M', 'Metro'),
        ('M2', 'Metro Quadrado'),
        ('HR', 'Hora'),
        ('SV', 'Serviço'),
    ]

    codigo = models.CharField(max_length=50, verbose_name='Código Interno')
    nome = models.CharField(max_length=255, verbose_name='Nome')
    descricao = models.TextField(blank=True, verbose_name='Descrição')
    unidade_medida = models.CharField(
        max_length=10,
        choices=UNIDADE_CHOICES,
        default='UN',
        verbose_name='Unidade de Medida',
    )
    preco_venda = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        verbose_name='Preço de Venda',
    )
    preco_custo = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        verbose_name='Preço de Custo',
    )
    estoque_minimo = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal('0.000'),
        validators=[MinValueValidator(Decimal('0.000'))],
        verbose_name='Estoque Mínimo',
    )

    objects = TenantManager()

    class Meta:
        verbose_name = 'Produto'
        verbose_name_plural = 'Produtos'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                fields=['empresa', 'codigo'],
                name='uniq_produto_empresa_codigo',
            ),
            models.CheckConstraint(
                condition=models.Q(empresa__isnull=False),
                name='chk_produto_empresa_obrigatoria',
            ),
        ]

    def __str__(self):
        return f'{self.codigo} - {self.nome}'

    def _validar_decimais(self):
        for campo in ('preco_venda', 'preco_custo', 'estoque_minimo'):
            valor = getattr(self, campo)
            if isinstance(valor, float):
                raise ValidationError(
                    {campo: 'Use Decimal, nunca float, para valores e quantidades.'}
                )
            if valor is None or valor < Decimal('0'):
                raise ValidationError({campo: 'Valor não pode ser negativo.'})

    def clean(self):
        super().clean()
        if not self.empresa_id:
            raise ValidationError({'empresa': 'Empresa é obrigatória.'})
        self.codigo = (self.codigo or '').strip()
        if not self.codigo:
            raise ValidationError({'codigo': 'Código interno é obrigatório.'})
        self._validar_decimais()

    def save(self, *args, **kwargs):
        if not self.empresa_id:
            raise ValidationError('Empresa é obrigatória.')
        self.codigo = (self.codigo or '').strip()
        if not self.codigo:
            raise ValidationError('Código interno é obrigatório.')
        self._validar_decimais()
        super().save(*args, **kwargs)
