print("Field weather alert program started...")

import json
import time
import base64
import urllib.request
import urllib.parse
import urllib.error

# ======================= FILL THESE IN =======================
TWILIO_SID = "AC81eb00286f1c41f515534e3e1e8c496c"   # Account SID
TWILIO_TOKEN = "3b6a72953143ecf61dfbd5660d4e333a"          # Auth Token
TWILIO_FROM = "+18392469129"                         # your Twilio number

MY_PHONE = "+919182224225"                           # farmer's mobile
FIELD_NAME = "My Field"
CITY = "Chennai"
LATITUDE = 13.0827
LONGITUDE = 80.2707

CHECK_EVERY_MINUTES = 30          # how often to check the weather
SAFE_SMS_EVERY_CHECK = False      # True = send "SAFE" SMS at every check
                                  # False = send "SAFE" only at start and when
                                  #         conditions return to normal
# =============================================================

# ---- Safe limits for the crop. Above/below these = WARNING ----
MAX_TEMP_C = 38.0         # heat above this harms crops
MIN_TEMP_C = 12.0         # cold below this harms crops
MAX_WIND_KMH = 40.0       # strong wind / gusts
MAX_RAIN_MM_PER_HR = 10.0 # heavy rain / flooding risk
MAX_RAIN_CHANCE_PCT = 80  # chance of rain in coming hours
LOOKAHEAD_HOURS = 6       # also checks the forecast for the next 6 hours


def get_weather():
    params = urllib.parse.urlencode({
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation",
        "hourly": "temperature_2m,precipitation,precipitation_probability,wind_gusts_10m",
        "forecast_days": 2,
        "timezone": "auto",
    })
    url = "https://api.open-meteo.com/v1/forecast?" + params
    with urllib.request.urlopen(url, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def now_line(w):
    c = w["current"]
    return (f"Now: {c['temperature_2m']}C, humidity {c['relative_humidity_2m']}%, "
            f"wind {c['wind_speed_10m']} km/h, rain {c['precipitation']} mm")


def check_conditions(w):
    """Returns a list of warnings. Empty list = SAFE."""
    c = w["current"]
    h = w["hourly"]
    n = LOOKAHEAD_HOURS
    times = [t[-5:] for t in h["time"][:n]]
    warnings = []

    # ---- Temperature: now ----
    temp = c["temperature_2m"]
    if temp >= MAX_TEMP_C:
        warnings.append(f"HIGH TEMP {temp}C (limit {MAX_TEMP_C}C) - irrigate, shade young plants")
    elif temp <= MIN_TEMP_C:
        warnings.append(f"LOW TEMP {temp}C (limit {MIN_TEMP_C}C) - cover crops, protect from cold")

    # ---- Temperature: coming hours ----
    for t, v in zip(times, h["temperature_2m"][:n]):
        if v is not None and v >= MAX_TEMP_C and temp < MAX_TEMP_C:
            warnings.append(f"Heat rising to {v}C by {t} (limit {MAX_TEMP_C}C)")
            break
    for t, v in zip(times, h["temperature_2m"][:n]):
        if v is not None and v <= MIN_TEMP_C and temp > MIN_TEMP_C:
            warnings.append(f"Cold dropping to {v}C by {t} (limit {MIN_TEMP_C}C)")
            break

    # ---- Wind ----
    wind_now = c["wind_speed_10m"]
    if wind_now >= MAX_WIND_KMH:
        warnings.append(f"STRONG WIND {wind_now} km/h (limit {MAX_WIND_KMH}) - support tall crops")
    else:
        for t, v in zip(times, h["wind_gusts_10m"][:n]):
            if v is not None and v >= MAX_WIND_KMH:
                warnings.append(f"Wind gusts {v} km/h expected by {t} (limit {MAX_WIND_KMH})")
                break

    # ---- Rain ----
    rain_now = c["precipitation"]
    if rain_now >= MAX_RAIN_MM_PER_HR:
        warnings.append(f"HEAVY RAIN {rain_now} mm/hr (limit {MAX_RAIN_MM_PER_HR}) - check drainage")
    else:
        found = False
        for t, v in zip(times, h["precipitation"][:n]):
            if v is not None and v >= MAX_RAIN_MM_PER_HR:
                warnings.append(f"Heavy rain {v} mm/hr expected by {t} - check drainage")
                found = True
                break
        if not found:
            for t, v in zip(times, h["precipitation_probability"][:n]):
                if v is not None and v >= MAX_RAIN_CHANCE_PCT:
                    warnings.append(f"Rain chance {v}% around {t} - protect harvested crop")
                    break

    return warnings


def send_sms(to_number, message):
    url = f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_SID}/Messages.json"
    data = urllib.parse.urlencode({
        "To": to_number,
        "From": TWILIO_FROM,
        "Body": message,
    }).encode("utf-8")

    auth = base64.b64encode(f"{TWILIO_SID}:{TWILIO_TOKEN}".encode()).decode()
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Authorization", "Basic " + auth)

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            print("SMS sent. Status:", result.get("status"), "| SID:", result.get("sid"))
            return True
    except urllib.error.HTTPError as e:
        print("Twilio error:", e.code, e.read().decode("utf-8"))
        return False
    except Exception as e:
        print("Could not send SMS:", e)
        return False


def main():
    last_status = None      # "SAFE" or "WARNING"
    last_warning_text = ""

    while True:
        print(time.strftime("%H:%M:%S"), "- checking", FIELD_NAME, "in", CITY)
        try:
            w = get_weather()
            warnings = check_conditions(w)
            summary = now_line(w)
        except Exception as e:
            print("Weather fetch failed:", e)
            time.sleep(60)
            continue

        print(summary)

        if warnings:
            # ---------- WARNING ----------
            text = (f"WARNING - {FIELD_NAME}, {CITY}\n{summary}\n"
                    + "\n".join("- " + x for x in warnings)
                    + "\nProtect your field!")
            signature = "|".join(warnings)
            if signature != last_warning_text:     # don't repeat the same warning
                if send_sms(MY_PHONE, text):
                    last_warning_text = signature
            else:
                print("Same warning already sent, skipping.")
            last_status = "WARNING"
        else:
            # ---------- SAFE ----------
            print("SAFE - all conditions within limits.")
            if SAFE_SMS_EVERY_CHECK or last_status != "SAFE":
                send_sms(MY_PHONE,
                         f"SAFE - {FIELD_NAME}, {CITY}\n{summary}\n"
                         f"All conditions are within safe limits. No action needed.")
            last_status = "SAFE"
            last_warning_text = ""

        time.sleep(CHECK_EVERY_MINUTES * 60)


main()