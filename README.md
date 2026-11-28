# Pipeline de Vendas — Predict Future Sales (Python + PostgreSQL)

Projeto avaliativo do Módulo 1 — **Análise de Dados com Python (T8)**.
Pipeline de dados em **Python + PostgreSQL** seguindo a **Arquitetura Medallion (Raw → Silver → Gold)** sobre a base pública *Predict Future Sales* do Kaggle.

---

## 1. Problema de negócio e objetivo

Uma rede de varejo quer organizar seu histórico de vendas para análise. Os arquivos operacionais não estão prontos para uso: datas chegam como texto (`DD.MM.YYYY`), preços e quantidades precisam ser convertidos, tabelas precisam ser relacionadas e o histórico original precisa ser preservado para auditoria.

O objetivo do pipeline é:

1. **Baixar automaticamente** os arquivos da competição no Kaggle (sem download manual);
2. **Preservar** os dados originais na camada **Raw**;
3. **Limpar, tipar e modelar** os dados na camada **Silver**, com PK, FK, NOT NULL, CHECK e UNIQUE;
4. **Responder perguntas de negócio** com SQL, tabelas e gráficos na camada **Gold**.

## 2. Fonte dos dados

- **Kaggle — Predict Future Sales** (competição `competitive-data-science-predict-future-sales`).
- Arquivos utilizados: `sales_train.csv`, `items.csv`, `item_categories.csv` e `shops.csv`.
- Período original: janeiro/2013 a outubro/2015.

### Escopo

Foram usados apenas os **12 primeiros blocos mensais** (`date_block_num` de **0 a 11**, janeiro a dezembro de 2013).
A filtragem é feita **na extração** (`src/1_extrair.py`), durante a leitura em chunks do `sales_train.csv`; os cadastros (itens, categorias e lojas) são carregados completos. O limite fica em `src/config.py` (`DATE_BLOCK_MIN = 0`, `DATE_BLOCK_MAX = 11`).

## 3. Arquitetura

```
 Kaggle (kagglehub)
        │  1_extrair.py  — download + leitura em chunks + filtro 0..11
        ▼
 ┌──────────────┐   raw_sales, raw_items, raw_categories, raw_shops
 │     RAW      │   cópia fiel, todas as colunas TEXT, sem constraints
 └──────┬───────┘
        │  2_transformar.py — conversão de tipos, limpeza, deduplicação, FKs
        ▼
 ┌──────────────┐   silver_categories → silver_shops → silver_items → silver_sales
 │    SILVER    │   tipado, PK/FK/NOT NULL/CHECK/UNIQUE, receita_linha
 └──────┬───────┘
        │  3_analise.ipynb — SQL + pandas + matplotlib/seaborn
        ▼
 ┌──────────────┐   gold_sales_monthly_shop (tabela, 1 linha por mês e loja)
 │     GOLD     │   vw_gold_category_performance (VIEW, 1 linha por categoria)
 └──────────────┘   vw_gold_shop_performance (VIEW, 1 linha por loja)
```

### Diagrama das relações (Silver)

```
 silver_categories                silver_items                       silver_sales
 ─────────────────                ────────────                       ────────────
 PK item_category_id  1 ──── N    PK item_id            1 ──── N     PK id_venda (BIGSERIAL)
    item_category_name (UNIQUE)      item_name (CHECK não vazio)        data_venda
                                  FK item_category_id                   date_block_num (0..11)
                                                                     FK item_id
 silver_shops                                                         FK shop_id
 ────────────                                                           item_price (CHECK >= 0)
 PK shop_id           1 ──────────────────────────────────── N          item_cnt_day (negativo = devolução)
    shop_name (UNIQUE)                                                  receita_linha
                                                                     UNIQUE (data_venda, shop_id, item_id)
```

## 4. Tecnologias

| Tecnologia | Uso |
|---|---|
| Python 3.10+ | linguagem do pipeline |
| PostgreSQL 14+ | banco relacional (Raw, Silver e Gold) |
| pandas | leitura em chunks e transformações |
| psycopg2-binary | conexão e inserção em lote (`execute_values`) |
| python-dotenv | leitura das credenciais do `.env` |
| kagglehub | download automatizado da competição |
| matplotlib / seaborn | gráficos |
| Jupyter | notebook de análise (Gold) |

## 5. Estrutura do repositório

