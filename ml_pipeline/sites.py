"""Nepalese reference locations: what the application scans and what the models learn from.

Coordinates are town centres from GeoNames (district entries use the district
headquarters). River points are hydrological station reaches on major rivers.
"""


def _site(key, name, lat, lon, **extra):
    return {"key": key, "name": name, "country": "Nepal", "lat": lat, "lon": lon, **extra}


# Locations the running application scans automatically.
MONITORED = [
    _site("kathmandu", "Kathmandu", 27.7017, 85.3206),
    _site("pokhara", "Pokhara", 28.2669, 83.9685),
    _site("chitwan", "Chitwan (Sauraha)", 27.5747, 84.4937, river=True),
    _site("lalitpur", "Lalitpur", 27.6766, 85.3142),
    _site("bhaktapur", "Bhaktapur", 27.6728, 85.4278),
    _site("biratnagar", "Biratnagar", 26.4550, 87.2701),
    _site("birgunj", "Birgunj", 27.0104, 84.8821),
    _site("butwal", "Butwal", 27.7006, 83.4484, river=True),
    _site("bharatpur", "Bharatpur", 27.6769, 84.4359, river=True),
    _site("hetauda", "Hetauda", 27.4284, 85.0322),
    _site("dharan", "Dharan", 26.8125, 87.2836),
    _site("janakpur", "Janakpur", 26.7183, 85.9065),
    _site("nepalgunj", "Nepalgunj", 28.0500, 81.6167),
    _site("dhangadhi", "Dhangadhi", 28.7079, 80.5961),
    _site("lumbini", "Lumbini", 27.4815, 83.2760),
    _site("mustang", "Mustang (Jomsom)", 28.7804, 83.7230),
    _site("gorkha", "Gorkha", 28.0000, 84.6333),
    _site("sindhupalchok", "Sindhupalchok (Chautara)", 27.7748, 85.7107),
    _site("dolakha", "Dolakha (Charikot)", 27.6667, 86.0333),
    _site("solukhumbu", "Solukhumbu (Salleri)", 27.5057, 86.5866),
    _site("birendranagar", "Birendranagar", 28.6019, 81.6339),
]

# Extra points on major rivers, used only to train the flood model.
RIVER_STATIONS = [
    _site("chatara", "Koshi at Chatara", 26.8667, 87.1667, river=True),
    _site("chisapani", "Karnali at Chisapani", 28.6400, 81.2800, river=True),
    _site("devghat", "Narayani at Devghat", 27.7400, 84.4300, river=True),
    _site("karmaiya", "Bagmati at Karmaiya", 27.1300, 85.4800, river=True),
    _site("kusum", "West Rapti at Kusum", 28.0100, 82.1200, river=True),
    _site("mahendranagar", "Mahakali near Mahendranagar", 28.9600, 80.1500, river=True),
]

SITES = MONITORED + RIVER_STATIONS

# Cities outside Nepal that are also scanned. Kept short on purpose: every
# location counts against the weather provider's free daily limit. Not training
# data, so the Nepal-trained models are not applied to them.
WORLD = [
    _site("delhi", "Delhi", 28.6139, 77.2090, country="India"),
    _site("dhaka", "Dhaka", 23.8103, 90.4125, country="Bangladesh"),
    _site("beijing", "Beijing", 39.9042, 116.4074, country="China"),
    _site("tokyo", "Tokyo", 35.6762, 139.6503, country="Japan"),
    _site("london", "London", 51.5074, -0.1278, country="United Kingdom"),
    _site("newyork", "New York", 40.7128, -74.0060, country="United States"),
    _site("nairobi", "Nairobi", -1.2921, 36.8219, country="Kenya"),
    _site("sydney", "Sydney", -33.8688, 151.2093, country="Australia"),
]
