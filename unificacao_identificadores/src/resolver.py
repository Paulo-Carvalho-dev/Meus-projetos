from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from sqlite3 import Connection

from src.db import get_connection
from src.parser import ResultadoParse, parse_identificador
from src.validator import ResultadoValidacao, validar_identificador


@dataclass
class _LinhaAvaliada:
    row: dict
    parsed: ResultadoParse
    validacao: ResultadoValidacao


def _garantir_colunas_entidade(conn: Connection) -> None:
    cols = {
        r["name"]
        for r in conn.execute("PRAGMA table_info(entidade_normalizada)").fetchall()
    }
    adicoes = {
        "status_validacao": "TEXT DEFAULT 'PENDENTE'",
        "confianca_media": "REAL DEFAULT 0.0",
        "qtd_origens": "INTEGER DEFAULT 0",
        "observacoes": "TEXT",
        "atualizado_em": "TEXT",
    }
    for nome, tipo in adicoes.items():
        if nome not in cols:
            conn.execute(f"ALTER TABLE entidade_normalizada ADD COLUMN {nome} {tipo}")


def _garantir_colunas_vinculo(conn: Connection) -> None:
    cols = {
        r["name"]
        for r in conn.execute("PRAGMA table_info(vinculo_identificador)").fetchall()
    }
    adicoes = {
        "chave_canonica_detectada": "TEXT",
        "status_validacao": "TEXT",
        "confianca": "REAL DEFAULT 0.0",
        "alertas_json": "TEXT",
        "motivos_json": "TEXT",
        "tipo_vinculo": "TEXT",
    }
    for nome, tipo in adicoes.items():
        if nome not in cols:
            conn.execute(f"ALTER TABLE vinculo_identificador ADD COLUMN {nome} {tipo}")


def _detectar_divergencias(itens: list[_LinhaAvaliada]) -> list[str]:
    if len(itens) <= 1:
        return []

    divergencias: list[str] = []
    campos = ("cliente", "valor_origem", "status_origem", "data_registro")
    for campo in campos:
        valores = {item.row[campo] for item in itens}
        if len(valores) > 1:
            divergencias.append(f"DIVERGENCIA_{campo.upper()}")
    return divergencias


def _mapear_decisao(status: str) -> str:
    if status == "VALIDO":
        return "ACEITO"
    if status == "CONFLITO":
        return "CONFLITO"
    if status == "REJEITADO":
        return "REJEITADO"
    return "REVISAO_MANUAL"


