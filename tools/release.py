"""Release candidates, simulated deployment, rollback and the health report (layers 9-10). Local only.

  python tools/release.py candidate --site _site --store DIR [--allow-preview]
  python tools/release.py deploy    --store DIR --target DIR --digest SHA [--allow-preview]
  python tools/release.py rollback  --store DIR --target DIR [--to SHA]
  python tools/release.py verify    --target DIR
  python tools/release.py health    [--sync REPORT] [--gate REPORT] [--target DIR] [--out FILE]

Nothing here talks to GitHub, DNS or any host. `deploy` copies a verified candidate into a local folder that stands
in for the web root; production deployment is a separate, inactive workflow that needs the owner's authorisation.
A candidate is immutable: it is stored under its artifact digest and verified again before every deploy and rollback.
A preview build is refused unless --allow-preview is given, and then only for local simulation.
"""
import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine.build import registry_digest, verify_artifact  # noqa: E402
from fsri_engine.util import read_json  # noqa: E402

HEALTH = ("HEALTHY", "NO_CHANGE", "UPDATE_AVAILABLE", "BUILDING", "VALIDATION_FAILED", "PUBLICATION_BLOCKED",
          "SOURCE_UNAVAILABLE", "STALE_DATA", "DEGRADED", "ROLLBACK_REQUIRED")


class ReleaseError(RuntimeError):
    pass


def _state(store):
    p = Path(store) / "releases.json"
    return read_json(p) if p.exists() else {"schema": "fsri-releases/1", "candidates": {}, "history": []}


def _save(store, state):
    Path(store).mkdir(parents=True, exist_ok=True)
    (Path(store) / "releases.json").write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def candidate(site, store, allow_preview=False):
    site = Path(site)
    problems = verify_artifact(site)
    if problems:
        raise ReleaseError(f"artifact does not verify: {problems[:5]}")
    man = read_json(site / "build-manifest.json")
    if man["mode"] != "production" and not allow_preview:
        raise ReleaseError("preview build: not a release candidate (owner review pending)")
    digest = man["artifact_digest"]
    dest = Path(store) / "candidates" / digest
    if dest.exists():
        if verify_artifact(dest):
            raise ReleaseError(f"stored candidate {digest[:12]} is corrupt")
    else:
        tmp = dest.with_name(digest + ".tmp")
        if tmp.exists():
            shutil.rmtree(tmp)
        shutil.copytree(site, tmp)
        tmp.rename(dest)
    state = _state(store)
    state["candidates"][digest] = {"mode": man["mode"], "registry_digest": man["registry_digest"],
                                   "files": len(man["files"]), "simulation_only": man["mode"] != "production"}
    _save(store, state)
    return digest


