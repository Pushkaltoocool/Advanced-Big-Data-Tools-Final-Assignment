"""InferFlow LSTM prototype (PyTorch; MLlib has no recurrent models).

Reads the zero-filled bucket series and the feature table written by inferflow_spark.py, so the
LSTM sees the same buckets, the same horizon and the same chronological 70/15/15 split as MLlib.

  python src/lstm_forecast.py --out out/local --horizon 3 --dataset burstgpt
  python src/lstm_forecast.py --dataset azure_code --horizon 6 --quantile 0.9   # capacity forecast

--quantile q trains with the pinball loss, so the network forecasts the q-quantile of future load
instead of its mean. Quantiles commute with the monotone log1p/standardise transform, so the loss is
applied in the transformed space and expm1 of the output is the q-quantile in tokens/min.
Without a matching features_res{res}_h{h} table the label is derived from the series (tok at b+h).
"""
import argparse
import glob
import json
import time

import numpy as np
import pandas as pd
import torch
from torch import nn

FEATS = ["tok", "req", "in_tok", "out_tok"]


def load(out, res, h, ds):
    s = pd.concat(pd.read_parquet(p) for p in glob.glob(f"{out}/series_res{res}/*.parquet"))
    s = s[s.dataset == ds].sort_values("b").reset_index(drop=True)
    files = glob.glob(f"{out}/features_res{res}_h{h}/*.parquet")
    if files:
        f = pd.concat(pd.read_parquet(p, columns=["dataset", "b", "label"]) for p in files)
        f = f[f.dataset == ds]
    else:  # same definition as the Spark job: label(b) = tok(b + h), first day dropped (lag-1440 feature)
        f = pd.DataFrame({"dataset": ds, "b": s.b, "label": s.tok.shift(-h)}).iloc[1440 if len(s) > 4000 else 60:-h]
        f = f.dropna()
    lo, hi = f.b.min(), f.b.max()
    f["pos"] = (f.b - lo) / (hi - lo)
    return s, f


def windows(s, f, L, h, res):
    X = np.log1p(s[FEATS].to_numpy(np.float32))
    sec = (s.b.to_numpy() * res) % 86400
    X = np.concatenate([X, np.sin(2 * np.pi * sec / 86400)[:, None], np.cos(2 * np.pi * sec / 86400)[:, None]], 1).astype(np.float32)
    idx = pd.Series(np.arange(len(s)), index=s.b.to_numpy())
    rows = idx.reindex(f.b.to_numpy()).to_numpy()
    ok = rows >= L - 1
    rows, ff = rows[ok], f[ok]
    seq = np.stack([X[r - L + 1:r + 1] for r in rows])
    return seq, ff.label.to_numpy(np.float32), ff.pos.to_numpy(), ff.b.to_numpy(), s.tok.to_numpy()[rows]


