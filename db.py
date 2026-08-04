# import os
# import oracledb
# from flask import g

# # Connection configuration mapping to your SQL Developer success parameters
# DB_USER = os.environ.get("DB_USER", "system")
# DB_PASSWORD = os.environ.get("DB_PASSWORD", "Password")
# DB_DSN = os.environ.get("DB_DSN", "localhost:1521/XEPDB1")

# # Global pool variable
# pool = None

# def init_db_pool():
#     """Initializes the Oracle connection pool in pure Thin mode."""
#     global pool
#     if pool is None:
#         try:
#             # oracledb runs in Thin mode by default (no Instant Client needed)
#             pool = oracledb.create_pool(
#                 user=DB_USER,
#                 password=DB_PASSWORD,
#                 dsn=DB_DSN,
#                 min=2,
#                 max=10,
#                 increment=1
#             )
#             print("✅ Oracle Connection Pool initialized successfully.")
#         except Exception as e:
#             print(f"❌ Failed to create Oracle connection pool: {e}")
#             raise e

# def get_db():
#     """Gets a connection from the pool for the current Flask request context."""
#     if 'db' not in g:
#         if pool is None:
#             init_db_pool()
#         g.db = pool.acquire()
#     return g.db

# def close_db(e=None):
#     """Releases the connection back to the pool when the request ends."""
#     db = g.pop('db', None)
#     if db is not None:
#         pool.release(db)
# # This block runs ONLY when you execute db.py directly
# if __name__ == "__main__":
#     from flask import Flask
    
#     # Create a dummy Flask app just to satisfy Flask's context requirement during this standalone test
#     app = Flask(__name__)
    
#     print("Testing Oracle connection pool initialization...")
#     try:
#         init_db_pool()
        
#         # Wrap the execution inside an application context block
#         with app.app_context():
#             conn = get_db()
#             cursor = conn.cursor()
#             cursor.execute("SELECT TO_CHAR(SYSDATE, 'YYYY-MM-DD HH24:MI:SS') FROM DUAL")
#             db_time = cursor.fetchone()[0]
#             print(f"🎉 Success! Connected to Oracle XE Pluggable DB.")
#             print(f"🕒 Database Time: {db_time}")
#             cursor.close()
#             close_db()
            
#         print("Connection pool closed cleanly.")
#     except Exception as error:
#         print(f"\n❌ Connection failed permanently: {error}")


# D:\Ddrive\AI\conversion_web\db.py
import oracledb
from flask import g

# Global pool variable
pool = None

def init_db_pool():
    global pool
    if pool is None:
        # Thin mode connection details for your XEPDB1 pluggable database
        pool = oracledb.create_pool(
            user="system",        # Replace with your Oracle Username
            password="Password", # Replace with your Oracle Password
            dsn="localhost:1521/XEPDB1",
            min=2,
            max=5,
            increment=1
        )

def get_db():
    if 'db' not in g:
        g.db = pool.acquire()
    return g.db

def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        pool.release(db)