# DisneyTAK

A lightweight Python application that integrates live Disneyland attraction wait times into the Team Awareness Kit (TAK) ecosystem using Cursor on Target (CoT) messaging.

The application retrieves publicly available theme park data, converts attraction locations and wait times into CoT messages, and publishes them to a TAK Server. This allows users to visualize attraction wait times directly on their TAK maps.

## Features

- Live attraction wait times
- Disneyland and Disney California Adventure support
- Automatic park and attraction discovery
- Geographically positioned CoT markers
- Persistent marker UIDs to prevent duplicate icons
- Automatic updates every 60 seconds
- Secure TLS communication with TAK Server
- Compatible with OpenTAKServer

## Architecture

```text
ThemeParks.wiki API
        |
        v
   DisneyTAK.py
        |
   JSON to CoT XML
        |
        v
     TAK Server
        |
   +----+----+
   |    |    |
 ATAK iTAK TAKX
```

## Requirements

- Python 3
- Internet connectivity
- An operational TAK Server
- Valid TAK client certificates

## Configuration

Update the application configuration with your environment-specific settings.

| Setting | Description |
|---|---|
| API | ThemeParks.wiki API endpoint |
| TAK Host | TAK Server hostname |
| TAK Port | TLS connection port (typically 8089) |
| CA Certificate | Trusted certificate authority |
| Client Certificate | Application certificate |
| Client Key | Application private key |
| Update Interval | 60 seconds by default |
| Stale Interval | Duration before a CoT marker becomes stale |

Certificates, private keys, and deployment-specific information should not be committed to the repository.

## Running the Application

Create a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Run the application:

```bash
python3 disneytak.py
```

The application will continuously retrieve and publish attraction wait times until stopped.

## How It Works

1. Discover Disneyland Resort parks through the ThemeParks.wiki API.
2. Retrieve and cache attraction names, identifiers, and geographic coordinates.
3. Query live attraction wait times.
4. Convert attraction data from JSON into CoT XML.
5. Transmit CoT messages to the TAK Server over TLS.
6. Repeat at the configured update interval.

Each attraction receives a persistent CoT UID, allowing subsequent messages to update existing map markers rather than create new ones.

Example marker names:

```text
Space Mountain_45min
Pirates of the Caribbean_15min
Matterhorn Bobsleds_35min
```

## Application Structure

| Function | Purpose |
|---|---|
| `api_get()` | Retrieves API data |
| `find_parks()` | Discovers Disneyland Resort parks |
| `get_attractions()` | Retrieves attraction metadata |
| `get_live_data()` | Retrieves current wait times |
| `timestamp()` | Generates CoT-compatible timestamps |
| `generate_cot()` | Constructs CoT XML messages |
| `connect_tak()` | Establishes a secure TAK connection |
| `publish_attractions()` | Publishes attraction markers |
| `main()` | Manages the application lifecycle |

## Future Development

- Historical wait-time collection and analysis
- Predictive wait-time modeling
- AI-assisted attraction recommendations
- Dynamic route generation within TAK
- Multimodal data fusion with additional data sources
- Integration with external situational awareness platforms

## Resources

- [ThemeParks.wiki API](https://themeparks.wiki/api)
- [OpenTAKServer](https://github.com/brian7704/OpenTAKServer)
- [TAK Product Center](https://tak.gov)

## Disclaimer

This is an independent proof-of-concept project and is not affiliated with or endorsed by Disney. Attraction data is provided through a third-party API and may be delayed or inaccurate.
