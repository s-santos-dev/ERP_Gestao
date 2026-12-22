from decimal import Decimal

from django import forms

from apps.cadastros.models import Produto
from apps.cadastros.selectors import produto_listar

from .models import MovimentacaoEstoque


class MovimentacaoEstoqueForm(forms.Form):
    produto = forms.ModelChoiceField(
        queryset=Produto.objects.none(),
        label='Produto',
    )
    tipo = forms.ChoiceField(
        choices=MovimentacaoEstoque.TIPO_CHOICES,
        label='Tipo de Movimentação',
    )
    quantidade = forms.DecimalField(
        max_digits=14,
        decimal_places=3,
        min_value=Decimal('0.001'),
        label='Quantidade',
    )
    custo_unitario = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal('0.0000'),
        required=False,
        label='Custo Unitário',
        help_text=(
            'Obrigatório em entradas e em ajuste positivo sem saldo/custo médio vigente. '
            'Em saídas e ajustes negativos é ignorado e usa o custo médio atual.'
        ),
    )
    referencia = forms.CharField(
        max_length=100,
        required=False,
        label='Referência',
        help_text='Opcional (ex.: número da nota, pedido ou inventário).',
    )
    motivo = forms.CharField(
        required=False,
        label='Motivo / Observação',
        help_text='Obrigatório em ajustes positivos e negativos.',
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        if empresa is not None:
            self.fields['produto'].queryset = produto_listar(empresa)

    def clean(self):
        cleaned = super().clean()
        tipo = cleaned.get('tipo')
        custo_unitario = cleaned.get('custo_unitario')
        motivo = (cleaned.get('motivo') or '').strip()

        if tipo == MovimentacaoEstoque.TIPO_ENTRADA and custo_unitario is None:
            self.add_error('custo_unitario', 'Custo unitário é obrigatório em entradas.')

        if tipo in MovimentacaoEstoque.TIPOS_AJUSTE and not motivo:
            self.add_error('motivo', 'Motivo é obrigatório em ajustes de estoque.')

        cleaned['motivo'] = motivo
        return cleaned
