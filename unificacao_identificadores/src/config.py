from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = BASE_DIR / "data" / "raw"
DB_PATH = BASE_DIR / "dados.db"
DADOS_TXR_PATH = DATA_RAW_DIR / "dados.txt"

UFS_BRASIL = frozenset({
    "AC", "AL", "AP", "AM", "BA", "CE", "DF",
    "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS",
    "RO", "RR", "SC", "SP", "SE", "TO",
})

PAIS_PADRAO = "BR"
ANO_MINIMO = 1900
