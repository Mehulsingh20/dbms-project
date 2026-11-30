import os
from getpass import getpass

from mysql.connector import Error

from auth import hash_password
from db import create_connection


def main():
    email = "admin@gmail.com"
    password = getpass(f"New app password for {email}: ")
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        print("Use at least 8 characters and no more than 72 UTF-8 bytes.")
        return 1
    if password != getpass("Confirm new app password: "):
        print("Passwords did not match.")
        return 1

    os.environ["ECOMMERCE_DB_PASSWORD"] = getpass("Local MySQL password: ")
    connection = create_connection()
    if connection is None:
        return 1

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET password_hash = %s WHERE email = %s AND role = 'ADMIN'",
                (hash_password(password), email),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                print(f"Expected one administrator account for {email}. No password was changed.")
                return 1
        connection.commit()
    except Error as error:
        connection.rollback()
        print(f"Password reset failed: {error}")
        return 1
    finally:
        connection.close()

    print(f"Password reset for {email}. You can sign in with the new password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
