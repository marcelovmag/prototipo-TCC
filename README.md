# Solidity Copilot

Protótipo de um copiloto de desenvolvimento Solidity que combina o analisador estático [Slither](https://github.com/crytic/slither) com o Gemini para explicar achados e sugerir refatorações.

## Escopo inicial

O script recebe um arquivo `.sol`, executa o Slither, envia o código e o relatório JSON ao Gemini e grava uma revisão Markdown. A resposta é uma sugestão para revisão humana: o protótipo não aplica alterações automaticamente e não afirma que um contrato está seguro.

## Estrutura

```text
src/solidity_copilot/
  cli.py       # interface de linha de comando
  slither.py   # adaptador do Slither
  gemini.py    # adaptador da API Gemini
  prompt.py    # contrato do prompt e formato esperado
  models.py    # objetos de entrada e saída
  schemas.py   # schema da resposta JSON do Gemini
  validation.py # validação contra os detectores do Slither
  markdown_report.py # geração do relatório consolidado
tests/         # testes sem chamadas externas
```

## Como executar

Pré-requisitos: Python 3.11+, Node/npm para dependências do Solidity quando necessário, `solc` compatível com o contrato e Slither instalado.

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env
# edite .env e preencha GEMINI_API_KEY

# Opção 1: ative o ambiente e use o comando instalado
.\.venv\Scripts\Activate.ps1
solidity-copilot examples\vulnerable.sol --slither .venv\Scripts\slither.exe

# Opção 2: execute diretamente, sem ativar o ambiente
.\.venv\Scripts\solidity-copilot.exe examples\vulnerable.sol --slither .venv\Scripts\slither.exe
```

### Escolher o modelo Gemini

Use `--model` para escolher o modelo em uma execução. Essa opção substitui
`GEMINI_MODEL` definido no arquivo `.env`:

```powershell
solidity-copilot examples\vulnerable.sol `
  --slither .venv\Scripts\slither.exe `
  --model gemini-4-hydrogen
```

Opções sugeridas:

- `gemini-4-hydrogen`
- `gemini-3.8-flash`
- `gemini-3.6-flash`
- `gemini-3.5-flash-lite`

Para definir o modelo padrão sem passar `--model` em cada execução, configure
`GEMINI_MODEL` no arquivo `.env`, por exemplo:

```dotenv
GEMINI_MODEL=gemini-3.8-flash
```

O CLI seleciona automaticamente um compilador instalado que satisfaça o `pragma`
do contrato. Se necessário, é possível substituir essa seleção com `--solc`. Por
exemplo, para usar explicitamente o compilador 0.4.19:

```powershell
solidity-copilot examples\reentrancy1.sol `
  --slither .venv\Scripts\slither.exe `
  --solc "$env:USERPROFILE\.solc-select\artifacts\solc-0.4.19\solc-0.4.19"
```

No Windows, se a ativação de scripts estiver bloqueada pelo PowerShell, use a Opção 2 ou execute:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

O contrato de exemplo está em `examples\vulnerable.sol`

Cada execução gera três arquivos no diretório do `--output`:

```text
reports/
  review.md             # relatório consolidado para leitura humana
  slither.raw.json      # saída original do Slither, sem alteração pelo Gemini
  gemini.response.json  # resposta JSON validada do Gemini
```

O Markdown é montado pelo Python. Os achados são filtrados antes do envio ao
Gemini: `solc-version`, `naming-convention` e `external-function` ficam fora do
escopo por conflitarem com as restrições de preservação do prompt. O arquivo
`slither.raw.json` mantém a saída original completa para comparação; o Markdown
e a análise do Gemini usam somente os achados filtrados. A resposta JSON inclui
o contrato refatorado completo e explicações associadas aos IDs e ao Markdown
originais dos achados considerados.

```powershell
.venv\Scripts\python -m pytest
```

## Decisões do protótipo

- **Python + CLI:** reduz a superfície inicial e facilita testes automatizados.
- **Slither como fonte de evidência:** o LLM não substitui análise estática; ele interpreta resultados e sugere mudanças.
- **Saída Markdown:** é legível durante a pesquisa e pode evoluir para JSON versionado.
- **Revisão humana obrigatória:** refatorações de contratos podem alterar segurança e comportamento; compilação, testes e nova análise Slither devem ser etapas posteriores.

## Próximos marcos

1. Adicionar validação de compilação com `solc` e reexecução do Slither sobre a proposta.
2. Definir um schema JSON para achados, evidências, confiança e diff.
3. Anexar o conjunto de contratos vulneráveis para avaliação reproduzível.
4. Integrar o módulo de fuzzing com Foundry