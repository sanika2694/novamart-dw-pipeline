import json
import os
import sys
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from etl.db_manager import DatabaseManager
from etl.main import run_pipeline

load_dotenv()

st.set_page_config(page_title="NovaMart Data Warehouse", page_icon="🏬", layout="wide")

PALETTES = {
    "Vibrant Coral & Navy": {
        "seq": ["#0F172A", "#FF5A5F", "#00A699", "#FC642D", "#6366F1", "#EC4899", "#0EA5E9", "#10B981", "#F59E0B", "#8B5CF6"],
        "hero": "#0F172A",
        "accent": "#FF5A5F",
        "secondary": "#00A699",
        "tier": {"Gold": "#F59E0B", "Silver": "#64748B", "Bronze": "#FC642D"},
        "channel": {"Store": "#0F172A", "Web": "#00A699", "App": "#FF5A5F"},
        "bg_tint": "#F8FAFC",
    },
    "Emerald & Amber": {
        "seq": ["#064E3B", "#10B981", "#F59E0B", "#0284C7", "#14B8A6", "#D97706", "#3B82F6", "#65A30D", "#6366F1", "#E11D48"],
        "hero": "#064E3B",
        "accent": "#10B981",
        "secondary": "#F59E0B",
        "tier": {"Gold": "#F59E0B", "Silver": "#475569", "Bronze": "#059669"},
        "channel": {"Store": "#064E3B", "Web": "#10B981", "App": "#F59E0B"},
        "bg_tint": "#F0FDF4",
    },
    "Royal Violet & Cyan": {
        "seq": ["#4C1D95", "#06B6D4", "#EC4899", "#7C3AED", "#3B82F6", "#14B8A6", "#F97316", "#A855F7", "#0EA5E9", "#F43F5E"],
        "hero": "#4C1D95",
        "accent": "#06B6D4",
        "secondary": "#EC4899",
        "tier": {"Gold": "#EC4899", "Silver": "#64748B", "Bronze": "#7C3AED"},
        "channel": {"Store": "#4C1D95", "Web": "#06B6D4", "App": "#EC4899"},
        "bg_tint": "#FAF5FF",
    },
}

FONT_SCALES = {
    "Compact": {"base": 13, "kpi": 1.25, "chart": 11, "title": 15, "height": 390},
    "Standard": {"base": 15, "kpi": 1.45, "chart": 12, "title": 17, "height": 430},
    "Large": {"base": 17, "kpi": 1.7, "chart": 14, "title": 19, "height": 470},
}


@st.cache_resource
def get_managers():
    oltp_name = os.getenv("OLTP_DB", "novamart_oltp")
    dw_name = os.getenv("DW_DB", "novamart_dw")
    try:
        oltp = DatabaseManager(database=oltp_name)
        dw = DatabaseManager(database=dw_name)
    except TypeError:
        oltp = DatabaseManager()
        dw = DatabaseManager()
        for attr in ("database", "db_name", "schema"):
            if hasattr(oltp, attr):
                setattr(oltp, attr, oltp_name)
            if hasattr(dw, attr):
                setattr(dw, attr, dw_name)
    return oltp, dw


def query_df(db: DatabaseManager, sql: str, params=None) -> pd.DataFrame:
    with db.get_cursor(dictionary=True) as cur:
        cur.execute(sql, params or ())
        rows = cur.fetchall()
    return pd.DataFrame(rows)


oltp_db, dw_db = get_managers()

