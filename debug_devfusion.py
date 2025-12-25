from apify_client import ApifyClient
import json

client = ApifyClient("apify_api_VNmL4XQXmHtpOhhfeG800jSYNGU5402o5dsk")

# This is the ID-based URL from the previous debug output
test_url = "https://www.linkedin.com/in/ACwAAAI24c0BMavv_jLio8C30xelOOOXvyMgeSg"

run_input = {
    "profileUrls": [test_url],
}

print(f"Running DevFusion Scraper for {test_url}...")
# Run the Actor
run = client.actor("dev_fusion/Linkedin-Profile-Scraper").call(run_input=run_input)

print(f"Run finished. Dataset ID: {run['defaultDatasetId']}")
dataset_items = client.dataset(run["defaultDatasetId"]).list_items().items

# Save to file
with open("debug_devfusion_output.json", "w", encoding="utf-8") as f:
    json.dump(dataset_items, f, indent=4)

print("Saved output to debug_devfusion_output.json")
