import hashlib
import hmac
import multiprocessing as mp
import time

PAIRS = {
    0: "48193d1e07bf25d03c92711599b94829",
    1: "12e030d09a1ece52557d6de8885ece29",
    2: "79b0ad9ff41bbb108f4690296bf1550e",
    3: "a0a2f04c606bfc204f67fbdfc2863d8f",
    4: "d384ac11403fc448468168bf89e32ea1",
}
ORIGINALS = {i: str(i) for i in PAIRS}


def idx_to_key(idx, charset, length):
    b = len(charset)
    chars = [''] * length
    for i in range(length - 1, -1, -1):
        idx, r = divmod(idx, b)
        chars[i] = charset[r]
    return ''.join(chars)


def digest_for(template, key, orig):
    if template == "key+value":
        return hashlib.md5((key + orig).encode()).hexdigest()
    if template == "value+key":
        return hashlib.md5((orig + key).encode()).hexdigest()
    if template == "key:value":
        return hashlib.md5((key + ":" + orig).encode()).hexdigest()
    if template == "value:key":
        return hashlib.md5((orig + ":" + key).encode()).hexdigest()
    if template == "key_value":
        return hashlib.md5((key + "_" + orig).encode()).hexdigest()
    if template == "value_key":
        return hashlib.md5((orig + "_" + key).encode()).hexdigest()
    if template == "hmac(key,value)":
        return hmac.new(key.encode(), orig.encode(), hashlib.md5).hexdigest()
    if template == "hmac(value,key)":
        return hmac.new(orig.encode(), key.encode(), hashlib.md5).hexdigest()
    raise ValueError(template)


TEMPLATES = ["key+value", "value+key", "key:value", "value:key",
             "key_value", "value_key", "hmac(key,value)", "hmac(value,key)"]


def try_key(key):
    # Fail fast on pair 0; only verify the rest if pair 0 matches that template.
    for template in TEMPLATES:
        if digest_for(template, key, ORIGINALS[0]).lower() != PAIRS[0].lower():
            continue
        if all(digest_for(template, key, ORIGINALS[i]).lower() == PAIRS[i].lower() for i in range(1, 5)):
            return template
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
    print("[*] Sequential pairs (0..4), all 32-hex MD5-shaped like pair 1")
    for i in range(5):
        print(f"    {i} -> {PAIRS[i]}")
    print()

    DEFAULT_KEYS = [
        "", "key", "secret", "password", "1234", "123456",
        "12345678", "123456789", "1234567890",
        "admin", "test", "default", "salt",
        "md5", "aes", "encrypt", "security",
    ]
    print("[*] Quick pass: common wordlist")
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
        ("alnum(mixed case) 5", ALNUM, [5], 2_000_000),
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
        print("[-] No match in any tested tier (key verified against all 5 pairs simultaneously).", flush=True)
