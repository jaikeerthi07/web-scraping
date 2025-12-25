from apify_client import ApifyClient
import json

# Initialize the ApifyClient with the user's token
client = ApifyClient("apify_api_VNmL4XQXmHtpOhhfeG800jSYNGU5402o5dsk")

# Prepare the Actor input
run_input = {
    "searchQuery": "Software Engineer",
    "locations": ["United States"],
    "maxItems": 1,
    "profileScraperMode": "Short", # Testing this flag
    "autoQuerySegmentation": False,
}

print("Running HarvestAPI Search (debug)...")
# Run the Actor and wait for it to finish
run = client.actor("harvestapi/linkedin-profile-search").call(run_input=run_input)

# Fetch and print Actor results from the run's dataset (if there are any)
print(f"Run finished. Dataset ID: {run['defaultDatasetId']}")
dataset_items = client.dataset(run["defaultDatasetId"]).list_items().items

# Save to file for inspection
with open("debug_harvest_output.json", "w", encoding="utf-8") as f:
    json.dump(dataset_items, f, indent=4)

print("Saved output to debug_harvest_output.json")
