"""Turns the web forms into BTCRecover command lines.

Everything in here is pure: a form goes in, a Plan comes out. Arguments stay a
list and never meet a shell, and candidate lists go into files.
"""

import base64
import binascii
import hashlib
import re
import shlex
import zlib
from dataclasses import dataclass, field

BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
HARDENED = 1 << 31

SEED_WALLETS = {
    "bip39",
    "aezeed",
    "electrum2",
    "electrum1",
    "ethereum",
    "litecoin",
    "bch",
    "dogecoin",
    "dash",
    "cardano",
    "ripple",
}
PASSPHRASE_WALLETS = SEED_WALLETS - {"aezeed", "electrum1", "ripple"}
SEED_LENGTHS = {12, 15, 18, 21, 24}
LANGUAGES = {"en", "cs", "es", "fr", "it", "ja", "ko", "pt", "zh-hans", "zh-hant"}
BIP38_COINS = {"bitcoin", "litecoin", "dash"}
TYPOS = {
    "case": ["--typos-case"],
    "capslock": ["--typos-capslock"],
    "swap": ["--typos-swap"],
    "repeat": ["--typos-repeat"],
    "delete": ["--typos-delete"],
    "insert": ["--typos-insert=%p"],
    "replace": ["--typos-replace=%p"],
}
# Without these, BTCRecover takes every xpub for a legacy account and never
# looks at the SegWit and Taproot accounts that many wallets export as xpub too.
ALL_SCRIPT_TYPES = ["--force-bip44", "--force-p2sh", "--force-bip84", "--force-p2tr"]
# Options that name a text file, which gets converted to UTF-8 first.
TEXT_FILE_OPTIONS = {
    "--passwordlist",
    "--tokenlist",
    "--seedlist",
    "--exclude-passwordlist",
    "--passphrase-list",
}


class FormError(ValueError):
    """A field the user has to correct. `code` is translated by the web page."""

    def __init__(self, code, name=None):
        super().__init__(code)
        self.code, self.field = code, name


@dataclass
class Step:
    kind: str  # "password", "seed" or "inspect", see runner.py
    argv: list
    label: str = ""
    expect: str | None = None


@dataclass
class Plan:
    mode: str
    steps: list
    texts: dict = field(default_factory=dict)  # file name -> content
    uploads: dict = field(default_factory=dict)  # file name -> path of an upload
    text_uploads: dict = field(default_factory=dict)  # same, but a text file
    resumable: bool = True


def number(form, name, default, low, high):
    value = form.get(name)
    if value in (None, ""):
        return default
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise FormError("number", name) from None
    if not low <= value <= high:
        raise FormError("number_range", name)
    return value


def choice(form, name, allowed, default=None):
    value = form.get(name) or default
    if value not in allowed:
        raise FormError("choice", name)
    return value


def base58check(text):
    value = 0
    for char in text:
        value = value * 58 + BASE58.index(char)
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    raw = b"\0" * (len(text) - len(text.lstrip("1"))) + raw
    payload, checksum = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] != checksum:
        raise ValueError("checksum")
    return payload


def seed_words(text, name="words"):
    """Accepts what people paste: numbering, commas, line breaks, capitals."""
    words = []
    for token in re.split(r"[\s,;]+", text or ""):
        token = re.sub(r"^\d+[.):]?(?=\D|$)", "", token).strip(".").lower()
        if token:
            words.append(token)
    if not words:
        raise FormError("required", name)
    return words


def known_target(form, wallet):
    """The address or xpub that proves a candidate seed right."""
    entries = re.split(r"[\s,;]+", (form.get("target") or "").strip())
    entries = [entry for entry in entries if entry]
    if not entries:
        raise FormError("required", "target")
    limit = number(form, "addrLimit", 10, 1, 100_000)
    paths = (form.get("path") or "").split()

    extended = [e for e in entries if re.match(r"[xyz]pub", e)]
    if extended:
        if len(entries) > 1:
            raise FormError("one_xpub", "target")
        try:
            raw = base58check(extended[0])
            depth, child = raw[4], int.from_bytes(raw[9:13], "big")
        except (ValueError, IndexError):
            raise FormError("bad_xpub", "target") from None
        argv = ["--mpk", extended[0]]
        if wallet == "bip39":
            if extended[0].startswith("xpub"):
                argv += ALL_SCRIPT_TYPES
            if not paths and depth == 3 and child > HARDENED:
                account = child - HARDENED
                paths = [f"m/{kind}'/0'/{account}'" for kind in (44, 49, 84, 86)]
    elif wallet == "electrum1" and re.fullmatch(r"[0-9a-fA-F]{128}", entries[0]):
        return ["--mpk", entries[0]]
    else:
        argv = ["--addrs", *entries]
        if wallet != "cardano":
            argv += ["--addr-limit", str(limit)]
    if paths:
        argv += ["--bip32-path", *paths]
    return argv


