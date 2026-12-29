from dataclasses import dataclass, field
import re
import unicodedata
from typing import Optional

from src.config import ANO_MINIMO, PAIS_PADRAO, UFS_BRASIL

_DASH_RE = re.compile(r"[\u2010-\u2015\u2212]")
_PAREN_PAIS_RE = re.compile(r"\(([A-Za-z]{2})\)\s*$")

# Ex.: BR-SP-2024/000123-A, br_sp_2024_123a, BR.RJ.24.987, SP 2024 123 A (BR)
_ESTRUTURADO_RE = re.compile(
    r"^\s*(?:([A-Z]{2})\s*[-_./\s]\s*)?"
    r"([A-Z]{2})\s*[-_./\s]\s*"
    r"(\d{2,4})"
    r"(?:\s*[-_./\s]\s*(\d+))?"
    r"(?:\s*[-_./\s-]?\s*([A-Z]))?"
    r"(?:\s*\(([A-Z]{2})\))?\s*$"
)

# Ex.: BRSP2024000123A, BRMS2023000045
_COMPACTO_RE = re.compile(
    r"^([A-Z]{2})([A-Z]{2})(\d{4})(\d+)([A-Z]?)$"
)


@dataclass(frozen=True)
class ResultadoParse:
    pais: Optional[str] = None
    uf: Optional[str] = None
    ano: Optional[int] = None
    sequencial: Optional[str] = None
    sufixo: Optional[str] = None
    chave_canonica: Optional[str] = None
    parse_ok: bool = False
    confianca_parse: float = 0.0
    regra_parse: str = "SEM_MATCH"
    alertas: list[str] = field(default_factory=list)


def _expandir_ano(ano_raw: str, alertas: list[str]) -> Optional[int]:
    valor = int(ano_raw)
    if len(ano_raw) == 4:
        return valor
    if len(ano_raw) == 2:
        ano_expandido = 2000 + valor if valor <= 69 else 1900 + valor
        alertas.append(f"ANO_2_DIGITOS:{ano_raw}->{ano_expandido}")
        return ano_expandido
    alertas.append(f"ANO_FORMATO_INVALIDO:{ano_raw}")
    return None


def _normalizar_sequencial(seq_raw: Optional[str], alertas: list[str]) -> Optional[str]:
    if not seq_raw:
        return None
    if not seq_raw.isdigit():
        alertas.append(f"SEQUENCIAL_NAO_NUMERICO:{seq_raw}")
        return None
    normalizado = seq_raw.zfill(6)
    if normalizado != seq_raw:
        alertas.append(f"SEQUENCIAL_ZERO_ESQUERDA:{seq_raw}->{normalizado}")
    return normalizado


def _montar_chave_canonica(
    pais: Optional[str],
    uf: Optional[str],
    ano: Optional[int],
    sequencial: Optional[str],
    sufixo: Optional[str],
) -> Optional[str]:
    if not (pais and uf and ano is not None and sequencial):
        return None
    base = f"{pais}-{uf}-{ano:04d}-{sequencial}"
    return f"{base}-{sufixo}" if sufixo else base


def _detectar_ocr_em_sequencial(texto_limpo: str, alertas: list[str]) -> str:
    # Ex.: BR-SP-2024/0OO123 -> detecta 'O' após separador em trecho numérico
    def _subst(match: re.Match[str]) -> str:
        trecho = match.group(0)
        corrigido = trecho.replace("O", "0")
        if corrigido != trecho:
            alertas.append(f"OCR_O_PARA_0:{trecho}->{corrigido}")
        return corrigido

    return re.sub(r"(?<=[/\-_])\s*[0O]{2,}[0-9O]+\b", _subst, texto_limpo)