with st.sidebar:
    st.header("🎨 Appearance & Typography")
    palette_name = st.selectbox("Color Theme", list(PALETTES.keys()), index=0)
    font_scale_name = st.select_slider("Interactive Font Size", options=list(FONT_SCALES.keys()), value="Standard")

    st.header("⚙️ Pipeline Control")
    if st.button("🚀 Run Full ETL Pipeline", use_container_width=True, type="primary"):
        with st.spinner("Extracting from OLTP, cleansing anomalies, and loading Star Schema..."):
            metrics = run_pipeline()
            st.cache_resource.clear()
            st.success("ETL completed!")
            st.dataframe(pd.DataFrame(metrics), use_container_width=True, hide_index=True)

    st.divider()
    st.header("🔍 Analytical & Customer Filters")
    stores_df = query_df(dw_db, "SELECT DISTINCT region FROM dim_store ORDER BY region")
    regions = stores_df["region"].tolist() if not stores_df.empty else []
    selected_regions = st.multiselect("Store Regions", options=regions, default=regions)

    years_df = query_df(
        dw_db,
        "SELECT DISTINCT d.year_num FROM fact_sales f JOIN dim_date d ON f.date_key = d.date_key ORDER BY d.year_num",
    )
    years = years_df["year_num"].tolist() if not years_df.empty else []
    selected_years = st.multiselect("Years", options=years, default=years)

    cats_df = query_df(dw_db, "SELECT DISTINCT category_name FROM dim_product ORDER BY category_name")
    categories = cats_df["category_name"].tolist() if not cats_df.empty else []
    selected_categories = st.multiselect("Product Categories", options=categories, default=categories)

    cities_df = query_df(dw_db, "SELECT DISTINCT city FROM dim_customer WHERE city IS NOT NULL ORDER BY city")
    cities = cities_df["city"].tolist() if not cities_df.empty else []
    selected_cities = st.multiselect("Customer Cities", options=cities, default=cities)

    tiers_df = query_df(dw_db, "SELECT DISTINCT loyalty_tier FROM dim_customer WHERE loyalty_tier IS NOT NULL ORDER BY loyalty_tier")
    loyalty_tiers = tiers_df["loyalty_tier"].tolist() if not tiers_df.empty else []
    selected_tiers = st.multiselect("Loyalty Tiers", options=loyalty_tiers, default=loyalty_tiers)

    customer_search = st.text_input(
        "Search Customer (ID, Name, or Email)",
        placeholder="e.g. 12 or Aarav or @gmail.com",
    ).strip()

    chart_metric = st.radio(
        "Bar Chart Metric",
        options=["revenue", "units_sold", "discount_amount"],
        format_func=lambda x: {
            "revenue": "Net Revenue (₹)",
            "units_sold": "Units Sold",
            "discount_amount": "Discounts (₹)",
        }[x],
    )

palette = PALETTES[palette_name]
fs = FONT_SCALES[font_scale_name]

st.markdown(
    f"""
    <style>
        html, body, [class*="css"] {{
            font-size: {fs["base"]}px;
        }}
        .block-container {{
            padding-top: 1.6rem;
            padding-bottom: 2.5rem;
        }}
        .hero-banner {{
            background: linear-gradient(120deg, {palette["hero"]} 0%, {palette["accent"]} 100%);
            color: #FFFFFF;
            padding: 20px 24px;
            border-radius: 14px;
            margin-bottom: 18px;
            box-shadow: 0 6px 18px rgba(15, 23, 42, 0.12);
        }}
        .hero-banner h1 {{
            margin: 0;
            font-size: {fs["kpi"] + 0.45:.2f}rem;
            color: #FFFFFF;
        }}
        .hero-banner p {{
            margin: 6px 0 0 0;
            opacity: 0.92;
            font-size: {fs["base"] * 0.95:.1f}px;
        }}
        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 14px;
            margin: 12px 0 22px 0;
        }}
        @media (max-width: 1100px) {{
            .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
        }}
        .kpi-card {{
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-top: 4px solid {palette["accent"]};
            border-radius: 12px;
            padding: 15px 17px;
            box-shadow: 0 3px 10px rgba(15, 23, 42, 0.05);
        }}
        .kpi-label {{
            font-size: {fs["base"] * 0.76:.1f}px;
            font-weight: 700;
            color: #64748b;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-bottom: 6px;
        }}
        .kpi-value {{
            font-size: {fs["kpi"]:.2f}rem;
            font-weight: 800;
            color: #0f172a;
            line-height: 1.2;
        }}
        .kpi-sub {{
            font-size: {fs["base"] * 0.82:.1f}px;
            color: #64748b;
            margin-top: 5px;
        }}
        button[data-baseweb="tab"] {{
            font-size: {fs["base"] * 0.95:.1f}px !important;
            font-weight: 600 !important;
            padding: 10px 16px !important;
        }}
    </style>
    <div class="hero-banner">
        <h1>🏬 NovaMart Operational-to-Analytical Data Warehouse</h1>
        <p>Interactive ETL Orchestrator, Data Quality Monitor &amp; Star Schema BI Dashboard</p>
    </div>
    """,
    unsafe_allow_html=True,
)


def kpi_card(label: str, value: str, sub: str = "") -> str:
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    return f'<div class="kpi-card"><div class="kpi-label">{label}</div><div class="kpi-value">{value}</div>{sub_html}</div>'


