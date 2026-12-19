"""
Indian retail calendar features for SmartStock Demand Forecasting v3.0.

Provides moving lunar/regional festival lead windows, monthly payday liquidity
cycles (1st-7th), and weekend signals without external dependencies.
"""
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

# Major Indian retail demand-driving festivals (2025-2028).
# Dates represent peak festival day; Kirana demand typically ramps 5-7 days prior.
INDIAN_FESTIVALS: Dict[date, str] = {
    # 2025
    date(2025, 1, 14): "Makar Sankranti / Pongal",
    date(2025, 2, 26): "Maha Shivaratri",
    date(2025, 3, 14): "Holi",
    date(2025, 3, 30): "Ugadi / Gudi Padwa",
    date(2025, 3, 31): "Eid-ul-Fitr",
    date(2025, 8, 9): "Raksha Bandhan",
    date(2025, 8, 15): "Independence Day",
    date(2025, 8, 27): "Ganesh Chaturthi",
    date(2025, 10, 2): "Dussehra",
    date(2025, 10, 20): "Diwali",
    date(2025, 12, 25): "Christmas",
    # 2026
    date(2026, 1, 14): "Makar Sankranti / Pongal",
    date(2026, 2, 15): "Maha Shivaratri",
    date(2026, 3, 4): "Holi",
    date(2026, 3, 19): "Ugadi / Gudi Padwa",
    date(2026, 3, 20): "Eid-ul-Fitr",
    date(2026, 8, 15): "Independence Day",
    date(2026, 8, 28): "Raksha Bandhan",
    date(2026, 9, 14): "Ganesh Chaturthi",
    date(2026, 10, 20): "Dussehra",
    date(2026, 11, 8): "Diwali",
    date(2026, 12, 25): "Christmas",
    # 2027
    date(2027, 1, 15): "Makar Sankranti / Pongal",
    date(2027, 3, 6): "Maha Shivaratri",
    date(2027, 3, 22): "Holi",
    date(2027, 3, 10): "Eid-ul-Fitr",
    date(2027, 4, 7): "Ugadi / Gudi Padwa",
    date(2027, 8, 15): "Independence Day",
    date(2027, 8, 17): "Raksha Bandhan",
    date(2027, 9, 4): "Ganesh Chaturthi",
    date(2027, 10, 9): "Dussehra",
    date(2027, 10, 29): "Diwali",
    date(2027, 12, 25): "Christmas",
    # 2028
    date(2028, 1, 15): "Makar Sankranti / Pongal",
    date(2028, 2, 23): "Maha Shivaratri",
    date(2028, 2, 27): "Eid-ul-Fitr",
    date(2028, 3, 11): "Holi",
    date(2028, 3, 27): "Ugadi / Gudi Padwa",
    date(2028, 8, 5): "Raksha Bandhan",
    date(2028, 8, 15): "Independence Day",
    date(2028, 8, 23): "Ganesh Chaturthi",
    date(2028, 9, 27): "Dussehra",
    date(2028, 10, 17): "Diwali",
    date(2028, 12, 25): "Christmas",
}

FESTIVAL_LEAD_DAYS = 7


def is_payday_window(target: date) -> bool:
    """True during the 1st-7th of the month when Indian retail salary spending peaks."""
    return 1 <= target.day <= 7


def get_festival_signal(target: date) -> Tuple[float, Optional[str]]:
    """
    Returns (buildup_intensity in [0.0, 1.0], festival_name_or_None) for a date.
    Intensity ramps linearly from 0.25 at T-7 days up to 1.0 on the festival day.
    """
    best_intensity = 0.0
    best_name: Optional[str] = None
    for fest_date, fest_name in INDIAN_FESTIVALS.items():
        delta = (fest_date - target).days
        if 0 <= delta <= FESTIVAL_LEAD_DAYS:
            intensity = round(1.0 - (delta / (FESTIVAL_LEAD_DAYS + 2.0)), 3)
            if intensity > best_intensity:
                best_intensity = intensity
                best_name = fest_name
    return best_intensity, best_name


def get_upcoming_festival_label(start: date, horizon_days: int = 14) -> Optional[str]:
    """Returns a short human-readable label if a major Indian festival falls within horizon."""
    end = start + timedelta(days=horizon_days)
    upcoming: List[Tuple[int, str]] = []
    for fest_date, fest_name in INDIAN_FESTIVALS.items():
        if start <= fest_date <= end:
            days_away = (fest_date - start).days
            upcoming.append((days_away, fest_name))
    if not upcoming:
        return None
    upcoming.sort(key=lambda x: x[0])
    days_away, name = upcoming[0]
    if days_away == 0:
        return f"{name} today"
    if days_away == 1:
        return f"{name} tomorrow"
    return f"{name} in {days_away}d"