class Net(nn.Module):
    def __init__(self, d, hdim=64):
        super().__init__()
        self.lstm = nn.LSTM(d, hdim, num_layers=2, batch_first=True, dropout=0.1)
        self.head = nn.Sequential(nn.Linear(hdim, 32), nn.ReLU(), nn.Linear(32, 1))

    def forward(self, x):
        o, _ = self.lstm(x)
        return self.head(o[:, -1]).squeeze(-1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="out/local")
    p.add_argument("--res", type=int, default=60)
    p.add_argument("--horizon", type=int, default=3)
    p.add_argument("--dataset", default="burstgpt")
    p.add_argument("--lookback", type=int, default=60)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--threads", type=int, default=8)
    p.add_argument("--batch", type=int, default=1024)
    p.add_argument("--quantile", type=float, default=None, help="pinball-loss quantile (e.g. 0.9); default MSE")
    p.add_argument("--device", default="cpu", help="cpu | cuda")
    p.add_argument("--no-cudnn", action="store_true",
                   help="use PyTorch's native LSTM kernels instead of cuDNN/MIOpen (the MIOpen LSTM did not train on RDNA4)")
    p.add_argument("--save-model", action="store_true", help="write model + scalers for online use")
    a = p.parse_args()
    torch.manual_seed(7); np.random.seed(7)
    torch.set_num_threads(a.threads)
    dev = torch.device(a.device)
    if a.no_cudnn:
        torch.backends.cudnn.enabled = False

    s, f = load(a.out, a.res, a.horizon, a.dataset)
    X, y, pos, b, tok_now = windows(s, f, a.lookback, a.horizon, a.res)
    tr, va, te = pos < 0.70, (pos >= 0.70) & (pos < 0.85), pos >= 0.85
    mu, sd = X[tr].reshape(-1, X.shape[2]).mean(0), X[tr].reshape(-1, X.shape[2]).std(0) + 1e-6
    X = (X - mu) / sd
    # log1p target, standardised: robust to the level shift between training and test periods
    yl = np.log1p(y); ym, ys = yl[tr].mean(), yl[tr].std()
    Xt, yt = torch.tensor(X).to(dev), torch.tensor(((yl - ym) / ys).astype(np.float32)).to(dev)
    inv = lambda z: np.expm1(z * ys + ym)

    net = Net(X.shape[2]).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-4)
    if a.quantile is None:
        loss_fn = nn.MSELoss()
    else:
        q = a.quantile
        loss_fn = lambda pr, tg: torch.mean(torch.maximum(q * (tg - pr), (q - 1) * (tg - pr)))
    tri, vai = np.where(tr)[0], np.where(va)[0]
    best, best_state, hist = 1e18, None, []
    t0 = time.perf_counter()
    for ep in range(a.epochs):
        net.train()
        perm = np.random.permutation(tri)
        for i in range(0, len(perm), a.batch):
            bi = perm[i:i + a.batch]
            opt.zero_grad()
            l = loss_fn(net(Xt[bi]), yt[bi]); l.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step()
        net.eval()
        with torch.no_grad():
            pv = inv(net(Xt[vai]).cpu().numpy())
        # model selection on the training objective (pinball for quantile models, MAE otherwise)
        e = y[vai] - pv
        vmae = float(np.abs(e).mean()) if a.quantile is None else float(np.maximum(a.quantile * e, (a.quantile - 1) * e).mean())
        hist.append(vmae)
        if vmae < best:
            best, best_state = vmae, {k: v.clone() for k, v in net.state_dict().items()}
        print(f"epoch {ep+1} val {'MAE' if a.quantile is None else 'pinball'} {vmae:,.0f}", flush=True)
    if dev.type == "cuda":
        torch.cuda.synchronize()
    train_s = time.perf_counter() - t0
    net.load_state_dict(best_state)

    tei = np.where(te)[0]
    t1 = time.perf_counter()
    with torch.no_grad():
        pt = np.concatenate([net(Xt[tei[i:i + 4096]]).cpu().numpy() for i in range(0, len(tei), 4096)])
    pt = inv(pt)
    infer_s = time.perf_counter() - t1
    pt = np.maximum(pt, 0)
    yte = y[tei]
    thr = float(np.quantile(y[tr], 0.95))
    sp = yte >= thr
    qtag = "" if a.quantile is None else f"_q{int(round(100 * a.quantile))}"
    key = f"lstm{qtag}"
    res = {"dataset": a.dataset, "model": "LSTM" + ("" if a.quantile is None else f" q{a.quantile}"),
           "features": "token-aware, log target (seq)", "key": key, "quantile": a.quantile, "horizon": a.horizon,
           "coverage": float((pt >= yte).mean()),
           "n_train": int(tr.sum()), "n_test": int(te.sum()), "spike_thr_p95": thr,
           "mae": float(np.abs(pt - yte).mean()), "rmse": float(np.sqrt(((pt - yte) ** 2).mean())),
           "r2": float(1 - ((pt - yte) ** 2).mean() / yte.var()),
           "spike_mae": float(np.abs(pt - yte)[sp].mean()), "spike_under": float((pt < yte)[sp].mean()),
           "spike_ratio": float((pt / yte)[sp].mean()), "n_spike": int(sp.sum()),
           "train_s": train_s, "infer_s": infer_s, "infer_rows_per_s": len(tei) / infer_s,
           "train_rows_per_s": tr.sum() * a.epochs / train_s, "epochs": a.epochs, "val_mae_hist": hist,
           "lookback": a.lookback, "params": sum(p.numel() for p in net.parameters()),
           "device": a.device if dev.type == "cpu" else torch.cuda.get_device_name(0), "threads": a.threads, "cudnn": torch.backends.cudnn.enabled,
           "torch": torch.__version__}
    print(json.dumps({k: v for k, v in res.items() if k != "val_mae_hist"}, indent=2))
    dtag = "" if dev.type == "cpu" else "_cuda"
    with open(f"{a.out}/lstm_{a.dataset}_h{a.horizon}{qtag}{dtag}.json", "w") as fh:
        json.dump(res, fh, indent=2)
    pd.DataFrame({"b": b[tei], "tok": tok_now[tei], "label": yte, "prediction": pt}).to_csv(
        f"{a.out}/preds_{a.dataset}_{key}" + ("" if a.horizon == 3 else f"_h{a.horizon}") + ".csv", index=False)
    if a.save_model:
        torch.save({"state": {k: v.cpu() for k, v in net.state_dict().items()}, "mu": mu, "sd": sd, "ym": ym, "ys": ys,
                    "lookback": a.lookback, "res": a.res, "horizon": a.horizon, "quantile": a.quantile,
                    "d": X.shape[2]}, f"{a.out}/model_{a.dataset}_{key}_h{a.horizon}.pt")


if __name__ == "__main__":
    main()
