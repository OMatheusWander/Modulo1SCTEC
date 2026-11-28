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

-- -----------------------------------------------------------------------------
-- 3. Camada SILVER — dados limpos, tipados e relacionados
--    Ordem de criação respeita as dependências das FOREIGN KEYs.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS silver_categories (
    item_category_id    INTEGER       NOT NULL,
    item_category_name  VARCHAR(255)  NOT NULL,
    CONSTRAINT pk_silver_categories PRIMARY KEY (item_category_id),
    CONSTRAINT uq_silver_categories_nome UNIQUE (item_category_name)
);

CREATE TABLE IF NOT EXISTS silver_shops (
    shop_id    INTEGER       NOT NULL,
    shop_name  VARCHAR(255)  NOT NULL,
    CONSTRAINT pk_silver_shops PRIMARY KEY (shop_id),
    CONSTRAINT uq_silver_shops_nome UNIQUE (shop_name)
);

CREATE TABLE IF NOT EXISTS silver_items (
    item_id           INTEGER       NOT NULL,
    item_name         VARCHAR(255)  NOT NULL,
    item_category_id  INTEGER       NOT NULL,
    CONSTRAINT pk_silver_items PRIMARY KEY (item_id),
    CONSTRAINT ck_silver_items_nome CHECK (char_length(trim(item_name)) > 0),
    CONSTRAINT fk_silver_items_categoria FOREIGN KEY (item_category_id)
        REFERENCES silver_categories (item_category_id)
);

CREATE TABLE IF NOT EXISTS silver_sales (
    id_venda        BIGSERIAL      NOT NULL,
    data_venda      DATE           NOT NULL,
    date_block_num  INTEGER        NOT NULL,
    shop_id         INTEGER        NOT NULL,
    item_id         INTEGER        NOT NULL,
    item_price      NUMERIC(12,2)  NOT NULL,
    item_cnt_day    NUMERIC(10,3)  NOT NULL,   -- negativos = devoluções (permitido)
    receita_linha   NUMERIC(14,2),             -- item_price * item_cnt_day
    CONSTRAINT pk_silver_sales PRIMARY KEY (id_venda),
    CONSTRAINT ck_silver_sales_preco CHECK (item_price >= 0),
    CONSTRAINT ck_silver_sales_bloco CHECK (date_block_num BETWEEN 0 AND 11),
    CONSTRAINT uq_silver_sales_data_loja_item UNIQUE (data_venda, shop_id, item_id),
    CONSTRAINT fk_silver_sales_loja FOREIGN KEY (shop_id)
        REFERENCES silver_shops (shop_id),
    CONSTRAINT fk_silver_sales_item FOREIGN KEY (item_id)
        REFERENCES silver_items (item_id)
);

-- Índices de apoio às consultas analíticas (FKs não criam índice automaticamente)
CREATE INDEX IF NOT EXISTS ix_silver_items_categoria ON silver_items (item_category_id);
CREATE INDEX IF NOT EXISTS ix_silver_sales_item ON silver_sales (item_id);
CREATE INDEX IF NOT EXISTS ix_silver_sales_bloco ON silver_sales (date_block_num);
