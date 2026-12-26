from dataclasses import dataclass
from datetime import datetime, timezone

from src.config import ANO_MINIMO, PAIS_PADRAO, UFS_BRASIL
from src.parser import ResultadoParse


@dataclass(frozen=True)
class ResultadoValidacao:
    valido: bool
    status: str  # "VALIDO" | "REVISAO_MANUAL" | "REJEITADO"
    motivos: list[str]
    confianca_final: float


_ALERTAS_BLOQUEANTES = {
    "IDENTIFICADOR_AUSENTE",
    "FORMATO_NAO_RECONHECIDO",
    "SEQUENCIAL_AUSENTE",
    "FORMATO_SUSPEITO_CURTO",
}


def validar_identificador(
    parsed: ResultadoParse,
    ano_referencia: int | None = None,
) -> ResultadoValidacao:
    motivos: list[str] = []
    ano_atual = ano_referencia or datetime.now(timezone.utc).year
    identificador_ausente = "IDENTIFICADOR_AUSENTE" in parsed.alertas

    if not parsed.parse_ok or not parsed.chave_canonica:
        motivos.append("Identificador não interpretado")

    for alerta in parsed.alertas:
        codigo = alerta.split(":", 1)[0]
        if codigo in _ALERTAS_BLOQUEANTES:
            motivos.append(f"Alerta bloqueante: {alerta}")

    if parsed.pais != PAIS_PADRAO:
        motivos.append(f"País fora do padrão: {parsed.pais}")

    if parsed.uf not in UFS_BRASIL:
        motivos.append(f"UF inválida: {parsed.uf}")

    if parsed.ano is None or not (ANO_MINIMO <= parsed.ano <= ano_atual):
        motivos.append(f"Ano fora do intervalo permitido: {parsed.ano}")

    seq = parsed.sequencial
    if not seq or not seq.isascii() or not seq.isdigit():
        motivos.append("Sequencial ausente ou inválido")

    suf = parsed.sufixo
    if suf is not None and (len(suf) != 1 or not suf.isascii() or not suf.isalpha()):
        motivos.append(f"Sufixo inválido: {suf}")

    if not motivos:
        status = "VALIDO"
        confianca_final = parsed.confianca_parse
    elif identificador_ausente:
        status = "REJEITADO"
        confianca_final = 0.0
    else:
        status = "REVISAO_MANUAL"
        confianca_final = round(min(parsed.confianca_parse, 0.59), 2)

    return ResultadoValidacao(
        valido=(status == "VALIDO"),
        status=status,
        motivos=motivos,
        confianca_final=confianca_final,
    )