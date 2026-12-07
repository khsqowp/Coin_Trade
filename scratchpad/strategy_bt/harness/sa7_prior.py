"""Replay SA5 synthetic boundary and causality fixtures with a new audit directory."""
from hashlib import sha256
import json

import sa5_verify as prior


def main():
    sandbox = prior.CACHE_DIR / "sa7_prior_20261207"
    prior.SANDBOX_RESOLVED = sandbox.resolve()
    sandbox.mkdir()
    result = dict(
        npz=prior.run_npz_tamper_suite(sandbox),
        causality=prior.run_all_12_causality(),
        independent_reproductions=prior.run_integration_and_regression_hunt(sandbox),
    )
    result["fixture_opens"] = len(prior.OPENED_IN_DATA)
    output = sandbox / "sa7_prior.json"
    output.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(output, sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
