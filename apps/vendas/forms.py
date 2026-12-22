from datetime import date
from decimal import Decimal

from django import forms

from apps.cadastros.models import Cliente, Produto
from apps.cadastros.selectors import cliente_listar, produto_listar
from apps.financeiro.models import CategoriaFinanceira
from apps.financeiro.selectors import categoria_listar


class PedidoVendaForm(forms.Form):
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.none(),
        label='Cliente',
    )
    data_pedido = forms.DateField(
        label='Data do Pedido',
        initial=date.today,
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
    )
    desconto = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('0.00'),
        label='Desconto Total (R$)',
    )
    observacoes = forms.CharField(
        required=False,
        label='Observações',
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        if empresa is not None:
            self.fields['cliente'].queryset = cliente_listar(empresa)


class ItemPedidoVendaForm(forms.Form):
    produto = forms.ModelChoiceField(
        queryset=Produto.objects.none(),
        label='Produto',
    )
    quantidade = forms.DecimalField(
        max_digits=14,
        decimal_places=3,
        min_value=Decimal('0.001'),
        label='Quantidade',
    )
    preco_unitario = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.00'),
        required=False,
        label='Preço Unitário (R$)',
        help_text='Deixe em branco para usar o preço de venda do produto.',
    )
    desconto = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('0.00'),
        label='Desconto do Item (R$)',
    )

    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        if empresa is not None:
            self.fields['produto'].queryset = produto_listar(empresa)


class ConfirmarPedidoForm(forms.Form):
    dias_vencimento = forms.IntegerField(
        min_value=0,
        initial=30,
        label='Prazo de Vencimento (dias)',
        help_text='Padrão: 30 dias. Use 0 para à vista. Ignorado se informar data específica.',
    )
    data_vencimento = forms.DateField(
        required=False,
        label='Data de Vencimento Específica',
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
    )
    categoria = forms.ModelChoiceField(
        queryset=CategoriaFinanceira.objects.none(),
        required=False,
        label='Categoria Financeira (Receita)',
        help_text='Opcional: padrão usa/cria a categoria "Vendas".',
    )

    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        if empresa is not None:
            self.fields['categoria'].queryset = categoria_listar(
                empresa, tipo=CategoriaFinanceira.TIPO_RECEITA
            )


class CancelarPedidoForm(forms.Form):
    motivo = forms.CharField(
        required=False,
        label='Motivo do Cancelamento',
        widget=forms.Textarea(attrs={'rows': 3}),
    )
