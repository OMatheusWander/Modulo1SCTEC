"""Fase 1 — Extração (Kaggle) e carga da camada Raw.

Etapas:
1. Baixa os arquivos da competição Predict Future Sales com kagglehub.
2. Lê os cadastros (items, item_categories, shops) como texto.
3. Lê sales_train.csv em chunks, mantendo apenas date_block_num de 0 a 11.
4. Carrega as tabelas raw_* preservando nomes, formatos e conteúdo originais.

Idempotência: todas as tabelas Raw são esvaziadas (TRUNCATE) e recarregadas
dentro de UMA única transação. Se qualquer etapa falhar, é feito ROLLBACK e
o estado anterior é mantido; reexecutar nunca duplica registros.

Uso:
    python src/1_extrair.py
"""

import logging
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd

from banco import contar_linhas, inserir_dataframe, transacao, truncar_tabelas
from config import (ARQUIVOS, CHUNK_SIZE, COLUNAS_RAW, DATE_BLOCK_MAX,
                    DATE_BLOCK_MIN, KAGGLE_COMPETICAO, PASTA_DADOS_RAW)

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("extrair")


# --------------------------------------------------------------------------
# Download
# --------------------------------------------------------------------------
def arquivos_presentes(pasta: Path) -> bool:
    """Verifica se os quatro CSVs usados no projeto já estão na pasta."""
    return all((pasta / nome).exists() for nome in ARQUIVOS.values())


def extrair_zips(pasta: Path) -> None:
    """Descompacta eventuais .zip baixados (alguns arquivos vêm compactados)."""
    for arquivo_zip in pasta.glob("*.zip"):
        with zipfile.ZipFile(arquivo_zip) as zf:
            zf.extractall(pasta)
        logger.info("Arquivo %s descompactado.", arquivo_zip.name)


