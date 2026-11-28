import argparse
import hashlib
import hmac

ORIGINAL = "100000000000"
TARGET = "d15ed1aaf20b1a8846aca16ac07ca040"

DEFAULT_KEYS = [
    "", "key", "secret", "password", "1234", "123456",
    "12345678", "123456789", "1234567890",
    "admin", "test", "default", "salt",
    "md5", "aes", "encrypt", "security",
]


def md5(value: str) -> str:
    return hashlib.md5(value.encode()).hexdigest()


def check(name, value, key=None):
    if value and hmac.compare_digest(value.lower(), TARGET.lower()):
        print("\n[+] MATCH FOUND")
        print("Algorithm:", name)
        print("Key:", repr(key))
        return True
    return False


def test_hashes():
    print("[*] Testing basic hashes (no key)")
    variants = {
        "Original": ORIGINAL,
        "Leading zeros (16)": ORIGINAL.zfill(16),
        "Leading zeros (32)": ORIGINAL.zfill(32),
        "Uppercase": ORIGINAL.upper(),
        "Newline": ORIGINAL + "\n",
        "Quoted": f'"{ORIGINAL}"',
        "Trailing space": ORIGINAL + " ",
        "Leading space": " " + ORIGINAL,
    }
    for label, value in variants.items():
        for algo in ["md5", "sha1", "sha256", "sha512"]:
            digest = hashlib.new(algo, value.encode()).hexdigest()
            if check(f"{algo} ({label})", digest):
                return True

    if check("MD5(MD5(value))", md5(md5(ORIGINAL))):
        return True
    if check("SHA1(MD5(value))", hashlib.sha1(md5(ORIGINAL).encode()).hexdigest()):
        return True
    if check("MD5(SHA1(value))", md5(hashlib.sha1(ORIGINAL.encode()).hexdigest())):
        return True
    return False


def test_keys(keys):
    print(f"[*] Testing {len(keys)} candidate keys (keyed MD5 / HMAC-MD5 combos)")
    for key in keys:
        expressions = {
            "MD5(value + key)": md5(ORIGINAL + key),
            "MD5(key + value)": md5(key + ORIGINAL),
            "MD5(value:key)": md5(ORIGINAL + ":" + key),
            "MD5(key:value)": md5(key + ":" + ORIGINAL),
            "MD5(value + '_' + key)": md5(ORIGINAL + "_" + key),
            "MD5(key + '_' + value)": md5(key + "_" + ORIGINAL),
            "HMAC-MD5(key, value)": hmac.new(key.encode(), ORIGINAL.encode(), hashlib.md5).hexdigest(),
            "HMAC-MD5(value, key)": hmac.new(ORIGINAL.encode(), key.encode(), hashlib.md5).hexdigest(),
            "HMAC-SHA1(key, value)": hmac.new(key.encode(), ORIGINAL.encode(), hashlib.sha1).hexdigest(),
            "HMAC-SHA256(key, value)": hmac.new(key.encode(), ORIGINAL.encode(), hashlib.sha256).hexdigest(),
        }
        for name, digest in expressions.items():
            if check(name, digest, key):
                return True
    return False


def load_wordlist(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return [line.rstrip("\n") for line in f if line.strip() != ""]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wordlist", help="candidate key list, one per line")
    args = parser.parse_args()

    print(f"[*] Original: {ORIGINAL}")
    print(f"[*] Target  : {TARGET}")
    print(f"[*] Target length: {len(TARGET)} hex chars -> looks like {len(TARGET)*4}-bit digest "
          f"({'MD5' if len(TARGET) == 32 else 'SHA1' if len(TARGET) == 40 else 'SHA256/other' if len(TARGET)==64 else 'unknown'})\n")

    if test_hashes():
        return

    keys = DEFAULT_KEYS
    if args.wordlist:
        keys = keys + load_wordlist(args.wordlist)

    if test_keys(keys):
        return

    print("\n[-] No match found among tested algorithms/keys.")
    print("    Target is 32 hex chars = MD5-shaped, but none of the tested")
    print("    plain/keyed/HMAC combinations with the default key list reproduced it.")
    print("    Next step if still unresolved: capture more known (original, target) pairs")
    print("    from the client, and/or extend --wordlist with app-specific strings")
    print("    found in the client-side JS (e.g. salts/constants seen in DevTools).")


if __name__ == "__main__":
    main()