def known_passphrase(form, plan):
    if not form.get("passphrase"):
        return []
    plan.texts["passphrase.txt"] = form["passphrase"].strip("\r\n") + "\n"
    return ["--passphrase-list", "passphrase.txt"]


def effort(form, cpu_count):
    argv = ["--threads", str(number(form, "threads", max(1, cpu_count - 1), 1, cpu_count))]
    argv += ["--max-eta", str(number(form, "maxEta", 168, 1, 100_000))]
    if form.get("saveMemory"):
        argv += ["--no-dupchecks", "--no-dupchecks"]
    skip = number(form, "skip", 0, 0, 10**18)
    if skip:
        argv += ["--skip", str(skip)]
    return argv


def candidates(form, plan, files):
    """Passwords to try: complete ones, or building blocks to combine."""
    tokens = choice(form, "passwordKind", {"list", "tokens"}, "list") == "tokens"
    name = "tokens.txt" if tokens else "passwords.txt"
    argv = ["--tokenlist" if tokens else "--passwordlist", name]
    if form.get("passwordFile"):
        path = upload(files, form["passwordFile"], "passwordFile")
        if upload_name(files, form["passwordFile"]).lower().endswith(".gz"):
            name = argv[1] = name + ".gz"  # BTCRecover unpacks these itself
            plan.uploads[name] = path
        else:
            plan.text_uploads[name] = path
    elif (form.get("passwords") or "").strip("\r\n"):
        plan.texts[name] = form["passwords"].rstrip("\r\n") + "\n"
    else:
        raise FormError("required", "passwords")

    kinds = form.get("typos") or []
    if kinds:
        if not set(kinds) <= set(TYPOS):
            raise FormError("choice", "typos")
        argv += ["--typos", str(number(form, "typoCount", 1, 1, 10))]
        for kind in sorted(kinds):
            argv += TYPOS[kind]
    return argv


def upload(files, file_id, name):
    if file_id not in files:
        raise FormError("file_missing", name)
    return files[file_id]["path"]


def upload_name(files, file_id):
    return files[file_id]["name"]


def pasted_extract(text):
    """Finds the extract in whatever was copied from the terminal window."""
    pieces = (text or "").split()
    if not pieces:
        raise FormError("required", "extract")
    for candidate in ["".join(pieces), *reversed(pieces)]:
        try:
            data = base64.b64decode(candidate, validate=True)
        except binascii.Error:
            continue
        checksum = int.from_bytes(data[-4:], "little")
        if len(data) >= 8 and zlib.crc32(data[:-4]) == checksum:
            return candidate
    raise FormError("bad_extract", "extract")


def wallet_password(form, files, cpu_count):
    plan = Plan("wallet", [])
    argv = ["--dsw"]
    if choice(form, "source", {"extract", "file"}, "extract") == "extract":
        argv += ["--data-extract-string", pasted_extract(form.get("extract"))]
    else:
        file_id = form.get("walletFile")
        if not file_id:
            raise FormError("required", "walletFile")
        path = upload(files, file_id, "walletFile")
        # Some wallets are only recognized by their original file name.
        name = "wallet/" + files[file_id]["original"]
        plan.uploads[name] = path
        argv += ["--wallet", name]
    argv += candidates(form, plan, files) + effort(form, cpu_count)
    plan.steps = [Step("password", argv)]
    return plan


SEED_BASICS = ["--no-gui", "--no-pause", "--dsw"]


