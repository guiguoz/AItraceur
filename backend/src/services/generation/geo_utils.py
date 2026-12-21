"""geo_utils — conversion mètres ↔ degrés géographiques."""
import math

M_PER_DEG_LAT = 111_320.0


def m_per_deg_lng(lat_deg: float) -> float:
    """Mètres par degré de longitude à la latitude lat_deg."""
    return M_PER_DEG_LAT * math.cos(math.radians(lat_deg))


def offset_lnglat(lng: float, lat: float, dx_m: float, dy_m: float) -> tuple[float, float]:
    """Déplace (lng, lat) de dx_m mètres à l'est et dy_m mètres au nord."""
    return lng + dx_m / m_per_deg_lng(lat), lat + dy_m / M_PER_DEG_LAT
