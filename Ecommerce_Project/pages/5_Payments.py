
import streamlit as st
import pandas as pd
from db import create_connection

from auth import require_admin

require_admin()

st.set_page_config(
    page_title="Payments Management",
    page_icon="💳",
    layout="wide"
)

st.title("💳 Payments Management")
st.caption("View and monitor customer payments")
st.divider()

conn = create_connection()

if conn:
    try:
        query = """
            SELECT
                p.payment_id,
                p.order_id,
                u.full_name,
                p.payment_method,
                p.payment_status,
                p.amount,
                p.transaction_reference,
                p.payment_date
            FROM payments p
            JOIN orders o
                ON p.order_id = o.order_id
            JOIN users u
                ON o.user_id = u.user_id
            ORDER BY p.payment_id DESC
        """

        df = pd.read_sql(query, conn)

        col1, col2, col3 = st.columns(3)

        col1.metric("Total Payments", len(df))

        successful = df[
            df["payment_status"] == "SUCCESS"
        ]

        col2.metric("Successful Payments", len(successful))

        col3.metric(
            "Successful Revenue",
            f"₹{successful['amount'].sum():,.2f}"
        )

        st.divider()

        st.subheader("🔍 Filter Payments")

        status_options = ["ALL"] + sorted(
            df["payment_status"].dropna().unique().tolist()
        )

        selected_status = st.selectbox(
            "Payment Status",
            status_options
        )

        if selected_status != "ALL":
            filtered_df = df[
                df["payment_status"] == selected_status
            ]
        else:
            filtered_df = df

        st.subheader("📋 Payment Records")

        st.dataframe(
            filtered_df,
            use_container_width=True,
            hide_index=True
        )

        st.caption(
            f"Showing {len(filtered_df)} of {len(df)} payments"
        )

    except Exception as e:
        st.error(f"Error loading payments: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
