import requests
import socket
import ssl
import time
import xml.etree.ElementTree as ET

from datetime import datetime, timedelta, timezone


# ==========================================
# CONFIGURATION
# ==========================================

API_BASE = "https://api.themeparks.wiki/v1"

TAK_HOST = "YOUR_TAK_SERVER"
TAK_PORT = 8089

CA_CERT = "/path/to/ca.pem"
CLIENT_CERT = "/path/to/client.pem"
CLIENT_KEY = "/path/to/client.key"

UPDATE_INTERVAL = 60
STALE_SECONDS = 180

PARK_NAMES = [
    "Disneyland Park",
    "Disney California Adventure Park"
]


# ==========================================
# THEME PARKS API
# ==========================================

def api_get(endpoint):

    response = requests.get(
        f"{API_BASE}/{endpoint.lstrip('/')}",
        timeout=30
    )

    response.raise_for_status()

    return response.json()


# ==========================================
# DISCOVER BOTH DISNEYLAND PARKS
# ==========================================

def find_parks():

    data = api_get("destinations")

    parks = {}

    for destination in data.get("destinations", []):

        if destination.get("name") != "Disneyland Resort":
            continue

        for park in destination.get("parks", []):

            park_name = park.get("name")
            park_id = park.get("id")

            if park_name in PARK_NAMES and park_id:

                parks[park_id] = park_name

                print(f"[PARK FOUND] {park_name}")

    missing = set(PARK_NAMES) - set(parks.values())

    if missing:

        raise RuntimeError(
            f"Unable to find parks: {missing}"
        )

    return parks


# ==========================================
# GET ATTRACTION METADATA
# ==========================================

def get_attractions(park_id):

    data = api_get(
        f"entity/{park_id}/children"
    )

    attractions = {}

    for entity in data.get("children", []):

        if entity.get("entityType") != "ATTRACTION":
            continue

        location = entity.get("location") or {}

        latitude = location.get("latitude")
        longitude = location.get("longitude")

        if latitude is None or longitude is None:
            continue

        attractions[entity["id"]] = {
            "name": entity["name"],
            "latitude": latitude,
            "longitude": longitude
        }

    return attractions


# ==========================================
# GET LIVE WAIT TIMES
# ==========================================

def get_live_data(park_id):

    data = api_get(
        f"entity/{park_id}/live"
    )

    return data.get("liveData", [])


# ==========================================
# FORMAT ATTRACTION STATUS
# ==========================================

def get_wait_status(ride):

    status = ride.get("status", "UNKNOWN")

    if status == "CLOSED":
        return "CLOSED"

    if status == "DOWN":
        return "DOWN"

    if status == "REFURBISHMENT":
        return "REFURBISHMENT"

    if status != "OPERATING":
        return status

    queue = ride.get("queue") or {}
    standby = queue.get("STANDBY") or {}

    wait_time = standby.get("waitTime")

    if wait_time is None:
        return "NO_DATA"

    return f"{wait_time}min"


# ==========================================
# GENERATE CURSOR ON TARGET TIMESTAMP
# ==========================================

def cot_timestamp(value):

    return value.strftime(
        "%Y-%m-%dT%H:%M:%S.000Z"
    )


# ==========================================
# GENERATE CURSOR ON TARGET XML
# ==========================================

def generate_cot(
    ride_id,
    name,
    latitude,
    longitude,
    wait_status,
    park_name
):

    now = datetime.now(timezone.utc)

    stale = now + timedelta(
        seconds=STALE_SECONDS
    )

    callsign = f"{name}_{wait_status}"

    event = ET.Element(
        "event",
        {
            "version": "2.0",
            "uid": f"disneyland-{ride_id}",
            "type": "a-n-G",
            "how": "m-g",
            "time": cot_timestamp(now),
            "start": cot_timestamp(now),
            "stale": cot_timestamp(stale)
        }
    )

    ET.SubElement(
        event,
        "point",
        {
            "lat": str(latitude),
            "lon": str(longitude),
            "hae": "0",
            "ce": "10",
            "le": "10"
        }
    )

    detail = ET.SubElement(event, "detail")

    ET.SubElement(
        detail,
        "contact",
        {
            "callsign": callsign
        }
    )

    remarks = ET.SubElement(
        detail,
        "remarks"
    )

    remarks.text = (
        f"Park: {park_name}\n"
        f"Attraction: {name}\n"
        f"Status: {wait_status}\n"
        f"Source: ThemeParks.wiki\n"
        f"Updated: {cot_timestamp(now)}"
    )

    return ET.tostring(
        event,
        encoding="utf-8",
        xml_declaration=True
    ) + b"\n"


