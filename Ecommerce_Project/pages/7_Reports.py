
import streamlit as st
import pandas as pd
from db import create_connection

from auth import require_admin

require_admin()

st.set_page_config(
    page_title="Reports & Analytics",
    page_icon="📊",
    layout="wide"
)

st.title("📊 Reports & Analytics")
st.caption("Analyze sales, orders and business performance")
st.divider()

conn = create_connection()

if conn:
    try:
        # 1. Overall business summary
        summary_query = """
            SELECT
                COUNT(*) AS total_orders,
                COALESCE(SUM(
                    CASE
                        WHEN order_status NOT IN ('CANCELLED', 'RETURNED')
                        THEN total_amount
                        ELSE 0
                    END
                ), 0) AS order_value
            FROM orders
        """

        summary = pd.read_sql(summary_query, conn)

        revenue_query = """
            SELECT COALESCE(SUM(amount), 0) AS revenue
            FROM payments
            WHERE payment_status = 'SUCCESS'
        """

        revenue = pd.read_sql(revenue_query, conn)

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Total Orders",
            int(summary.iloc[0]["total_orders"])
        )

        col2.metric(
            "Order Value",
            f"₹{summary.iloc[0]['order_value']:,.2f}"
        )

        col3.metric(
            "Successful Revenue",
            f"₹{revenue.iloc[0]['revenue']:,.2f}"
        )

        st.divider()

        # 2. Order status report
        st.subheader("📦 Orders by Status")

        status_query = """
            SELECT
                order_status,
                COUNT(*) AS total_orders
            FROM orders
            GROUP BY order_status
            ORDER BY total_orders DESC
        """

        status_df = pd.read_sql(status_query, conn)

        st.dataframe(
            status_df,
            use_container_width=True,
            hide_index=True
        )

        if not status_df.empty:
            st.bar_chart(
                status_df.set_index("order_status")
            )

        st.divider()

        # 3. Monthly revenue
        st.subheader("📅 Monthly Revenue")

        monthly_query = """
            SELECT
                DATE_FORMAT(payment_date, '%Y-%m') AS month,
                SUM(amount) AS revenue
            FROM payments
            WHERE payment_status = 'SUCCESS'
            GROUP BY DATE_FORMAT(payment_date, '%Y-%m')
            ORDER BY month
        """

        monthly_df = pd.read_sql(monthly_query, conn)

        if not monthly_df.empty:
            st.line_chart(
                monthly_df.set_index("month")
            )
        else:
            st.info(
                "No successful payments available for monthly revenue."
            )

        st.divider()

        # 4. Top-selling products
        st.subheader("🏆 Top-Selling Products")

        products_query = """
            SELECT
                p.product_name,
                SUM(oi.quantity) AS units_sold,
                SUM(
                    oi.quantity * oi.unit_price *
                    (1 - oi.discount_percent / 100) *
                    (1 + oi.tax_percent / 100)
                ) AS sales_value
            FROM order_items oi
            JOIN orders o
                ON oi.order_id = o.order_id
            JOIN products p
                ON oi.product_id = p.product_id
            WHERE o.order_status NOT IN ('CANCELLED', 'RETURNED')
            GROUP BY p.product_id, p.product_name
            ORDER BY units_sold DESC
            LIMIT 10
        """

        products_df = pd.read_sql(products_query, conn)

        if not products_df.empty:
            st.dataframe(
                products_df,
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No product sales available.")

        st.divider()

        # 5. Category-wise sales
        st.subheader("🛍️ Category-wise Sales")

        category_query = """
            SELECT
                c.category_name,
                SUM(oi.quantity) AS units_sold
            FROM order_items oi
            JOIN orders o
                ON oi.order_id = o.order_id
            JOIN products p
                ON oi.product_id = p.product_id
            JOIN categories c
                ON p.category_id = c.category_id
            WHERE o.order_status NOT IN ('CANCELLED', 'RETURNED')
            GROUP BY c.category_id, c.category_name
            ORDER BY units_sold DESC
        """

        category_df = pd.read_sql(category_query, conn)

        if not category_df.empty:
            st.bar_chart(
                category_df.set_index("category_name")
            )
        else:
            st.info("No category sales available.")

    except Exception as e:
        st.error(f"Error generating reports: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
