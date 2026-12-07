"""Run the reviewed harness test modules and record a local regression receipt."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_repository, require_within_trading_data

PYTHON = HERE.parents[2] / ".venv/bin/python"
REVIEWED = frozenset("""
CR2 CR3 CR4 FX11 FX1 FX3 FX5 FX8 K3 K4 K5 KR1 KR1b M5 US2 ba3 ba4 ba5_fx9 ba5
ba6 data1 h6 h7 ir1 k2 k3_integration m4 rm0 rm1b rm3 s1 sp1 u1 x1 x2
y1 y2 y3 y4 y5 z1 z2 z3 z4 z5 z6 z7
""".split())
EXTRAS = ("K1_test_coin_roster_v2", "K2_test_coin_roster_v3")
BLOCKED = {
    "h6_test": "실자료 로더의 사전 경계 확인 미완",
    "h7_test": "실자료 로더의 사전 경계 확인 미완",
    "x1_test": "모듈 import에서 실자료를 직접 읽으며 사전 종료일 검사 없음",
    "x2_test": "K3 파일럿 실자료 로더의 사전 경계 확인 미완",
}
PARTIAL = {
    "rm1b_test": (["-k", "test_flip_years"], "실자료 재생·CSV 직접 읽기 제외"),
    "K1_test_coin_roster_v2": (["-k", "Guards"], "실자료 재생 제외"),
    "K2_test_coin_roster_v3": (
        ["-k", "test_cli_path_override", "-k", "test_environment_token", "-k", "test_data_root_overrides"],
        "승인 토큰 파일 생성 및 실자료 재생 제외",
    ),
    "z2_test": (["-k", "test_y3_batch_register", "-k", "test_y3_conflicting",
                 "-k", "test_lifecycle", "-k", "test_diagnose", "-k", "test_20pct",
                 "-k", "test_failed_new", "-k", "test_custom_failed"],
                "실자료 통합 재생 제외"),
    "FX11_test": (
        ["-k", "test_iam_watchdog_policies", "-k", "M1TeardownTests",
         "-k", "test_m2_lifecycle_filter", "-k", "test_m4_estimate", "-k", "M3SymbolEvidenceTests"],
        "서명 생성 시험 제외",
    ),
    "FX5_test": ([], "TRAIN 승인 기록 생성 시험 제외"),
    "ba5_fx9_test": ([], "승인 서명 생성 시험 제외"),
    "K3_test": (["-k", "AccessTests", "-k", "ExecutionTests"], "실자료 재생 제외"),
    "K4_test": (["-k", "AccessTests", "-k", "ExecutionTests"], "실자료 재생 제외"),
    "y4_test": (
        ["-k", "RunbookTests", "-k", "AmiManifestTests", "-k", "SetupDryRunTests",
         "-k", "UserDataAndFetchTests", "-k", "MeasuredCostTests"],
        "고정 /tmp 쓰기 및 승인 서명 생성 제외",
    ),
    "FX3_test": ([], "TRAIN 승인 기록 생성 시험 제외"),
}
EXCLUDED_METHODS = {
    "FX5_test": ("test_ba3_registered",),
    "ba5_fx9_test": ("test_signed_authority_and_watchdog",),
}
KNOWN_FAILURES = {
    "FX8_test": "FX8 픽스처의 귀무 초과 횟수 누락 및 1,000회에서 불가능한 p=0.0032",
    "y4_test": "설정 시험 2건은 저장소 밖 서명 키 경로를 요구하고 내부 TMPDIR에서 거부됨",
}


def method_targets(module, excluded):
    import ast

    source = require_within_repository(HERE / (module + ".py"))
    tree = ast.parse(source.read_text())
    return [f"{module}.{cls.name}.{method.name}" for cls in tree.body
            if isinstance(cls, ast.ClassDef) for method in cls.body
            if isinstance(method, ast.FunctionDef) and method.name.startswith("test_")
            and not method.name.startswith(excluded)]


def run(module, env, root):
    if module in BLOCKED:
        return dict(module=module, status="차단", ran=0, note=BLOCKED[module])
    if module not in EXTRAS and module.removesuffix("_test") not in REVIEWED:
        return dict(module=module, status="PENDING", ran=0, note="새 모듈 경로 사전검토 필요")
    filters, note = PARTIAL.get(module, ([], ""))
    targets = [module]
    if module in EXCLUDED_METHODS:
        targets = method_targets(module, EXCLUDED_METHODS[module])
    if module in ("y3_test", "M5_test", "FX3_test"):
        targets = [f"z5_test.LegacySuites.{module}"]
    command = [str(PYTHON), "-B", "-m", "unittest", "-v", *filters, *targets]
    source = require_within_repository(HERE / f"{module}.py")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    try:
        result = subprocess.run(command, cwd=HERE, env=env, timeout=600, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log = require_within_trading_data(root / f"{module}.log")
        log.write_text(result.stdout)
        count = re.search(r"^Ran (\d+) tests?", result.stdout, re.MULTILINE)
        ran = int(count[1]) if count else 0
        summary = re.findall(
            r"^(?:FAILED|OK) \(([^\r\n]+)\)$", result.stdout, re.MULTILINE
        )
        details = dict(re.findall(r"(failures|errors|skipped)=(\d+)", summary[-1])) if summary else {}
        failed = int(details.get("failures", 0)) + int(details.get("errors", 0))
        skipped = int(details.get("skipped", 0))
        status = "실패" if result.returncode else ("부분" if note else "통과")
        if not ran and not result.returncode:
            status = "미수집"
        if result.returncode:
            names = re.findall(r"^(?:ERROR|FAIL): ([^\s]+)", result.stdout, re.MULTILINE)
            note = " · ".join(filter(None, (note, KNOWN_FAILURES.get(module), ", ".join(names))))
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            status, note = "PENDING", "실행 중 시험 파일 변경"
        return dict(module=module, status=status, ran=ran, note=note,
                    failed=failed, skipped=skipped, test_sha256=digest)
    except subprocess.TimeoutExpired:
        return dict(module=module, status="실패", ran=0, note="600초 타임아웃")


def main(argv=None):
    data = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    root = require_within_trading_data(data / "cache/z5_regression_20261208")
    modules = sorted({p.stem for p in HERE.glob("*_test.py")} | set(EXTRAS))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", action="append", choices=modules,
                        help="병행 레인 완료 후 해당 모듈만 다시 실행한다")
    args = parser.parse_args(argv)
    targets = sorted(set(args.module)) if args.module else modules
    root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TMPDIR=str(root), TMP=str(root), TEMP=str(root),
               XDG_CACHE_HOME=str(root), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               AWS_EC2_METADATA_DISABLED="true", AWS_CONFIG_FILE=str(root / "unused_aws_config"),
               AWS_SHARED_CREDENTIALS_FILE=str(root / "unused_aws_credentials"),
               OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                 "AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_WEB_IDENTITY_TOKEN_FILE",
                 "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "AWS_CONTAINER_CREDENTIALS_FULL_URI"):
        env.pop(name, None)
    out = require_within_trading_data(root / "receipt.json")
    prior = {}
    if args.module and out.is_file():
        prior = {row["module"]: row for row in json.loads(out.read_text()) if row["module"] in modules}
    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        updated = list(pool.map(lambda module: run(module, env, root), targets))
    prior.update((row["module"], row) for row in updated)
    receipt = [prior.get(module, dict(module=module, status="PENDING", ran=0, note="회귀 미실행"))
               for module in modules]
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, prefix=".receipt_", delete=False) as stream:
        pending = Path(stream.name)
        try:
            json.dump(receipt, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.close()
            pending.replace(out)
        finally:
            pending.unlink(missing_ok=True)
    for row in updated:
        print(row["module"], row["status"], row["ran"], row["note"])
    return any(row["status"] == "실패" for row in updated)


if __name__ == "__main__":
    raise SystemExit(main())
