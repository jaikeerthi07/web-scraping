from app import scrape_google_maps_selenium, get_driver
import pandas as pd
import time

def test_maps():
    print("Testing Google Maps Selenium Scraper...")
    
    # Test Parameters
    category = "Software Companies"
    location = "San Francisco, CA"
    
    # Run Scraper
    print(f"Searching for {category} in {location}")
    df = scrape_google_maps_selenium(category, location, max_results=3)
    
    # Verification
    if not df.empty and "Error" not in df.columns:
        print("\n✅ Scraper Success!")
        print(df[["Company_Name", "Website", "Email id"]].to_string())
    elif "Error" in df.columns:
        print(f"\n❌ Scraper Failed with Error: {df.iloc[0]['Error']}")
    else:
        print("\n⚠️ Scraper returned empty results (no error, but no data).")

if __name__ == "__main__":
    test_maps()