def style_chart(fig, height: int | None = None, show_legend: bool = True, text_fmt: str = ".2s", is_pie: bool = False):
    h = height or fs["height"]
    fig.update_layout(
        template="plotly_white",
        height=h,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Segoe UI, Arial, sans-serif", size=fs["chart"], color="#1E293B"),
        title=dict(
            text=f"<b>{fig.layout.title.text or ''}</b>",
            font=dict(size=fs["title"], color="#0F172A"),
            x=0.0,
            xanchor="left",
            y=0.98,
            yanchor="top",
        ),
        margin=dict(l=20, r=20, t=108 if show_legend else 76, b=64),
        showlegend=show_legend,
        legend=dict(
            title=None,
            orientation="h",
            yanchor="bottom",
            y=1.06,
            xanchor="left",
            x=0.0,
            font=dict(size=max(10, fs["chart"] - 1)),
            bgcolor="rgba(255,255,255,0.92)",
        ),
        hoverlabel=dict(bgcolor="#0F172A", font_color="#FFFFFF", font_size=fs["chart"]),
    )
    if not is_pie:
        fig.update_traces(
            cliponaxis=False,
            texttemplate=f"%{{value:{text_fmt}}}" if text_fmt else None,
            textposition="outside",
            textfont=dict(size=max(10, fs["chart"] - 1), color="#334155"),
            selector=dict(type="bar"),
        )
        fig.update_xaxes(showgrid=False, linecolor="#CBD5E1", tickfont=dict(size=fs["chart"]), title_font=dict(size=fs["chart"] + 1))
        fig.update_yaxes(showgrid=True, gridcolor="#E2E8F0", zerolinecolor="#CBD5E1", tickfont=dict(size=fs["chart"]), title_font=dict(size=fs["chart"] + 1))
    return fig


if not selected_regions or not selected_years or not selected_categories or not selected_cities or not selected_tiers:
    st.warning("Select at least one Region, Year, Category, Customer City, and Loyalty Tier in the sidebar (or run the ETL pipeline first).")
    st.stop()

reg_ph = ",".join(["%s"] * len(selected_regions))
yr_ph = ",".join(["%s"] * len(selected_years))
cat_ph = ",".join(["%s"] * len(selected_categories))
city_ph = ",".join(["%s"] * len(selected_cities))
tier_ph = ",".join(["%s"] * len(selected_tiers))

base_where = f"""
    s.region IN ({reg_ph})
    AND d.year_num IN ({yr_ph})
    AND p.category_name IN ({cat_ph})
    AND c.city IN ({city_ph})
    AND c.loyalty_tier IN ({tier_ph})
"""
filter_params: list = (
    list(selected_regions)
    + list(selected_years)
    + list(selected_categories)
    + list(selected_cities)
    + list(selected_tiers)
)

if customer_search:
    if customer_search.isdigit():
        base_where += " AND (c.customer_nk = %s OR c.customer_sk = %s)"
        filter_params.extend([int(customer_search), int(customer_search)])
    else:
        like_term = f"%{customer_search}%"
        base_where += " AND (LOWER(c.full_name) LIKE LOWER(%s) OR LOWER(c.email) LIKE LOWER(%s) OR LOWER(c.city) LIKE LOWER(%s))"
        filter_params.extend([like_term, like_term, like_term])

filter_params_tuple = tuple(filter_params)

kpi_sql = f"""
    SELECT
        ROUND(COALESCE(SUM(f.total_revenue), 0), 2) AS net_revenue,
        ROUND(COALESCE(SUM(f.quantity_sold * f.unit_price), 0), 2) AS gross_revenue,
        COUNT(DISTINCT f.order_id) AS orders,
        COALESCE(SUM(f.quantity_sold), 0) AS units,
        ROUND(COALESCE(SUM(f.discount_amount), 0), 2) AS discounts,
        ROUND(COALESCE(SUM(f.total_revenue) / NULLIF(COUNT(DISTINCT f.order_id), 0), 0), 2) AS aov,
        COUNT(DISTINCT p.category_name) AS active_categories,
        COUNT(DISTINCT c.customer_nk) AS active_customers
    FROM fact_sales f
    JOIN dim_store s ON f.store_sk = s.store_sk
    JOIN dim_date d ON f.date_key = d.date_key
    JOIN dim_product p ON f.product_sk = p.product_sk
    JOIN dim_customer c ON f.customer_sk = c.customer_sk
    WHERE {base_where}
"""
kpi = query_df(dw_db, kpi_sql, filter_params_tuple).iloc[0]
gross = float(kpi["gross_revenue"] or 0.0)
disc = float(kpi["discounts"] or 0.0)
disc_pct = (disc / gross * 100.0) if gross > 0 else 0.0

if customer_search:
    st.info(f"Active customer filter: **{customer_search}** ({int(kpi['active_customers'])} matching customer(s), {int(kpi['orders'])} order(s))")

