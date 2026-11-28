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


# --------------------------------------------------------------------------
# Funções de deduplicação / integridade
# --------------------------------------------------------------------------
def descartar(df: pd.DataFrame, mascara: pd.Series, motivo: str, tabela: str) -> pd.DataFrame:
    """Remove as linhas marcadas e registra quantas foram descartadas e por quê."""
    qtd = int(mascara.sum())
    if qtd:
        logger.warning("%s: %d linha(s) descartada(s) — %s", tabela, qtd, motivo)
    return df.loc[~mascara]


def deduplicar_cadastro(df: pd.DataFrame, chave: str, nome: str, tabela: str,
                        nome_unico: bool) -> pd.DataFrame:
    """Aplica as regras de PK e UNIQUE dos cadastros."""
    df = descartar(df, df[chave].isna() | (df[nome] == ""), "chave ou nome vazio", tabela)
    df = descartar(df, df.duplicated(subset=[chave], keep="first"),
                   f"{chave} repetido (mantida a 1ª ocorrência)", tabela)
    if nome_unico:
        df = df.sort_values(chave)
        df = descartar(df, df.duplicated(subset=[nome], keep="first"),
                       f"{nome} repetido (mantido o menor {chave})", tabela)
    longos = df[nome].str.len() > TAMANHO_MAX_NOME
    if longos.any():
        logger.warning("%s: %d nome(s) truncado(s) para %d caracteres",
                       tabela, int(longos.sum()), TAMANHO_MAX_NOME)
        df[nome] = df[nome].str.slice(0, TAMANHO_MAX_NOME).str.rstrip()
    return df.sort_values(chave).reset_index(drop=True)


# --------------------------------------------------------------------------
# Transformações por tabela
# --------------------------------------------------------------------------
def transformar_categorias(raw: pd.DataFrame) -> pd.DataFrame:
    df = pd.DataFrame({
        "item_category_id": converter_inteiro(raw["item_category_id"]),
        "item_category_name": limpar_texto(raw["item_category_name"]),
    })
    return deduplicar_cadastro(df, "item_category_id", "item_category_name",
                               "silver_categories", nome_unico=True)


def transformar_lojas(raw: pd.DataFrame) -> pd.DataFrame:
    df = pd.DataFrame({
        "shop_id": converter_inteiro(raw["shop_id"]),
        "shop_name": limpar_texto(raw["shop_name"]),
    })
    return deduplicar_cadastro(df, "shop_id", "shop_name", "silver_shops",
                               nome_unico=True)


def transformar_itens(raw: pd.DataFrame, categorias: pd.DataFrame) -> pd.DataFrame:
    df = pd.DataFrame({
        "item_id": converter_inteiro(raw["item_id"]),
        "item_name": limpar_texto(raw["item_name"]),
        "item_category_id": converter_inteiro(raw["item_category_id"]),
    })
    df = deduplicar_cadastro(df, "item_id", "item_name", "silver_items",
                             nome_unico=False)
    sem_categoria = ~df["item_category_id"].isin(categorias["item_category_id"])
    return descartar(df, sem_categoria, "categoria inexistente (FK)",
                     "silver_items").reset_index(drop=True)


def transformar_vendas(raw: pd.DataFrame, lojas: pd.DataFrame,
                       itens: pd.DataFrame) -> pd.DataFrame:
    tabela = "silver_sales"
    df = pd.DataFrame({
        "data_venda": converter_data(raw["date"]),
        "date_block_num": converter_inteiro(raw["date_block_num"]),
        "shop_id": converter_inteiro(raw["shop_id"]),
        "item_id": converter_inteiro(raw["item_id"]),
        "item_price": converter_preco(raw["item_price"]),
        "item_cnt_day": converter_quantidade(raw["item_cnt_day"]),
    })

    df = descartar(df, df.isna().any(axis=1), "valor inválido na conversão de tipos", tabela)
    df = descartar(df, ~df["date_block_num"].between(DATE_BLOCK_MIN, DATE_BLOCK_MAX),
                   "date_block_num fora do escopo 0–11", tabela)
    df = descartar(df, df["item_price"] < 0, "item_price negativo (CHECK >= 0)", tabela)
    df = descartar(df, df.duplicated(keep="first"), "duplicata exata", tabela)

    chave = ["data_venda", "shop_id", "item_id"]
    df = descartar(df, df.duplicated(subset=chave, keep="first"),
                   "conflito em UNIQUE (data_venda, shop_id, item_id); mantida a 1ª ocorrência",
                   tabela)
    df = descartar(df, ~df["shop_id"].isin(lojas["shop_id"]), "loja inexistente (FK)", tabela)
    df = descartar(df, ~df["item_id"].isin(itens["item_id"]), "item inexistente (FK)", tabela)

    devolucoes = int((df["item_cnt_day"] < 0).sum())
    logger.info("%s: %d linha(s) de devolução (item_cnt_day < 0) preservadas", tabela, devolucoes)

    df["receita_linha"] = calcular_receita(df["item_price"], df["item_cnt_day"])
    return df.sort_values(chave).reset_index(drop=True)


# --------------------------------------------------------------------------
# Leitura da Raw e carga da Silver
# --------------------------------------------------------------------------
def ler_raw(tabela: str) -> pd.DataFrame:
    """Lê uma tabela Raw preservando a ordem física de inserção (ordem do arquivo)."""
    df = consultar(f"SELECT * FROM {tabela} ORDER BY ctid")
    logger.info("%s: %d linhas lidas", tabela, len(df))
    return df


def carregar_silver(tabelas: dict[str, pd.DataFrame]) -> None:
    """Recarrega a Silver em uma transação, respeitando a ordem referencial."""
    ordem = ["silver_categories", "silver_shops", "silver_items", "silver_sales"]
    with transacao() as conexao:
        truncar_tabelas(conexao, ordem)
        for tabela in ordem:
            inserir_dataframe(conexao, tabela, tabelas[tabela])
            logger.info("%s: %d linhas carregadas", tabela, contar_linhas(conexao, tabela))


def main() -> int:
    inicio = time.perf_counter()
    try:
        categorias = transformar_categorias(ler_raw("raw_categories"))
        lojas = transformar_lojas(ler_raw("raw_shops"))
        itens = transformar_itens(ler_raw("raw_items"), categorias)
        vendas = transformar_vendas(ler_raw("raw_sales"), lojas, itens)

        carregar_silver({
            "silver_categories": categorias,
            "silver_shops": lojas,
            "silver_items": itens,
            "silver_sales": vendas,
        })
    except Exception as erro:  # noqa: BLE001
        logger.error("Fase 2 interrompida: %s", erro)
        return 1
    logger.info("Fase 2 concluída em %.1f s.", time.perf_counter() - inicio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
