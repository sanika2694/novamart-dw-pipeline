# NovaMart Retail Sales & Inventory Data Warehouse Pipeline

An end-to-end Operational-to-Analytical (OLTP-to-OLAP) Data Engineering pipeline built for **NovaMart**. This project models a normalized 3NF operational database (`novamart_oltp`), transforms and cleanses messy transactional records using an Object-Oriented Python ETL pipeline, loads a dimensional Star Schema Data Warehouse (`novamart_dw`) with Slowly Changing Dimensions (SCD Type 2), runs analytical SQL queries, and provides an interactive Streamlit BI dashboard.

---

## Architecture Overview

```text
+-----------------------+       +-----------------------------------+       +------------------------+
|  Synthetic Generator  | ----> |       novamart_oltp (3NF)         | ----> |   Python OOP ETL       |
| scripts/generate_data |       | categories, products, customers,  |       | BaseETL -> Dim/Fact    |
+-----------------------+       | stores, orders, order_items       |       | Cleansing + SCD Type 2 |
                                +-----------------------------------+       +------------------------+
                                                                                        |
                                                                                        v
+-----------------------+       +-----------------------------------+       +------------------------+
|  Streamlit BI App     | <---- |       novamart_dw (Star)          | <---- |  Execution Metrics Log |
|  dashboard/app.py     |       | dim_date, dim_customer,           |       | logs/etl_pipeline.log  |
+-----------------------+       | dim_product, dim_store,           |       +------------------------+
                                | fact_sales                        |
                                +-----------------------------------+
```

### Entity-Relationship & Star Schema Diagrams
* **Operational EER Diagram (`novamart_oltp`)**: ![OLTP EER Diagram](docs/oltp_eer_diagram.png)
* **Data Warehouse Star Schema (`novamart_dw`)**: ![DW Star Schema](docs/dw_star_schema.png)

---

## Repository Structure

```text
novamart-dw-pipeline/
├── app/                         # Optional app directory
├── dashboard/
│   └── app.py                   # Interactive Streamlit & Plotly BI dashboard
├── docs/
│   ├── oltp_eer_diagram.png     # Exported MySQL Workbench EER diagram
│   └── dw_star_schema.png       # Exported MySQL Workbench Star Schema diagram
├── etl/
│   ├── __init__.py
│   ├── db_manager.py            # Connection pooling, transactions, custom exceptions
│   ├── base_etl.py              # Abstract BaseETL class with runtime & row metrics
│   ├── dimension_etl.py         # DateDimensionETL, CustomerETL (SCD2), ProductETL, StoreETL
│   ├── fact_etl.py              # SalesETL (key mapping, discount cleansing, revenue calc)
│   └── main.py                  # Pipeline orchestrator & file/console logger
├── logs/
│   └── etl_pipeline.log         # Structured ETL execution logs
├── scripts/
│   └── generate_data.py         # Deterministic synthetic OLTP data + anomaly generator
├── sql/
│   ├── 01_oltp_schema.sql       # Phase 1: 3NF operational DDL
│   ├── 02_dw_schema.sql         # Phase 2: Star Schema dimensional DDL & indexes
│   └── 03_analytics_queries.sql # Phase 4: MoM growth, DENSE_RANK, segmentation, weekend SQL
├── .env.example                 # Environment variable template
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Key Engineering Highlights

1. **Normalized Operational Schema (`novamart_oltp`)**:
   * 6 core tables (`categories`, `products`, `customers`, `stores`, `orders`, `order_items`) with foreign-key constraints and indexes.
2. **Controlled Synthetic Data & Anomalies (`scripts/generate_data.py`)**:
   * Uses `Faker` and `random` with seed `42` across 10 retail categories, 80 products, 260+ customers, 12 stores, 750 orders, and ~1,850+ order items.
   * Intentionally injects ~8% `NULL` emails, ~10% inconsistent casing/whitespace, ~3% duplicate customer rows, and ~2% negative discounts.
3. **Star Schema Data Warehouse (`novamart_dw`)**:
   * **`dim_date`**: Pre-populated calendar dimension (`YYYYMMDD` integer surrogate keys, weekday/weekend flags).
   * **`dim_customer`**: **SCD Type 2** tracking (`effective_from`, `effective_to`, `is_current`, SHA-256 `row_hash`) to preserve historical customer city/loyalty tier changes.
   * **`dim_product`**: Denormalized product + category + category group attributes.
   * **`dim_store`**: Store location, region, store type, and manager details.
   * **`fact_sales`**: Surrogate-keyed fact table with `quantity_sold`, `unit_price`, `discount_amount`, and derived `total_revenue`.
4. **Object-Oriented Python ETL (`etl/`)**:
   * **Abstraction & Inheritance**: `BaseETL` (`abc.ABC`) enforces `extract()`, `transform()`, and `load()` across all dimension and fact loaders.
   * **Encapsulation**: `DatabaseManager` loads credentials from `.env` and manages MySQL connection pools and context-managed transactions.
   * **Data Quality & Logging**: Standardizes casing/whitespace, imputes `unknown@novamart.local`, deduplicates customer records while remapping duplicate customer orders to surviving surrogate keys, clips negative discounts to `0.00`, and logs metrics to `logs/etl_pipeline.log`.
5. **Interactive Streamlit Dashboard (`dashboard/app.py`)**:
   * One-click ETL execution trigger, live SCD Type 2 testing simulator, theme and font-scale controls, KPI cards, and interactive Plotly charts covering all analytical queries.

---

## Local Setup & Execution Guide

### 1. Prerequisites
* Python 3.10+
* MySQL Server 8.0+ & MySQL Workbench
* Git

### 2. Clone & Configure Environment
```bash
git clone https://github.com/<your-username>/novamart-dw-pipeline.git
cd novamart-dw-pipeline

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux / Git Bash:
# source .venv/bin/activate

pip install -r requirements.txt
```

Create your local `.env` file from `.env.example` and update `DB_PASSWORD`:
```bash
cp .env.example .env
```

### 3. Create Databases (Phase 1 & Phase 2)
Run the DDL scripts in MySQL Workbench or via terminal:

**Windows PowerShell:**
```powershell
Get-Content sql/01_oltp_schema.sql | mysql -h 127.0.0.1 -u root -p
Get-Content sql/02_dw_schema.sql | mysql -h 127.0.0.1 -u root -p
```

**macOS / Linux / Git Bash:**
```bash
mysql -h 127.0.0.1 -u root -p < sql/01_oltp_schema.sql
mysql -h 127.0.0.1 -u root -p < sql/02_dw_schema.sql
```

### 4. Seed Operational Data & Run ETL (Phase 3)
```bash
python scripts/generate_data.py
python -m etl.main
```
Check `logs/etl_pipeline.log` to verify extracted, cleaned, and loaded row counts with `errors=0`.

### 5. Run Analytical SQL Queries (Phase 4)
**Windows PowerShell:**
```powershell
Get-Content sql/03_analytics_queries.sql | mysql -h 127.0.0.1 -u root -p
```

**macOS / Linux / Git Bash:**
```bash
mysql -h 127.0.0.1 -u root -p < sql/03_analytics_queries.sql
```

### 6. Launch the Interactive Streamlit Dashboard
```bash
streamlit run dashboard/app.py
```
Open `http://localhost:8501` in your browser.

---

## Version Control Note
All project phases and deliverables were developed and committed directly on the `main` branch as a single-developer repository without separate feature branches.