st.markdown(
    f"""
    <div class="kpi-grid">
        {kpi_card("Net Revenue", f"₹{kpi['net_revenue']:,.2f}", "After discounts")}
        {kpi_card("Gross Revenue", f"₹{gross:,.2f}", "Qty × Unit Price")}
        {kpi_card("Completed Orders", f"{int(kpi['orders']):,}", "Distinct invoices")}
        {kpi_card("Units Sold", f"{int(kpi['units']):,}", "Line-item volume")}
        {kpi_card("Avg Order Value", f"₹{kpi['aov']:,.2f}", "Revenue / Order")}
        {kpi_card("Total Discounts", f"₹{disc:,.2f}", "Cleaned ≥ 0.00")}
        {kpi_card("Discount Rate", f"{disc_pct:.2f}%", "Share of gross")}
        {kpi_card("Active Categories", f"{int(kpi['active_categories'])}", f"{int(kpi['active_customers'])} buyers")}
    </div>
    """,
    unsafe_allow_html=True,
)

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📊 Category, Store & Channel Bars",
    "📈 MoM Revenue Growth",
    "🏆 Top Regional Products",
    "💎 Customer 360° & Tiers",
    "📅 Weekend vs Weekday",
    "🧪 Data Quality & SCD2 Lab",
])

with tab1:
    cat_sql = f"""
        SELECT
            p.category_name, p.category_group,
            ROUND(SUM(f.total_revenue), 2) AS revenue,
            SUM(f.quantity_sold) AS units_sold,
            ROUND(SUM(f.discount_amount), 2) AS discount_amount
        FROM fact_sales f
        JOIN dim_product p ON f.product_sk = p.product_sk
        JOIN dim_store s ON f.store_sk = s.store_sk
        JOIN dim_date d ON f.date_key = d.date_key
        JOIN dim_customer c ON f.customer_sk = c.customer_sk
        WHERE {base_where}
        GROUP BY p.category_name, p.category_group
        ORDER BY revenue DESC
    """
    cat_df = query_df(dw_db, cat_sql, filter_params_tuple)

    store_sql = f"""
        SELECT
            s.region, s.store_type,
            ROUND(SUM(f.total_revenue), 2) AS revenue,
            SUM(f.quantity_sold) AS units_sold,
            ROUND(SUM(f.discount_amount), 2) AS discount_amount
        FROM fact_sales f
        JOIN dim_store s ON f.store_sk = s.store_sk
        JOIN dim_date d ON f.date_key = d.date_key
        JOIN dim_product p ON f.product_sk = p.product_sk
        JOIN dim_customer c ON f.customer_sk = c.customer_sk
        WHERE {base_where}
        GROUP BY s.region, s.store_type
        ORDER BY revenue DESC
    """
    store_df = query_df(dw_db, store_sql, filter_params_tuple)

    channel_df = query_df(
        oltp_db,
        """
        SELECT
            o.channel,
            COUNT(DISTINCT o.order_id) AS orders,
            ROUND(SUM((oi.quantity * oi.unit_price) - GREATEST(oi.discount_amount, 0)), 2) AS revenue,
            SUM(oi.quantity) AS units_sold
        FROM orders o
        JOIN order_items oi ON o.order_id = oi.order_id
        WHERE o.order_status = 'Completed'
        GROUP BY o.channel
        ORDER BY revenue DESC
        """,
    )

    top_prod_sql = f"""
        SELECT
            p.product_name, p.category_name,
            ROUND(SUM(f.total_revenue), 2) AS revenue,
            SUM(f.quantity_sold) AS units_sold,
            ROUND(SUM(f.discount_amount), 2) AS discount_amount
        FROM fact_sales f
        JOIN dim_product p ON f.product_sk = p.product_sk
        JOIN dim_store s ON f.store_sk = s.store_sk
        JOIN dim_date d ON f.date_key = d.date_key
        JOIN dim_customer c ON f.customer_sk = c.customer_sk
        WHERE {base_where}
        GROUP BY p.product_name, p.category_name
        ORDER BY revenue DESC
        LIMIT 10
    """
    top_prod_df = query_df(dw_db, top_prod_sql, filter_params_tuple)

    col_a, col_b = st.columns(2)
    if not cat_df.empty:
        for col in ["revenue", "units_sold", "discount_amount"]:
            cat_df[col] = pd.to_numeric(cat_df[col], errors="coerce").fillna(0)
        fig_cat = px.bar(
            cat_df, x="category_name", y=chart_metric, color="category_group",
            color_discrete_sequence=palette["seq"], title="Metric by Category",
        )
        fig_cat.update_xaxes(tickangle=-30)
        col_a.plotly_chart(style_chart(fig_cat), use_container_width=True)

        grp_df = cat_df.groupby("category_group", as_index=False)[["revenue", "units_sold", "discount_amount"]].sum()
        fig_grp = px.bar(
            grp_df.sort_values(chart_metric, ascending=False), x="category_group", y=chart_metric,
            color="category_group", color_discrete_sequence=palette["seq"], title="Category Group Totals",
        )
        fig_grp.update_xaxes(tickangle=-20)
        col_b.plotly_chart(style_chart(fig_grp, show_legend=False), use_container_width=True)

    col_c, col_d = st.columns(2)
    if not store_df.empty:
        for col in ["revenue", "units_sold", "discount_amount"]:
            store_df[col] = pd.to_numeric(store_df[col], errors="coerce").fillna(0)
        fig_st = px.bar(
            store_df, x="region", y=chart_metric, color="store_type", barmode="group",
            color_discrete_sequence=palette["seq"][:3], title="Region vs Store Type",
        )
        col_c.plotly_chart(style_chart(fig_st), use_container_width=True)

    if not channel_df.empty:
        y_col = "revenue" if chart_metric in ("revenue", "discount_amount") else "units_sold"
        fig_ch = px.bar(
            channel_df, x="channel", y=y_col, color="channel",
            color_discrete_map=palette["channel"], title="Channel Performance",
        )
        col_d.plotly_chart(style_chart(fig_ch, show_legend=False), use_container_width=True)

    if not top_prod_df.empty:
        fig_tp = px.bar(
            top_prod_df.sort_values(chart_metric), x=chart_metric, y="product_name",
            color="category_name", orientation="h", color_discrete_sequence=palette["seq"],
            title="Top 10 Products",
        )
        st.plotly_chart(style_chart(fig_tp, height=460), use_container_width=True)

    if not cat_df.empty:
        st.dataframe(cat_df, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Download Category Summary CSV",
            data=cat_df.to_csv(index=False).encode("utf-8"),
            file_name="novamart_category_summary.csv",
            mime="text/csv",
        )

