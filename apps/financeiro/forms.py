from datetime import date

from django import forms

from apps.cadastros.models import Cliente, Fornecedor

from .models import BaixaFinanceira, CategoriaFinanceira, Lancamento


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = CategoriaFinanceira
        fields = ['nome', 'tipo', 'descricao']
        widgets = {'descricao': forms.Textarea(attrs={'rows': 2})}

    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.empresa = empresa

    def validate_unique(self):
        # Unicidade é tratada pelo service (empresa não está nos campos do form).
        pass


class LancamentoForm(forms.ModelForm):
    """Form de conta a pagar/receber; querysets restritos à empresa."""

    valor = forms.DecimalField(
        max_digits=12, decimal_places=2, min_value=0.01, label='Valor'
    )

    class Meta:
        model = Lancamento
        fields = [
            'descricao', 'categoria', 'valor', 'data_emissao', 'data_vencimento',
            'fornecedor', 'cliente', 'documento', 'observacoes',
        ]
        widgets = {
            'data_emissao': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'data_vencimento': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'observacoes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, empresa, tipo, **kwargs):
        super().__init__(*args, **kwargs)
        self.tipo = tipo
        self.instance.empresa = empresa
        self.instance.tipo = tipo
        tipo_categoria = (
            CategoriaFinanceira.TIPO_DESPESA
            if tipo == Lancamento.TIPO_PAGAR
            else CategoriaFinanceira.TIPO_RECEITA
        )
        self.fields['categoria'].queryset = CategoriaFinanceira.objects.para_empresa(
            empresa
        ).filter(ativo=True, tipo=tipo_categoria)
        if tipo == Lancamento.TIPO_PAGAR:
            del self.fields['cliente']
            self.fields['fornecedor'].queryset = Fornecedor.objects.para_empresa(
                empresa
            ).filter(ativo=True)
        else:
            del self.fields['fornecedor']
            self.fields['cliente'].queryset = Cliente.objects.para_empresa(
                empresa
            ).filter(ativo=True)
        self.fields['data_emissao'].initial = date.today()


class BaixaForm(forms.Form):
    valor = forms.DecimalField(
        max_digits=12, decimal_places=2, min_value=0.01, label='Valor'
    )
    data_baixa = forms.DateField(
        label='Data da Baixa',
        initial=date.today,
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
    )
    forma_pagamento = forms.ChoiceField(
        choices=BaixaFinanceira.FORMA_CHOICES, label='Forma de Pagamento'
    )
    observacoes = forms.CharField(
        required=False, label='Observações', widget=forms.Textarea(attrs={'rows': 2})
    )


class CancelamentoForm(forms.Form):
    motivo = forms.CharField(
        required=False,
        max_length=500,
        label='Motivo do cancelamento (opcional)',
        widget=forms.Textarea(
            attrs={
                'rows': 2,
                'placeholder': 'Informe o motivo do cancelamento, se desejar.',
            }
        ),
    )


class PeriodoForm(forms.Form):
    inicio = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    fim = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
