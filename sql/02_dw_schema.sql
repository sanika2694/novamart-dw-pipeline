DROP DATABASE IF EXISTS novamart_dw;
CREATE DATABASE novamart_dw CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE novamart_dw;

CREATE TABLE dim_date (
    date_key INT PRIMARY KEY,
    full_date DATE NOT NULL UNIQUE,
    day_of_month TINYINT NOT NULL,
    month_num TINYINT NOT NULL,
    month_name VARCHAR(15) NOT NULL,
    quarter_num TINYINT NOT NULL,
    year_num SMALLINT NOT NULL,
    is_weekend BOOLEAN NOT NULL
);

CREATE TABLE dim_customer (
    customer_sk INT AUTO_INCREMENT PRIMARY KEY,
    customer_nk INT NOT NULL,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(150) NOT NULL,
    city VARCHAR(100) NOT NULL,
    loyalty_tier VARCHAR(20) NOT NULL,
    signup_date DATE NOT NULL,
    effective_from DATE NOT NULL,
    effective_to DATE NOT NULL DEFAULT '9999-12-31',
    is_current BOOLEAN NOT NULL DEFAULT TRUE,
    row_hash CHAR(64) NOT NULL
);

CREATE TABLE dim_product (
    product_sk INT AUTO_INCREMENT PRIMARY KEY,
    product_nk INT NOT NULL UNIQUE,
    sku VARCHAR(50) NOT NULL,
    product_name VARCHAR(150) NOT NULL,
    category_name VARCHAR(100) NOT NULL,
    category_group VARCHAR(50) NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL
);

CREATE TABLE dim_store (
    store_sk INT AUTO_INCREMENT PRIMARY KEY,
    store_nk INT NOT NULL UNIQUE,
    store_name VARCHAR(120) NOT NULL,
    city VARCHAR(100) NOT NULL,
    region VARCHAR(20) NOT NULL,
    store_type VARCHAR(20) NOT NULL,
    manager_name VARCHAR(120) NOT NULL
);

CREATE TABLE fact_sales (
    sales_sk BIGINT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    order_item_id INT NOT NULL UNIQUE,
    date_key INT NOT NULL,
    customer_sk INT NOT NULL,
    product_sk INT NOT NULL,
    store_sk INT NOT NULL,
    quantity_sold INT NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    discount_amount DECIMAL(10, 2) NOT NULL,
    total_revenue DECIMAL(12, 2) NOT NULL,
    CONSTRAINT fk_fact_date FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    CONSTRAINT fk_fact_customer FOREIGN KEY (customer_sk) REFERENCES dim_customer(customer_sk),
    CONSTRAINT fk_fact_product FOREIGN KEY (product_sk) REFERENCES dim_product(product_sk),
    CONSTRAINT fk_fact_store FOREIGN KEY (store_sk) REFERENCES dim_store(store_sk)
);

CREATE INDEX idx_dim_customer_nk_curr ON dim_customer(customer_nk, is_current);
CREATE INDEX idx_fact_date_key ON fact_sales(date_key);
CREATE INDEX idx_fact_customer_sk ON fact_sales(customer_sk);
CREATE INDEX idx_fact_product_sk ON fact_sales(product_sk);
CREATE INDEX idx_fact_store_sk ON fact_sales(store_sk);