with tab2:
    mom_sql = f"""
        WITH monthly_rev AS (
            SELECT
                d.year_num, d.month_num, d.month_name,
                ROUND(SUM(f.total_revenue), 2) AS monthly_revenue,
                SUM(f.quantity_sold) AS monthly_units
            FROM fact_sales f
            JOIN dim_date d ON f.date_key = d.date_key
            JOIN dim_store s ON f.store_sk = s.store_sk
            JOIN dim_product p ON f.product_sk = p.product_sk
            JOIN dim_customer c ON f.customer_sk = c.customer_sk
            WHERE {base_where}
            GROUP BY d.year_num, d.month_num, d.month_name
        )
        SELECT
            CONCAT(year_num, '-', LPAD(month_num, 2, '0')) AS period,
            month_name, monthly_revenue, monthly_units,
            LAG(monthly_revenue) OVER (ORDER BY year_num, month_num) AS prev_month_revenue,
            ROUND(
                ((monthly_revenue - LAG(monthly_revenue) OVER (ORDER BY year_num, month_num))
                / NULLIF(LAG(monthly_revenue) OVER (ORDER BY year_num, month_num), 0)) * 100, 2
            ) AS mom_growth_pct
        FROM monthly_rev
        ORDER BY year_num, month_num
    """
    mom_df = query_df(dw_db, mom_sql, filter_params_tuple)
    if not mom_df.empty:
        for col in ["monthly_revenue", "monthly_units", "prev_month_revenue", "mom_growth_pct"]:
            mom_df[col] = pd.to_numeric(mom_df[col], errors="coerce")
        mom_df["growth_direction"] = mom_df["mom_growth_pct"].apply(
            lambda v: "Positive" if pd.notna(v) and v >= 0 else ("Negative" if pd.notna(v) else "Baseline")
        )
        fig_line = px.line(mom_df, x="period", y="monthly_revenue", markers=True, title="Monthly Revenue Trend")
        fig_line.update_traces(line=dict(color=palette["hero"], width=3.5), marker=dict(color=palette["accent"], size=9))
        st.plotly_chart(style_chart(fig_line, show_legend=False, text_fmt=""), use_container_width=True)

        m1, m2 = st.columns(2)
        fig_growth = px.bar(
            mom_df, x="period", y="mom_growth_pct", color="growth_direction",
            color_discrete_map={"Positive": "#10B981", "Negative": "#EF4444", "Baseline": "#94A3B8"},
            title="MoM Revenue Growth (%)",
        )
        m1.plotly_chart(style_chart(fig_growth, text_fmt=".1f"), use_container_width=True)

        fig_units = px.bar(mom_df, x="period", y="monthly_units", color_discrete_sequence=[palette["secondary"]], title="Monthly Units Sold")
        m2.plotly_chart(style_chart(fig_units, show_legend=False), use_container_width=True)
        st.dataframe(mom_df.drop(columns=["growth_direction"]), use_container_width=True, hide_index=True)

