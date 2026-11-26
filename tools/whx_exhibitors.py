"""Download the WHX Dubai 2027 exhibitor list from the public exhibitor page.

Usage: python3 tools/whx_exhibitors.py [OUT_DIR]
Writes OUT_DIR/exhibitors.json (raw) and OUT_DIR/exhibitors.csv.
"""
import csv, json, os, re, sys, time, urllib.request

PAGE = "https://connections.whxevents.com/widget/event/world-healthcare-week-2027/exhibitors/RXZlbnRWaWV3XzI2NTkzNDU"
API = "https://api.swapcard.com/graphql"
VIEW_ID = "RXZlbnRWaWV3XzI2NTkzNDU"
UA = "Mozilla/5.0"

RICH = """
query($v: ID!, $e: ID!, $after: String) {
  view: Core_eventExhibitorListView(viewId: $v) {
    exhibitors(cursor: {first: 50, after: $after}) {
      totalCount pageInfo { hasNextPage endCursor }
      nodes { id name type websiteUrl htmlDescription
        address { country city }
        withEvent(eventId: $e) { booths { name category } } }
    }
  }
}"""
BASIC = """
query($v: ID!, $e: ID!, $after: String) {
  view: Core_eventExhibitorListView(viewId: $v) {
    exhibitors(cursor: {first: 50, after: $after}) {
      totalCount pageInfo { hasNextPage endCursor }
      nodes { id name type withEvent(eventId: $e) { booths { name category } } }
    }
  }
}"""


def page_data():
    req = urllib.request.Request(PAGE, headers={"User-Agent": UA})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    props = json.loads(m.group(1))["props"]
    event_id = next(v["id"] for k, v in props["apolloState"].items() if k.startswith("Core_Event:"))
    return event_id, (props.get("tokens") or {}).get("accessToken")


def gql(query, variables, token):
    headers = {"Content-Type": "application/json", "User-Agent": UA, "Origin": "https://connections.whxevents.com"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API, json.dumps({"query": query, "variables": variables}).encode(), headers)
    return json.load(urllib.request.urlopen(req, timeout=60))


def fetch_all(event_id, token):
    query = RICH
    first = gql(query, {"v": VIEW_ID, "e": event_id, "after": None}, token)
    if first.get("errors"):
        print("Rich query failed, using basic fields:", first["errors"][0].get("message"))
        query = BASIC
    nodes, after = [], None
    while True:
        res = gql(query, {"v": VIEW_ID, "e": event_id, "after": after}, token)
        if res.get("errors"):
            raise SystemExit(f"API error: {res['errors']}")
        conn = res["data"]["view"]["exhibitors"]
        nodes += conn["nodes"]
        print(f"{len(nodes)}/{conn['totalCount']}", flush=True)
        if not conn["pageInfo"]["hasNextPage"]:
            return nodes
        after = conn["pageInfo"]["endCursor"]
        time.sleep(0.5)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "whx_out"
    os.makedirs(out, exist_ok=True)
    event_id, token = page_data()
    nodes = fetch_all(event_id, token)
    json.dump(nodes, open(os.path.join(out, "exhibitors.json"), "w"), ensure_ascii=False, indent=1)
    with open(os.path.join(out, "exhibitors.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "venue_list", "booths", "country", "city", "website", "description"])
        for n in nodes:
            booths = (n.get("withEvent") or {}).get("booths") or []
            addr = n.get("address") or {}
            desc = re.sub(r"<[^>]+>", " ", n.get("htmlDescription") or "")
            w.writerow([n["name"], n.get("type"), "; ".join(b["name"] for b in booths),
                        addr.get("country"), addr.get("city"), n.get("websiteUrl"), " ".join(desc.split())])
    print(f"Saved {len(nodes)} exhibitors to {out}")


if __name__ == "__main__":
    main()
