import hashlib
import hmac
import multiprocessing as mp
import time

ORIGINAL = "100000000000"
TARGET = "d15ed1aaf20b1a8846aca16ac07ca040"


def idx_to_key(idx, charset, length):
    b = len(charset)
    chars = [''] * length
    for i in range(length - 1, -1, -1):
        idx, r = divmod(idx, b)
        chars[i] = charset[r]
    return ''.join(chars)


def try_key(key):
    o = ORIGINAL
    combos = {
        "MD5(key+value)": hashlib.md5((key + o).encode()).hexdigest(),
        "MD5(value+key)": hashlib.md5((o + key).encode()).hexdigest(),
        "MD5(key:value)": hashlib.md5((key + ":" + o).encode()).hexdigest(),
        "MD5(value:key)": hashlib.md5((o + ":" + key).encode()).hexdigest(),
        "MD5(key_value)": hashlib.md5((key + "_" + o).encode()).hexdigest(),
        "MD5(value_key)": hashlib.md5((o + "_" + key).encode()).hexdigest(),
        "HMAC-MD5(key,value)": hmac.new(key.encode(), o.encode(), hashlib.md5).hexdigest(),
        "HMAC-MD5(value,key)": hmac.new(o.encode(), key.encode(), hashlib.md5).hexdigest(),
    }
    for name, digest in combos.items():
        if digest.lower() == TARGET.lower():
            return name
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
    DIGITS = "0123456789"
    LOWER = "abcdefghijklmnopqrstuvwxyz"
    LOWER_DIGIT = LOWER + DIGITS
    ALNUM = LOWER + LOWER.upper() + DIGITS
    HEX = "0123456789abcdef"

    tiers = [
        ("digits 1-8", DIGITS, range(1, 9), 2_000_000),
        ("hex 1-6", HEX, range(1, 7), 2_000_000),
        ("lowercase 1-5", LOWER, range(1, 6), 2_000_000),
        ("lowercase+digits 1-5", LOWER_DIGIT, range(1, 6), 2_000_000),
        ("alnum(mixed case) 1-4", ALNUM, range(1, 5), 2_000_000),
        ("alnum(mixed case) 5", ALNUM, [5], 5_000_000),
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
        print("[-] No match in any tested tier.", flush=True)
        print("    Key is not a short digit/hex/letter/alnum string (<=8 digits, <=6 hex, <=5 letters,", flush=True)
        print("    <=5 lower+digit, <=5 mixed-case alnum) combined with the original value via", flush=True)
        print("    plain concat / ':' / '_' separators or HMAC-MD5, in either order.", flush=True)
