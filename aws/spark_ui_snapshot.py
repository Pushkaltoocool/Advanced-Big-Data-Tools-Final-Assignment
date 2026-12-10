"""Save pages of EMR's persistent Spark History Server as local HTML (with their CSS/JS) and screenshot them.

The SHS of a terminated cluster is only reachable through a presigned URL that sets a session cookie, so a
headless browser cannot open it directly. This script opens the session with urllib, downloads the page and
its /shs/static assets, rewrites the links to the local copies and screenshots the result with headless Edge.

usage: AWS_PROFILE=... python aws/spark_ui_snapshot.py <cluster-id> <app-name-substring> <out-prefix> [pages...]
pages: jobs, stages, executors, environment, sql (default: stages executors)
e.g.   python aws/spark_ui_snapshot.py j-03975882MGVJE5F5VZSO req_w1 figures/evidence/sparkui_req_w1
"""
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from http.cookiejar import CookieJar

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect_spark_metrics import aws  # noqa: E402

EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe", "google-chrome", "chromium"]


def session(cluster, region):
    ui = "p-" + cluster[2:]
    arn = aws("emr", "describe-cluster", "--cluster-id", cluster, region=region)["Cluster"]["ClusterArn"]
    try:
        aws("emr", "create-persistent-app-ui", "--target-resource-arn", arn, region=region)
    except RuntimeError:
        pass
    url = aws("emr", "get-persistent-app-ui-presigned-url", "--persistent-app-ui-id", ui,
              "--persistent-app-ui-type", "SHS", region=region)["PresignedURL"]
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    op.open(url, timeout=60).read()
    return op, url.split("/shs")[0]


def main():
    cluster, app_sub, prefix = sys.argv[1:4]
    pages = sys.argv[4:] or ["stages", "executors"]
    region = os.environ.get("REGION", "ap-northeast-2")
    op, host = session(cluster, region)
    import json
    for _ in range(12):
        apps = json.loads(op.open(host + "/shs/api/v1/applications", timeout=60).read())
        app = next((a for a in apps if app_sub in a["name"]), None)
        if app:
            break
        time.sleep(15)
    if not app:
        sys.exit(f"no application matching {app_sub}")
    work = tempfile.mkdtemp()
    cache = {}

    def asset(path):
        if path not in cache:
            local = os.path.join(work, "static", os.path.basename(path.split("?")[0]))
            os.makedirs(os.path.dirname(local), exist_ok=True)
            try:
                open(local, "wb").write(op.open(host + path, timeout=60).read())
            except Exception:
                pass
            cache[path] = "static/" + os.path.basename(local)
        return cache[path]

    browser = next(b for b in EDGE if os.path.exists(b) or not os.path.isabs(b))
    for page in pages:
        path = page if "?" in page else page + "/"
        html = op.open(f"{host}/shs/history/{app['id']}/{path}", timeout=120).read().decode("utf-8", "replace")
        html = re.sub(r'(src|href)="(/shs/static/[^"]+)"', lambda m: f'{m.group(1)}="{asset(m.group(2))}"', html)
        name = re.sub(r"[^A-Za-z0-9]+", "_", page).strip("_")
        f = os.path.join(work, f"{name}.html")
        open(f, "w", encoding="utf-8").write(html)
        out = os.path.abspath(f"{prefix}_{name}.png")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1600,1200",
                        "--virtual-time-budget=8000", f"--screenshot={out}", "file:///" + f.replace("\\", "/")],
                       capture_output=True, timeout=120)
        print(out, os.path.getsize(out) if os.path.exists(out) else "FAILED")


if __name__ == "__main__":
    main()
