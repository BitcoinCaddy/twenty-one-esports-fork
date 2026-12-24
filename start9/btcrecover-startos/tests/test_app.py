"""Unit tests without BTCRecover: python3 -m unittest discover tests"""

import os
import pathlib
import re
import sys
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))

import jobs  # noqa: E402
import recipes  # noqa: E402

XPUB = (
    "xpub6CDFDkxWxgSmakpHp7Get99DPxxYyUefp4j6pouhwDf3ZQ5tQdJtm21vHLrk5JAn2riFPfcnbck3ft"
    "ExcqNQGS5hYKVvgJ8KZboEsLVofd6"
)
BIP38 = "6PnM7h9sBC9EMZxLVsKzpafvBN8zjKp8MZj6h9mfvYEQRMkKBTPTyWZHHx"


def build(mode, files=(), **fields):
    return recipes.build({"mode": mode, **fields}, dict(files), 4)


def arguments(plan):
    return plan.steps[0].argv


class Recipes(unittest.TestCase):
    def refuses(self, code, mode, **fields):
        with self.assertRaises(recipes.FormError) as caught:
            build(mode, **fields)
        self.assertEqual(caught.exception.code, code)

    def test_seed_words_survive_common_ways_to_paste_them(self):
        for text in ("1. Abandon\n2. ability", "abandon, ability", "1abandon 2ability"):
            self.assertEqual(recipes.seed_words(text), ["abandon", "ability"])
        self.assertEqual(recipes.seed_words("abandon ? 3. ?"), ["abandon", "?", "?"])

    def test_three_gaps_are_searched_and_not_skipped(self):
        plan = build("seed", words="a b c d e f g h i ? ? ?", target="bc1qx")
        argv = arguments(plan)
        self.assertEqual(argv[argv.index("--big-typos") + 1], "3")
        self.assertTrue(plan.resumable)

    def test_xpub_checks_all_script_types_of_its_account(self):
        argv = arguments(build("seed", words="a b", target=XPUB))
        self.assertIn("--force-bip84", argv)
        self.assertNotIn("--addr-limit", argv)
        self.assertNotIn("--bip32-path", argv)
        third = "xpub6BgCDhMefYxRXwDfoLG86BAQQuesJ52B4wggkf4ZJnLFcqxDgUYfFrmDPYy6DRbjCrrk9yB2qVDMRk"
        third += "nmvqCZYhJagrzDy2G7XCjxMbxcWFZ"
        self.assertIn("m/84'/0'/3'", arguments(build("seed", words="a b", target=third)))

    def test_seed_problems(self):
        self.refuses("required", "seed", target="bc1qx")
        self.refuses("required", "seed", words="a b")
        self.refuses("bad_xpub", "seed", words="a b", target=XPUB[:-1] + "5")
        self.refuses("one_xpub", "seed", words="a b", target=XPUB + " bc1qx")
        self.refuses("number", "seed", words="a b", target="bc1qx", addrLimit="ten")
        self.refuses("number_range", "seed", words="a b", target="bc1qx", threads=5)
        self.refuses("choice", "seed", words="a b", target="bc1qx", wallet="--help")
        self.refuses("skip_needs_mistakes", "seed", words="a b", target="bc1qx", skip=5)

    def test_order_pins_words(self):
        words = "1:a 2: b c d e f g h i j k l"
        plan = build("order", words=words, target="bc1qx")
        self.assertTrue(plan.texts["words.txt"].startswith("^1^a\n^2^b\nc\n"))
        self.refuses("position_twice", "order", words="1:a 1:b", target="bc1qx")
        self.refuses("position_range", "order", words=words + " 13:m", length=12, target="x")
        self.refuses("word_count", "order", words="a b c", target="bc1qx")
        self.refuses("bad_word", "order", words="a ? c", target="bc1qx")

    def test_extract_is_found_in_a_pasted_terminal_window(self):
        extract = recipes.SAMPLE_CORE
        pasted = f"\nWARNING: read this\nkey, salt and crc in base64:\n{extract}\n"
        self.assertEqual(recipes.pasted_extract(pasted), extract)
        self.assertEqual(recipes.pasted_extract(extract[:20] + "\n" + extract[20:]), extract)
        self.refuses("bad_extract", "wallet", extract=extract[:-1] + "Q", passwords="x")
        self.refuses("required", "wallet", extract=" ", passwords="x")

    def test_passwords_keep_their_spaces(self):
        plan = build("bip38", key=BIP38, passwords="\n  a b \nc\n\n")
        self.assertEqual(plan.texts["passwords.txt"], "\n  a b \nc\n")

    def test_uploads_keep_the_name_that_wallets_depend_on(self):
        files = {"1": {"name": "mbhd.wallet-2.aes", "original": "mbhd.wallet.aes", "path": "/x"}}
        plan = build("wallet", files, source="file", walletFile="1", passwords="x")
        self.assertEqual(plan.uploads, {"wallet/mbhd.wallet.aes": "/x"})
        files = {"1": {"name": "list.txt.gz", "original": "list.txt.gz", "path": "/x"}}
        plan = build("bip38", files, key=BIP38, passwordFile="1")
        self.assertIn("passwords.txt.gz", arguments(plan))

    def test_expert_accepts_commands_from_the_documentation(self):
        command = 'python3 ./seedrecover.py --mnemonic "a b" \\\n --addrs x'
        step = build("expert", args=command).steps[0]
        self.assertEqual(step.kind, "seed")
        self.assertEqual(step.argv[-4:], ["--mnemonic", "a b", "--addrs", "x"])
        self.refuses("quotes", "expert", args='--mnemonic "a b')
        self.refuses("bad_args", "expert", args="rm -rf /")
        self.refuses("required", "expert", args="python btcrecover.py")


