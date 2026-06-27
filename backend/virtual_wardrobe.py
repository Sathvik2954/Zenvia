import os
from flask import Blueprint, request, jsonify, render_template
import json
import sys
from datetime import datetime, timezone, timedelta

from flask_cors import CORS
from dotenv import load_dotenv
import threading
import time
import requests

load_dotenv()

vir_bp = Blueprint("vir", __name__)

file_lock = threading.Lock()

@vir_bp.route("/api/schedule-outfit", methods=["POST"])
def schedule_outfit():
    try:
        data = request.get_json()

        email = data.get("email")
        schedule_date = data.get("schedule_date")

        if not email or not schedule_date:
            return (
                jsonify(
                    {"success": False, "error": "Email and schedule date required"}
                ),
                400,
            )

        upper_data = {
            "name": data.get("upper_name"),
            "brand": data.get("upper_brand"),
            "type": data.get("upper_type"),
            "image": data.get("upper_image"),
        }

        lower_data = {
            "name": data.get("lower_name"),
            "brand": data.get("lower_brand"),
            "type": data.get("lower_type"),
            "image": data.get("lower_image"),
        }

        entry = {
            "email": email,
            "schedule_date": schedule_date,
            "upper_data": upper_data,
            "lower_data": lower_data,
            "saved_at": datetime.now().isoformat(),
            "reminder_sent": False,
        }

        with file_lock:
            try:
                with open("scheduled_outfits.json", "r") as f:
                    schedules = json.load(f)
            except:
                schedules = []

            schedules.append(entry)

            with open("scheduled_outfits.json", "w") as f:
                json.dump(schedules, f, indent=4)

        return jsonify({"success": True, "message": "Outfit scheduled successfully!"})

    except Exception as e:
        print("Error in /api/schedule-outfit:", e)
        return jsonify({"success": False, "error": str(e)}), 500


@vir_bp.route("/virtual-wardrobe")
def wardrobe_page():
    return render_template(
        "virtual_wardrobe.html",
        WEATHER_API_KEY=os.getenv("OPENWEATHER_API_KEY", ""),
        CLOUD_NAME=os.getenv("CLOUDINARY_CLOUD_NAME", ""),
        UPLOAD_PRESET=os.getenv("CLOUDINARY_UPLOAD_PRESET", "virtual_wardrobe"),
    )


def send_reminder_via_emailjs(to_email, schedule_date, upper, lower):
    service_id = os.getenv("EMAILJS_SERVICE_ID")
    template_id = os.getenv("EMAILJS_TEMPLATE_ID")
    public_key = os.getenv("EMAILJS_PUBLIC_KEY")

    if not (service_id and template_id and public_key):
        print("[Reminder Scheduler] EmailJS credentials not set, skipping morning reminder email.", flush=True)
        return False

    formatted_date = datetime.strptime(schedule_date, "%Y-%m-%d").strftime("%B %d, %Y")

    html_body = f"""
    <html>
    <body style="font-family: Arial; padding: 20px;">
        <h2 style="color: #4F46E5;">Morning Outfit Reminder! 👗</h2>
        <p>Here is your scheduled outfit for today, <strong>{formatted_date}</strong>:</p>

        <h3>Upper Outfit</h3>
        <p>
            <strong>Name:</strong> {upper.get('name', 'N/A')}<br>
            <strong>Brand:</strong> {upper.get('brand', 'N/A')}<br>
            <strong>Type:</strong> {upper.get('type', 'N/A')}
        </p>
        <img src="{upper.get('image', '')}" width="220" style="border-radius: 8px;">

        <h3>Lower Outfit</h3>
        <p>
            <strong>Name:</strong> {lower.get('name', 'N/A')}<br>
            <strong>Brand:</strong> {lower.get('brand', 'N/A')}<br>
            <strong>Type:</strong> {lower.get('type', 'N/A')}
        </p>
        <img src="{lower.get('image', '')}" width="220" style="border-radius: 8px;">

        <br><br>
        <p style="color: gray;">— Zenvia Virtual Wardrobe</p>
    </body>
    </html>
    """

    payload = {
        "service_id": service_id,
        "template_id": template_id,
        "user_id": public_key,
        "template_params": {
            "to_email": to_email,
            "subject": f"Reminder: Your Outfit for Today ({formatted_date})!",
            "html_body": html_body
        }
    }

    try:
        res = requests.post(
            "https://api.emailjs.com/api/v1.0/email/send",
            json=payload,
            headers={"Content-Type": "application/json"}
        )
        if res.status_code == 200:
            print(f"[Reminder Scheduler] Sent reminder email to {to_email} successfully!", flush=True)
            return True
        else:
            print(f"[Reminder Scheduler] EmailJS failed: {res.status_code} - {res.text}", file=sys.stderr, flush=True)
            return False
    except Exception as e:
        print(f"[Reminder Scheduler] Error calling EmailJS: {e}", file=sys.stderr, flush=True)
        return False


def reminder_scheduler_loop():
    # Initial startup sleep (15 seconds) to allow the Flask server to initialize
    time.sleep(15)
    print("[Reminder Scheduler] Started background daemon thread.", flush=True)

    schedules_file = os.path.join(os.path.dirname(__file__), "scheduled_outfits.json")

    while True:
        try:
            if os.path.exists(schedules_file):
                with file_lock:
                    with open(schedules_file, "r") as f:
                        schedules = json.load(f)

                ist_tz = timezone(timedelta(hours=5, minutes=30))
                now_ist = datetime.now(timezone.utc).astimezone(ist_tz)
                today_str = now_ist.strftime("%Y-%m-%d")
                current_hour = now_ist.hour

                # Send reminders in the morning, between 6 AM and 12 PM local time
                if 6 <= current_hour < 12:
                    updated = False
                    for entry in schedules:
                        if entry.get("schedule_date") == today_str and not entry.get("reminder_sent", False):
                            email = entry.get("email")
                            upper = entry.get("upper_data")
                            lower = entry.get("lower_data")

                            if email and upper and lower:
                                success = send_reminder_via_emailjs(email, today_str, upper, lower)
                                if success:
                                    entry["reminder_sent"] = True
                                    updated = True

                    if updated:
                        with file_lock:
                            with open(schedules_file, "w") as f:
                                json.dump(schedules, f, indent=4)

        except Exception as e:
            print(f"[Reminder Scheduler] Exception in background loop: {e}", file=sys.stderr, flush=True)

        # Check every 10 minutes (600 seconds)
        time.sleep(600)


threading.Thread(target=reminder_scheduler_loop, daemon=True).start()
