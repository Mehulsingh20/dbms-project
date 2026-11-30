import bcrypt


def hash_password(password):
    password_bytes = password.encode("utf-8")
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password, hashed_password):
    password_bytes = password.encode("utf-8")
    hashed_bytes = hashed_password.encode("utf-8")

    return bcrypt.checkpw(password_bytes, hashed_bytes)





from db import create_connection


def register_user(name, email, phone, password):
    conn = create_connection()

    if not conn:
        return False, "Database connection failed."

    try:
        cursor = conn.cursor()

        password_hash = hash_password(password)

        query = """
            INSERT INTO users
            (full_name, email, phone, password_hash, role)
            VALUES (%s, %s, %s, %s, 'CUSTOMER')
        """

        cursor.execute(
            query,
            (name, email, phone, password_hash)
        )

        conn.commit()
        return True, "Registration successful!"

    except Exception as e:
        conn.rollback()
        return False, str(e)

    finally:
        cursor.close()
        conn.close()




def authenticate_user(email, password):
    conn = create_connection()

    if not conn:
        return None

    cursor = None

    try:
        cursor = conn.cursor(dictionary=True)

        query = """
            SELECT user_id, full_name, email, password_hash, role
            FROM users
            WHERE email = %s
        """

        cursor.execute(query, (email,))
        user = cursor.fetchone()

        if user and verify_password(password, user["password_hash"]):
            return {
                "user_id": user["user_id"],
                "name": user["full_name"],
                "email": user["email"],
                "role": user["role"]
            }

        return None

    except Exception as e:
        print("Login Error:", e)
        return None

    finally:
        if cursor:
            cursor.close()
        conn.close()




def require_admin():
    import streamlit as st

    user = st.session_state.get("user")

    if not user:
        st.error("Please login first.")
        st.stop()

    if user.get("role") != "ADMIN":
        st.error("Access denied! Admin only.")
        st.stop()
