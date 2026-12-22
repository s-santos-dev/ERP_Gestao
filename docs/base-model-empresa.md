# Avaliação de `BaseModel.empresa` (`null=True, blank=True`) e Proposta de Evolução

## 1. Resumo da Decisão

**Decisão:** **NÃO remover** `null=True, blank=True` de `BaseModel.empresa` em `apps/core/models.py` (nem aplicar constraint `NOT NULL` em `Empresa` ou `Usuario` neste momento).

**Por quê:** `BaseModel` é herdado tanto por entidades de negócio multi-tenant (`cadastros`, `estoque`, `financeiro`) quanto por entidades globais/de plataforma (`empresas.Empresa` e `usuarios.Usuario`). Tornar `BaseModel.empresa` obrigatório (ou impor `CheckConstraint` condicional em `Usuario` sem refatorar fluxos e testes existentes) **quebra imediatamente** a criação de tenants, o bootstrap de superusuário, formulários/serviços de usuários e testes existentes da suíte.

Ao mesmo tempo, **todos os 8 modelos dos apps de negócio (`cadastros`, `estoque`, `financeiro`) já impõem `empresa` obrigatória em três camadas** (banco de dados via `CheckConstraint`, ORM via `clean()`/`save()` com `ValidationError`, e camada de serviço/consulta via `_exigir_empresa` + `TenantManager.para_empresa`).

---

## 2. Inventário Completo dos Modelos do Repositório