def seed_typos(form, files, cpu_count):
    wallet = choice(form, "wallet", SEED_WALLETS, "bip39")
    words = seed_words(form.get("words"))
    argv = [*SEED_BASICS, "--wallet-type", wallet, f"--mnemonic={' '.join(words)}"]
    # Electrum seeds have 12 words, before version 2.7 of October 2016 it was 13.
    guess = min(max(len(words), 12), 13) if wallet == "electrum2" else None
    length = number(form, "length", guess, 12, 24)
    if length:
        argv += ["--mnemonic-length", str(length)]
    if form.get("language"):
        argv += ["--language", choice(form, "language", LANGUAGES)]
    argv += known_target(form, wallet)

    plan = Plan("seed", [])
    argv += known_passphrase(form, plan)
    mistakes = number(form, "mistakes", 0, 0, 6)
    # BTCRecover's automatic phases replace at most two whole words. With more
    # gaps they would all be skipped and end in a wrong "not found".
    if not mistakes and words.count("?") > 2:
        mistakes = words.count("?")
    if mistakes:
        argv += ["--typos", str(mistakes), "--big-typos", str(mistakes)]
    if form.get("swapped"):
        argv += ["--transform-wordswaps", str(number(form, "swapped", 1, 1, 3))]
    if number(form, "skip", 0, 0, 10**18) and not mistakes:
        raise FormError("skip_needs_mistakes", "skip")
    plan.resumable = bool(mistakes)
    plan.steps = [Step("seed", argv + effort(form, cpu_count))]
    return plan


def seed_order(form, files, cpu_count):
    """All words known, order unknown. `3:monkey` pins a word to position 3."""
    wallet = choice(form, "wallet", {"bip39", "aezeed", "electrum2"}, "bip39")
    lines = []
    pinned = set()
    text = re.sub(r"(\d+)\s*:\s*", r"\1:", form.get("words") or "")
    for token in re.split(r"[\s,;]+", text.lower()):
        if not token:
            continue
        match = re.fullmatch(r"(?:(\d+):)?([^\W\d_]+)", token)
        if not match:
            raise FormError("bad_word", "words")
        position, word = match.groups()
        if position:
            if position in pinned:
                raise FormError("position_twice", "words")
            pinned.add(position)
            word = f"^{int(position)}^{word}"
        lines.append(word)
    length = number(form, "length", len(lines), 1, 100)
    if length not in SEED_LENGTHS or len(lines) < length:
        raise FormError("word_count", "words")
    if any(not 1 <= int(position) <= length for position in pinned):
        raise FormError("position_range", "words")

    plan = Plan("order", [], texts={"words.txt": "\n".join(lines) + "\n"})
    argv = [*SEED_BASICS, "--wallet-type", wallet]
    argv += ["--tokenlist", "words.txt", "--mnemonic-length", str(length)]
    argv += ["--language", choice(form, "language", LANGUAGES, "en")]
    argv += known_passphrase(form, plan)
    argv += known_target(form, wallet) + effort(form, cpu_count)
    plan.steps = [Step("seed", argv)]
    return plan


def seed_passphrase(form, files, cpu_count):
    wallet = choice(form, "wallet", PASSPHRASE_WALLETS, "bip39")
    words = seed_words(form.get("words"))
    argv = ["--dsw"]
    argv += ["--bip39"] if wallet == "bip39" else ["--wallet-type", wallet]
    argv += [f"--mnemonic={' '.join(words)}"]
    if form.get("language"):
        argv += ["--language", choice(form, "language", LANGUAGES)]
    plan = Plan("passphrase", [])
    argv += known_target(form, wallet)
    argv += candidates(form, plan, files) + effort(form, cpu_count)
    plan.steps = [Step("password", argv)]
    return plan


def paper_wallet(form, files, cpu_count):
    key = re.sub(r"\s+", "", form.get("key") or "")
    if not key:
        raise FormError("required", "key")
    try:
        if not key.startswith("6P") or len(base58check(key)) != 39:
            raise ValueError
    except ValueError:
        raise FormError("bad_bip38", "key") from None
    argv = ["--dsw", "--bip38-enc-privkey", key]
    coin = choice(form, "coin", BIP38_COINS, "bitcoin")
    if coin != "bitcoin":
        argv += ["--bip38-currency", coin]
    plan = Plan("bip38", [])
    argv += candidates(form, plan, files) + effort(form, cpu_count)
    plan.steps = [Step("password", argv)]
    return plan


