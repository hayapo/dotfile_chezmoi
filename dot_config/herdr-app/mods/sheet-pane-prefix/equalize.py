"""Give the side-by-side panes of the given herdr-app tabs equal widths.

argv[1]: JSON {tab id: [pane ids]}, the tabs whose panes just changed.
"""
import json
import subprocess
import sys
import time


def leaves(node):
    if "children" not in node:
        return [node["id"]]
    return [leaf for child in node["children"] for leaf in leaves(child)]


def columns(node):
    """How many panes wide the node is."""
    if "children" not in node:
        return 1
    widths = [columns(child) for child in node["children"]]
    return sum(widths) if node["type"] == "row" else max(widths)


def equalize(node):
    for child in node.get("children", []):
        if node["type"] == "row":
            child["size"] = {"weight": columns(child) / columns(node)}
        equalize(child)


def rpc(method, **params):
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    out = subprocess.run(["hc", "connect"], input=json.dumps(request) + "\n",
                         capture_output=True, text=True, timeout=10, check=True).stdout
    return json.loads(out.splitlines()[0])


def main(wanted):
    # The app may not have written the new panes to the core yet, and a
    # concurrent write makes doc.set fail: read again in both cases.
    for _ in range(20):
        doc = rpc("doc.get", name="herdr-app")["result"]
        tabs = {t["id"]: t for s in doc["value"]["spaces"] for t in s["tabs"]}
        if all(tab in tabs and sorted(leaves(tabs[tab]["root"])) == sorted(panes)
               for tab, panes in wanted.items()):
            for tab in wanted:
                equalize(tabs[tab]["root"])
            if "result" in rpc("doc.set", name="herdr-app", value=doc["value"], version=doc["version"]):
                return
        time.sleep(0.25)
    sys.exit("herdr-app layout did not settle")


if __name__ == "__main__":
    main(json.loads(sys.argv[1]))