# ==========================================
# CONNECT TO TAK SERVER USING MUTUAL TLS
# ==========================================

def connect_tak():

    context = ssl.create_default_context(
        ssl.Purpose.SERVER_AUTH,
        cafile=CA_CERT
    )

    context.load_cert_chain(
        certfile=CLIENT_CERT,
        keyfile=CLIENT_KEY
    )

    raw_socket = socket.create_connection(
        (TAK_HOST, TAK_PORT),
        timeout=15
    )

    try:

        tak_socket = context.wrap_socket(
            raw_socket,
            server_hostname=TAK_HOST
        )

    except Exception:

        raw_socket.close()

        raise

    print("[TAK] Secure connection established")

    print(
        f"[TAK] TLS version: {tak_socket.version()}"
    )

    return tak_socket


# ==========================================
# PROCESS AND PUBLISH ATTRACTION DATA
# ==========================================

def publish_attractions(
    tak_socket,
    attractions,
    live_data,
    park_name
):

    count = 0

    for ride in live_data:

        ride_id = ride.get("id")

        if ride_id not in attractions:
            continue

        attraction = attractions[ride_id]

        name = attraction["name"]
        latitude = attraction["latitude"]
        longitude = attraction["longitude"]

        wait_status = get_wait_status(ride)

        cot_message = generate_cot(
            ride_id,
            name,
            latitude,
            longitude,
            wait_status,
            park_name
        )

        tak_socket.sendall(cot_message)

        print(
            f"[CoT] {park_name} | "
            f"{name}_{wait_status}"
        )

        count += 1

    print(
        f"[UPDATE] {park_name}: "
        f"{count} markers published"
    )

    return count


# ==========================================
# MAIN APPLICATION
# ==========================================

def main():

    print("=" * 60)
    print("DISNEYLAND TAK APPLICATION")
    print("=" * 60)

    parks = {}
    attraction_cache = {}
    tak_socket = None

    try:

        while True:

            cycle_start = time.monotonic()

            try:

                # Discover both theme parks
                if not parks:

                    parks = find_parks()

                # Establish secure TAK connection
                if tak_socket is None:

                    tak_socket = connect_tak()

                total_markers = 0

                # Process each park independently
                for park_id, park_name in parks.items():

                    try:

                        print(
                            f"\n[PROCESSING] {park_name}"
                        )

                        # Cache attraction metadata
                        if park_id not in attraction_cache:

                            attraction_cache[park_id] = (
                                get_attractions(park_id)
                            )

                            print(
                                f"[CACHE] "
                                f"{len(attraction_cache[park_id])} "
                                f"attractions"
                            )

                        # Retrieve current wait times
                        live_data = get_live_data(
                            park_id
                        )

                        # Generate and transmit CoT
                        total_markers += publish_attractions(
                            tak_socket,
                            attraction_cache[park_id],
                            live_data,
                            park_name
                        )

                    except requests.RequestException as error:

                        print(
                            f"[API ERROR] {park_name}: "
                            f"{error}"
                        )

                print("-" * 60)

                print(
                    f"[COMPLETE] Published "
                    f"{total_markers} markers"
                )

                print("-" * 60)

            except requests.RequestException as error:

                print(f"[API ERROR] {error}")

            except (OSError, ssl.SSLError):

                print("[TAK ERROR] Connection failed")

                if tak_socket is not None:

                    tak_socket.close()

                tak_socket = None

                print(
                    "[TAK] Will reconnect on next cycle"
                )

            except Exception as error:

                print(f"[ERROR] {error}")

            # Maintain the configured update interval
            elapsed = time.monotonic() - cycle_start

            sleep_time = max(
                0,
                UPDATE_INTERVAL - elapsed
            )

            print(
                f"[WAIT] Next update in "
                f"{sleep_time:.1f} seconds"
            )

            time.sleep(sleep_time)

    except KeyboardInterrupt:

        print("\n[STOP] Disneyland TAK application stopped")

    finally:

        if tak_socket is not None:

            tak_socket.close()


# ==========================================
# APPLICATION ENTRY POINT
# ==========================================

if __name__ == "__main__":

    main()