```
├── data/
│   └── raw/                # arquivos do Kaggle (ignorada no Git)
├── notebooks/
│   └── 3_analise.ipynb     # Fase 3 — Gold: perguntas, SQL, gráficos, tabela e VIEWs
├── src/
│   ├── config.py           # parâmetros, leitura do .env, DATE_BLOCK_MAX = 11
│   ├── banco.py            # conexão PostgreSQL e funções de execução/inserção em lote
│   ├── 1_extrair.py        # Fase 1 — download Kaggle + chunks + carga Raw
│   └── 2_transformar.py    # Fase 2 — Raw → Silver
├── sql/
│   └── 0_criar_banco.sql   # Fase 0 — database + 8 tabelas (4 Raw + 4 Silver)
├── .env.example            # modelo das credenciais
├── .gitignore
├── requirements.txt
└── README.md
```

## 6. Como configurar

### 6.1 Ambiente Python

```bash
git clone https://github.com/OMatheusWander/Modulo1SCTEC.git
cd Modulo1SCTEC
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

### 6.2 Credenciais do PostgreSQL (`.env`)

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

Edite o `.env` com os dados do seu PostgreSQL:

```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=vendas_kaggle
DB_USER=postgres
DB_PASSWORD=sua_senha
```

O `.env` está no `.gitignore` e **nunca** é versionado. Mantenha `DB_NAME=vendas_kaggle`, que é o nome criado pelo `0_criar_banco.sql`.

### 6.3 Autenticação no Kaggle

O token do Kaggle é configurado pelo mecanismo oficial da ferramenta, nunca no código:

1. Em <https://www.kaggle.com/settings>, seção **API**, clique em **Create New Token** (baixa o `kaggle.json`).
2. Coloque o arquivo em `~/.kaggle/kaggle.json` (Windows: `C:\Users\<usuario>\.kaggle\kaggle.json`)
   **ou** defina as variáveis de ambiente `KAGGLE_USERNAME` e `KAGGLE_KEY`.
3. Acesse a página da competição e aceite as regras: <https://www.kaggle.com/c/competitive-data-science-predict-future-sales/rules>. Sem esse aceite o download é recusado.

## 7. Como executar

Execute na raiz do projeto, nesta ordem:

```bash
# Fase 0 — cria o database vendas_kaggle e as 8 tabelas (idempotente)
psql -U postgres -h localhost -f sql/0_criar_banco.sql

# Fase 1 — baixa os dados do Kaggle e carrega a camada Raw
python src/1_extrair.py

# Fase 2 — transforma Raw → Silver
python src/2_transformar.py