with tab3:
    top_n = st.slider("Top N products per category & region", min_value=1, max_value=5, value=3)
    top_sql = f"""
        WITH regional_product_sales AS (
            SELECT
                s.region, p.category_name, p.product_name,
                SUM(f.quantity_sold) AS units_sold,
                ROUND(SUM(f.total_revenue), 2) AS revenue,
                ROUND(SUM(f.discount_amount), 2) AS discount_amount
            FROM fact_sales f
            JOIN dim_store s ON f.store_sk = s.store_sk
            JOIN dim_product p ON f.product_sk = p.product_sk
            JOIN dim_date d ON f.date_key = d.date_key
            JOIN dim_customer c ON f.customer_sk = c.customer_sk
            WHERE {base_where}
            GROUP BY s.region, p.category_name, p.product_name
        ),
        ranked AS (
            SELECT *, DENSE_RANK() OVER (PARTITION BY region, category_name ORDER BY units_sold DESC, revenue DESC) AS rnk
            FROM regional_product_sales
        )
        SELECT region, category_name, product_name, units_sold, revenue, discount_amount, rnk
        FROM ranked WHERE rnk <= %s ORDER BY region, category_name, rnk
    """
    top_df = query_df(dw_db, top_sql, filter_params_tuple + (top_n,))
    if not top_df.empty:
        fig_bar = px.bar(
            top_df, x="category_name", y=chart_metric, color="region", barmode="group",
            color_discrete_sequence=palette["seq"][:4],
            hover_data=["product_name", "units_sold", "rnk"], title="Top Products by Category & Region",
        )
        fig_bar.update_xaxes(tickangle=-30)
        st.plotly_chart(style_chart(fig_bar, height=460), use_container_width=True)
        st.dataframe(top_df, use_container_width=True, hide_index=True)

