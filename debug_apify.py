from apify_client import ApifyClient
import json

TOKEN = "apify_api_VNmL4XQXmHtpOhhfeG800jSYNGU5402o5dsk"
ACTOR_ID = "dev_fusion/Linkedin-Profile-Scraper"

try:
    client = ApifyClient(TOKEN)
    runs = client.actor(ACTOR_ID).runs().list().items
    if runs:
        last_run = runs[0]
        dataset_id = last_run["defaultDatasetId"]
        items = client.dataset(dataset_id).list_items().items
        if items:
            with open("debug_output.json", "w", encoding="utf-8") as f:
                json.dump(items[0], f, indent=2)
            print("Dumped to debug_output.json")
        else:
            print("No items")
    else:
        print("No runs")
except Exception as e:
    print(e)