# Fase 3 — abre o notebook da camada Gold (executar todas as células)
jupyter notebook notebooks/3_analise.ipynb
```

> Usando pgAdmin/DBeaver em vez do `psql`: crie o database `vendas_kaggle`, conecte-se a ele e execute o `0_criar_banco.sql` a partir do bloco 2 (as linhas com `\gexec` e `\connect` são comandos do `psql`).

### O que cada fase faz

**Fase 0 — `0_criar_banco.sql`**
Cria o database e as 8 tabelas. As 4 Raw têm todas as colunas `TEXT` e nenhuma constraint; as 4 Silver são tipadas e declaram, dentro do `CREATE TABLE`, PK, FK, `NOT NULL`, `CHECK (item_price >= 0)`, `CHECK (char_length(trim(item_name)) > 0)`, `UNIQUE (shop_name)`, `UNIQUE (item_category_name)` e `UNIQUE (data_venda, shop_id, item_id)`. Usa `IF NOT EXISTS`, então pode ser executado mais de uma vez.

**Fase 1 — `1_extrair.py`**
- Download com `kagglehub.competition_download(..., output_dir="data/raw")`. Se a rede ou a autenticação falharem e os arquivos já existirem de uma execução anterior, segue com a cópia local e avisa no log.
- Cadastros lidos com `dtype=str` para preservar o texto original (ex.: `02.01.2013`, `999.0`, `1.0`).
- `sales_train.csv` lido em **chunks de 100 mil linhas**; cada chunk é filtrado para `date_block_num` 0–11 e inserido em lote.
- **Idempotência:** `TRUNCATE` das tabelas Raw e recarga completa em **uma única transação**. Se algo falhar, ocorre `ROLLBACK` e nada fica pela metade; reexecutar nunca duplica registros.
- Tratamento de exceções com mensagens orientando o que verificar (credenciais, aceite das regras, conexão com o banco).

**Fase 2 — `2_transformar.py`**
Funções específicas para cada conversão:

| Função | O que faz |
|---|---|
| `converter_data` | `DD.MM.YYYY` → `DATE` |
| `converter_inteiro` | `date_block_num`, `shop_id`, `item_id`, `item_category_id` → `INTEGER` |
| `converter_preco` | `item_price` → `NUMERIC(12,2)` |
| `converter_quantidade` | `item_cnt_day` → `NUMERIC(10,3)`, **mantendo negativos** |
| `calcular_receita` | `receita_linha = item_price * item_cnt_day` |
| `limpar_texto` | remove espaços no início/fim e espaços repetidos em nomes |

Carga na ordem **categories → shops → items → sales**, também com `TRUNCATE` + recarga em uma transação.

### Regras de deduplicação e limpeza

| Situação | Regra aplicada | Motivo |
|---|---|---|
| `item_cnt_day < 0` | **mantido** | representa devolução/ajuste; removê-lo inflaria receita e unidades |
| `item_price < 0` | descartado | viola `CHECK (item_price >= 0)`; devolução é indicada pela quantidade, não pelo preço, então é erro de registro |
| Linha com data, id, preço ou quantidade inválidos | descartada | não cabe nos tipos `NOT NULL` da Silver |
| Duplicata exata (todas as colunas iguais) | mantida 1 cópia | registro repetido |
| Mesmo `(data_venda, shop_id, item_id)` com valores diferentes | mantida a **1ª ocorrência na ordem do arquivo** | exigido pelo `UNIQUE`; regra simples, determinística e auditável |
| Venda com loja ou item inexistente | descartada | integridade referencial (FK) |
| PK repetida nos cadastros | mantida a 1ª ocorrência | exigido pela PK |
| Nome repetido em lojas/categorias (após limpeza de espaços) | mantido o menor id | exigido pelo `UNIQUE` |
| Item com categoria inexistente | descartado | integridade referencial (FK) |

Cada descarte é registrado no log com a quantidade de linhas e o motivo, e o log também informa quantas devoluções foram preservadas.

**Fase 3 — `3_analise.ipynb`**
- Perguntas 1, 2 e 3 respondidas **diretamente com SQL** + tabela + gráfico.
- Criação dos objetos Gold (idempotente, recriados a cada execução), todos com `JOIN` + `GROUP BY`:
  - `gold_sales_monthly_shop` — tabela, **1 linha por mês e loja**: receita líquida, unidades líquidas, unidades devolvidas, itens distintos e linhas de venda. Validada contra a Silver (somas iguais).
  - `vw_gold_category_performance` — VIEW, **1 linha por categoria**: receita líquida, unidades vendidas/líquidas/devolvidas, receita devolvida, taxa de devolução, preço médio.
  - `vw_gold_shop_performance` — VIEW, **1 linha por loja**: itens e categorias distintos, meses ativos, receita.
- Perguntas 4, 5 e 6 respondidas a partir dos objetos Gold, com gráficos e interpretação.

## 8. Perguntas de negócio e principais insights

Definições: **receita líquida** = soma de `receita_linha` (devoluções reduzem a receita); **quantidade líquida** = soma de `item_cnt_day`; valores em rublos (RUB).

| # | Pergunta | Resposta |
|---|---|---|
| 1 | Quais são as 5 lojas com maior receita líquida no período? | _a preencher após a execução com a base completa_ |
| 2 | Quais são os 10 itens com maior quantidade líquida vendida? | _a preencher_ |
| 3 | Qual mês apresentou a maior receita líquida? | _a preencher_ |
| 4 | Quais são as 5 categorias com maior receita líquida? | _a preencher_ |
| 5 | Qual loja comercializou a maior diversidade de itens distintos? | _a preencher_ |
| 6 | Quais categorias apresentaram o maior volume de devoluções? | _a preencher_ |

## 9. Limitações e melhorias futuras

**Limitações**
- Apenas 2013 (blocos 0–11): não permite comparar o mesmo mês entre anos nem medir crescimento anual.
- A regra "1ª ocorrência" para conflitos de `(data_venda, shop_id, item_id)` descarta uma pequena parte das linhas; uma alternativa seria consolidá-las (somar quantidades e receitas).
- Nomes de lojas, itens e categorias estão em russo, e a base não traz custo, então não é possível calcular margem.
- A Raw é recarregada inteira a cada execução (simples e idempotente, mas não incremental).
- Algumas lojas aparecem com nomes quase iguais (ex.: duplicatas de uma mesma loja com sufixos diferentes); foram mantidas como lojas distintas porque têm ids distintos na fonte.

**Melhorias futuras**
- Carga incremental por `date_block_num` e uso de `COPY` para acelerar a Raw.
- Tabela de auditoria com as linhas descartadas na Silver.
- Tradução/normalização de nomes e unificação de lojas duplicadas.
- Orquestração (Airflow/Prefect), testes automatizados e Docker Compose para o PostgreSQL.
- Ampliar o escopo para toda a série (blocos 0–33) e modelos de previsão de vendas.

---

Autor: **Matheus Wander** — Projeto Avaliativo Módulo 1, SCTEC.