with tab4:
    col_g, col_s, col_sort = st.columns(3)
    gold_min = col_g.number_input("Gold Tier Threshold (₹)", value=50000, step=1000)
    silver_min = col_s.number_input("Silver Tier Threshold (₹)", value=15000, step=500)
    sort_by = col_sort.selectbox(
        "Sort Customers By",
        options=["lifetime_spend DESC", "total_orders DESC", "total_units DESC", "full_name ASC"],
        format_func=lambda x: {
            "lifetime_spend DESC": "Highest Spend",
            "total_orders DESC": "Most Orders",
            "total_units DESC": "Most Units",
            "full_name ASC": "Name (A–Z)",
        }[x],
    )

    cust_where = f"c.is_current = TRUE AND c.city IN ({city_ph}) AND c.loyalty_tier IN ({tier_ph})"
    cust_params: list = [gold_min, silver_min] + list(selected_cities) + list(selected_tiers)
    if customer_search:
        if customer_search.isdigit():
            cust_where += " AND (c.customer_nk = %s OR c.customer_sk = %s)"
            cust_params.extend([int(customer_search), int(customer_search)])
        else:
            like_term = f"%{customer_search}%"
            cust_where += " AND (LOWER(c.full_name) LIKE LOWER(%s) OR LOWER(c.email) LIKE LOWER(%s) OR LOWER(c.city) LIKE LOWER(%s))"
            cust_params.extend([like_term, like_term, like_term])

    seg_sql = f"""
        WITH customer_spend AS (
            SELECT
                c.customer_nk,
                c.customer_sk,
                c.full_name,
                c.email,
                c.city,
                c.loyalty_tier,
                COUNT(DISTINCT f.order_id) AS total_orders,
                COALESCE(SUM(f.quantity_sold), 0) AS total_units,
                ROUND(COALESCE(SUM(f.total_revenue), 0), 2) AS lifetime_spend
            FROM dim_customer c
            LEFT JOIN fact_sales f ON c.customer_nk = (
                SELECT dc2.customer_nk FROM dim_customer dc2 WHERE dc2.customer_sk = f.customer_sk
            )
            WHERE {cust_where}
            GROUP BY c.customer_nk, c.customer_sk, c.full_name, c.email, c.city, c.loyalty_tier
        )
        SELECT
            customer_nk AS customer_id,
            customer_sk,
            full_name,
            email,
            city,
            loyalty_tier,
            total_orders,
            total_units,
            lifetime_spend,
            CASE
                WHEN lifetime_spend >= %s THEN 'Gold'
                WHEN lifetime_spend >= %s THEN 'Silver'
                ELSE 'Bronze'
            END AS calculated_spend_tier
        FROM customer_spend
        ORDER BY {sort_by}
    """
    seg_df = query_df(dw_db, seg_sql, tuple(cust_params))
    if not seg_df.empty:
        seg_df["lifetime_spend"] = pd.to_numeric(seg_df["lifetime_spend"], errors="coerce").fillna(0.0)
        tier_counts = seg_df.groupby("calculated_spend_tier", as_index=False).agg(
            customers=("customer_id", "count"),
            total_spend=("lifetime_spend", "sum"),
        )
        city_spend = (
            seg_df.groupby("city", as_index=False)
            .agg(customers=("customer_id", "count"), total_spend=("lifetime_spend", "sum"))
            .sort_values("total_spend", ascending=False)
        )

        c_left, c_right = st.columns(2)
        fig_pie = px.pie(
            tier_counts,
            names="calculated_spend_tier",
            values="customers",
            color="calculated_spend_tier",
            color_discrete_map=palette["tier"],
            hole=0.45,
            title="Customers by Spend Tier",
        )
        c_left.plotly_chart(style_chart(fig_pie, text_fmt="", is_pie=True), use_container_width=True)

        fig_tier_bar = px.bar(
            tier_counts,
            x="calculated_spend_tier",
            y="total_spend",
            color="calculated_spend_tier",
            color_discrete_map=palette["tier"],
            title="Lifetime Spend by Tier",
        )
        c_right.plotly_chart(style_chart(fig_tier_bar, show_legend=False), use_container_width=True)

        fig_city = px.bar(
            city_spend,
            x="city",
            y="total_spend",
            color="total_spend",
            color_continuous_scale=[palette["secondary"], palette["hero"]],
            hover_data=["customers"],
            title="Customer Lifetime Spend by City",
        )
        st.plotly_chart(style_chart(fig_city, show_legend=False), use_container_width=True)

        st.dataframe(seg_df, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Download Filtered Customers CSV",
            data=seg_df.to_csv(index=False).encode("utf-8"),
            file_name="novamart_customers_filtered.csv",
            mime="text/csv",
        )

        st.divider()
        st.subheader("🔎 Customer 360° Drill-Down (Order History & SCD2 Versions)")
        customer_options = [
            f"ID {int(r.customer_id)} — {r.full_name} ({r.city}, {r.loyalty_tier})"
            for r in seg_df.itertuples(index=False)
        ]
        selected_label = st.selectbox("Select Customer to Inspect", options=customer_options)
        selected_cust_nk = int(selected_label.split("—")[0].replace("ID", "").strip())

        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**SCD Type 2 Dimension Versions**")
            scd_hist_df = query_df(
                dw_db,
                """
                SELECT customer_sk, customer_nk, full_name, email, city, loyalty_tier, effective_from, effective_to, is_current
                FROM dim_customer
                WHERE customer_nk = %s
                ORDER BY customer_sk ASC
                """,
                (selected_cust_nk,),
            )
            st.dataframe(scd_hist_df, use_container_width=True, hide_index=True)

        with d2:
            st.markdown("**Customer Purchase History (Star Schema)**")
            cust_orders_df = query_df(
                dw_db,
                """
                SELECT
                    f.order_id,
                    d.full_date AS order_date,
                    p.product_name,
                    p.category_name,
                    s.store_name,
                    s.region,
                    f.customer_sk AS mapped_customer_sk,
                    f.quantity_sold,
                    f.unit_price,
                    f.discount_amount,
                    f.total_revenue
                FROM fact_sales f
                JOIN dim_customer c ON f.customer_sk = c.customer_sk
                JOIN dim_date d ON f.date_key = d.date_key
                JOIN dim_product p ON f.product_sk = p.product_sk
                JOIN dim_store s ON f.store_sk = s.store_sk
                WHERE c.customer_nk = %s
                ORDER BY d.full_date DESC, f.order_id DESC
                """,
                (selected_cust_nk,),
            )
            st.dataframe(cust_orders_df, use_container_width=True, hide_index=True)
    else:
        st.info("No customers match the current city, tier, or search filters.")

