import hashlib
import hmac
import multiprocessing as mp
import time

ORIGINAL = "5366480000000000"
TARGET = "43040bc9f5d1db792ca75a2845b74ab55565bae540877207012e46c2eb9af4db"

# target is 64 hex chars -> sha256 / sha3_256 / blake2s(digest_size=32) shaped, NOT md5 like pair 1.
ALGOS = {
    "sha256": lambda b: hashlib.sha256(b).hexdigest(),
    "sha3_256": lambda b: hashlib.sha3_256(b).hexdigest(),
    "blake2s": lambda b: hashlib.blake2s(b, digest_size=32).hexdigest(),
}
HMAC_DIGESTMODS = {
    "sha256": hashlib.sha256,
    "sha3_256": hashlib.sha3_256,
}


def idx_to_key(idx, charset, length):
    b = len(charset)
    chars = [''] * length
    for i in range(length - 1, -1, -1):
        idx, r = divmod(idx, b)
        chars[i] = charset[r]
    return ''.join(chars)


def try_key(key):
    o = ORIGINAL
    templates = {
        "key+value": key + o,
        "value+key": o + key,
        "key:value": key + ":" + o,
        "value:key": o + ":" + key,
        "key_value": key + "_" + o,
        "value_key": o + "_" + key,
    }
    for tname, s in templates.items():
        for aname, fn in ALGOS.items():
            if fn(s.encode()).lower() == TARGET.lower():
                return f"{aname}({tname})"
    for aname, dm in HMAC_DIGESTMODS.items():
        if hmac.new(key.encode(), o.encode(), dm).hexdigest().lower() == TARGET.lower():
            return f"HMAC-{aname}(key,value)"
        if hmac.new(o.encode(), key.encode(), dm).hexdigest().lower() == TARGET.lower():
            return f"HMAC-{aname}(value,key)"
    return None


def worker(args):
    charset, length, start, end = args
    for idx in range(start, end):
        key = idx_to_key(idx, charset, length)
        hit = try_key(key)
        if hit:
            return (hit, key)
    return None


def run_tier(name, charset, lengths, chunk_size, pool):
    print(f"[*] Tier: {name} (charset size {len(charset)}, lengths {list(lengths)})", flush=True)
    t0 = time.time()
    for length in lengths:
        total = len(charset) ** length
        tasks = []
        start = 0
        while start < total:
            end = min(start + chunk_size, total)
            tasks.append((charset, length, start, end))
            start = end
        for result in pool.imap_unordered(worker, tasks):
            if result:
                print(f"\n[+] MATCH FOUND: {result[0]}  key={result[1]!r}", flush=True)
                return result
        print(f"    length {length}: {total:,} keys checked, no match ({time.time()-t0:.1f}s elapsed)", flush=True)
    return None


if __name__ == "__main__":
    print(f"[*] Original: {ORIGINAL}")
    print(f"[*] Target  : {TARGET}  ({len(TARGET)} hex chars -> sha256/sha3_256/blake2s-256 shaped)")
    print("[*] NOTE: pair 1 target was 32 hex (MD5-shaped), this pair is 64 hex -> different algorithm")
    print("          family than pair 1. These two pairs likely do NOT share one simple scheme,")
    print("          so no direct diff/XOR key-recovery across pairs 1 and 2 is possible here.\n")

    DEFAULT_KEYS = [
        "", "key", "secret", "password", "1234", "123456",
        "12345678", "123456789", "1234567890",
        "admin", "test", "default", "salt",
        "sha256", "aes", "encrypt", "security",
    ]
    print("[*] Quick pass: common wordlist (longer than brute-force tiers reach)")
    for key in DEFAULT_KEYS:
        hit = try_key(key)
        if hit:
            print(f"\n[+] MATCH FOUND: {hit}  key={key!r}")
            raise SystemExit
    print("    no match\n")

    DIGITS = "0123456789"
    LOWER = "abcdefghijklmnopqrstuvwxyz"
    LOWER_DIGIT = LOWER + DIGITS
    ALNUM = LOWER + LOWER.upper() + DIGITS
    HEX = "0123456789abcdef"

    tiers = [
        ("digits 1-8", DIGITS, range(1, 9), 1_000_000),
        ("hex 1-6", HEX, range(1, 7), 1_000_000),
        ("lowercase 1-5", LOWER, range(1, 6), 1_000_000),
        ("lowercase+digits 1-5", LOWER_DIGIT, range(1, 6), 1_000_000),
        ("alnum(mixed case) 1-4", ALNUM, range(1, 5), 1_000_000),
    ]

    n_workers = max(1, (mp.cpu_count() or 2) - 1)
    print(f"[*] Using {n_workers} worker processes", flush=True)
    pool = mp.Pool(n_workers)
    found = None
    t_total = time.time()
    try:
        for name, charset, lengths, chunk in tiers:
            found = run_tier(name, charset, lengths, chunk, pool)
            if found:
                break
    finally:
        pool.close()
        pool.join()
    print(f"\n[*] Total elapsed: {time.time()-t_total:.1f}s", flush=True)
    if not found:
        print("[-] No match in any tested tier for pair 2 (sha256/sha3_256/blake2s + templates).", flush=True)
