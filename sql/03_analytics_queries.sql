USE novamart_dw;

-- 1. Monthly Revenue Growth (MoM % using LAG)
WITH monthly_rev AS (
    SELECT
        d.year_num,
        d.month_num,
        d.month_name,
        ROUND(SUM(f.total_revenue), 2) AS monthly_revenue
    FROM fact_sales f
    JOIN dim_date d ON f.date_key = d.date_key
    GROUP BY d.year_num, d.month_num, d.month_name
)
SELECT
    year_num,
    month_num,
    month_name,
    monthly_revenue,
    LAG(monthly_revenue) OVER (ORDER BY year_num, month_num) AS prev_month_revenue,
    ROUND(
        (
            (monthly_revenue - LAG(monthly_revenue) OVER (ORDER BY year_num, month_num))
            / NULLIF(LAG(monthly_revenue) OVER (ORDER BY year_num, month_num), 0)
        ) * 100,
        2
    ) AS mom_growth_pct
FROM monthly_rev
ORDER BY year_num, month_num;

-- 2. Top 3 Best-Selling Products per Category within Each Region
WITH regional_product_sales AS (
    SELECT
        s.region,
        p.category_name,
        p.product_name,
        SUM(f.quantity_sold) AS units_sold,
        ROUND(SUM(f.total_revenue), 2) AS revenue
    FROM fact_sales f
    JOIN dim_store s ON f.store_sk = s.store_sk
    JOIN dim_product p ON f.product_sk = p.product_sk
    GROUP BY s.region, p.category_name, p.product_name
),
ranked_products AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY region, category_name
            ORDER BY units_sold DESC, revenue DESC
        ) AS rnk
    FROM regional_product_sales
)
SELECT region, category_name, product_name, units_sold, revenue, rnk
FROM ranked_products
WHERE rnk <= 3
ORDER BY region, category_name, rnk;

-- 3. Customer Segmentation (Gold / Silver / Bronze by Lifetime Spend)
WITH customer_spend AS (
    SELECT
        c.customer_sk,
        c.full_name,
        c.city,
        ROUND(COALESCE(SUM(f.total_revenue), 0), 2) AS lifetime_spend
    FROM dim_customer c
    LEFT JOIN fact_sales f ON c.customer_sk = f.customer_sk
    WHERE c.is_current = TRUE
    GROUP BY c.customer_sk, c.full_name, c.city
)
SELECT
    customer_sk,
    full_name,
    city,
    lifetime_spend,
    CASE
        WHEN lifetime_spend >= 50000 THEN 'Gold'
        WHEN lifetime_spend >= 15000 THEN 'Silver'
        ELSE 'Bronze'
    END AS spend_tier
FROM customer_spend
ORDER BY lifetime_spend DESC;

-- 4. Weekend vs. Weekday Performance
SELECT
    CASE WHEN d.is_weekend = TRUE THEN 'Weekend' ELSE 'Weekday' END AS day_type,
    COUNT(DISTINCT f.order_id) AS total_orders,
    SUM(f.quantity_sold) AS units_sold,
    ROUND(SUM(f.total_revenue), 2) AS total_revenue,
    ROUND(SUM(f.total_revenue) / NULLIF(COUNT(DISTINCT f.order_id), 0), 2) AS avg_order_value
FROM fact_sales f
JOIN dim_date d ON f.date_key = d.date_key
GROUP BY d.is_weekend;