with tab5:
    wk_sql = f"""
        SELECT
            CASE WHEN d.is_weekend = TRUE THEN 'Weekend' ELSE 'Weekday' END AS day_type,
            COUNT(DISTINCT f.order_id) AS total_orders,
            SUM(f.quantity_sold) AS units_sold,
            ROUND(SUM(f.total_revenue), 2) AS total_revenue,
            ROUND(SUM(f.discount_amount), 2) AS discount_amount,
            ROUND(SUM(f.total_revenue) / NULLIF(COUNT(DISTINCT f.order_id), 0), 2) AS avg_order_value
        FROM fact_sales f
        JOIN dim_date d ON f.date_key = d.date_key
        JOIN dim_store s ON f.store_sk = s.store_sk
        JOIN dim_product p ON f.product_sk = p.product_sk
        JOIN dim_customer c ON f.customer_sk = c.customer_sk
        WHERE {base_where}
        GROUP BY d.is_weekend
    """
    wk_df = query_df(dw_db, wk_sql, filter_params_tuple)
    if not wk_df.empty:
        for col in ["total_orders", "units_sold", "total_revenue", "discount_amount", "avg_order_value"]:
            wk_df[col] = pd.to_numeric(wk_df[col], errors="coerce").fillna(0)

        rev_aov_long = wk_df.melt(id_vars="day_type", value_vars=["total_revenue", "avg_order_value"], var_name="metric", value_name="amount")
        orders_units_long = wk_df.melt(id_vars="day_type", value_vars=["total_orders", "units_sold"], var_name="metric", value_name="count")

        w1, w2 = st.columns(2)
        w1.plotly_chart(style_chart(px.bar(rev_aov_long, x="day_type", y="amount", color="metric", barmode="group", color_discrete_sequence=[palette["hero"], palette["accent"]], title="Revenue & Average Order Value")), use_container_width=True)
        w2.plotly_chart(style_chart(px.bar(orders_units_long, x="day_type", y="count", color="metric", barmode="group", color_discrete_sequence=[palette["secondary"], "#6366F1"], title="Orders & Units Sold")), use_container_width=True)
        st.dataframe(wk_df, use_container_width=True, hide_index=True)

with tab6:
    st.subheader("1. OLTP Anomalies vs DW Cleaned Verification")
    q1, q2 = st.columns(2)
    q1.dataframe(query_df(oltp_db, "SELECT (SELECT COUNT(*) FROM customers WHERE email IS NULL) AS null_emails_oltp, (SELECT COUNT(*) FROM order_items WHERE discount_amount < 0) AS neg_discounts_oltp, (SELECT COUNT(*) FROM categories) AS categories_oltp"), hide_index=True)
    q2.dataframe(query_df(dw_db, "SELECT (SELECT COUNT(*) FROM dim_customer WHERE email = 'unknown@novamart.local') AS imputed_emails_dw, (SELECT COUNT(*) FROM fact_sales WHERE discount_amount < 0) AS neg_discounts_dw, (SELECT COUNT(DISTINCT category_name) FROM dim_product) AS categories_dw"), hide_index=True)

    st.subheader("2. Live SCD Type 2 Tester")
    sample_cust = query_df(oltp_db, "SELECT customer_id, full_name, city, loyalty_tier FROM customers ORDER BY customer_id LIMIT 50")
    if not sample_cust.empty:
        chosen_id = st.selectbox("Pick OLTP Customer ID to modify", sample_cust["customer_id"].tolist())
        new_city = st.text_input("New City", value="Nashik")
        new_tier = st.selectbox("New Loyalty Tier", ["Bronze", "Silver", "Gold"], index=2)
        if st.button("Update OLTP Customer & Re-run ETL"):
            with oltp_db.get_cursor() as cur:
                cur.execute("UPDATE customers SET city = %s, loyalty_tier = %s WHERE customer_id = %s", (new_city, new_tier, int(chosen_id)))
            run_pipeline()
            st.cache_resource.clear()
            st.success(f"Updated customer_id={chosen_id} and executed SCD Type 2 merge!")

        st.dataframe(query_df(dw_db, "SELECT customer_sk, customer_nk, full_name, city, loyalty_tier, effective_from, effective_to, is_current FROM dim_customer WHERE customer_nk = %s ORDER BY customer_sk", (int(chosen_id),)), use_container_width=True, hide_index=True)

    st.subheader("3. Latest Pipeline Execution Summary & Log (`logs/etl_pipeline.log`)")
    log_path = ROOT_DIR / os.getenv("LOG_FILE", "logs/etl_pipeline.log")
    if log_path.exists():
        log_text = log_path.read_text(encoding="utf-8")
        summary_lines = [line for line in log_text.splitlines() if "PIPELINE_SUMMARY " in line]
        if summary_lines:
            try:
                latest_json = summary_lines[-1].split("PIPELINE_SUMMARY ", 1)[1]
                summary_data = json.loads(latest_json)
                s1, s2, s3, s4, s5 = st.columns(5)
                s1.metric("Overall Status", summary_data.get("overall_status", "N/A"))
                s2.metric("Duration (s)", summary_data.get("total_duration_sec", 0))
                s3.metric("Extracted", summary_data.get("total_extracted", 0))
                s4.metric("Cleaned", summary_data.get("total_cleaned", 0))
                s5.metric("Loaded", summary_data.get("total_loaded", 0))
                if summary_data.get("jobs"):
                    st.dataframe(pd.DataFrame(summary_data["jobs"]), use_container_width=True, hide_index=True)
            except Exception:
                pass
        st.code(log_text[-4000:], language="text")