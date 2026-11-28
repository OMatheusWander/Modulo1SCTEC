"""Parâmetros do projeto e leitura das credenciais do arquivo .env.

Todas as constantes usadas pelos scripts do pipeline ficam centralizadas aqui,
para que nenhum valor sensível ou "número mágico" fique espalhado pelo código.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# --------------------------------------------------------------------------
# Caminhos
# --------------------------------------------------------------------------
RAIZ_PROJETO = Path(__file__).resolve().parent.parent
PASTA_DADOS_RAW = RAIZ_PROJETO / "data" / "raw"

# Carrega o .env da raiz do projeto (se existir)
load_dotenv(RAIZ_PROJETO / ".env")

# --------------------------------------------------------------------------
# Banco de dados (somente via .env, nada hardcoded)
# --------------------------------------------------------------------------
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "dbname": os.getenv("DB_NAME", "vendas_kaggle"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# --------------------------------------------------------------------------
# Kaggle
# --------------------------------------------------------------------------
KAGGLE_COMPETICAO = "competitive-data-science-predict-future-sales"

ARQUIVOS = {
    "sales": "sales_train.csv",
    "items": "items.csv",
    "categories": "item_categories.csv",
    "shops": "shops.csv",
}

# --------------------------------------------------------------------------
# Escopo do projeto: 12 primeiros blocos mensais (jan/2013 a dez/2013)
# --------------------------------------------------------------------------
DATE_BLOCK_MIN = 0
DATE_BLOCK_MAX = 11

# --------------------------------------------------------------------------
# Parâmetros de processamento
# --------------------------------------------------------------------------
CHUNK_SIZE = 100_000      # linhas lidas por vez do sales_train.csv
TAMANHO_LOTE = 10_000     # linhas por INSERT em lote no PostgreSQL

# Colunas originais de cada arquivo, na ordem das tabelas Raw
COLUNAS_RAW = {
    "raw_sales": ["date", "date_block_num", "shop_id", "item_id",
                  "item_price", "item_cnt_day"],
    "raw_items": ["item_name", "item_id", "item_category_id"],
    "raw_categories": ["item_category_name", "item_category_id"],
    "raw_shops": ["shop_name", "shop_id"],
}
