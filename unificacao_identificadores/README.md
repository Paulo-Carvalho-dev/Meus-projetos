# Unificação de Identificadores

Pipeline modular em Python para ingestão idempotente, parsing canônico, validação de domínio, resolução de conflitos e auditoria de identificadores a partir de tabelas Markdown, persistindo em SQLite e exportando relatórios em CSV e JSON.

## Arquitetura e Módulos

- `src/config.py`: caminhos base, constantes e configurações do pipeline.
- `src/db.py`: inicialização do schema e acesso a conexões SQLite.
- `src/ingest.py`: leitura de dados brutos em Markdown, deduplicação por hash SHA-256 e normalização inicial de campos.
- `src/parser.py`: extração de componentes, tratamento de ruídos/OCR, ano, sequencial, sufixo e `chave_canonica`.
- `src/validator.py`: regras de domínio (país, UF, faixa de ano, formatos suspeitos e alertas bloqueantes).
- `src/resolver.py`: agrupamento por chave canônica, detecção de divergências entre origens e gravação auditável.
- `main.py`: orquestração CLI e exportação de relatórios.
- `tests/test_validator.py`: testes unitários das regras de validação.
- `tests/test_pipeline.py`: teste de integração isolado (banco temporário, idempotência e exportação).

## Modelo de Dados (SQLite)

1. `registro_original`: snapshot imutável/idempotente das linhas ingeridas da fonte bruta.
2. `entidade_normalizada`: entidades consolidadas por `chave_canonica`, com status (`VALIDO`, `CONFLITO`, `REVISAO_MANUAL`), confiança média e observações.
3. `vinculo_identificador`: trilha de auditoria ligando cada `id_original` ao `id_entidade` (ou `NULL` quando sem chave), com regra aplicada, decisão e motivos.

## Como Executar

```powershell
# Pipeline completo + exportação
python main.py --ano-referencia 2026

# Suíte de testes (unitários + integração)
python -m unittest discover -s tests -v