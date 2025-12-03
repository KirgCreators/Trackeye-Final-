#!/usr/bin/env python3
import mysql.connector
from flask import Flask, request, jsonify
from datetime import datetime
from flask_cors import CORS

# ================= DB CONFIG =================
DB_CONFIG = {
    "host": "localhost",
    "user": "trackeye_user",   # sama macam yang kau CREATE USER
    "password": "ros",         # tukar kalau password lain
    "database": "trackeye_db"
}

def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

# ================= GLOBAL FLAG =================
logging_enabled = True   # untuk Start / Stop logging

# ================= FLASK APP =================
app = Flask(__name__)
CORS(app)  # allow frontend access (data.html)

# ================= HELPER: LATEST GPS =================
def get_latest_gps():
    """
    Ambil GPS paling latest dari gps_log.
    Kalau tak ada, return 0,0.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT latitude, longitude
            FROM gps_log
            ORDER BY timestamp DESC
            LIMIT 1;
        """)
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if row is None:
            return {"latitude": 0.0, "longitude": 0.0}
        return row
    except Exception as e:
        print("[ERROR] get_latest_gps:", e)
        return {"latitude": 0.0, "longitude": 0.0}


# ================= API: SAVE GPS (FROM ESP32) =================
@app.route("/api/save_gps", methods=["POST"])
def save_gps():
    """
    ESP32 akan POST:
    {
      "latitude": 3.123456,
      "longitude": 101.123456
    }
    Disimpan dalam gps_log (timestamp + lat + lng).
    """
    try:
        data = request.get_json(force=True)
        lat = float(data.get("latitude", 0.0))
        lng = float(data.get("longitude", 0.0))

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO gps_log (timestamp, latitude, longitude) VALUES (NOW(), %s, %s)",
            (lat, lng)
        )
        conn.commit()
        cursor.close()
        conn.close()

        return jsonify({"success": True}), 200

    except Exception as e:
        print("[ERROR] save_gps:", e)
        return jsonify({"success": False, "error": str(e)}), 500


# ================= API: INSPECTION LOGS (TABLE + GRAPH) =================
@app.route("/api/inspection_logs", methods=["GET"])
def get_inspection_logs():
    """
    Return last 100 inspection rows untuk table + graph.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT id, timestamp, latitude, longitude,
                   thickness_mm, status, severity, problem_type, details
            FROM inspection_logs
            ORDER BY timestamp DESC
            LIMIT 100;
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()

        # Convert datetime ke string
        for r in rows:
            if isinstance(r["timestamp"], datetime):
                r["timestamp"] = r["timestamp"].strftime("%Y-%m-%d %H:%M:%S")

        return jsonify(rows), 200
    except Exception as e:
        print("[ERROR] get_inspection_logs:", e)
        return jsonify({"success": False, "error": str(e)}), 500

# ================= API: SAVE INSPECTION (DARI LIDAR) =================
@app.route("/api/save_inspection", methods=["POST"])
def save_inspection():
    """
    Lidar8.py akan POST JSON:
    {
      "thickness_mm": 123.4,
      "status": "OK" or "DEFECT",
      "severity": 0-3,
      "problem_type": "normal"/"thinning"/"crack"/...,
      "details": "some text"
    }

    Backend akan ambil latest GPS dari gps_log,
    then simpan ke inspection_logs.
    """
    global logging_enabled

    if not logging_enabled:
        # Kalau logging off, jangan simpan tapi respond OK
        return jsonify({"success": False, "message": "logging_disabled"}), 200

    data = request.get_json(force=True)

    thickness = data.get("thickness_mm")
    status = data.get("status", "OK")
    severity = float(data.get("severity", 0.0))
    problem_type = data.get("problem_type", "normal")
    details = data.get("details", "")

    # Ambil GPS paling latest
    gps = get_latest_gps()
    lat = gps.get("latitude", 0.0)
    lng = gps.get("longitude", 0.0)

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        sql = """
            INSERT INTO inspection_logs
            (timestamp, latitude, longitude, thickness_mm, status, severity, problem_type, details)
            VALUES (NOW(), %s, %s, %s, %s, %s, %s, %s)
        """
        cursor.execute(sql, (lat, lng, thickness, status, severity, problem_type, details))
        conn.commit()

        cursor.close()
        conn.close()
        return jsonify({"success": True, "message": "Inspection saved"}), 200

    except Exception as e:
        print("[ERROR] save_inspection:", e)
        return jsonify({"success": False, "error": str(e)}), 500

# ================= API: LATEST INSPECTIONS (OPTIONAL) =================
@app.route("/api/latest_inspections", methods=["GET"])
def latest_inspections():
    """
    Return last 50 inspection rows (kalau nak view lain-lain).
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, timestamp, latitude, longitude,
                   thickness_mm, status, severity, problem_type, details
            FROM inspection_logs
            ORDER BY timestamp DESC
            LIMIT 50;
        """)

        rows = cursor.fetchall()
        cursor.close()
        conn.close()

        for r in rows:
            if isinstance(r["timestamp"], datetime):
                r["timestamp"] = r["timestamp"].strftime("%Y-%m-%d %H:%M:%S")

        return jsonify(rows), 200

    except Exception as e:
        print("[ERROR] latest_inspections:", e)
        return jsonify({"success": False, "error": str(e)}), 500

# ================= API: CONTROL (START / STOP) =================
@app.route("/api/control", methods=["GET"])
def api_control():
    """
    /api/control?action=start  -> logging_enabled = True
    /api/control?action=stop   -> logging_enabled = False
    """
    global logging_enabled
    action = request.args.get("action", "")

    if action == "start":
        logging_enabled = True
    elif action == "stop":
        logging_enabled = False

    return jsonify({"logging": logging_enabled}), 200

# ================= API: RESET DATA =================
@app.route("/api/reset_data", methods=["GET"])
def reset_data():
    """
    Clear table inspection_logs (untuk button Reset).
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("TRUNCATE TABLE inspection_logs;")
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({"success": True}), 200
    except Exception as e:
        print("[ERROR] reset_data:", e)
        return jsonify({"success": False, "error": str(e)}), 500

# ================= SIMPLE HEALTHCHECK =================
@app.route("/api/status", methods=["GET"])
def api_status():
    return jsonify({"status": "ok"}), 200

# ================= MAIN =================
if __name__ == "__main__":
    # run on port 3001
    app.run(host="0.0.0.0", port=3001, debug=True)
