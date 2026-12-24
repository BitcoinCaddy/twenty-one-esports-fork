#!/usr/bin/env python3
"""Drives every form of a running service with public test data.

usage: UI_PASSWORD=... tests/service_test.py BTCRECOVER_CHECKOUT URL [URL ...]

All seeds, wallets and passwords come from the documentation and the test suite
of BTCRecover, so every search has a known answer. Several URLs share the work.
"""

import json
import os
import pathlib
import queue
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

PASSWORD = "btcr-test-password"
PASSWORDS = f"wrong\n{PASSWORD}\nBtcr-test-passw0rd\nBTCR-test-passw0rd\n{PASSWORD}:p2pkh\n"
PIE = "element entire sniff tired miracle solve shadow scatter hello never tank side"
PIE += " sight isolate sister uniform advice pen praise soap lizard festival connect baby"
MANGO = "cable top mango offer mule air lounge refuse stove text cattle opera"
SLAB = "certain come keen collect slab gauge photo inside mechanic deny leader drop"
QUOTE = "quote voice evidence aspect warfare hire system black rate wing ask rug"
OCEAN = "ocean hidden kidney famous rich season gloom husband spring convince attitude boy"
SLAB_ADDRESS = "1AmugMgC6pBbJGYuYmuRrEpQVB9BBMvCCn"  # with PASSWORD as passphrase

# wallet type -> (seed words, address with PASSWORD as BIP39 passphrase)
WITH_PASSPHRASE = {
    "bip39": (SLAB, SLAB_ADDRESS),
    "electrum2": (QUOTE, "bc1q6n3u9aar3vgydfr6q23fzcfadh4zlp2ns2ljp6"),
    "ethereum": (MANGO, "0x4daE22510CE2fE1BC81B97b31350Faf07c0A80D2"),
    "bch": (MANGO, "bitcoincash:qqv8669jcauslc88ty5v0p7xj6p6gpmlgv04ejjq97"),
    "dash": (MANGO, "XuTTeMZjUJuZGotrtTPRCmHCaxnX44a2aP"),
    "dogecoin": (MANGO, "DSTy3eptg18QWm6pCJGG4BvodSkj3KWvHx"),
    "litecoin": (MANGO, "LdxLVMdt49CXcrnQRVJFRs8Yftu9dE8xxP"),
    "ripple": (MANGO, "rwv2s1wPjaCxmEFRm4j724yQ5Lh161mzwK"),
    "cardano": (
        OCEAN,
        "addr1q90kk6lsmk3fdy54mqfr50hy025ymnmn5hhj8ztthcv3qlzh5aynphrad3d26hzxg7xzzf8h"
        "nmdpxwtwums4nmryj3jqk8kvak",
    ),
}

# Accounts of SLAB without passphrase: script type and account number -> key
ACCOUNT_KEYS = {
    "bip44 #3": "xpub6BgCDhMefYxRXwDfoLG86BAQQuesJ52B4wggkf4ZJnLFcqxDgUYfFrmDPYy6DRbjCrrk9yB2qVDMRk"
    "nmvqCZYhJagrzDy2G7XCjxMbxcWFZ",
    "bip49 #3": "xpub6BjGLKjqpWnusesGCM2pRZH7oWynj9Q91pgZobLbjEgfyLTM7fcBApDuYPNyS63sjjmxf3Rka19jGM"
    "XDhMDV5qb61FViG9FpRhSaSUashp5",
    "bip49 #3 ypub": "ypub6WZXdzQkyCLPix4P2hpSdeNcyV8EfmPdvwCnazEV7F4Z2SGaNKmjnst3ZbLZRzho9NtmQX2K2"
    "fWH9e8nR3dVt5GgsbC8r45JhRWDq5vUVJh",
    "bip84 #0": "xpub6CDFDkxWxgSmakpHp7Get99DPxxYyUefp4j6pouhwDf3ZQ5tQdJtm21vHLrk5JAn2riFPfcnbck3ft"
    "ExcqNQGS5hYKVvgJ8KZboEsLVofd6",
    "bip84 #0 zpub": "zpub6qsmq6JMG3XjHMCXUpquJKLDjuFSridfeHmYPbhUhEQofbiLuwe219LCKkmv57Ucr8wrtcouW"
    "wT9STU64ECRruSuGztmr7mJ73vXeZU29C8",
    "bip86 #3": "xpub6CdZt86daTicTp3uFqiedJfTda1AHFV2fnkHWD4Whs9H5LQtFenLuJNMMzz6tyqkBXxRsEDENydRFk"
    "4JX765RU3pbFfuxW2UKeDo9jzo5jg",
}

