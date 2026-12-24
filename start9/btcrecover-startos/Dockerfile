# python:3.13-slim-trixie of 2026-12-19, multi-arch index
FROM --platform=$BUILDPLATFORM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
ARG TARGETARCH

# BTCRecover 1.13.0. Upstream has no tag for it, so the commit is pinned.
ARG BTCRECOVER_COMMIT=35e6d246f5e57c5522c3c4da1f4817535d7857c8
ADD --checksum=sha256:e180e0517d8b5a18a92cdb4643b74dd96a1c5d60dca3bf1e8d8a8533f2310767 \
    https://codeload.github.com/3rdIteration/btcrecover/tar.gz/${BTCRECOVER_COMMIT} /tmp/source.tar.gz
COPY app /app

# The secret is only for builds behind a proxy with its own certificate:
# docker buildx build --secret id=ca,src=ca-bundle.crt .
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi \
 && mkdir /tmp/source /opt/btcrecover \
 && tar xzf /tmp/source.tar.gz -C /tmp/source --strip-components=1 \
 && cd /tmp/source \
 && rm -r btcrecover/test \
 && find lib -type d -name tests -prune -exec rm -r {} + \
 && mv btcrecover lib derivationpath-lists typos extract-scripts Licences \
       LICENSE.txt README.md donate.txt compatibility_check.py /opt/btcrecover/ \
 && python /app/build_extract_zip.py /opt/btcrecover /app/static/extract-scripts.zip \
 && case $TARGETARCH in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; esac \
 && pip install --no-cache-dir --no-deps --require-hashes --only-binary :all: \
       --platform manylinux_2_34_$arch --platform manylinux_2_28_$arch \
       --platform manylinux2014_$arch --platform manylinux_2_17_$arch \
       --target /packages/lib/python3.13/site-packages -r /app/requirements.lock \
 && rm /app/build_extract_zip.py /app/requirements.lock \
 && python -W ignore -m compileall -q -j 0 /app /opt/btcrecover

# The service never writes bytecode, so the standard library is compiled here.
# Bytecode is the same on every architecture, only the file times differ.
RUN python -W ignore -m compileall -q -f -j 0 --invalidation-mode unchecked-hash \
      -x site-packages /usr/local/lib/python3.13 \
 && cd /usr/local/lib/python3.13 \
 && find . -name __pycache__ -not -path "./site-packages/*" \
      -exec cp -r --parents {} /packages/lib/python3.13/ \; \
 && chmod -R a+rX /app /opt/btcrecover /packages

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin btcrecover
COPY --from=build /packages /usr/local
COPY --from=build /opt/btcrecover /opt/btcrecover
COPY --from=build /app /app

EXPOSE 8080
# Starts as root to build the sandbox and drops all privileges right after.
CMD ["python3", "-s", "-B", "/app/launcher.py"]
