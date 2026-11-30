
import os

import mysql.connector
from mysql.connector import Error


def create_connection():
    try:
        connection = mysql.connector.connect(
            host=os.getenv("ECOMMERCE_DB_HOST", "127.0.0.1"),
            user=os.getenv("ECOMMERCE_DB_USER", "root"),
            password=os.getenv("ECOMMERCE_DB_PASSWORD"),
            database=os.getenv("ECOMMERCE_DB_NAME", "ecommerce_db"),
            port=int(os.getenv("ECOMMERCE_DB_PORT", "3306")),
        )

        if connection.is_connected():
            print("MySQL Database Connected Successfully!")
            return connection

    except Error as e:
        print("Database Connection Failed:", e)

    return None
