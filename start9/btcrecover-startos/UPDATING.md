# Updating the upstream version

"Upstream" is [3rdIteration/btcrecover](https://github.com/3rdIteration/btcrecover). Its tags stop at 1.12.0 while the program itself reports newer versions, so this package pins a commit of the default branch.

## Determining the upstream version

The version is `__version__` in `btcrecover/btcrpass/_engine.py`, the newest commit is:

```sh
git ls-remote https://github.com/3rdIteration/btcrecover HEAD
```

The current pin is `BTCRECOVER_COMMIT` in the `Dockerfile`.

## Applying the bump

1. Set `BTCRECOVER_COMMIT` and the checksum next to it:

   ```sh
   curl -sL https://codeload.github.com/3rdIteration/btcrecover/tar.gz/<commit> | sha256sum
   ```

2. Compare upstream's `requirements.txt` with `app/requirements.lock`. The lock file holds the hashes of the wheels for both architectures. To refresh it, download them for each platform and hash them:

   ```sh
   for arch in x86_64 aarch64; do
     pip download --only-binary :all: --no-deps --python-version 3.13 \
       --platform manylinux_2_28_$arch --platform manylinux2014_$arch \
       --platform manylinux_2_17_$arch --platform manylinux_2_34_$arch \
       -d wheels -r <(sed -n 's/^\([a-z][^ ]*==[^ ]*\).*/\1/p' app/requirements.lock)
   done
   pip hash wheels/*
   ```

3. Update the digest of the Python base image in both `FROM` lines.
4. Update the version in `startos/versions/current.ts` and in the footer of `app/static/app.js`.
5. Run the tests below. `jobs.py` reads BTCRecover's terminal output, so a changed wording there breaks the progress display first.

## Tests

```sh
python3 -B -m unittest discover tests

docker buildx build --load -t btcrecover-dev .
docker run -d --name btcrecover-dev -p 127.0.0.1:8080:8080 \
  --cap-add SYS_ADMIN --security-opt apparmor=unconfined --security-opt seccomp=unconfined \
  -e UI_PASSWORD_HASH="$(python3 tests/hash_password.py test)" btcrecover-dev
UI_PASSWORD=test python3 tests/service_test.py <checkout of btcrecover> http://127.0.0.1:8080
```

The second test runs every form against public seeds and wallets with a known answer. Start several containers and pass all their addresses to make it faster.
