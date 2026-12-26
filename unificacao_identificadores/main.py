import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from src.config import BASE_DIR
from src.db import get_connection, init_db
from src.ingest import ingerir_dados_brutos
from src.resolver import resolver_identificadores


def _exportar_csv(caminho: Path, colunas: list[str], linhas: list[dict]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=colunas)
        writer.writeheader()
        writer.writerows(linhas)


def gerar_relatorios(
    resumo_ingestao: dict,
    resumo_resolucao: dict,
    pasta_saida: Path,
) -> dict[str, str]:
    pasta_saida.mkdir(parents=True, exist_ok=True)

    with get_connection() as conn:
        total_orig = conn.execute("SELECT COUNT(*) FROM registro_original").fetchone()[0]
        total_vinc = conn.execute("SELECT COUNT(*) FROM vinculo_identificador").fetchone()[0]

        entidades = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    id_identidade,
                    chave_canonica,
                    pais,
                    uf,
                    ano,
                    sequencial,
                    sufixo,
                    status_validacao,
                    confianca_media,
                    qtd_origens,
                    observacoes,
                    atualizado_em
                FROM entidade_normalizada
                ORDER BY chave_canonica
                """
            ).fetchall()
        ]

        fila_atencao = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    v.id_vinculo,
                    v.id_original,
                    r.identificador_original,
                    r.sistema_origem,
                    r.cliente,
                    r.valor_origem,
                    r.status_origem,
                    r.data_registro,
                    v.id_entidade,
                    e.chave_canonica,
                    v.tipo_vinculo,
                    v.regra_aplicada,
                    v.status_validacao,
                    v.decisao,
                    v.confianca,
                    v.alertas_json,
                    v.motivos_json
                FROM vinculo_identificador v
                JOIN registro_original r ON r.id_original = v.id_original
                LEFT JOIN entidade_normalizada e ON e.id_identidade = v.id_entidade
                WHERE v.id_entidade IS NULL
                   OR v.status_validacao != 'VALIDO'
                   OR e.status_validacao != 'VALIDO'
                ORDER BY
                    CASE WHEN v.id_entidade IS NULL THEN 0 ELSE 1 END,
                    v.status_validacao,
                    v.id_original
                """
            ).fetchall()
        ]

        por_status = {
            r["status_validacao"]: r["qtd"]
            for r in conn.execute(
                """
                SELECT status_validacao, COUNT(*) AS qtd
                FROM entidade_normalizada
                GROUP BY status_validacao
                ORDER BY status_validacao
                """
            ).fetchall()
        }

    cols_entidades = [
        "id_identidade",
        "chave_canonica",
        "pais",
        "uf",
        "ano",
        "sequencial",
        "sufixo",
        "status_validacao",
        "confianca_media",
        "qtd_origens",
        "observacoes",
        "atualizado_em",
    ]
    cols_fila = [
        "id_vinculo",
        "id_original",
        "identificador_original",
        "sistema_origem",
        "cliente",
        "valor_origem",
        "status_origem",
        "data_registro",
        "id_entidade",
        "chave_canonica",
        "tipo_vinculo",
        "regra_aplicada",
        "status_validacao",
        "decisao",
        "confianca",
        "alertas_json",
        "motivos_json",
    ]

    arq_entidades = pasta_saida / "entidades_consolidadas.csv"
    arq_fila = pasta_saida / "fila_revisao_conflitos.csv"
    arq_resumo = pasta_saida / "resumo_execucao.json"

    _exportar_csv(arq_entidades, cols_entidades, entidades)
    _exportar_csv(arq_fila, cols_fila, fila_atencao)

    payload_resumo = {
        "executado_em_utc": datetime.now(timezone.utc).isoformat(),
        "integridade_vinculos_ok": total_orig == total_vinc,
        "total_originais": total_orig,
        "total_vinculos": total_vinc,
        "entidades_por_status": por_status,
        "qtd_fila_revisao_conflitos": len(fila_atencao),
        "ingestao": resumo_ingestao,
        "resolucao": resumo_resolucao,
    }
    arq_resumo.write_text(
        json.dumps(payload_resumo, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "entidades_csv": str(arq_entidades),
        "fila_csv": str(arq_fila),
        "resumo_json": str(arq_resumo),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Executa ingestão, resolução e exportação de identificadores."
    )
    parser.add_argument(
        "--ano-referencia",
        type=int,
        default=None,
        help="Ano de referência para validação de limite superior (ex.: 2026).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=BASE_DIR / "output",
        help="Diretório de saída para CSV e JSON.",
    )
    args = parser.parse_args()

    init_db()
    resumo_ingestao = ingerir_dados_brutos()
    resumo_resolucao = resolver_identificadores(ano_referencia=args.ano_referencia)
    arquivos = gerar_relatorios(resumo_ingestao, resumo_resolucao, args.output_dir)

    print("Ingestão:", resumo_ingestao)
    print("Resolução:", resumo_resolucao)
    print("Relatórios gerados:")
    for chave, caminho in arquivos.items():
        print(f"  - {chave}: {caminho}")


if __name__ == "__main__":
    main()