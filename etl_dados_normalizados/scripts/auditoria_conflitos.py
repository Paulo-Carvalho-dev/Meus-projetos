import argparse
import json
from src.db import get_connection


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Lista entidades em conflito, revisão manual e registros sem chave."
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=50,
        help="Quantidade máxima de linhas exibidas por seção.",
    )
    args = parser.parse_args()

    with get_connection() as conn:
        entidades = conn.execute(
            """
            SELECT
                chave_canonica,
                status_validacao,
                qtd_origens,
                confianca_media,
                observacoes
            FROM entidade_normalizada
            WHERE status_validacao != 'VALIDO'
            ORDER BY status_validacao, chave_canonica
            LIMIT ?
            """,
            (args.limite,),
        ).fetchall()

        sem_chave = conn.execute(
            """
            SELECT
                v.id_original,
                r.identificador_original,
                r.sistema_origem,
                v.status_validacao,
                v.decisao,
                v.motivos_json
            FROM vinculo_identificador v
            JOIN registro_original r ON r.id_original = v.id_original
            WHERE v.id_entidade IS NULL
            ORDER BY v.id_original
            LIMIT ?
            """,
            (args.limite,),
        ).fetchall()

    print(f"=== Entidades fora de VALIDO ({len(entidades)}) ===")
    for row in entidades:
        obs = json.loads(row["observacoes"] or "{}")
        divergencias = ", ".join(obs.get("divergencias", [])) or "-"
        print(
            f"- {row['chave_canonica']} | {row['status_validacao']} | "
            f"origens={row['qtd_origens']} | conf={row['confianca_media']} | "
            f"divergencias={divergencias}"
        )

    print(f"\n=== Registros sem chave ({len(sem_chave)}) ===")
    for row in sem_chave:
        print(
            f"- id={row['id_original']} | origem={row['sistema_origem']} | "
            f"raw={row['identificador_original']!r} | {row['status_validacao']} ({row['decisao']})"
        )


if __name__ == "__main__":
    main()