# extract script -> wallet file of the BTCRecover test suite
EXTRACTS = {
    "extract-bitcoincore-mkey.py": "bitcoincore-0.21.1-wallet.dat",
    "extract-bitcoincore-mkey-from-pywallet.py": "bitcoincore-pywallet-dumpwallet.txt",
    "extract-bither-partkey.py": "bither-wallet.db",
    "extract-blockchain-main-data.py": "blockchain-v3.0-MAY2020-wallet.aes.json",
    "extract-dogechain-privkey.py": "dogechain.wallet.aes.json.2024-cbc",
    "extract-electrum-halfseed.py": "electrum-wallet",
    "extract-electrum2-partmpk.py": "electrum27-wallet",
    "extract-metamask-privkey.py": "metamask_vault_v11_12_1.txt",
    "extract-msigna-partmpk.py": "msigna-wallet.vault",
    "extract-multibit-hd-data.py": "mbhd.wallet.aes",
    "extract-multibit-privkey.py": "multibit-wallet.key",
}

WALLET_FILES = [
    "bitcoincore-wallet.dat",
    "bitcoincore-0.21.1-wallet.dat",
    "litecoincore-0.18.1-wallet.dat",
    "electrum-wallet",
    "electrum27-wallet",
    "electrum41-wallet",
    "multibit-wallet.key",
    "multibit.wallet.bitcoinj.encrypted",
    "mbhd.wallet.aes",
    "android-bitcoin-wallet-backup-2022",
    "bither-wallet.db",
    "coinomi.wallet.desktop",
    "msigna-wallet.vault",
    "blockchain-v4.0-wallet.aes.json",
    "blockchain-v5.0-official-wallet.aes.json",
    "metamask_vault_v11_12_1.txt",
    "utc-keystore-v3-scrypt-myetherwallet.json",
    "toastwallet.txt",
]


class Api:
    def __init__(self, url):
        self.url, self.token = url.rstrip("/"), ""
        self.token = self.post("/api/login", {"password": os.environ["UI_PASSWORD"]})["token"]

    def request(self, path, data=None):
        request = urllib.request.Request(self.url + path, data=data)
        request.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read()
        except urllib.error.HTTPError as e:
            return e.read()

    def get(self, path):
        return json.loads(self.request(path))

    def post(self, path, body):
        return json.loads(self.request(path, json.dumps(body).encode()))

    def upload(self, name, content):
        path = "/api/files?name=" + urllib.parse.quote(name)
        return json.loads(self.request(path, content))["id"]

    def run(self, form):
        answer = self.post("/api/job", {"threads": 1, **form})
        if "error" in answer:
            return {"outcome": "refused", "hint": answer["error"], "secret": None}
        while True:
            job = self.get("/api/state")["job"]
            if job["outcome"]:
                return job
            time.sleep(0.1)