def baixar_dados_kaggle(pasta: Path = PASTA_DADOS_RAW) -> Path:
    """Baixa a competição do Kaggle via kagglehub para data/raw.

    A autenticação usa o mecanismo oficial do Kaggle (kaggle.json ou variáveis
    de ambiente KAGGLE_USERNAME/KAGGLE_KEY). Nenhum token fica no código.
    Se o download falhar mas os arquivos já existirem localmente (execução
    anterior), o pipeline segue com a cópia local.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        import kagglehub

        logger.info("Baixando competição '%s' do Kaggle...", KAGGLE_COMPETICAO)
        caminho = kagglehub.competition_download(KAGGLE_COMPETICAO,
                                                 output_dir=str(pasta))
        logger.info("Download concluído em: %s", caminho)
        caminho = Path(caminho)
        if caminho.is_dir() and caminho.resolve() != pasta.resolve():
            # Garante que os arquivos fiquem em data/raw
            for nome in ARQUIVOS.values():
                origem = caminho / nome
                if origem.exists() and not (pasta / nome).exists():
                    (pasta / nome).write_bytes(origem.read_bytes())
    except Exception as erro:  # noqa: BLE001 - qualquer falha de rede/autenticação
        if arquivos_presentes(pasta):
            logger.warning("Falha no download (%s). Usando arquivos já existentes "
                           "em %s.", erro, pasta)
        else:
            logger.error(
                "Não foi possível baixar os dados do Kaggle: %s\n"
                "Verifique: (1) credenciais em ~/.kaggle/kaggle.json ou variáveis "
                "KAGGLE_USERNAME/KAGGLE_KEY; (2) se você aceitou as regras da "
                "competição em https://www.kaggle.com/c/%s/rules",
                erro, KAGGLE_COMPETICAO,
            )
            raise

    extrair_zips(pasta)
    if not arquivos_presentes(pasta):
        faltando = [n for n in ARQUIVOS.values() if not (pasta / n).exists()]
        raise FileNotFoundError(f"Arquivos não encontrados em {pasta}: {faltando}")
    return pasta


# --------------------------------------------------------------------------
# Leitura
# --------------------------------------------------------------------------
def ler_csv_texto(caminho: Path, colunas: list[str]) -> pd.DataFrame:
    """Lê um CSV inteiro mantendo TODOS os valores como texto (fidelidade Raw)."""
    df = pd.read_csv(caminho, dtype=str, keep_default_na=False, encoding="utf-8")
    validar_colunas(df, colunas, caminho.name)
    return df[colunas]


def validar_colunas(df: pd.DataFrame, esperadas: list[str], nome: str) -> None:
    """Garante que o arquivo tem as colunas esperadas."""
    faltando = set(esperadas) - set(df.columns)
    if faltando:
        raise ValueError(f"{nome}: colunas ausentes {sorted(faltando)}")


def filtrar_escopo(chunk: pd.DataFrame) -> pd.DataFrame:
    """Mantém apenas date_block_num entre DATE_BLOCK_MIN e DATE_BLOCK_MAX.

    A conversão numérica é usada só para o filtro; o valor gravado na Raw
    continua sendo o texto original.
    """
    bloco = pd.to_numeric(chunk["date_block_num"], errors="coerce")
    return chunk[bloco.between(DATE_BLOCK_MIN, DATE_BLOCK_MAX)]


def carregar_vendas_em_chunks(conexao, caminho: Path) -> tuple[int, int]:
    """Lê sales_train.csv em chunks, filtra o escopo e insere em raw_sales.

    Retorna (linhas_lidas, linhas_carregadas).
    """
    colunas = COLUNAS_RAW["raw_sales"]
    lidas = carregadas = 0
    leitor = pd.read_csv(caminho, dtype=str, keep_default_na=False,
                         chunksize=CHUNK_SIZE, encoding="utf-8")
    for numero, chunk in enumerate(leitor, start=1):
        validar_colunas(chunk, colunas, caminho.name)
        no_escopo = filtrar_escopo(chunk[colunas])
        inserir_dataframe(conexao, "raw_sales", no_escopo)
        lidas += len(chunk)
        carregadas += len(no_escopo)
        logger.info("Chunk %d: %d lidas | %d no escopo (acumulado: %d)",
                    numero, len(chunk), len(no_escopo), carregadas)
    return lidas, carregadas


# --------------------------------------------------------------------------
# Carga Raw
# --------------------------------------------------------------------------
def carregar_raw(pasta: Path) -> None:
    """Recarrega as quatro tabelas Raw em uma única transação (idempotente)."""
    cadastros = {
        "raw_categories": ARQUIVOS["categories"],
        "raw_shops": ARQUIVOS["shops"],
        "raw_items": ARQUIVOS["items"],
    }
    with transacao() as conexao:
        truncar_tabelas(conexao, list(COLUNAS_RAW.keys()))
        logger.info("Tabelas Raw esvaziadas para recarga idempotente.")

        for tabela, arquivo in cadastros.items():
            df = ler_csv_texto(pasta / arquivo, COLUNAS_RAW[tabela])
            inserir_dataframe(conexao, tabela, df)
            logger.info("%s: %d linhas carregadas de %s", tabela, len(df), arquivo)

        lidas, carregadas = carregar_vendas_em_chunks(conexao, pasta / ARQUIVOS["sales"])
        logger.info("raw_sales: %d linhas lidas, %d carregadas (date_block_num %d a %d)",
                    lidas, carregadas, DATE_BLOCK_MIN, DATE_BLOCK_MAX)

        for tabela in COLUNAS_RAW:
            logger.info("Conferência | %s: %d linhas", tabela,
                        contar_linhas(conexao, tabela))


def main() -> int:
    inicio = time.perf_counter()
    try:
        pasta = baixar_dados_kaggle()
        carregar_raw(pasta)
    except Exception as erro:  # noqa: BLE001
        logger.error("Fase 1 interrompida: %s", erro)
        return 1
    logger.info("Fase 1 concluída em %.1f s.", time.perf_counter() - inicio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
