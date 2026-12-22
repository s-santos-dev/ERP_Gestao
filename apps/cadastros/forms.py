from django import forms

from apps.core.utils import limpar_e_validar_documento

from .models import Cliente, Fornecedor, Produto

CAMPOS_PESSOA_FORM = [
    'tipo_pessoa',
    'cpf_cnpj',
    'nome',
    'nome_fantasia',
    'inscricao_estadual',
    'telefone',
    'celular',
    'email',
    'site',
    'cep',
    'logradouro',
    'numero',
    'complemento',
    'bairro',
    'cidade',
    'estado',
    'observacoes',
]


class _PessoaFormBase(forms.ModelForm):
    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        if empresa is not None:
            self.instance.empresa = empresa

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get('tipo_pessoa')
        cpf_cnpj = cleaned_data.get('cpf_cnpj')
        if tipo and cpf_cnpj:
            try:
                cleaned_data['cpf_cnpj'] = limpar_e_validar_documento(cpf_cnpj, tipo)
            except ValueError as exc:
                self.add_error('cpf_cnpj', str(exc))
        return cleaned_data

    def _post_clean(self):
        # A empresa é atribuída pela view via service; evita falha na validação do ModelForm.
        opts = self._meta
        exclude = self._get_validation_exclusions()
        exclude.add('empresa')
        try:
            self.instance = forms.models.construct_instance(
                self, self.instance, opts.fields, opts.exclude
            )
            self.instance.full_clean(exclude=exclude, validate_unique=False)
        except forms.ValidationError as exc:
            self._update_errors(exc)


class ClienteForm(_PessoaFormBase):
    class Meta:
        model = Cliente
        fields = CAMPOS_PESSOA_FORM
        widgets = {
            'observacoes': forms.Textarea(attrs={'rows': 3}),
        }


class FornecedorForm(_PessoaFormBase):
    class Meta:
        model = Fornecedor
        fields = CAMPOS_PESSOA_FORM
        widgets = {
            'observacoes': forms.Textarea(attrs={'rows': 3}),
        }


class ProdutoForm(forms.ModelForm):
    def __init__(self, *args, empresa=None, **kwargs):
        super().__init__(*args, **kwargs)
        if empresa is not None:
            self.instance.empresa = empresa

    class Meta:
        model = Produto
        fields = [
            'codigo',
            'nome',
            'descricao',
            'unidade_medida',
            'preco_venda',
            'preco_custo',
            'estoque_minimo',
            'ativo',
        ]
        widgets = {
            'descricao': forms.Textarea(attrs={'rows': 3}),
        }

    def _post_clean(self):
        # A empresa é atribuída pela view via service; evita falha na validação do ModelForm.
        opts = self._meta
        exclude = self._get_validation_exclusions()
        exclude.add('empresa')
        try:
            self.instance = forms.models.construct_instance(
                self, self.instance, opts.fields, opts.exclude
            )
            self.instance.full_clean(exclude=exclude, validate_unique=False)
        except forms.ValidationError as exc:
            self._update_errors(exc)


class ImportacaoCSVForm(forms.Form):
    arquivo = forms.FileField(
        label='Arquivo CSV',
        help_text='Envie um arquivo .csv (UTF-8 ou Latin-1, separado por vírgula ou ponto e vírgula, máx. 5 MB).',
        widget=forms.ClearableFileInput(attrs={'accept': '.csv,text/csv'}),
    )

    def clean_arquivo(self):
        arquivo = self.cleaned_data['arquivo']
        if not arquivo.name.lower().endswith('.csv'):
            raise forms.ValidationError('Envie apenas arquivos com extensão .csv.')
        if arquivo.size > 5 * 1024 * 1024:
            raise forms.ValidationError('O arquivo não pode ultrapassar 5 MB.')
        return arquivo
