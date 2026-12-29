# Reproducible Ubuntu 24.04 container matching Embers CI tooling.
# Runs QEMU in software emulation (TCG) only; never run Embers on hardware.
FROM --platform=linux/amd64 ubuntu:24.04

ARG RUST_KERNEL_TOOLCHAIN=1.90.0
ARG INSTALL_TLC=1
ARG TLA_VERSION=1.7.4
ARG TLA_SHA256=936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88
ARG INSTALL_KANI=1
ARG KANI_VERSION=0.68.0

ENV DEBIAN_FRONTEND=noninteractive \
    RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    KANI_HOME=/usr/local/kani \
    TLA_TOOLS_JAR=/opt/tla/tla2tools-${TLA_VERSION}.jar \
    PATH="/usr/local/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

RUN apt-get update && apt-get install -y --no-install-recommends \
    binutils \
    build-essential \
    ca-certificates \
    curl \
    git \
    make \
    openjdk-17-jre-headless \
    ovmf \
    python3 \
    qemu-system-x86 \
    sudo \
    tar \
    unzip \
    xorriso \
    xz-utils \
    && rm -rf /var/lib/apt/lists/*

# Install pinned Rust 1.90.0 for kernel/validation targets and stable for policy-guard.
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
      | sh -s -- -y --no-modify-path --profile minimal --default-toolchain "${RUST_KERNEL_TOOLCHAIN}" && \
    rustup component add --toolchain "${RUST_KERNEL_TOOLCHAIN}" clippy rustfmt && \
    rustup target add --toolchain "${RUST_KERNEL_TOOLCHAIN}" x86_64-unknown-none && \
    rustup toolchain install stable --profile minimal --component clippy,rustfmt && \
    rustup default "${RUST_KERNEL_TOOLCHAIN}"

# Optional pinned TLC model checker used by research/formal/revocation and research/darh.
RUN if [ "${INSTALL_TLC}" = "1" ]; then \
      mkdir -p /opt/tla && \
      curl --fail --location --retry 3 --max-time 120 \
        "https://github.com/tlaplus/tlaplus/releases/download/v${TLA_VERSION}/tla2tools.jar" \
        -o "${TLA_TOOLS_JAR}" && \
      echo "${TLA_SHA256}  ${TLA_TOOLS_JAR}" | sha256sum --check --status; \
    fi

# Optional pinned Kani verifier used by research harnesses under rust-kernel/research/.
RUN if [ "${INSTALL_KANI}" = "1" ]; then \
      cargo +stable install --locked kani-verifier --version "${KANI_VERSION}" && \
      cargo kani setup && \
      chmod -R a+rX "${KANI_HOME}" && \
      rustup default "${RUST_KERNEL_TOOLCHAIN}" && \
      rm -rf "${CARGO_HOME}/registry" "${CARGO_HOME}/git"; \
    fi

WORKDIR /workspace
CMD ["/bin/bash"]
