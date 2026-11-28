"""Conexão com o PostgreSQL e funções utilitárias de execução e inserção em lote."""

import logging
from contextlib import contextmanager

import pandas as pd
import psycopg2
from psycopg2 import sql
from psycopg2.extras import execute_values

from config import DB_CONFIG, TAMANHO_LOTE

logger = logging.getLogger(__name__)


def conectar():
    """Abre uma conexão com o banco configurado no .env."""
    try:
        return psycopg2.connect(**DB_CONFIG)
    except psycopg2.OperationalError as erro:
        logger.error(
            "Não foi possível conectar ao PostgreSQL em %s:%s/%s. "
            "Verifique o arquivo .env e se o banco foi criado (sql/0_criar_banco.sql).",
            DB_CONFIG["host"], DB_CONFIG["port"], DB_CONFIG["dbname"],
        )
        raise erro


@contextmanager
def transacao():
    """Context manager que faz COMMIT ao final ou ROLLBACK em caso de erro."""
    conexao = conectar()
    try:
        yield conexao
        conexao.commit()
    except Exception:
        conexao.rollback()
        logger.exception("Erro durante a transação. ROLLBACK executado.")
        raise
    finally:
        conexao.close()


def executar(conexao, comando, parametros=None):
    """Executa um comando SQL (DDL/DML) sem retorno."""
    with conexao.cursor() as cursor:
        cursor.execute(comando, parametros)


def truncar_tabelas(conexao, tabelas):
    """Esvazia tabelas (reinicia sequências) para garantir cargas idempotentes."""
    comando = sql.SQL("TRUNCATE TABLE {} RESTART IDENTITY CASCADE").format(
        sql.SQL(", ").join(sql.Identifier(t) for t in tabelas)
    )
    executar(conexao, comando)


def inserir_em_lote(conexao, tabela, colunas, linhas, tamanho_lote=TAMANHO_LOTE):
    """Insere uma lista de tuplas na tabela usando execute_values em lotes.

    Retorna a quantidade de linhas inseridas.
    """
    if not linhas:
        return 0
    comando = sql.SQL("INSERT INTO {} ({}) VALUES %s").format(
        sql.Identifier(tabela),
        sql.SQL(", ").join(sql.Identifier(c) for c in colunas),
    )
    with conexao.cursor() as cursor:
        execute_values(cursor, comando.as_string(conexao), linhas,
                       page_size=tamanho_lote)
    return len(linhas)


def inserir_dataframe(conexao, tabela, df, tamanho_lote=TAMANHO_LOTE):
    """Insere um DataFrame (colunas = colunas da tabela). NaN vira NULL."""
    df_limpo = df.astype(object).where(pd.notna(df), None)
    linhas = list(df_limpo.itertuples(index=False, name=None))
    return inserir_em_lote(conexao, tabela, list(df.columns), linhas, tamanho_lote)


def consultar(comando, parametros=None):
    """Executa um SELECT e devolve o resultado como DataFrame."""
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            cursor.execute(comando, parametros)
            colunas = [desc[0] for desc in cursor.description]
            return pd.DataFrame(cursor.fetchall(), columns=colunas)
    finally:
        conexao.close()


def contar_linhas(conexao, tabela):
    """Retorna o número de linhas de uma tabela."""
    with conexao.cursor() as cursor:
        cursor.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(tabela)))
        return cursor.fetchone()[0]