def _install(src, target):
    target = Path(target)
    staging = target.with_name(target.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    shutil.copytree(src, staging)
    if verify_artifact(staging):
        shutil.rmtree(staging)
        raise ReleaseError("copy did not verify; the live folder is unchanged")
    old = target.with_name(target.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if target.exists():
        target.rename(old)
    staging.rename(target)
    if old.exists():
        shutil.rmtree(old)


def deploy(store, target, digest, allow_preview=False, note="deploy", current_registry=None):
    state = _state(store)
    meta = state["candidates"].get(digest)
    if not meta:
        raise ReleaseError(f"{digest[:12]} is not a recorded candidate")
    if current_registry is not None and meta["registry_digest"] != current_registry:
        raise ReleaseError(f"candidate {digest[:12]} was built from an older registry; build a new candidate")
    if meta["simulation_only"] and not allow_preview:
        raise ReleaseError("candidate is a preview build; only a local simulation with --allow-preview is possible")
    src = Path(store) / "candidates" / digest
    probs = verify_artifact(src)
    if probs or read_json(src / "build-manifest.json")["artifact_digest"] != digest:
        raise ReleaseError(f"candidate {digest[:12]} no longer matches its digest: {probs[:3]}")
    _install(src, target)
    state["history"].append({"digest": digest, "action": note, "target": str(Path(target).name)})
    _save(store, state)
    return digest


def rollback(store, target, to=None):
    state = _state(store)
    deployed = [h["digest"] for h in state["history"]]
    if not deployed:
        raise ReleaseError("nothing has been deployed")
    current = deployed[-1]
    if to is None:
        earlier = [d for d in reversed(deployed[:-1]) if d != current]
        if not earlier:
            raise ReleaseError("no earlier release to roll back to")
        to = earlier[0]
    if to not in state["candidates"]:
        raise ReleaseError(f"{to[:12]} is not a recorded candidate")
    meta = state["candidates"][to]
    return deploy(store, target, to, allow_preview=meta["simulation_only"], note=f"rollback from {current[:12]}")


def health(sync=None, gate=None, target=None, today=None, stale_days=14):
    """Combine the latest sync report, gate report and the deployed folder into one status per component."""
    today = today or dt.date.today()
    comp = {}
    if sync is None:
        comp["sync"] = {"status": "DEGRADED", "detail": "no sync report"}
    else:
        overall = sync.get("overall")
        comp["sync"] = {"status": {"NO_CHANGE": "NO_CHANGE", "UPDATE_AVAILABLE": "UPDATE_AVAILABLE",
                                   "BLOCKED": "PUBLICATION_BLOCKED"}.get(overall, "DEGRADED"), "detail": overall}
        for name, src in sorted(sync.get("sources", {}).items()):
            st = src.get("status")
            comp[f"source:{name}"] = {"status": "SOURCE_UNAVAILABLE" if st in ("SOURCE_UNAVAILABLE", "BLOCKED")
                                      else "DEGRADED" if st == "NOT_FOUND" else "HEALTHY",
                                      "detail": f"{st}: {src.get('detail', '')}"}
            seen = src.get("last_verified")
            if seen and comp[f"source:{name}"]["status"] == "HEALTHY":
                age = (today - dt.date.fromisoformat(seen[:10])).days
                if age > stale_days:
                    comp[f"source:{name}"] = {"status": "STALE_DATA", "detail": f"last verified {seen} ({age} days)"}
    if gate is None:
        comp["gate"] = {"status": "DEGRADED", "detail": "no gate report"}
    else:
        g = gate["overall"]
        comp["gate"] = {"status": {"PASS": "HEALTHY", "WARN": "HEALTHY", "FAIL": "VALIDATION_FAILED",
                                   "BLOCKED": "PUBLICATION_BLOCKED"}[g], "detail": f"gate {g}"}
    if target is not None:
        t = Path(target)
        if not (t / "build-manifest.json").exists():
            comp["deployment"] = {"status": "DEGRADED", "detail": "nothing deployed in the target"}
        else:
            probs = verify_artifact(t)
            comp["deployment"] = ({"status": "ROLLBACK_REQUIRED", "detail": f"deployed files changed: {probs[:3]}"}
                                  if probs else {"status": "HEALTHY", "detail": "deployed artifact verifies"})
    rank = {s: i for i, s in enumerate(("HEALTHY", "NO_CHANGE", "UPDATE_AVAILABLE", "BUILDING", "STALE_DATA",
                                         "DEGRADED", "SOURCE_UNAVAILABLE", "PUBLICATION_BLOCKED", "VALIDATION_FAILED",
                                         "ROLLBACK_REQUIRED"))}
    worst = max((c["status"] for c in comp.values()), key=lambda s: rank[s])
    for c in comp.values():
        assert c["status"] in HEALTH
    return {"schema": "fsri-health/1", "date": today.isoformat(), "overall": worst, "components": comp}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidate"); c.add_argument("--site", required=True); c.add_argument("--store", required=True)
    c.add_argument("--allow-preview", action="store_true")
    d = sub.add_parser("deploy"); d.add_argument("--store", required=True); d.add_argument("--target", required=True)
    d.add_argument("--digest", required=True); d.add_argument("--allow-preview", action="store_true")
    r = sub.add_parser("rollback"); r.add_argument("--store", required=True); r.add_argument("--target", required=True)
    r.add_argument("--to")
    v = sub.add_parser("verify"); v.add_argument("--target", required=True)
    h = sub.add_parser("health"); h.add_argument("--sync"); h.add_argument("--gate"); h.add_argument("--target")
    h.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "candidate":
            print(candidate(a.site, a.store, a.allow_preview))
        elif a.cmd == "deploy":
            print(deploy(a.store, a.target, a.digest, a.allow_preview, current_registry=registry_digest()))
        elif a.cmd == "rollback":
            print(rollback(a.store, a.target, a.to))
        elif a.cmd == "verify":
            probs = verify_artifact(a.target)
            print("OK" if not probs else "\n".join(probs))
            return 1 if probs else 0
        elif a.cmd == "health":
            rep = health(read_json(Path(a.sync)) if a.sync else None, read_json(Path(a.gate)) if a.gate else None,
                         a.target)
            text = json.dumps(rep, indent=1, ensure_ascii=False) + "\n"
            if a.out:
                Path(a.out).write_text(text, encoding="utf-8")
            print(text)
    except ReleaseError as exc:
        print(f"REFUSED: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
