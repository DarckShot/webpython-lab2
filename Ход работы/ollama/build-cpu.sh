#!/bin/bash
set -euo pipefail

archive=ollama-linux-amd64.tar.zst
version=v0.40.19
checksum=8eb99f9dd91c82f4c51a2c891415bfbdf07bd43f627d82514c47dfd613d2070f

if [ ! -s "$archive" ]; then
    curl --fail --silent --show-error --location --retry 2 \
        -o "$archive.part" "https://github.com/ollama/ollama/releases/download/$version/$archive"
    mv "$archive.part" "$archive"
fi
printf '%s  %s\n' "$checksum" "$archive" | sha256sum -c
mkdir -p cpu-runtime
tar --zstd -xf "$archive" -C cpu-runtime \
    --exclude='lib/ollama/cuda*' --exclude='lib/ollama/rocm*' \
    --exclude='lib/ollama/vulkan*' --exclude='lib/ollama/mlx*' \
    bin/ollama lib/ollama
docker build -t "webpython-lab2/ollama-cpu:0.40.19" .
