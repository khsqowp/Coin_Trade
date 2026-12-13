"""Build the self-contained offline R12 delivery and verify transport limits."""
from io import BytesIO
import json
from pathlib import Path
import tarfile

from ba5_common import atomic, data, digest, encode
from z25_common import BUNDLE_CAP, MANIFEST_CAP, RECEIPT_CAP, CHUNK, load_job, read
from z25_extract import ROOT

HERE = Path(__file__).parent
DEST = "scratchpad/strategy_bt/harness/"
PREFIX = "z12/r12"
CODE_CAP = 16 * 1024**2


def code_archive():
    copies = {name: HERE / name for name in
              ("rm2_null.py", "ba5_common.py", "z25_common.py", "z25_run.py")}
    copies.update(z25_cloud_io_reference=HERE / "z12_cloud_io.py",
                  z25_checkpoint_reference=HERE / "z15_checkpoint.py")
    sources = {DEST + (name if name.endswith(".py") else name + ".py"): path.read_bytes()
               for name, path in copies.items()}
    sources["scratchpad/strategy_bt/orderblock_loop/research_paths.py"] = (
        HERE.parent / "orderblock_loop/research_paths.py").read_bytes()
    requirements = (HERE / "z12_requirements.txt").read_bytes().splitlines()
    sources[DEST + "z25_requirements.txt"] = next(x for x in requirements if x.startswith(b"numpy==")) + b"\n"
    if b"16 * 1024**2" not in sources[DEST + "z25_checkpoint_reference.py"]:
        raise ValueError("missing current Z15 checkpoint reference")
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, raw in sorted(sources.items()):
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            archive.addfile(info, BytesIO(raw))
    return buffer.getvalue()


def package():
    job = data(ROOT / "job_r12")
    batch, bundle, binding = load_job(job)
    if batch["prereg_sha256"] != digest(Path(HERE / "z25_prereg.md").read_bytes()):
        raise ValueError("R12 preregistration hash differs")
    count = len(bundle["representatives"])
    chunks = 2 * count * ((batch["paths_per_method"] + CHUNK - 1) // CHUNK)
    # Filename + SHA + JSON encoding, with reserved bytes for all stream summaries.
    manifest_budget = chunks * 192 + count * 512 + 4096
    if manifest_budget > MANIFEST_CAP:
        raise ValueError("manifest cap is insufficient")
    archive = code_archive()
    if len(archive) > CODE_CAP:
        raise ValueError("code archive cap exceeded")
    atomic(job / "code.tar", archive)
    inputs = {}
    for name, cap in (("code.tar", CODE_CAP), ("batch.json", 65536), ("z25_inputs.json", BUNDLE_CAP)):
        raw = read(job / name, cap)
        inputs[name] = dict(bytes=len(raw), sha256=digest(raw), key=f"{PREFIX}/input/{name}",
                            file=str(job / name), read_cap=cap)
    checks = "\n".join(f"{info['sha256']}  {name}" for name, info in inputs.items())
    template = (HERE / "z25_userdata.sh").read_text()
    script = template.replace("@Z25_SHA256SUMS@", checks).encode()
    if len(script) > 16 * 1024:
        raise ValueError("EC2 user data exceeds 16 KiB")
    atomic(job / "userdata.sh", script)
    artifact = dict(run_id="r12", prefix=PREFIX, instance_type="c7i.4xlarge", input=inputs,
                    marker_key=f"{PREFIX}/results/status.json", binding=binding, g_pass=0,
                    deadline_seconds=batch["deadline_seconds"], shutdown_minutes=660, sync_seconds=300,
                    representatives=count, total_paths=2 * count * batch["paths_per_method"],
                    receipt_count=chunks, manifest_budget=manifest_budget, manifest_read_cap=MANIFEST_CAP,
                    receipt_read_cap=RECEIPT_CAP, modeled_compute_seconds=batch["modeled_compute_seconds"],
                    userdata=dict(file=str(job / "userdata.sh"), bytes=len(script), sha256=digest(script)))
    atomic(job / "inventory.json", encode(artifact))
    print(json.dumps(artifact, sort_keys=True), flush=True)


if __name__ == "__main__":
    package()