| App | Modelo | Herda `BaseModel`? | Precisa `empresa=NULL`? | Como `empresa` é tratada hoje |
|---|---|---|---|---|
| `core` | `BaseModel` *(abstrato)* | — | Sim (enquanto unificado) | `ForeignKey('empresas.Empresa', null=True, blank=True, on_delete=CASCADE)` |
| `empresas` | `Empresa` | **Sim** | **Sim (sempre)** | Auto-FK `empresas_empresa.empresa_id` gerada pela herança (`0002_initial.py`); todo tenant raiz é criado com `empresa=None` |
| `usuarios` | `Usuario` | **Sim** | **Sim** | `createsuperuser`, `usuario_criar(..., empresa=None)`, `UsuarioCriarForm` e cenários de usuário ainda não vinculado a empresa usam `empresa=None` |
| `auditoria` | `LogAuditoria` | **Não** | **Sim** | Define FK própria `empresa` (`null=True, blank=True`); eventos fora de request/tenant ou de superusuário gravam `empresa=None` |
| `cadastros` | `PessoaCadastro` *(abstrato)* | **Sim** | **Não** | `clean()` e `save()` levantam `ValidationError` se `not self.empresa_id`; `TenantManager` |
| `cadastros` | `Cliente` | **Sim** (via `PessoaCadastro`) | **Não** | `chk_cliente_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `clean()`/`save()` + `TenantManager` |
| `cadastros` | `Fornecedor` | **Sim** (via `PessoaCadastro`) | **Não** | `chk_fornecedor_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `clean()`/`save()` + `TenantManager` |
| `cadastros` | `Produto` | **Sim** | **Não** | `chk_produto_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `clean()`/`save()` + `TenantManager` |
| `estoque` | `SaldoEstoque` | **Sim** | **Não** | `chk_saldo_estoque_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `_validar_integridade()` em `clean()`/`save()` + `TenantManager` |
| `estoque` | `MovimentacaoEstoque` | **Sim** | **Não** | `chk_mov_estoque_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `_validar_integridade()` em `clean()`/`save()` + `TenantManager` |
| `financeiro` | `CategoriaFinanceira` | **Sim** | **Não** | `chk_categoriafin_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `clean()`/`save()` + `TenantManager` |
| `financeiro` | `Lancamento` | **Sim** | **Não** | `chk_lancamento_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `_validar()` em `clean()`/`save()` + `TenantManager` |
| `financeiro` | `BaixaFinanceira` | **Sim** | **Não** | `chk_baixafin_empresa_obrigatoria` (`Q(empresa__isnull=False)`) + `_validar()` em `clean()`/`save()` + `TenantManager` |

---

## 3. Por Que Fechar `BaseModel.empresa` Hoje Quebra o Sistema

### 3.1. Deadlock circular em `empresas.Empresa`
`Empresa` herda de `BaseModel` (`apps/empresas/models.py`), o que criou na tabela `empresas_empresa` uma chave estrangeira auto-referenciada `empresa_id -> empresas_empresa.id` (`apps/empresas/migrations/0002_initial.py`).
- Se `BaseModel.empresa` passar a `null=False`, **nenhuma `Empresa` pode ser inserida** no banco sem referenciar outra `Empresa` já existente (`IntegrityError: NOT NULL constraint failed: empresas_empresa.empresa_id`).
- Quebraria `empresa_criar()` (`apps/empresas/services.py`), `EmpresaForm` (`apps/empresas/forms.py`, que não possui campo `empresa`), `scripts/empresas_seed.py` e todas as fixtures de testes do projeto.

### 3.2. Bootstrap de superusuário e fluxos de `usuarios.Usuario`
`Usuario` também herda de `BaseModel` (`apps/usuarios/models.py`):
1. **`createsuperuser` e bootstrap inicial:** `REQUIRED_FIELDS = ['nome']` não solicita `empresa`. No fluxo oficial (`README.md` passos 7–8 e `scripts/empresas_seed.py`), o superusuário é criado **antes** de existir qualquer `Empresa` cadastrada.
2. **Serviço e formulário atuais de usuário:** `usuario_criar()` (`apps/usuarios/services.py`) define `empresa=None` como padrão, e `UsuarioCriarForm` (`apps/usuarios/forms.py`) contém apenas `['email', 'nome', 'cargo', 'departamento', 'telefone']`.
3. **Constraint condicional (`is_superuser=True OR empresa IS NOT NULL`) também quebra testes existentes:**
   - `apps/cadastros/tests.py::test_controle_acesso_modulo_e_permissao` cria um usuário comum (`is_superuser=False`, `empresa=None`) para validar que o decorator `requer_modulo` responde HTTP `403` (`"Usuário sem empresa ativa vinculada."`).
   - `apps/estoque/tests.py::test_usuario_de_outra_empresa_rejeitado` cria `usuario_sem_empresa` (`is_superuser=False`, `empresa=None`) para validar que `_validar_usuarios_da_empresa` rejeita operações sem vínculo de tenant.

### 3.3. `auditoria.LogAuditoria` em sinais globais
Embora `LogAuditoria` não herde de `BaseModel`, sua FK `empresa` precisa continuar `null=True, blank=True`: o signal `auditoria_post_save` (`apps/auditoria/signals.py`) dispara em todo `save()` de qualquer modelo do ERP. Quando a operação ocorre fora de uma requisição autenticada com tenant (testes automatizados, scripts CLI, criação de `Empresa`, ações de superusuário global), `empresa` é `None`.

### 3.4. Comportamento de `ValidationError` vs `IntegrityError` nos apps de negócio
Nos apps `cadastros`, `estoque` e `financeiro`, os formulários (`ModelForm`) omitem `empresa` dos campos expostos ao cliente por segurança (atribuindo `request.user.empresa` na view/service) e os testes validam explicitamente que `Model.objects.create(...)` sem `empresa` levanta `django.core.exceptions.ValidationError` antes de atingir o banco, enquanto a `CheckConstraint` no banco garante proteção contra `NULL` em operações bulk/SQL direto (`QuerySet.update(empresa=None)` -> `IntegrityError`).

---

## 4. Proposta Pronta para Aplicação Futura

Para eliminar `null=True, blank=True` nos modelos multi-tenant de forma limpa e definitiva em uma fase dedicada de refatoração arquitetural, a hierarquia base deve ser separada em **`BaseModel`** (metadados universais: `id`, `criado_em`, `atualizado_em`, `ativo`) e **`TenantModel(BaseModel)`** (vínculo `empresa` obrigatório com `null=False, blank=False` e `TenantManager` padrão).

### Passo 1 — Pré-verificação de dados antes da migração

Executar no banco de produção/homologação para garantir ausência de registros órfãos nas tabelas de negócio:

```sql
SELECT 'cadastros_cliente' AS tabela, COUNT(*) FROM cadastros_cliente WHERE empresa_id IS NULL
UNION ALL
SELECT 'cadastros_fornecedor', COUNT(*) FROM cadastros_fornecedor WHERE empresa_id IS NULL
UNION ALL
SELECT 'cadastros_produto', COUNT(*) FROM cadastros_produto WHERE empresa_id IS NULL
UNION ALL
SELECT 'estoque_saldoestoque', COUNT(*) FROM estoque_saldoestoque WHERE empresa_id IS NULL
UNION ALL
SELECT 'estoque_movimentacaoestoque', COUNT(*) FROM estoque_movimentacaoestoque WHERE empresa_id IS NULL
UNION ALL
SELECT 'financeiro_categoriafinanceira', COUNT(*) FROM financeiro_categoriafinanceira WHERE empresa_id IS NULL
UNION ALL
SELECT 'financeiro_lancamento', COUNT(*) FROM financeiro_lancamento WHERE empresa_id IS NULL
UNION ALL
SELECT 'financeiro_baixafinanceira', COUNT(*) FROM financeiro_baixafinanceira WHERE empresa_id IS NULL;
```
*(Todas as contagens devem retornar `0`, o que já é garantido hoje pelas `CheckConstraint`s `chk_*_empresa_obrigatoria`.)*

### Passo 2 — Separar `BaseModel` e `TenantModel` em `apps/core/models.py`

```python
class BaseModel(models.Model):
    """
    Base abstrata universal (id UUID, timestamps e soft-delete).
    Usada diretamente apenas por modelos globais/de plataforma (ex.: Empresa, Usuario).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True, verbose_name='Criado em')
    atualizado_em = models.DateTimeField(auto_now=True, verbose_name='Atualizado em')
    ativo = models.BooleanField(default=True, verbose_name='Ativo')

    class Meta:
        abstract = True
        ordering = ['-criado_em']

    def __str__(self):
        return f"{self.__class__.__name__} ({self.id})"


class TenantModel(BaseModel):
    """
    Base abstrata para TODOS os modelos multi-tenant de negócio.
    Impõe empresa obrigatória (NOT NULL no banco) e TenantManager por padrão.
    """
    empresa = models.ForeignKey(
        'empresas.Empresa',
        on_delete=models.CASCADE,
        related_name='%(class)s_empresa',
        verbose_name='Empresa',
    )

    objects = TenantManager()

    class Meta(BaseModel.Meta):
        abstract = True
```

### Passo 3 — Ajustar herança nos modelos

1. **`apps/empresas/models.py` (`Empresa`)**:
   - Continua herdando `BaseModel` (agora **sem** a auto-FK `empresa`).
2. **`apps/usuarios/models.py` (`Usuario`)**:
   - Herda `BaseModel` e declara explicitamente `empresa` nullable:
     ```python
     empresa = models.ForeignKey(
         'empresas.Empresa',
         on_delete=models.CASCADE,
         related_name='%(class)s_empresa',
         verbose_name='Empresa',
         null=True,
         blank=True,
     )
     ```
   - *(Opcional, após adaptar `UsuarioCriarForm`, `usuario_criar` e os testes de usuário sem empresa)* adicionar `CheckConstraint` condicional exigindo `empresa` para usuários não-superusuários ativos:
     ```python
     models.CheckConstraint(
         condition=models.Q(is_superuser=True) | models.Q(empresa__isnull=False),
         name='chk_usuario_empresa_obrigatoria_exceto_superuser',
     )
     ```
3. **Apps de negócio (`cadastros`, `estoque`, `financeiro`)**:
   - Trocar `BaseModel` por `TenantModel` em `PessoaCadastro`, `Produto`, `SaldoEstoque`, `MovimentacaoEstoque`, `CategoriaFinanceira`, `Lancamento` e `BaixaFinanceira` (mantendo `save()`/`clean()` com `if not self.empresa_id: raise ValidationError(...)` para preservar `ValidationError` amigável na camada Python antes do `NOT NULL` do banco).
4. **`apps/auditoria/models.py` (`LogAuditoria`)**:
   - Permanece sem `TenantModel`, mantendo `empresa` com `null=True, blank=True`.

### Passo 4 — Esboço das Migrações Geradas

1. **`apps/empresas/migrations/0003_remove_empresa_empresa.py`**:
   ```python
   from django.db import migrations


   class Migration(migrations.Migration):
       dependencies = [
           ('empresas', '0002_initial'),
       ]

       operations = [
           migrations.RemoveField(
               model_name='empresa',
               name='empresa',
           ),
       ]
   ```

2. **`apps/cadastros/migrations/0002_alter_empresa_not_null.py`** *(análoga para `estoque` e `financeiro`)*:
   ```python
   import django.db.models.deletion
   from django.db import migrations, models


   class Migration(migrations.Migration):
       dependencies = [
           ('cadastros', '0001_initial'),
           ('empresas', '0003_remove_empresa_empresa'),
       ]

       operations = [
           migrations.AlterField(
               model_name='cliente',
               name='empresa',
               field=models.ForeignKey(
                   on_delete=django.db.models.deletion.CASCADE,
                   related_name='%(class)s_empresa',
                   to='empresas.empresa',
                   verbose_name='Empresa',
               ),
           ),
           migrations.AlterField(
               model_name='fornecedor',
               name='empresa',
               field=models.ForeignKey(
                   on_delete=django.db.models.deletion.CASCADE,
                   related_name='%(class)s_empresa',
                   to='empresas.empresa',
                   verbose_name='Empresa',
               ),
           ),
           migrations.AlterField(
               model_name='produto',
               name='empresa',
               field=models.ForeignKey(
                   on_delete=django.db.models.deletion.CASCADE,
                   related_name='%(class)s_empresa',
                   to='empresas.empresa',
                   verbose_name='Empresa',
               ),
           ),
       ]
   ```