def expert(form, files, cpu_count):
    """Free arguments. Uploads lie in the working folder under their own name."""
    text = (form.get("args") or "").replace("\\\r\n", " ").replace("\\\n", " ")
    try:
        argv = shlex.split(text)
    except ValueError:
        raise FormError("quotes", "args") from None
    kind = choice(form, "tool", {"password", "seed"}, "password")
    # Commands copied from the documentation start with the program name.
    while argv and not argv[0].startswith("-"):
        program = argv.pop(0)
        if program.endswith("seedrecover.py"):
            kind = "seed"
        elif program.endswith("btcrecover.py"):
            kind = "password"
        elif not re.fullmatch(r"(python|py)[\d.]*(\.exe)?", program):
            raise FormError("bad_args", "args")
    if not argv:
        raise FormError("required", "args")
    argv = (SEED_BASICS if kind == "seed" else ["--dsw"]) + argv

    plan = Plan("expert", [Step(kind, argv)])
    text_names = set()
    for option, value in zip(argv, argv[1:] + [""]):
        head, _, inline = option.partition("=")
        if head in TEXT_FILE_OPTIONS:
            text_names.add(inline or value)
    for item in files.values():
        target = plan.text_uploads if item["name"] in text_names else plan.uploads
        target[item["name"]] = item["path"]
    return plan


# Public examples from the BTCRecover documentation and its test suite.
SAMPLE_SEED = (
    "element entire sniff tired miracle solve shadow scatter hello never tank side "
    "sight isolate sister uniform advice pen praise soap lizard festival connect baby"
)
SAMPLE_ADDRESS = "bc1qv87qf7prhjf2ld8vgm7l0mj59jggm6ae5jdkx2"
SAMPLE_PASSWORD = "btcr-test-password"
SAMPLE_CORE = "YmM65iRhIMReOQ2qaldHbn++T1fYP3nXX5tMHbaA/lqEbLhFk6/1Y5F5x0QJAQBI/maR"
SAMPLE_BIP38 = "6PnM7h9sBC9EMZxLVsKzpafvBN8zjKp8MZj6h9mfvYEQRMkKBTPTyWZHHx"


def self_test(form, files, cpu_count):
    """Finds three known secrets, then measures the speed of this machine."""
    listed = ["--passwordlist", "passwords.txt"]
    quick = ["--skip-pre-start", "--threads", str(max(1, cpu_count - 1))]
    speed = ["--performance", "--performance-duration", "6", "--no-dupchecks", *quick]
    seed = [*SEED_BASICS, "--wallet-type", "bip39", "--addrs", SAMPLE_ADDRESS]
    core = ["--dsw", "--data-extract-string", SAMPLE_CORE]
    bip38 = ["--dsw", "--bip38-enc-privkey", SAMPLE_BIP38]
    gap = f"--mnemonic={SAMPLE_SEED.rsplit(' ', 1)[0]}"
    steps = [
        Step("seed", [*seed, "--addr-limit", "5", gap, *quick], "seed", SAMPLE_SEED),
        Step("password", [*core, *listed, *quick], "core", SAMPLE_PASSWORD),
        Step("password", [*bip38, *listed, *quick], "bip38", SAMPLE_PASSWORD),
        Step("seed", [*seed, "--addr-limit", "1", *speed], "speed_seed"),
        Step("password", [*core, *speed], "speed_core"),
        Step("password", [*bip38, *speed], "speed_bip38"),
    ]
    texts = {"passwords.txt": f"wrong-1\nwrong-2\n{SAMPLE_PASSWORD}\nwrong-3\n"}
    return Plan("selftest", steps, texts=texts, resumable=False)


RECIPES = {
    "wallet": wallet_password,
    "seed": seed_typos,
    "order": seed_order,
    "passphrase": seed_passphrase,
    "bip38": paper_wallet,
    "expert": expert,
    "selftest": self_test,
}


def build(form, files, cpu_count):
    recipe = RECIPES.get(form.get("mode"))
    if not recipe:
        raise FormError("choice", "mode")
    return recipe(form, files, cpu_count)
