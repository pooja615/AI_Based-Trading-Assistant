import psycopg2

creds = [
    {"user": "postgres", "password": "pooja123@#"},
    {"user": "pooja123@#", "password": "postgres"}
]

for c in creds:
    print(f"Trying user: {c['user']}, password: {c['password']}")
    try:
        conn = psycopg2.connect(
            host="localhost",
            database="postgres",
            user=c["user"],
            password=c["password"],
            port="5432"
        )
        print(f"SUCCESS: Connected with user: {c['user']}")
        conn.close()
        break
    except Exception as e:
        print(f"FAILED: {e}")
