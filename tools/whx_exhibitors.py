"""Download the WHX Dubai 2027 exhibitor list from the public exhibitor page.

Usage: python3 tools/whx_exhibitors.py [OUT_DIR]
Writes OUT_DIR/exhibitors.json (raw) and OUT_DIR/exhibitors.csv.
"""
import csv, json, os, re, sys, time, urllib.error, urllib.request

PAGE = "https://connections.whxevents.com/widget/event/world-healthcare-week-2027/exhibitors/RXZlbnRWaWV3XzI2NTkzNDU"
API = "https://api.swapcard.com/graphql"
VIEW_ID = "RXZlbnRWaWV3XzI2NTkzNDU"
UA = "Mozilla/5.0"

RICH = """
query($v: ID!, $e: ID!, $after: String) {
  view: Core_eventExhibitorListView(viewId: $v) {
    exhibitors(cursor: {first: 50, after: $after}) {
      totalCount pageInfo { hasNextPage endCursor }
      nodes { _id name type websiteUrl htmlDescription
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
      nodes { _id name type withEvent(eventId: $e) { booths { name category } } }
    }
  }
}"""


def page_data():
    req = urllib.request.Request(PAGE, headers={"User-Agent": UA})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    props = json.loads(m.group(1))["props"]
    event_id = next(k.split(":", 1)[1] for k in props["apolloState"] if k.startswith("Core_Event:"))
    return event_id, (props.get("tokens") or {}).get("accessToken"), props["apolloState"]


def gql(query, variables, token):
    headers = {"Content-Type": "application/json", "User-Agent": UA, "Origin": "https://connections.whxevents.com"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API, json.dumps({"query": query, "variables": variables}).encode(), headers)
    try:
        return json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            return json.loads(body)
        except ValueError:
            return {"errors": [{"message": f"HTTP {e.code}: {body[:500]}"}]}


def fetch_all(event_id, token):
    query = RICH
    first = gql(query, {"v": VIEW_ID, "e": event_id, "after": None}, token)
    if first.get("errors"):
        print("Rich query failed, using basic fields:", json.dumps(first["errors"])[:800])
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


FILTERED = """
query($v: ID!, $f: [Core_EventExhibitorListViewFilterInput!], $after: String) {
  view: Core_eventExhibitorListView(viewId: $v, filters: $f) {
    exhibitors(cursor: {first: 50, after: $after}) {
      totalCount pageInfo { hasNextPage endCursor } nodes { _id }
    }
  }
}"""


def fetch_tags(token, apollo, filter_name, out):
    """Tag exhibitors with each value of one list filter (e.g. Nature of Business)."""
    view = apollo[f"Core_EventExhibitorListView:{VIEW_ID}="]
    flt = next(f for f in view["filters"] if f["name"] == filter_name)
    tags = {}
    for ref in flt["values"]:
        val = apollo[ref["__ref"]]
        label = " > ".join(x["text"] for x in val["path"]) if val.get("path") else (val.get("value") or val.get("label"))
        after, n = None, 0
        while True:
            res = gql(FILTERED, {"v": VIEW_ID, "f": [{"mustEventFiltersIn": [{"filterId": flt["id"], "values": [ref["__ref"].split(":", 1)[1]]}]}], "after": after}, token)
            if res.get("errors"):
                raise SystemExit(f"Filter error: {json.dumps(res['errors'])[:800]}")
            conn = res["data"]["view"]["exhibitors"]
            for node in conn["nodes"]:
                tags.setdefault(node["_id"], []).append(label)
            n += len(conn["nodes"])
            if not conn["pageInfo"]["hasNextPage"]:
                break
            after = conn["pageInfo"]["endCursor"]
            time.sleep(0.3)
        print(f"{filter_name}: {label}: {n}", flush=True)
    path = os.path.join(out, re.sub(r"\W+", "_", filter_name.lower()) + ".json")
    json.dump(tags, open(path, "w"), ensure_ascii=False, indent=1)
    print(f"Saved tags to {path}")


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "whx_out"
    os.makedirs(out, exist_ok=True)
    event_id, token, apollo = page_data()
    if len(sys.argv) > 3 and sys.argv[2] == "--tags":
        return fetch_tags(token, apollo, sys.argv[3], out)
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
