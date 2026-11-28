#!/bin/bash
set -euo pipefail

runner=webpython-lab2-qemu-tools
vm=webpython-lab2-vm
data=$(pwd -P)

docker build -t "$runner" .
docker run --rm --user "$(id -u):$(id -g)" -e "ADMIN_PUB=$(cat admin.pub)" -v "$data:/vm" "$runner" /bin/bash -euc '
  cd /vm
  if [ ! -s disk.qcow2 ]; then
    base=https://cloud-images.ubuntu.com/noble/current
    image=noble-server-cloudimg-amd64.img
    curl --silent --show-error --fail --retry 2 --location "$base/SHA256SUMS" --output SHA256SUMS
    curl --silent --show-error --fail --retry 2 --location "$base/$image" --output "$image"
    awk -v name="$image" "\$2 == \"*\"name || \$2 == name {print}" SHA256SUMS > selected.sha256
    test -s selected.sha256
    sha256sum -c selected.sha256
    qemu-img convert -O qcow2 "$image" disk.qcow2
    qemu-img resize disk.qcow2 17G
    rm "$image"
  fi
  sed "s|__ADMIN_PUBLIC_KEY__|$ADMIN_PUB|" user-data.yaml > user-data
  printf "instance-id: webpython-lab2-r2\nlocal-hostname: webpython-lab2\n" > meta-data
  cloud-localds seed.img user-data meta-data
'
if ! docker container inspect "$vm" >/dev/null 2>&1; then
  docker run -d --name "$vm" --restart unless-stopped \
    --user "$(id -u):$(id -g)" --group-add "$(stat -c %g /dev/kvm)" \
    --cap-drop=ALL --security-opt=no-new-privileges --device /dev/kvm \
    --memory=5g --cpus=3 --publish 127.0.0.1::2222 \
    --log-opt max-size=5m --log-opt max-file=2 \
    -v "$data:/vm" "$runner" qemu-system-x86_64 \
    -machine accel=kvm -cpu host -smp 2 -m 4096 -nographic \
    -monitor unix:/vm/monitor.sock,server=on,wait=off \
    -drive file=/vm/disk.qcow2,if=virtio,format=qcow2 \
    -drive file=/vm/seed.img,if=virtio,format=raw,readonly=on \
    -netdev user,id=labnetwork,hostfwd=tcp:0.0.0.0:2222-:22 \
    -device virtio-net-pci,netdev=labnetwork
fi
docker port "$vm" 2222/tcp