def cases(checkout, extract_scripts):
    """Yields (name, function that returns a form, expected secret or hint)."""
    wallets = checkout / "btcrecover/test/test-wallets"

    def form(mode, **fields):
        return lambda api: {"mode": mode, **fields}

    # --- seeds with a missing word ---
    gap = PIE.rsplit(" ", 1)[0]
    for address in (
        "bc1qv87qf7prhjf2ld8vgm7l0mj59jggm6ae5jdkx2",
        "3NiRFNztVLMZF21gx6eE1nL3Q57GMGuunG",
    ):
        yield f"seed {address[:4]}", form("seed", words=gap, target=address, addrLimit=5), PIE
    lightning = "absorb original enlist once climb erode kid thrive kitchen giant define tube"
    lightning += " orange leader harbor comfort olive fatal success suggest drink penalty chimney"
    address = "1Hp6UXuJjzt9eSBa9LhtW97KPb44bq4CAQ"
    lnd = form("seed", wallet="aezeed", words=lightning, target=address, addrLimit=5)
    yield "seed aezeed", lnd, lightning + " ritual"
    old = "milk hungry group sound Lift Connect throw rabbit gift leg new lady pie government"
    old += " swear flat dove imagination sometime prepare lot trembl alone bus"
    address = "1Pw1yjF5smzg6eWbE2LbFm7fr1zq7WUYc7"
    old_form = form("seed", wallet="electrum1", words=old, target=address, addrLimit=2)
    found = "milk hungry group sound lift connect throw rabbit gift leg new lady pie government"
    found += " swear flat dove imagination sometimes prepare lot tremble lonely bus"
    yield "seed electrum1", old_form, found
    for name, (words, address) in WITH_PASSPHRASE.items():
        fields = {"wallet": name, "words": words.rsplit(" ", 1)[0], "target": address}
        yield f"seed {name}", form("seed", passphrase=PASSWORD, **fields), words
    placeholder = SLAB.replace("collect", "?")
    fields = {"passphrase": PASSWORD, "target": SLAB_ADDRESS}
    yield "seed placeholder", form("seed", words=placeholder, mistakes=1, **fields), SLAB
    swapped = SLAB.replace("come keen", "keen come")
    yield "seed swapped", form("seed", words=swapped, swapped=1, mistakes=1, **fields), SLAB
    pasted = " ".join(f"{i}. {w.upper()}," for i, w in enumerate(SLAB.split()[:-1], 1))
    yield "seed pasted list", form("seed", words=pasted, **fields), SLAB

    words = SLAB.rsplit(" ", 1)[0]
    for name, key in ACCOUNT_KEYS.items():
        yield f"account key {name}", form("seed", words=words, target=key, mistakes=1), SLAB

    # --- order unknown ---
    words = SLAB.split()
    shuffled = "\n".join(f"{i}: {w}" for i, w in enumerate(words[:6], 1))
    shuffled += "\n" + " ".join(sorted(words[6:]))
    address = "bc1qyj9t5lq4vcqwmnljsjwhnl80zyptxng8uyckx4"
    yield "order", form("order", words=shuffled, target=address), SLAB
    fields = {"words": shuffled, "target": SLAB_ADDRESS, "passphrase": PASSWORD}
    yield "order with passphrase", form("order", **fields), SLAB

    # --- passphrase ---
    for name, (words, address) in WITH_PASSPHRASE.items():
        if name != "ripple":
            fields = {"wallet": name, "words": words, "target": address}
            yield f"passphrase {name}", form("passphrase", passwords=PASSWORDS, **fields), PASSWORD
    tokens = "+ btcr\n-test\n-password -passwort\n"
    fields = {"words": SLAB, "target": SLAB_ADDRESS}
    combine = form("passphrase", passwordKind="tokens", passwords=tokens, **fields)
    yield "passphrase tokens", combine, PASSWORD

    def old_windows_list(encoding):
        # Umlauts in a list that is not UTF-8 must not get lost.
        def build(api):
            content = "wrong\r\nMüller-Straße 7\r\n".encode(encoding)
            address = "bc1q52dr067hp3gsvuk2gtafenwv06ke3lstmuaku5"
            file_id = api.upload("list.txt", content)
            return form("passphrase", words=SLAB, target=address, passwordFile=file_id)(api)

        return build

    for encoding in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
        yield f"passphrase {encoding}", old_windows_list(encoding), "Müller-Straße 7"

    # --- BIP38 ---
    for coin, key in {
        "bitcoin": "6PnM7h9sBC9EMZxLVsKzpafvBN8zjKp8MZj6h9mfvYEQRMkKBTPTyWZHHx",
        "litecoin": "6PfVHSTbgRNDaSwddBNgx2vMhMuNdiwRWjFgMGcJPb6J2pCG32SuL3vo6q",
        "dash": "6PnZC9Snn1DHyvfEq9UKUmZwonqpfaWav6vRiSVNXXLUEDAuikZTxBUTEA",
    }.items():
        yield f"bip38 {coin}", form("bip38", key=key, coin=coin, passwords=PASSWORDS), PASSWORD
    typo = form("bip38", key=key, coin="dash", passwords="Btcr-test-password", typos=["case"])
    yield "bip38 typo", typo, PASSWORD

    # --- wallet passwords ---
    def extract_with(script, wallet):
        def build(api):
            # Some scripts look for their modules relative to this folder.
            command = [sys.executable, "-s", script, str(wallets / wallet)]
            result = subprocess.run(
                command, cwd=extract_scripts, capture_output=True, text=True, check=True
            )
            return form("wallet", extract=result.stdout, passwords=PASSWORDS)(api)

        return build

    def wallet_file(name):
        def build(api):
            file_id = api.upload(name, (wallets / name).read_bytes())
            return form("wallet", source="file", walletFile=file_id, passwords=PASSWORDS)(api)

        return build

    for script, wallet in EXTRACTS.items():
        yield f"extract {wallet}", extract_with(script, wallet), PASSWORD
    for name in WALLET_FILES:
        special = {
            "toastwallet.txt": "Btcr-test-passw0rd",
            "blockchain-v5.0-official-wallet.aes.json": "BTCR-test-passw0rd",
        }
        yield f"file {name}", wallet_file(name), special.get(name, PASSWORD)

    # --- expert mode with commands copied from the documentation ---
    command = "python btcrecover.py --brainwallet --addrs 1BBRWFHjFhEQc1iS6WTQCtPu2GtZvrRcwy"

    def with_list(api):
        api.upload("my list.txt", PASSWORDS.encode())
        return {"mode": "expert", "args": command + " \\\n --passwordlist my_list.txt"}

    yield "expert brainwallet", with_list, PASSWORD + ":p2pkh"
    command2 = f'python seedrecover.py --wallet-type bip39 --mnemonic "{gap}" --addr-limit 5'
    command2 += " --addrs bc1qv87qf7prhjf2ld8vgm7l0mj59jggm6ae5jdkx2"
    yield "expert seed", form("expert", args=command2), PIE

    # --- mistakes that need a helpful answer ---
    yield "not found", form("bip38", key=key, coin="dash", passwords="nope"), "not_found"
    fields = {"key": key, "coin": "dash", "passwordKind": "tokens"}
    huge = form("bip38", passwords="%8a%8a", **fields)
    yield "too large", huge, "too_large"
    yield "bad token", form("bip38", passwords="%zz", **fields), "token_syntax"
    yield "bad address", form("seed", words=gap, target="bc1qwrong"), "bad_address"
    yield "junk extract", form("wallet", extract="AAAA", passwords="x"), "bad_extract"
    junk = "YmM65iRhIMReOQ2qaldHbn++T1fYP3nXX5tMHbaA/lqEbLhFk6/1Y5F5x0QJAQBI/mbR"
    yield "damaged extract", form("wallet", extract=junk, passwords="x"), "bad_extract"
    yield "unknown option", form("expert", args="--nonsense 1"), "bad_args"
    yield "typo in key", form("bip38", key=key[:-1] + "B", passwords="x"), "bad_bip38"

    def junk_wallet(api):
        file_id = api.upload("holiday.jpg", b"\xff\xd8 no wallet" * 99)
        return form("wallet", source="file", walletFile=file_id, passwords="x")(api)

    yield "junk wallet", junk_wallet, "unknown_wallet"


