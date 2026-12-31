USE novamart_dw;

SELECT * FROM dim_customer;
SELECT
    customer_nk,
    COUNT(*) AS total_versions
FROM dim_customer
GROUP BY customer_nk
HAVING COUNT(*) > 1;


SELECT
    customer_sk,
    customer_nk,
    full_name,
    city,
    effective_from,
    effective_to,
    is_current
FROM dim_customer
WHERE customer_nk = 101
ORDER BY effective_from;



SELECT
    customer_nk,
    COUNT(*) AS current_versions
FROM dim_customer
WHERE is_current = 1
GROUP BY customer_nk
HAVING COUNT(*) > 1;


SELECT
    COUNT(*) AS historical_records
FROM dim_customer
WHERE is_current = 0;


SELECT
    customer_nk,
    COUNT(*) AS total_versions,
    SUM(is_current = 1) AS current_versions,
    SUM(is_current = 0) AS historical_versions
FROM dim_customer
GROUP BY customer_nk
ORDER BY total_versions DESC;