class Output(unittest.TestCase):
    def test_progress_line(self):
        parser = jobs.OutputParser()
        parser.feed(b"Counting passwords ...\n  2,800,000  ETA: 2 minutes and counting   \r")
        self.assertEqual((parser.activity, parser.done), ("counting", 2_800_000))
        parser.feed(b"Will try 4,000 passwords, ETA 6 minutes ...\n")
        # one update arrives in two pieces
        parser.feed(b"80 of 4000 [##--] 0:00:06, ETA:  0:05:25\r84 of 40")
        self.assertEqual((parser.activity, parser.done), ("searching", 80))
        parser.feed(b"00 [##--] 0:00:06, ETA:  0:05:25\r")
        self.assertEqual((parser.done, parser.total), (84, 4000))

    def test_facts_from_the_log(self):
        parser = jobs.OutputParser()
        parser.feed(b"2026-01-01 00:00:00 : Phase 2/4: 1 mistake\n")
        parser.feed(b"Wallet Type: btcrpass.bip38.WalletBIP38\n\n")
        parser.feed(b"found at derivation path: m/84'/0'/0'/0/1\n")
        parser.feed(b"Interrupted after finishing password # 1,084\n")
        facts = (parser.phase, parser.wallet, parser.path, parser.finished_until)
        self.assertEqual(facts, ([2, 4], "BIP38", "m/84'/0'/0'/0/1", 1084))
        self.assertEqual(len(parser.log), 4)

    def test_speed_starts_over_with_every_phase(self):
        speed = jobs.Speed()
        speed.update(0, 0)
        speed.update(100, 10)
        self.assertEqual(speed.value, 10)
        speed.update(5, 11)
        self.assertIsNone(speed.value)

    def test_lists_become_utf8(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = os.path.join(folder, "in"), os.path.join(folder, "out")
            for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1", "utf-16"):
                with open(source, "wb") as f:
                    f.write("Müller-Straße\r\n".encode(encoding))
                jobs.as_utf8(source, target)
                with open(target, encoding="utf-8-sig", newline="") as f:
                    self.assertEqual(f.read(), "Müller-Straße\r\n", encoding)
                os.unlink(target)


class Texts(unittest.TestCase):
    """The page must be able to explain everything the service can say."""

    def setUp(self):
        text = (APP / "static/texts.js").read_text()
        parts = re.split(r"^const (\w+) = \{$", text, flags=re.M)[1:]
        self.texts = {
            name: re.findall(r"^  '?([\w.]+)'?:", body, re.M)
            for name, body in zip(parts[::2], parts[1::2])
        }

    def test_languages_match(self):
        self.assertEqual(self.texts["de"], self.texts["en"])
        self.assertEqual(len(self.texts["de"]), len(set(self.texts["de"])))

    def test_every_code_has_a_text(self):
        source = "".join(path.read_text() for path in APP.glob("*.py"))
        codes = re.findall(r'FormError\(\s*"(\w+)"', source)
        codes += re.findall(r'ApiError\(\s*\d+, "(\w+)"', source)
        wanted = {f"error.{code}" for code in codes} - {"error.bad_request", "error.not_found"}
        wanted |= {f"hint.{hint}" for _, hint in jobs.HINTS} | {"hint.nothing_searched"}
        wanted |= {f"typos.{kind}" for kind in recipes.TYPOS}
        wanted |= {f"wallet.{wallet}" for wallet in recipes.SEED_WALLETS}
        wanted |= {f"mode.{mode}" for mode in recipes.RECIPES}
        page = (APP / "static/app.js").read_text()
        wanted |= set(re.findall(r"\bt\('([\w.]+[\w])'", page))
        self.assertEqual(wanted - set(self.texts["en"]), set())


if __name__ == "__main__":
    unittest.main()
