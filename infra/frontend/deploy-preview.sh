#!/usr/bin/env bash
# Install only the HTML preview on an existing Ubuntu Swarm worker.
set -euo pipefail

case "${1:-}" in
  a) site=a; label=A; node_ip=172.16.2.12 ;;
  b) site=b; label=B; node_ip=172.16.1.12 ;;
  c) site=c; label=C; node_ip=172.16.3.12 ;;
  *) echo "Usage: bash infra/frontend/deploy-preview.sh a|b|c" >&2; exit 2 ;;
esac

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
source_html="$repo_root/app/frontend/index.html"
name="todo-html-$site"
html_dir="$HOME/todo-html-preview-$site/html"
image=nginxinc/nginx-unprivileged:stable-alpine

for tool in ip sudo sed install curl; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 1; }
done
[[ -f "$source_html" ]] || { echo "Missing HTML source: $source_html" >&2; exit 1; }
ip -4 -o address show | awk '{print $4}' | grep -Fxq "$node_ip/24" || {
  echo "STOP: expected local worker address $node_ip/24. Check the VM/site." >&2
  exit 1
}
# Fail before changing files if Docker is unavailable or this is not an existing worker.
sudo docker info >/dev/null
[[ $(sudo docker info --format '{{.Swarm.LocalNodeState}}') == active ]] || {
  echo "STOP: this node is not active in the existing Swarm. Do not create another Swarm." >&2
  exit 1
}
[[ $(sudo docker info --format '{{.Swarm.ControlAvailable}}') == false ]] || {
  echo "STOP: run this on a worker, not a manager." >&2
  exit 1
}
if sudo docker container inspect "$name" >/dev/null 2>&1; then
  echo "STOP: $name already exists. Verify it instead of replacing it." >&2
  exit 1
fi

# Existing services are never stopped/deleted. Docker rejects a conflicting publication.
sudo docker pull "$image"
install -d -m 755 "$html_dir"
sed -e "s/Site A/Site $label/g" -e "s/worker-a/worker-$site/g" \
  "$source_html" > "$html_dir/index.html"
chmod 644 "$html_dir/index.html"

sudo docker run -d \
  --name "$name" \
  --restart unless-stopped \
  --user 101:101 \
  --read-only \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --tmpfs /tmp:rw,noexec,nosuid,size=32m,mode=1777 \
  --publish "$node_ip:8080:8080" \
  --mount "type=bind,src=$html_dir,dst=/usr/share/nginx/html,readonly" \
  --entrypoint nginx \
  "$image" -g 'daemon off;'

sudo docker exec "$name" nginx -t
# Short, bounded startup retries, never an unbounded background loop.
curl --fail --show-error --connect-timeout 3 --max-time 5 \
  --retry 5 --retry-connrefused --retry-delay 1 "http://$node_ip:8080/"
printf '\nPreview: http://%s:8080/ (LAN access required)\n' "$node_ip"
printf 'Generated HTML: %s/index.html\n' "$html_dir"
sudo docker inspect "$name" \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
sudo docker image inspect "$image" --format '{{json .RepoDigests}}'
