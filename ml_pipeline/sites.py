"""Reference locations used to build the time-series training datasets."""

# key, display name, country, latitude, longitude, extra
SITES = [
    # River sites (flood model, GloFAS river discharge)
    {"key": "patna", "name": "Patna", "country": "India", "lat": 25.61, "lon": 85.14, "river": True},
    {"key": "guwahati", "name": "Guwahati", "country": "India", "lat": 26.19, "lon": 91.74, "river": True},
    {"key": "vijayawada", "name": "Vijayawada", "country": "India", "lat": 16.51, "lon": 80.62, "river": True},
    {"key": "dhaka", "name": "Dhaka", "country": "Bangladesh", "lat": 23.81, "lon": 90.41, "river": True},
    {"key": "nakhonsawan", "name": "Nakhon Sawan", "country": "Thailand", "lat": 15.70, "lon": 100.12, "river": True},
    {"key": "cologne", "name": "Cologne", "country": "Germany", "lat": 50.94, "lon": 6.97, "river": True},
    {"key": "stlouis", "name": "St. Louis", "country": "United States", "lat": 38.63, "lon": -90.19, "river": True},
    {"key": "sacramento", "name": "Sacramento", "country": "United States", "lat": 38.58, "lon": -121.50, "river": True},
    # US counties (drought model, US Drought Monitor labels)
    {"key": "fresno", "name": "Fresno", "country": "United States", "lat": 36.75, "lon": -119.77, "fips": "06019"},
    {"key": "sanangelo", "name": "San Angelo", "country": "United States", "lat": 31.46, "lon": -100.44, "fips": "48451"},
    {"key": "phoenix", "name": "Phoenix", "country": "United States", "lat": 33.45, "lon": -112.07, "fips": "04013"},
    {"key": "fargo", "name": "Fargo", "country": "United States", "lat": 46.88, "lon": -96.79, "fips": "38017"},
    {"key": "dodgecity", "name": "Dodge City", "country": "United States", "lat": 37.75, "lon": -100.02, "fips": "20057"},
    {"key": "greeley", "name": "Greeley", "country": "United States", "lat": 40.42, "lon": -104.71, "fips": "08123"},
    {"key": "roswell", "name": "Roswell", "country": "United States", "lat": 33.39, "lon": -104.52, "fips": "35005"},
    {"key": "lincoln", "name": "Lincoln", "country": "United States", "lat": 40.81, "lon": -96.68, "fips": "31109"},
    # Coastal sites (cyclone model, NOAA IBTrACS labels)
    {"key": "chennai", "name": "Chennai", "country": "India", "lat": 13.08, "lon": 80.27, "coastal": True},
    {"key": "visakhapatnam", "name": "Visakhapatnam", "country": "India", "lat": 17.69, "lon": 83.22, "coastal": True},
    {"key": "bhubaneswar", "name": "Bhubaneswar", "country": "India", "lat": 20.30, "lon": 85.82, "coastal": True},
    {"key": "kolkata", "name": "Kolkata", "country": "India", "lat": 22.57, "lon": 88.36, "coastal": True},
    {"key": "mumbai", "name": "Mumbai", "country": "India", "lat": 19.08, "lon": 72.88, "coastal": True},
    {"key": "chittagong", "name": "Chittagong", "country": "Bangladesh", "lat": 22.36, "lon": 91.78, "coastal": True},
    {"key": "manila", "name": "Manila", "country": "Philippines", "lat": 14.60, "lon": 120.98, "coastal": True},
    {"key": "miami", "name": "Miami", "country": "United States", "lat": 25.76, "lon": -80.19, "coastal": True},
    {"key": "neworleans", "name": "New Orleans", "country": "United States", "lat": 29.95, "lon": -90.07, "coastal": True},
    # Inland heat sites
    {"key": "delhi", "name": "New Delhi", "country": "India", "lat": 28.61, "lon": 77.21},
    {"key": "bengaluru", "name": "Bengaluru", "country": "India", "lat": 12.97, "lon": 77.59},
]

# Locations the running application scans automatically.
MONITORED_KEYS = [
    "chennai", "mumbai", "delhi", "bengaluru", "kolkata", "visakhapatnam", "patna", "guwahati",
    "dhaka", "manila", "miami", "neworleans", "fresno", "phoenix", "cologne", "stlouis",
]