def main():
    checkout, urls = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2:]
    only = os.environ.get("ONLY", "")
    failures = []
    with tempfile.TemporaryDirectory() as folder:
        apis = [Api(url) for url in urls]
        archive = pathlib.Path(folder, "scripts.zip")
        archive.write_bytes(apis[0].request("/extract-scripts.zip"))
        zipfile.ZipFile(archive).extractall(folder)
        todo = queue.Queue()
        for case in cases(checkout, pathlib.Path(folder, "btcrecover/extract-scripts")):
            if only in case[0]:
                todo.put(case)
        total = todo.qsize()

        def work(api):
            while True:
                try:
                    name, build, expected = todo.get_nowait()
                except queue.Empty:
                    return
                started = time.time()
                try:
                    job = api.run(build(api))
                except Exception as e:  # noqa: BLE001
                    job = {"outcome": "test broke", "hint": repr(e), "secret": None}
                answers = (job["secret"], job["hint"], job["outcome"])
                passed = expected in answers
                if not passed:
                    failures.append(name)
                    print(json.dumps({**job, "log": job.get("log", [])[-12:]}, indent=1))
                word = "ok  " if passed else "FAIL"
                print(f"{word} {time.time() - started:5.1f}s  {name}", flush=True)

        threads = [threading.Thread(target=work, args=(api,)) for api in apis]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    print(f"{total - len(failures)} of {total} passed", *failures, sep="\n  ")
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
