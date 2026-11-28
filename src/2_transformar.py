"""Fase 2 — Transformação Raw → Silver.

Lê as tabelas raw_* (tudo texto), converte tipos, higieniza textos, aplica as
regras de deduplicação e de integridade referencial e carrega as tabelas
silver_* na ordem: categories → shops → items → sales.

Regras de deduplicação e limpeza (documentadas também no README):

Cadastros (categories, shops, items)
  * Linhas com chave ou nome nulo/vazio após a conversão são descartadas.
  * Chave primária repetida: mantém-se a PRIMEIRA ocorrência do arquivo.
  * Nome repetido (UNIQUE em shop_name / item_category_name), após remover
    espaços excedentes: mantém-se o registro de MENOR id.
  * Item cuja categoria não existe em silver_categories é descartado (FK).

Vendas (sales)
  * Linhas com data, ids, preço ou quantidade inválidos são descartadas.
  * item_cnt_day negativo é MANTIDO: representa devolução/ajuste.
  * item_price negativo viola CHECK (item_price >= 0); não é devolução (a
    devolução é sinalizada pela quantidade), e sim erro de cadastro: descartado.
  * Duplicatas exatas (todas as colunas iguais) são removidas.
  * Conflitos restantes em UNIQUE (data_venda, shop_id, item_id) — mesmo dia,
    loja e item com preço/quantidade diferentes: mantém-se a PRIMEIRA
    ocorrência na ordem original do arquivo. Os descartes são registrados no log.
  * Vendas com shop_id ou item_id inexistentes nos cadastros são descartadas (FK).

Idempotência: TRUNCATE das Silver + recarga completa em uma única transação.

Uso:
    python src/2_transformar.py
"""

import logging
import sys
import time

import pandas as pd

from banco import consultar, contar_linhas, inserir_dataframe, transacao, truncar_tabelas
from config import DATE_BLOCK_MAX, DATE_BLOCK_MIN

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("transformar")

TAMANHO_MAX_NOME = 255  # VARCHAR(255) da Silver


# --------------------------------------------------------------------------
# Funções de conversão
# --------------------------------------------------------------------------
def converter_data(serie: pd.Series) -> pd.Series:
    """Converte texto DD.MM.YYYY em data (valores inválidos viram NaT)."""
    return pd.to_datetime(serie.str.strip(), format="%d.%m.%Y", errors="coerce").dt.date


def converter_inteiro(serie: pd.Series) -> pd.Series:
    """Converte texto em inteiro (aceita '12' e '12.0'); inválidos viram <NA>."""
    numero = pd.to_numeric(serie.str.strip(), errors="coerce")
    inteiro = numero.where(numero == numero.round())  # descarta frações
    return inteiro.astype("Int64")


def converter_preco(serie: pd.Series) -> pd.Series:
    """Converte item_price para numérico com 2 casas (NUMERIC(12,2))."""
    return pd.to_numeric(serie.str.strip(), errors="coerce").round(2)


def converter_quantidade(serie: pd.Series) -> pd.Series:
    """Converte item_cnt_day para numérico com 3 casas (NUMERIC(10,3)).

    Valores negativos são preservados: representam devoluções/ajustes.
    """
    return pd.to_numeric(serie.str.strip(), errors="coerce").round(3)


def calcular_receita(preco: pd.Series, quantidade: pd.Series) -> pd.Series:
    """receita_linha = item_price * item_cnt_day (negativa em devoluções)."""
    return (preco * quantidade).round(2)


def limpar_texto(serie: pd.Series) -> pd.Series:
    """Remove espaços no início/fim e espaços repetidos no meio do texto."""
    return serie.fillna("").str.split().str.join(" ")


