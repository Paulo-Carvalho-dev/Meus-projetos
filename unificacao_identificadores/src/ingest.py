import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from src.config import DADOS_TXR_PATH
from src.db import get_connection


@dataclass(frozen=True)
class RegistroBrutoEntrada:
    numero_linha: int
    identificador_original: Optional[str]
    sistema_origem: str
    data_registro: str
    cliente: str
    valor_origem: float
    status_origem: str


def parse_valor_br(valor_str: str) -> float:
    limpo = valor_str.strip()
    if "," in limpo:
        limpo = limpo.replace(",", "").replace(",", ".")
    return float(Decimal(limpo))


def normalizador_indentificador_bruto(raw_cell: str) -> Optional[str]:
    texto = raw_cell.strip()
    if texto.startswith("`") and texto.endswith("`") and len(texto) >= 2:
        texto = texto[1:-1]
    if texto == "" or texto.lower() in {"_(vazio)_", "vazio", "null", "none"}:
        return None
    return texto


def calcular_hash_payload(item: RegistroBrutoEntrada) -> str:
    payload = "|".join([
        item.identificador_original or "",
        item.sistema_origem.strip(),
        item.data_registro.strip(),
        item.cliente.strip(),
        f"{item.valor_origem:.2f}",
        item.status_origem.strip(),  
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ler_dados_markdown(caminho: Path = DADOS_TXR_PATH) -> list[RegistroBrutoEntrada]:
    if not caminho.exists():
        raise FileNotFoundError(f'Arquivo de entrada não encontrado: {caminho}')

    conteudo = caminho.read_text(encoding="utf-8")
    registro: list[RegistroBrutoEntrada] = []

    for linha in conteudo.splitlines():
        linha_strip = linha.strip()
        if not linha_strip.startswith("|"):
            continue

        partes = [c.strip() for c in linha_strip.strip("|").split("|")]
        if len(partes) < 7:
            continue

        if not re.fullmatch(r"\d+", partes[0]):
            continue

        numero_linha = int(partes[0])
        identificador = normalizador_indentificador_bruto(partes[1])
        sistema = partes[2]
        data_registro = partes[3]
        cliente = partes[4]
        valor = parse_valor_br(partes[5])
        status = partes[6]

        registro.append(
            RegistroBrutoEntrada(
                numero_linha=numero_linha,
                identificador_original=identificador,
                sistema_origem=sistema,
                data_registro=data_registro,
                cliente=cliente,
                valor_origem=valor,
                status_origem=status,
            )
        )

    return registro


def ingerir_dados_brutos(caminho: Path = DADOS_TXR_PATH) -> dict[str, int]:
    registro = ler_dados_markdown(caminho)
    data_recebimento = datetime.now(timezone.utc).isoformat()

    inseridos = 0
    ignorados_duplicados = 0

    with get_connection() as conn:
        for item in registro:
            hash_payload = calcular_hash_payload(item)
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO registro_original (
                    identificador_original,
                    sistema_origem,
                    data_registro,
                    cliente,
                    valor_origem,
                    status_origem,
                    data_recebimento,
                    hash_payload
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.identificador_original,
                    item.sistema_origem,
                    item.data_registro,
                    item.cliente,
                    item.valor_origem,
                    item.status_origem,
                    data_recebimento,
                    hash_payload,
                ),
            )
            if cursor.rowcount > 0:
                inseridos += 1
            else:
                ignorados_duplicados += 1

        conn.commit()
    return {
        "linha": len(registro),
        "inseridos": inseridos,
        "ignorados_duplicados": ignorados_duplicados,
    }

