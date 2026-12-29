import sqlite3
from pathlib import Path
from src.config import DB_PATH

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS registro_original (
    id_original INTEGER PRIMARY KEY AUTOINCREMENT,
    identificador_original TXT,
    sistema_origem TXT NOT NULL,
    data_registro TXT NOT NULL,
    cliente TXT NOT NULL,
    valor_origem REAL NOT NULL,
    status_origem TXT NOT NULL,
    data_recebimento TXT NOT NULL,
    hash_payload TXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS entidade_normalizada (
    id_identidade INTEGER PRIMARY KEY AUTOINCREMENT,
    pais TEXT NOT NULL,
    uf TEXT NOT NULL,
    ano INTEGER NOT NULL,
    sequencial TEXT NOT NULL,
    sufixo TEXT,
    chave_canonica TEXT NOT NULL UNIQUE,
    data_criacao TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vinculo_identificador (
    id_vinculo INTEGER PRIMARY KEY AUTOINCREMENT,
    id_original INTEGER,
    id_entidade INTEGER,
    regra_aplicada TEXT NOT NULL,
    resultado TEXT NOT NULL,
    confianca REAL NOT NULL,
    decisao TEXT NOT NULL,
    detalhes TEXT,
    decidido_por TEXT NOT NULL,
    decidido_em TEXT NOT NULL,
    FOREIGN KEY (id_original) REFERENCES registro_original(id_original),
    FOREIGN KEY (id_entidade) REFERENCES entidade_normalizada(id_entidade)
);

CREATE INDEX IF NOT EXISTS idx_vinculo_original
    ON vinculo_identificador(id_original);

CREATE INDEX IF NOT EXISTS idx_vinculo_entidade
    ON vinculo_identificador(id_entidade);

CREATE INDEX IF NOT EXISTS idx_vinculo_entidade
    ON vinculo_identificador(decisao);
"""

def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_key = ON;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
