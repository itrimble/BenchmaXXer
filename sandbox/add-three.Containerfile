# Adds Three.js 0.187.0 (MIT) at /opt/three to the image the v3 suites ran in, for The Last Shift v4 stretch view.
# One layer on top of localhost/bench-sandbox:2026-11-25, so every other tool is byte-for-byte the same; a full
# rebuild of sandbox/Containerfile (which carries the same step) would pull newer apt and mise packages.
# The image has no curl, so fetch the tarball on the host and check it first (hash checked against
# registry.npmjs.org on 2026-11-27):
#   curl -fsSL -o sandbox/three-0.187.0.tgz https://registry.npmjs.org/three/-/three-0.187.0.tgz
#   podman build -t localhost/bench-sandbox:2026-11-28 -f sandbox/add-three.Containerfile sandbox/
# Load that tag on the other host, then point runner/session.py IMAGE at it.
FROM localhost/bench-sandbox:2026-11-25
USER root
ARG THREE_SHA256=ff540832ded0cfe919764d24a3d88f3e2a05f23303f876423e4f893841e90728
COPY three-0.187.0.tgz /tmp/three.tgz
RUN echo "$THREE_SHA256  /tmp/three.tgz" | sha256sum -c - \
    && mkdir -p /tmp/three-src /opt/three \
    && tar --no-same-owner --no-same-permissions -xzf /tmp/three.tgz -C /tmp/three-src \
    && cp /tmp/three-src/package/build/three.module.js /tmp/three-src/package/build/three.core.js /opt/three/ \
    && cp /tmp/three-src/package/LICENSE /opt/three/LICENSE \
    && cp -r /tmp/three-src/package/examples/jsm /opt/three/addons \
    && chown -R root:root /opt/three \
    && chmod -R a+rX,go-w /opt/three \
    && rm -rf /tmp/three.tgz /tmp/three-src
USER bench
