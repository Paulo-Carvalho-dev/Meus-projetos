# Unificação de Identificadores

Pipeline modular em Python para ingestão idempotente, parsing canônico, validação de domínio, detecção de conflitos, resolução de entidades e auditoria de identificadores a partir de tabelas Markdown, com persistência em SQLite e exportação de relatórios em CSV e JSON.

---

## Sumário

- [Visão Geral e Problema de Negócio](#visão-geral-e-problema-de-negócio)
- [Arquitetura e Fluxo de Dados](#arquitetura-e-fluxo-de-dados)
- [Estrutura de Diretórios](#estrutura-de-diretórios)
- [Responsabilidade dos Módulos](#responsabilidade-dos-módulos)
- [Modelo de Dados (SQLite)](#modelo-de-dados-sqlite)
- [Regras de Parsing, Validação e Conflito](#regras-de-parsing-validação-e-conflito)
- [Pré-requisitos e Configuração](#pré-requisitos-e-configuração)
- [Execução, Auditoria e Artefatos](#execução-auditoria-e-artefatos)
- [Estratégia de Testes](#estratégia-de-testes)
- [Versionamento e Boas Práticas](#versionamento-e-boas-práticas)
- [Limitações Conhecidas e Evoluções Futuras](#limitações-conhecidas-e-evoluções-futuras)

---

## Visão Geral e Problema de Negócio

Em cenários onde múltiplos sistemas (ex.: ERP, CRM, legados ou planilhas convertidas para Markdown) registram o mesmo identificador com variações de caixa, separadores, ruídos de OCR, ausência de preenchimento ou divergência de atributos, a consolidação manual é lenta e propensa a perda de rastreabilidade.

Este projeto resolve o problema por meio de um pipeline determinístico e auditável que:

1. Preserva o snapshot bruto de origem sem duplicar registros em reexecuções.
2. Extrai componentes estruturados e deriva uma `chave_canonica`.
3. Aplica validações de domínio e registra alertas/motivos de bloqueio.
4. Agrupa ocorrências equivalentes e detecta divergências entre sistemas/linhas.
5. Mantém vínculo explícito entre cada linha original e a entidade consolidada (ou `NULL` quando não há chave).
6. Exporta relatórios prontos para revisão operacional e conferência executiva.

---

## Arquitetura e Fluxo de Dados

```text
[Fonte Markdown]
       │
       ▼
  src/ingest.py        ──▶ Deduplicação (SHA-256) ──▶ registro_original
       │
       ▼
  src/parser.py        ──▶ Normalização/OCR & chave_canonica
       │
       ▼
  src/validator.py     ──▶ Regras de domínio, status e confiança
       │
       ▼
  src/resolver.py      ──▶ Agrupamento, conflitos e auditoria
       │                      ├──▶ entidade_normalizada
       │                      └──▶ vinculo_identificador
       ▼
     main.py           ──▶ output/
                              ├── entidades_consolidadas.csv
                              ├── fila_revisao_conflitos.csv
                              └── resumo_execucao.json
```

---

## Estrutura de Diretórios

```text
unificacao_identificadores/
├── .gitignore
├── README.md
├── main.py
├── dados.db                        # Banco SQLite local (ignorado no Git)
├── output/                         # Relatórios gerados (ignorado no Git)
│   ├── entidades_consolidadas.csv
│   ├── fila_revisao_conflitos.csv
│   └── resumo_execucao.json
├── scripts/
│   └── auditoria_conflitos.py
├── src/
│   ├── config.py
│   ├── db.py
│   ├── ingest.py
│   ├── parser.py
│   ├── validator.py
│   └── resolver.py
└── tests/
    ├── test_validator.py
    └── test_pipeline.py
```

---

## Responsabilidade dos Módulos

| Arquivo | Responsabilidade Principal |
| :--- | :--- |
| `src/config.py` | Centraliza caminhos base, diretórios de dados/saída e constantes do projeto. |
| `src/db.py` | Gerencia conexões SQLite (`row_factory = sqlite3.Row`) e inicialização/schema das tabelas. |
| `src/ingest.py` | Lê tabelas Markdown brutas, calcula hash de deduplicação e insere de forma idempotente em `registro_original`. |
| `src/parser.py` | Interpreta strings brutas, trata variações de separadores e ruídos de OCR (ex.: `0OO123`), monta `chave_canonica` e registra alertas. |
| `src/validator.py` | Avalia conformidade de país, UF, faixa de ano (com suporte a `--ano-referencia`), sequencial, sufixo e score de confiança. |
| `src/resolver.py` | Consolida grupos por `chave_canonica`, calcula divergências entre origens, grava `entidade_normalizada` e preenche `vinculo_identificador`. |
| `main.py` | Orquestra o pipeline via CLI (`init_db` → ingestão → resolução → exportação de CSV/JSON). |
| `scripts/auditoria_conflitos.py` | Utilitário de linha de comando para inspecionar entidades fora de `VALIDO` e registros sem chave. |
| `tests/test_validator.py` | Testes unitários isolados das regras de validação e casos de borda. |
| `tests/test_pipeline.py` | Teste de integração end-to-end com banco temporário, idempotência, fechamento de conexões e validação de saídas. |

---

## Modelo de Dados (SQLite)

### 1. `registro_original`
Armazena os registros brutos ingeridos a partir do Markdown, servindo como base imutável/idempotente para reprocessamentos.

### 2. `entidade_normalizada`
Representa a entidade consolidada por `chave_canonica`, contendo:
- Componentes estruturados: `pais`, `uf`, `ano`, `sequencial`, `sufixo`.
- Métricas e governança: `status_validacao` (`VALIDO`, `CONFLITO`, `REVISAO_MANUAL`), `confianca_media`, `qtd_origens`, `observacoes` (JSON com divergências e IDs de origem), `data_criacao` e `atualizado_em`.

### 3. `vinculo_identificador`
Tabela de auditoria que liga cada `id_original` a um `id_entidade` (ou `NULL` quando não há chave canônica):
- Rastreabilidade da decisão: `regra_aplicada`, `resultado`, `confianca`, `decisao` (`ACEITO`, `CONFLITO`, `REJEITADO`, `REVISAO_MANUAL`), `detalhes`, `decidido_por` e `decidido_em`.
- Diagnóstico complementar: `chave_canonica_detectada`, `status_validacao`, `alertas_json`, `motivos_json` e `tipo_vinculo`.

---

## Regras de Parsing, Validação e Conflito

- **Parsing e OCR:** variações de formatação (maiúsculas/minúsculas, barras, underscores, ausência de separadores) e substituições típicas de OCR são normalizadas antes da formação da chave.
- **Validação de domínio:** verifica consistência de país, UF, ano limite (`ano_referencia`), presença de sequencial válido e alertas bloqueantes (ex.: identificador ausente ou formato não reconhecido).
- **Detecção de conflitos:** quando duas ou mais linhas compartilham a mesma `chave_canonica`, o resolver compara atributos de origem (`cliente`, `valor_origem`, `status_origem`, `data_registro`). Divergências elevam a entidade para `CONFLITO`, limitam a confiança média e propagam o motivo para os vínculos.
- **Registros sem chave:** permanecem auditáveis em `vinculo_identificador` com `id_entidade = NULL`, `tipo_vinculo = 'SEM_CHAVE'` e status adequado (`REVISAO_MANUAL` ou `REJEITADO`).

---

## Pré-requisitos e Configuração

- **Python:** 3.11 ou superior.
- **Dependências:** apenas biblioteca padrão do Python (`sqlite3`, `csv`, `json`, `argparse`, `dataclasses`, `unittest`, `pathlib`, `contextlib`).
- **Ambiente:** testado em Windows (PowerShell), compatível com Linux/WSL/macOS.

---

## Execução, Auditoria e Artefatos

### Rodar a suíte de testes

```powershell
python -m unittest discover -s tests -v
```

### Executar o pipeline completo

```powershell
python main.py --ano-referencia 2026
```

Opções disponíveis no `main.py`:

- `--ano-referencia <ANO>`: define o ano de referência para validação de limite superior.
- `--output-dir <CAMINHO>`: define o diretório de exportação (padrão: `output/`).

### Auditar conflitos e registros sem chave no terminal

```powershell
python -m scripts.auditoria_conflitos --limite 20
```

### Artefatos exportados em `output/`

- `entidades_consolidadas.csv`: catálogo consolidado das entidades normalizadas e respectivas métricas.
- `fila_revisao_conflitos.csv`: fila operacional priorizada com itens sem chave, entidades em conflito e revisões manuais.
- `resumo_execucao.json`: consolidação da execução (`executado_em_utc`, `integridade_vinculos_ok`, totais, distribuição por status e resumos de ingestão/resolução).

```powershell
Get-Content "output\resumo_execucao.json"
```

---

## Estratégia de Testes

- **Unitários (`tests/test_validator.py`):** cobrem cenários válidos com sufixo, formatos compactos/snake_case, UF inválida, país fora do padrão, ano futuro e entradas vazias/ausentes.
- **Integração (`tests/test_pipeline.py`):** executa em diretório e banco SQLite temporários (sem contaminar `dados.db`), valida idempotência da ingestão (`inseridos == 0` na segunda passada), integridade `COUNT(registro_original) == COUNT(vinculo_identificador)`, geração de CSV/JSON e fechamento controlado de conexões no Windows.

---

## Versionamento e Boas Práticas

```powershell
git status
git add README.md
git commit -m "docs: add comprehensive technical README"
```

- Mantenha `dados.db`, arquivos WAL/journal e `output/` fora do controle de versão via `.gitignore`.
- Prefira reexecutar `main.py` de forma idempotente em vez de editar manualmente tabelas consolidadas.

---

## Limitações Conhecidas e Evoluções Futuras

1. **Gerenciamento de conexões em `src/db.py`:** garantir `conn.close()` explícito no encerramento do context manager para eliminar `ResourceWarning` fora do ambiente de testes.
2. **Granularidade de `DIVERGENCIA_DATA_REGISTRO`:** avaliar se reprocessamentos em datas distintas devem gerar apenas alerta informativo em vez de forçar `CONFLITO` na entidade.
3. **Integração contínua (CI):** adicionar `.github/workflows/tests.yml` para executar `python -m unittest discover -s tests -v` em push e pull requests.
4. **Fluxo de resolução manual:** incluir comandos ou tabela de decisão humana para registrar `decidido_por` e `decidido_em` após triagem da `fila_revisao_conflitos.csv`.