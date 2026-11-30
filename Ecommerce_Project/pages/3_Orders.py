
import streamlit as st
import pandas as pd
from db import create_connection

from auth import require_admin

require_admin()

st.set_page_config(
    page_title="Orders Management",
    page_icon="🛍️",
    layout="wide"
)

st.title("🛍️ Orders Management")
st.caption("View and track customer orders")
st.divider()

conn = create_connection()

if conn:
    try:
        query = """
            SELECT
                o.order_id,
                u.full_name,
                u.email,
                o.order_date,
                o.order_status,
                o.total_amount
            FROM orders o
            JOIN users u
                ON o.user_id = u.user_id
            ORDER BY o.order_date DESC
        """

        df = pd.read_sql(query, conn)

        col1, col2 = st.columns(2)

        col1.metric("Total Orders", len(df))

        pending = (
            df["order_status"] == "PENDING"
        ).sum()

        col2.metric("Pending Orders", int(pending))

        st.divider()
        st.subheader("🔍 Search Orders")

        search = st.text_input(
            "Search by Order ID or Customer Name"
        )

        if search:
            filtered_df = df[
                df["order_id"].astype(str).str.contains(
                    search, na=False
                )
                |
                df["full_name"].str.contains(
                    search, case=False, na=False
                )
            ]
        else:
            filtered_df = df

        st.subheader("📋 All Orders")

        st.dataframe(
            filtered_df,
            use_container_width=True,
            hide_index=True
        )

        st.divider()
        st.subheader("📦 Order Details")

        if not df.empty:
            order_id = st.selectbox(
                "Select Order ID",
                df["order_id"].tolist()
            )

            details_query = """
                SELECT
                    p.product_name,
                    oi.quantity,
                    oi.unit_price,
                    oi.discount_percent,
                    oi.tax_percent
                FROM order_items oi
                JOIN products p
                    ON oi.product_id = p.product_id
                WHERE oi.order_id = %s
            """

            details = pd.read_sql(
                details_query,
                conn,
                params=(int(order_id),)
            )

            st.dataframe(
                details,
                use_container_width=True,
                hide_index=True
            )

    except Exception as e:
        st.error(f"Error loading orders: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
