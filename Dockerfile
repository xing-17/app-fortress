# Needs dist/*.whl and build/requirements.image.txt, written by `make dist` (`make image` runs both)
FROM python:3.12-slim AS build
WORKDIR /build

# zstd (of the SLS client) has no wheel for aarch64, it is compiled here
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
COPY build/requirements.image.txt requirements.txt
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt
COPY dist/*.whl .
RUN /opt/venv/bin/pip install --no-cache-dir --no-deps ./*.whl

FROM python:3.12-slim
RUN useradd -r -m -d /opt/fortress -s /usr/sbin/nologin fortress
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1
USER fortress
WORKDIR /opt/fortress

# settings/ holds secrets: mount it at runtime, never bake it in
ENTRYPOINT ["fortress"]
CMD ["start", "--setting", "/opt/fortress/settings/node.yaml"]
