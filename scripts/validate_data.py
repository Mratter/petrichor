"""Check game provenance, deterministic replay and integer inference from independent reads."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from jobs import ENGINE, RESULTS, digest, save

START="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
PIECES="PNBRQKpnbrqk"


def active(frame):
    return sorted(64*PIECES.index(pc)+i for i,pc in enumerate(frame) if pc!=".")


def scores(path,features):
    vals=struct.unpack("<"+"h"*(770*16),path.read_bytes()[8:])
    def hidden(indices,i):
        return min(256,max(0,vals[768*16+i]+sum(vals[f*16+i] for f in indices)))
    flip=[((f//64+6)%12)*64+(f%64^56) for f in features]
    return int(400*sum((hidden(features,i)-hidden(flip,i))*vals[769*16+i] for i in range(16))/65536)


def check():
    evidence={}
    fingerprints={}
    seeds=set()
    verify_fen="5rk1/3p1p2/1p2p1p1/p1n1P2p/2P2P2/P1N1K1P1/7P/3R4 b - - 4 37"
    features=active(subprocess.check_output([ENGINE,"replay",verify_fen],text=True).strip())
    for model in sorted((RESULTS/"models").glob("*.nn")):
        expected=-scores(model,features)
        actual=int(subprocess.check_output([ENGINE,"evaluate",model,verify_fen]))
        if actual!=expected:
            raise ValueError("integer inference differs from Python")
        evidence[model.name]=dict(rust=actual,python=expected)
    for folder in sorted((RESULTS/"selfplay").iterdir()):
        if not (folder/"throughput.json").exists():
            continue
        sha=hashlib.sha256()
        plan=json.loads((folder/"plan.json").read_text())
        count=0
        for idx,path in enumerate(sorted(folder.glob("*.gz"))):
            blob=path.read_bytes()
            sha.update(hashlib.sha256(blob).digest())
            g=json.loads(gzip.decompress(blob))
            if g["seed"] in seeds or g["seed"]!=plan["seed"]+idx:
                raise ValueError("overlapping game seeds")
            seeds.add(g["seed"])
            if idx%23==0:
                frames=subprocess.check_output([ENGINE,"replay",START,*g["moves"]],text=True).splitlines()
                for ply,_,features in g["samples"]:
                    if active(frames[ply])!=sorted(features):
                        raise ValueError("stored features differ from legal game trace")
                count+=1
        fingerprints[folder.name]=sha.hexdigest()
        evidence[folder.name]=dict(games_replayed=count,sha256=sha.hexdigest())
    for path in (RESULTS/"models").glob("*.json"):
        model=json.loads(path.read_text())
        for label,sha in model.get("data",{}).items():
            if fingerprints.get(label)!=sha:
                raise ValueError(f"training input changed for {path.name}")
    save(RESULTS/"training-audit.json",evidence)


if __name__=="__main__":
    check()

