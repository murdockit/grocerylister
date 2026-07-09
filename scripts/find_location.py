"""CLI helper: look up Kroger locationIds near a zip code.

Usage: python -m scripts.find_location 45202
"""
from __future__ import annotations

import sys

from app.config import get_settings
from app.kroger import KrogerClient


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python -m scripts.find_location <zip_code>")
        raise SystemExit(1)

    zip_code = sys.argv[1]
    kroger = KrogerClient(get_settings())
    locations = kroger.search_locations(zip_code)
    if not locations:
        print("No locations found.")
        return

    for loc in locations:
        address = loc.get("address", {})
        print(f"{loc.get('locationId')}  {loc.get('name')}  "
              f"{address.get('addressLine1', '')} {address.get('city', '')} {address.get('zipCode', '')}")
    print("\nSet KROGER_LOCATION_ID in your .env to the locationId of your store.")


if __name__ == "__main__":
    main()