def resolver_identificadores(ano_referencia: int | None = None) -> dict[str, int]:
    agora = datetime.now(timezone.utc).isoformat()
    grupos_canonicos: dict[str, list[_LinhaAvaliada]] = defaultdict(list)
    sem_chave: list[_LinhaAvaliada] = []

    with get_connection() as conn:
        _garantir_colunas_entidade(conn)
        _garantir_colunas_vinculo(conn)

        rows = conn.execute(
            """
            SELECT
                id_original,
                identificador_original,
                sistema_origem,
                data_registro,
                cliente,
                valor_origem,
                status_origem
            FROM registro_original
            ORDER BY id_original
            """
        ).fetchall()

        for row in rows:
            row_dict = dict(row)
            parsed = parse_identificador(row_dict["identificador_original"])
            validacao = validar_identificador(parsed, ano_referencia=ano_referencia)
            avaliado = _LinhaAvaliada(row=row_dict, parsed=parsed, validacao=validacao)

            if parsed.chave_canonica:
                grupos_canonicos[parsed.chave_canonica].append(avaliado)
            else:
                sem_chave.append(avaliado)

        conn.execute("DELETE FROM vinculo_identificador")
        conn.execute("DELETE FROM entidade_normalizada")

        entidades_criadas = 0
        entidades_em_conflito = 0
        vinculos_criados = 0
        registros_sem_chave = 0

        for chave, itens in sorted(grupos_canonicos.items()):
            divergencias = _detectar_divergencias(itens)
            primeiro = itens[0].parsed

            todos_validos = all(i.validacao.valido for i in itens)
            if divergencias:
                status_entidade = "CONFLITO"
                entidades_em_conflito += 1
            elif todos_validos:
                status_entidade = "VALIDO"
            else:
                status_entidade = "REVISAO_MANUAL"

            confianca_media = round(
                sum(i.validacao.confianca_final for i in itens) / len(itens),
                2,
            )
            if divergencias:
                confianca_media = min(confianca_media, 0.50)

            obs = {
                "divergencias": divergencias,
                "origens_ids": [i.row["id_original"] for i in itens],
            }

            cursor = conn.execute(
                """
                INSERT INTO entidade_normalizada (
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
                    data_criacao,
                    atualizado_em
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chave,
                    primeiro.pais,
                    primeiro.uf,
                    primeiro.ano,
                    primeiro.sequencial,
                    primeiro.sufixo,
                    status_entidade,
                    confianca_media,
                    len(itens),
                    json.dumps(obs, ensure_ascii=False),
                    agora,
                    agora,
                ),
            )
            id_entidade = cursor.lastrowid
            entidades_criadas += 1

            for item in itens:
                status_item = "CONFLITO" if divergencias else item.validacao.status
                tipo_vinculo = (
                    "CONFLITO_CANONICO"
                    if divergencias
                    else ("UNIFICADO" if len(itens) > 1 else "DIRETO")
                )
                regra_aplicada = (
                    f"{item.parsed.regra_parse}:CONFLITO"
                    if divergencias
                    else item.parsed.regra_parse
                )
                motivos_completos = item.validacao.motivos + divergencias
                detalhes_json = json.dumps(
                    {
                        "alertas": item.parsed.alertas,
                        "motivos": motivos_completos,
                    },
                    ensure_ascii=False,
                )

                conn.execute(
                    """
                    INSERT INTO vinculo_identificador (
                        id_original,
                        id_entidade,
                        regra_aplicada,
                        resultado,
                        confianca,
                        decisao,
                        detalhes,
                        decidido_por,
                        decidido_em,
                        chave_canonica_detectada,
                        status_validacao,
                        alertas_json,
                        motivos_json,
                        tipo_vinculo
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.row["id_original"],
                        id_entidade,
                        regra_aplicada,
                        status_item,
                        item.validacao.confianca_final,
                        _mapear_decisao(status_item),
                        detalhes_json,
                        "resolver_automatico",
                        agora,
                        chave,
                        status_item,
                        json.dumps(item.parsed.alertas, ensure_ascii=False),
                        json.dumps(motivos_completos, ensure_ascii=False),
                        tipo_vinculo,
                    ),
                )
                vinculos_criados += 1

        for item in sem_chave:
            status_item = item.validacao.status
            detalhes_json = json.dumps(
                {
                    "alertas": item.parsed.alertas,
                    "motivos": item.validacao.motivos,
                },
                ensure_ascii=False,
            )

            conn.execute(
                """
                INSERT INTO vinculo_identificador (
                    id_original,
                    id_entidade,
                    regra_aplicada,
                    resultado,
                    confianca,
                    decisao,
                    detalhes,
                    decidido_por,
                    decidido_em,
                    chave_canonica_detectada,
                    status_validacao,
                    alertas_json,
                    motivos_json,
                    tipo_vinculo
                )
                VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, 'SEM_CHAVE')
                """,
                (
                    item.row["id_original"],
                    item.parsed.regra_parse,
                    status_item,
                    item.validacao.confianca_final,
                    _mapear_decisao(status_item),
                    detalhes_json,
                    "resolver_automatico",
                    agora,
                    status_item,
                    json.dumps(item.parsed.alertas, ensure_ascii=False),
                    json.dumps(item.validacao.motivos, ensure_ascii=False),
                ),
            )
            vinculos_criados += 1
            registros_sem_chave += 1

        conn.commit()

    return {
        "total_originais": len(rows),
        "entidades_criadas": entidades_criadas,
        "entidades_em_conflito": entidades_em_conflito,
        "vinculos_criados": vinculos_criados,
        "registros_sem_chave": registros_sem_chave,
    }