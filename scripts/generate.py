"""Each deterministic game is an independent, atomically committed gzip shard."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import time

from jobs import CACHE, ENGINE, RESULTS, digest, locked, save, snapshot


def run(args):
    folder = RESULTS / "selfplay" / args.label
    folder.mkdir(parents=True, exist_ok=True)
    model = "material" if args.model == "material" else str(snapshot(Path(args.model)))
    plan = dict(label=args.label, model="material" if model=="material" else Path(model).stem,
                engine=digest(ENGINE), seed=args.seed, nodes=args.nodes, games=args.games)
    manifest = folder / "plan.json"
    if manifest.exists():
        old = json.loads(manifest.read_text())
        # Rebuilding can change the PE timestamp. Resume the pinned executable.
        plan["engine"] = old["engine"]
        if old != plan:
            raise ValueError("run parameters differ from recorded plan")
        engine = CACHE / (old["engine"]+".exe")
        if not engine.exists() and digest(ENGINE)==old["engine"]:
            snapshot(ENGINE)
        if digest(engine)!=old["engine"]:
            raise ValueError("missing pinned executable")
    else:
        engine = snapshot(ENGINE)
        save(manifest, plan)

    def game(index):
        path = folder / f"{index:05}.gz"
        if path.exists():
            return
        start = time.monotonic()
        output = subprocess.check_output([engine, "selfplay", str(args.seed+index),
                                          str(args.nodes), model], text=True, creationflags=subprocess.CREATE_NO_WINDOW).splitlines()
        if not output[-1].startswith("end "):
            raise ValueError("incomplete game")
        result, reason = output[-1].split()[1:]
        rows = [line.split() for line in output if line.startswith("sample ")]
        data = dict(seed=args.seed+index, moves=[line[5:] for line in output if line.startswith("move ")],
                    samples=[[int(ply),int(score),list(map(int,features.split(",")))]
                             for _,ply,score,features in rows], result=int(result),reason=reason,
                    seconds=round(time.monotonic()-start, 5))
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(data,separators=(",",":")).encode(),mtime=0))
        tmp.replace(path)
    start = time.monotonic()
    count = len(list(folder.glob("*.gz")))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for index, _ in enumerate(pool.map(game,range(args.games)),1):
            if index%32==0:
                print(f"{index}/{args.games}",flush=True)
    games = [json.loads(gzip.decompress(p.read_bytes())) for p in sorted(folder.glob("*.gz"))]
    elapsed = time.monotonic()-start
    rate = dict(completed_this_run=len(games)-count,seconds=elapsed,workers=args.workers)
    if rate["completed_this_run"]:
        save(folder/"throughput.json",rate)
    print(sum(len(g["samples"]) for g in games),"training samples")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("model")
    parser.add_argument("seed",type=int)
    parser.add_argument("games",type=int)
    parser.add_argument("nodes",type=int)
    parser.add_argument("--workers",type=int,choices=range(1,7),default=3)
    args=parser.parse_args()
    with locked("generate-"+args.label):
        run(args)