def parse_identificador(identificador: Optional[str]) -> ResultadoParse:
    if identificador is None or not identificador.strip():
        return ResultadoParse(
            regra_parse="IDENTIFICADOR_VAZIO",
            alertas=["IDENTIFICADOR_AUSENTE"],
        )

    alertas: list[str] = []
    texto = unicodedata.normalize("NFKC", identificador).strip()
    if texto != identificador:
        alertas.append("UNICODE_NORMALIZADO")

    texto_tracos = _DASH_RE.sub("-", texto).upper()
    if texto_tracos != texto.upper():
        alertas.append("TRAVESSOES_UNIFICADOS")

    # Extrai país entre parênteses no final, ex.: "SP 2024 123 A (BR)"
    pais_parenteses: Optional[str] = None
    match_paren = _PAREN_PAIS_RE.search(texto_tracos)
    if match_paren:
        pais_parenteses = match_paren.group(1).upper()
        texto_tracos = texto_tracos[: match_paren.start()].strip()
        alertas.append(f"PAIS_EM_PARENTESES:{pais_parenteses}")

    texto_ocr = _detectar_ocr_em_sequencial(texto_tracos, alertas)

    pais: Optional[str] = None
    uf: Optional[str] = None
    ano: Optional[int] = None
    sequencial: Optional[str] = None
    sufixo: Optional[str] = None
    regra = "SEM_MATCH"

    # 1) Tenta formato estruturado com separadores
    m_est = _ESTRUTURADO_RE.match(texto_ocr)
    if m_est:
        pais_raw, uf_raw, ano_raw, seq_raw, suf_raw, pais_fim = m_est.groups()
        pais = (pais_raw or pais_fim or pais_parenteses or PAIS_PADRAO).upper()
        uf = uf_raw.upper()
        ano = _expandir_ano(ano_raw, alertas)
        sequencial = _normalizar_sequencial(seq_raw, alertas)
        sufixo = suf_raw.upper() if suf_raw else None
        regra = "REGEX_ESTRUTURADO"
    else:
        # 2) Tenta formato compacto sem separadores
        compacto = re.sub(r"[^A-Z0-9]", "", texto_ocr)
        m_cmp = _COMPACTO_RE.match(compacto)
        if m_cmp:
            pais_raw, uf_raw, ano_raw, seq_raw, suf_raw = m_cmp.groups()
            pais = (pais_parenteses or pais_raw).upper()
            uf = uf_raw.upper()
            ano = _expandir_ano(ano_raw, alertas)
            sequencial = _normalizar_sequencial(seq_raw, alertas)
            sufixo = suf_raw.upper() if suf_raw else None
            regra = "REGEX_COMPACTO"
        else:
            alertas.append("FORMATO_NAO_RECONHECIDO")
            return ResultadoParse(
                regra_parse="SEM_MATCH",
                confianca_parse=0.0,
                alertas=alertas,
            )

    if sequencial is None:
        alertas.append("SEQUENCIAL_AUSENTE")

    if ano is not None and ano < ANO_MINIMO:
        alertas.append(f"ANO_ABAIXO_MINIMO:{ano}")

    if uf not in UFS_BRASIL:
        alertas.append(f"UF_DESCONHECIDA:{uf}")

    if pais != PAIS_PADRAO:
        alertas.append(f"PAIS_FORA_PADRAO:{pais}")

    chave = _montar_chave_canonica(pais, uf, ano, sequencial, sufixo)
    parse_ok = chave is not None

    confianca = 1.0 if parse_ok else 0.0
    if any(a.startswith("OCR_O_PARA_0") for a in alertas):
        confianca -= 0.35
    if any(a.startswith("ANO_2_DIGITOS") for a in alertas):
        confianca -= 0.15
    if any(a.startswith("SEQUENCIAL_ZERO_ESQUERDA") for a in alertas):
        confianca -= 0.05
    if any(a.startswith(("UF_DESCONHECIDA", "PAIS_FORA_PADRAO", "SEQUENCIAL_AUSENTE")) for a in alertas):
        confianca -= 0.40

    texto_sem_espacos = re.sub(r"\s+", "", texto_ocr)
    if len(texto_sem_espacos) <= 11 and regra == "REGEX_COMPACTO":
        alertas.append("FORMATO_SUSPEITO_CURTO")
        confianca -= 0.40

    confianca = max(0.0, min(1.0, round(confianca, 2)))

    return ResultadoParse(
        pais=pais,
        uf=uf,
        ano=ano,
        sequencial=sequencial,
        sufixo=sufixo,
        chave_canonica=chave,
        parse_ok=parse_ok,
        confianca_parse=confianca,
        regra_parse=regra,
        alertas=alertas,
    )