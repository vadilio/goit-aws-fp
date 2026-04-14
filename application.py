from flask import Flask, request, jsonify, render_template
import psycopg2
import os
import requests

application = Flask(__name__)

DB_HOST = os.environ.get("DB_HOST")
DB_NAME = os.environ.get("DB_NAME")
DB_USER = os.environ.get("DB_USER")
DB_PASS = os.environ.get("DB_PASS")


def get_db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASS
    )


def init_db():
    conn = get_db_connection()
    cur = conn.cursor()

    # Создание таблицы (если нет)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS visits (
        id SERIAL PRIMARY KEY,
        ip VARCHAR(50),
        user_agent TEXT,
        country VARCHAR(100),
        city VARCHAR(100),
        visit_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # ✅ МИГРАЦИЯ (если таблица уже была без этих колонок)
    cur.execute("ALTER TABLE visits ADD COLUMN IF NOT EXISTS user_agent TEXT;")
    cur.execute("ALTER TABLE visits ADD COLUMN IF NOT EXISTS country VARCHAR(100);")
    cur.execute("ALTER TABLE visits ADD COLUMN IF NOT EXISTS city VARCHAR(100);")
    cur.execute("ALTER TABLE visits ADD COLUMN IF NOT EXISTS visit_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")
    cur.execute("ALTER TABLE visits ALTER COLUMN visit_time SET DEFAULT CURRENT_TIMESTAMP;")

    conn.commit()
    cur.close()
    conn.close()


init_db()


# 🌍 Получаем геолокацию
def get_geo(ip):
    try:
        r = requests.get(f"http://ip-api.com/json/{ip}").json()
        return r.get("country"), r.get("city")
    except:
        return "Unknown", "Unknown"


@application.route("/")
def index():
    # ✅ правильный IP
    ip = request.headers.get('X-Forwarded-For', request.remote_addr)
    if ip:
        ip = ip.split(',')[0].strip()

    user_agent = request.headers.get('User-Agent')

    # ❌ исключаем health check
    if user_agent and "ELB-HealthChecker" in user_agent:
        return "OK", 200

    # 🌍 гео
    country, city = get_geo(ip)

    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(
        "INSERT INTO visits (ip, user_agent, country, city) VALUES (%s, %s, %s, %s)",
        (ip, user_agent, country, city)
    )

    cur.execute("SELECT COUNT(*) FROM visits WHERE ip = %s", (ip,))
    total_visits = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM visits 
        WHERE ip = %s AND visit_time > NOW() - INTERVAL '24 hours'
    """, (ip,))
    visits_24h = cur.fetchone()[0]

    cur.execute("""
        SELECT visit_time FROM visits 
        WHERE ip = %s 
        ORDER BY visit_time DESC LIMIT 2
    """, (ip,))
    rows = cur.fetchall()

    last_visit = rows[1][0] if len(rows) > 1 else "First visit"

    conn.commit()
    cur.close()
    conn.close()

    return render_template(
        "index.html",
        ip=ip,
        user_agent=user_agent,
        country=country,
        city=city,
        total_visits=total_visits,
        visits_24h=visits_24h,
        last_visit=last_visit
    )

@application.route("/history")
def history():
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT ip, user_agent, country, city, visit_time 
        FROM visits 
        ORDER BY visit_time DESC
    """)

    rows = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("history.html", rows=rows)


# 🔌 API endpoint
@application.route("/api/stats")
def api_stats():
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM visits")
    total = cur.fetchone()[0]

    cur.execute("SELECT COUNT(DISTINCT ip) FROM visits")
    unique_users = cur.fetchone()[0]

    cur.close()
    conn.close()

    return jsonify({
        "total_visits": total,
        "unique_users": unique_users
    })
    
    
@application.route("/health")
def health():
    return "OK", 200


if __name__ == "__main__":
    application.run()