"""One-command demo for the talk: reactive vs InferFlow hybrid, side by side.

Default: the dashboard animates the recorded AWS L4 experiment (3 g6.2xlarge VMs, real vLLM, real VM cold
starts, 4,536 requests per policy) from minute 0, about 30 s for the hour. Every number on screen is measured.

--live additionally runs the controller live on the laptop, same window, capacity and policies (real online
q0.9 LSTM), with simulated GPU replicas and compressed time (one trace minute every --minute-s seconds, the
131 s VM cold start scaled accordingly, waits reported in trace seconds on the request schedule). The simulated
replica is a FIFO server at 1.3x the SLO capacity, which reproduces the reactive latency spike at minutes 3-5 but
is noisier than the real batching GPU, so present it as "the controller running live", not as a measurement.

  python src/serving/demo.py            # http://127.0.0.1:8050/?a=aws_l4_reactive&b=aws_l4_hybrid&play=1
  python src/serving/demo.py --live     # http://127.0.0.1:8050/?a=demo_reactive&b=demo_hybrid (~3 min)

The dashboard keeps running; press "Play from minute 0" to replay again; stop with Ctrl+C.
"""
import argparse
import glob
import os
import subprocess
import sys
import time
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COLD_VM_S = 131.0   # measured g6.2xlarge VM start to healthy vLLM


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minute-s", type=float, default=3.0, help="seconds per trace minute (3 -> the hour in 3 min)")
    ap.add_argument("--lead-s", type=float, default=15.0, help="seconds before the trace clock starts")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--out", default="out/demo")
    ap.add_argument("--live", action="store_true", help="run the controller live with simulated replicas")
    ap.add_argument("--speed", type=float, default=2.0, help="playback: trace minutes per second")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    os.chdir(ROOT)
    os.makedirs(a.out, exist_ok=True)
    py = sys.executable

    dash = subprocess.Popen([py, "src/serving/dashboard.py", "--dir", a.out, "out/aws_gpu/replay", "--port", str(a.port)])
    procs = []
    if not a.live:
        url = f"http://127.0.0.1:{a.port}/?a=aws_l4_reactive&b=aws_l4_hybrid&play=1&speed={a.speed:g}"
    else:
        for f in glob.glob(os.path.join(a.out, "*demo_*.json")):
            os.remove(f)
        start_at = time.time() + a.lead_s
        common = ["--dataset", "azure_code", "--start-b", "28597661", "--minutes", "60", "--cap", "151224",
                  "--peak-replicas", "2.0", "--min-replicas", "1", "--max-replicas", "3", "--backend", "fake",
                  "--fake-speed", "1.3", "--fake-cold-s", f"{COLD_VM_S / 60 * a.minute_s:.2f}",
                  "--minute-s", str(a.minute_s), "--start-at", f"{start_at:.2f}", "--out", a.out]
        logs = []
        for pol in ("reactive", "hybrid"):
            lf = open(os.path.join(a.out, f"demo_{pol}.log"), "w")
            logs.append(lf)
            procs.append(subprocess.Popen([py, "src/serving/replay.py", "--policy", pol, "--tag", f"demo_{pol}", *common],
                                          stdout=lf, stderr=subprocess.STDOUT))
        url = f"http://127.0.0.1:{a.port}/?a=demo_reactive&b=demo_hybrid"
        print(f"live replay starts in {a.lead_s:.0f} s; one trace minute every {a.minute_s:g} s "
              f"(~{60 * a.minute_s / 60:.0f} min total)")
    time.sleep(2)
    if not a.no_browser:
        webbrowser.open(url)
    print(f"dashboard: {url}   (Ctrl+C to stop)")
    try:
        for p in procs:
            p.wait()
        if procs:
            print("replays finished; dashboard still running (Ctrl+C to stop)")
        dash.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs + [dash]:
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
