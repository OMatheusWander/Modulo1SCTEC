-- =============================================================================
-- Fase 0 — Criação do banco e das 8 tabelas (4 Raw + 4 Silver)
-- Projeto: Pipeline Predict Future Sales (Arquitetura Medallion)
--
-- Execução (psql):
--   psql -U postgres -h localhost -f sql/0_criar_banco.sql
--
-- O script é idempotente: pode ser executado mais de uma vez sem erro.
-- Se usar pgAdmin/DBeaver, crie o database manualmente (bloco 1), conecte-se
-- nele e execute a partir do bloco 2.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Database (CREATE DATABASE não aceita IF NOT EXISTS; usamos \gexec do psql)
-- -----------------------------------------------------------------------------
SELECT 'CREATE DATABASE vendas_kaggle ENCODING ''UTF8'''
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'vendas_kaggle')\gexec

\connect vendas_kaggle

-- -----------------------------------------------------------------------------
-- 2. Camada RAW — cópia fiel dos arquivos (tudo TEXT, sem constraints)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_sales (
    date            TEXT,
    date_block_num  TEXT,
    shop_id         TEXT,
    item_id         TEXT,
    item_price      TEXT,
    item_cnt_day    TEXT
);

CREATE TABLE IF NOT EXISTS raw_items (
    item_name         TEXT,
    item_id           TEXT,
    item_category_id  TEXT
);

CREATE TABLE IF NOT EXISTS raw_categories (
    item_category_name  TEXT,
    item_category_id    TEXT
);

CREATE TABLE IF NOT EXISTS raw_shops (
    shop_name  TEXT,
    shop_id    TEXT
);

