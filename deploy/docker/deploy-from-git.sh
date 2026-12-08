#!/usr/bin/env bash
set -euo pipefail
umask 077

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
compose_dir=$PWD
git_dir=$compose_dir/git-deploy
base_context=$compose_dir/context
node_bin=/opt/gilead-ai4bi/toolchains/node-v22.22.3/bin
release_user=ubuntu
application_branch=master
platform_branch=main
git_base=git@newgitlab.digitalchina.com:gilead
services=(application platform nginx)
unset APPLICATION_RELEASE_TAG PLATFORM_RELEASE_TAG NGINX_RELEASE_TAG

check_only=0
if [[ ${1:-} == --check ]]; then
    check_only=1
    shift
fi
if (( $# )); then
    printf 'Usage: %s [--check]\n' "${0##*/}" >&2
    exit 2
fi

if (( EUID != 0 )); then
    printf 'Run this script as root on the deployment host.\n' >&2
    exit 1
fi

for required in .env compose.yaml Dockerfile "$git_dir/id_ed25519" "$git_dir/known_hosts" \
                "$base_context/python" "$base_context/venvs/application/pyvenv.cfg" \
                "$base_context/venvs/platform/pyvenv.cfg" "$node_bin/corepack"; do
    if [[ ! -e $required ]]; then
        printf 'Missing release prerequisite: %s\n' "$required" >&2
        exit 1
    fi
done

export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$git_dir/known_hosts -i $git_dir/id_ed25519"

verify_services() {
    curl --noproxy '*' -fsS --retry 3 --retry-connrefused --retry-delay 2 --max-time 10 \
        -o /dev/null http://127.0.0.1/api/v2/health/ready
    curl --noproxy '*' -fsS --retry 3 --retry-connrefused --retry-delay 2 --max-time 10 \
        -o /dev/null http://127.0.0.1:8080/health
}

if (( check_only )); then
    git ls-remote --exit-code "$git_base/gilead-ai4bi.git" "refs/heads/$application_branch"
    git ls-remote --exit-code "$git_base/gilead-ai4bi-platform.git" "refs/heads/$platform_branch"
    verify_services
    printf 'Production Git access and service readiness verified.\n'
    exit 0
fi

# Share locks with the existing single-service release commands.
exec 8>/run/lock/gilead-application-release.lock
exec 9>/run/lock/gilead-platform-release.lock
if ! flock -n 8 || ! flock -n 9; then
    printf 'A release is already running.\n' >&2
    exit 1
fi

work=$(mktemp -d /var/tmp/gilead-git-release.XXXXXX)
activated=0
backup=

apply_env() {
    install -m 0600 -- "$1" "$compose_dir/.env.git-next" &&
        mv -T -- "$compose_dir/.env.git-next" "$compose_dir/.env"
}

cleanup() {
    local status=$?
    trap - EXIT HUP INT TERM
    if (( activated )); then
        printf 'Release verification failed. Restoring previous containers.\n' >&2
        if ! apply_env "$backup/release.env" ||
           ! docker compose up -d --no-build --no-deps --wait --wait-timeout 150 "${services[@]}"; then
            printf 'Rollback requires attention. Previous settings: %s/release.env\n' "$backup" >&2
        fi
    fi
    rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

fetch_revision() {
    local repo=$1 branch=$2 expected=$3 revision
    local mirror=$git_dir/$repo.git
    if [[ ! -d $mirror ]]; then
        git init --bare --quiet "$mirror"
    fi
    git -C "$mirror" fetch --no-tags --depth=1 "$git_base/$repo.git" "refs/heads/$branch" >&2
    revision=$(git -C "$mirror" rev-parse --verify 'FETCH_HEAD^{commit}')
    if [[ -n $expected && $revision != "$expected" ]]; then
        printf '%s/%s resolved to %s, expected %s\n' "$repo" "$branch" "$revision" "$expected" >&2
        return 1
    fi
    printf '%s\n' "$revision"
}

export_source() {
    local repo=$1 revision=$2 destination=$3
    shift 3
    install -d -m 0755 "$destination"
    (
        umask 022
        git -C "$git_dir/$repo.git" archive "$revision" "$@" |
            tar -xf - --no-same-owner -C "$destination"
    )
}

run_frontend() {
    local frontend=$1
    shift
    runuser -u "$release_user" -- env -i \
        PATH="$node_bin:/usr/bin:/bin" HOME="$work/builder" CI=true \
        NPM_CONFIG_CACHE="$work/builder/npm" COREPACK_HOME="$work/builder/corepack" \
        bash -c 'cd -- "$1"; shift; exec "$@"' bash "$frontend" "$@"
}

application_rev=$(fetch_revision gilead-ai4bi "$application_branch" "${GILEAD_EXPECT_APPLICATION_REV:-}")
platform_rev=$(fetch_revision gilead-ai4bi-platform "$platform_branch" "${GILEAD_EXPECT_PLATFORM_REV:-}")
tag=git-$(date -u +%Y%m%dT%H%M%SZ)-${application_rev:0:8}-${platform_rev:0:8}
printf 'Building %s\nApplication %s\nPlatform    %s\n' "$tag" "$application_rev" "$platform_rev"

chmod 0711 "$work"
install -d -m 0700 -o "$release_user" "$work/builder"
application=$work/application
platform=$work/platform
export_source gilead-ai4bi "$application_rev" "$application" backend_v2 deploy/nginx knowledge_gilead frontend
export_source gilead-ai4bi-platform "$platform_rev" "$platform" backend frontend
chown -R "$release_user" "$application/frontend" "$platform/frontend"
run_frontend "$application/frontend" npm ci --no-audit --no-fund
run_frontend "$application/frontend" npm run build
run_frontend "$platform/frontend" corepack pnpm@10.33.0 install --frozen-lockfile --store-dir "$work/builder/pnpm"
run_frontend "$platform/frontend" corepack pnpm@10.33.0 run build
run_frontend "$platform/frontend" corepack pnpm@10.33.0 run build:share

context=$work/context
install -d -m 0755 "$context/application/frontend" "$context/platform/frontend"
cp -al -- "$base_context/python" "$base_context/venvs" "$context/"
rsync -a --exclude='.env*' --exclude='.venv/' --exclude='__pycache__/' --exclude='tests/' \
    --exclude='var/' --exclude='*.sqlite*' \
    "$application/backend_v2" "$application/deploy" "$application/knowledge_gilead" "$context/application/"
rsync -a --chmod=D755,F644 "$application/frontend/dist" "$context/application/frontend/"
rsync -a --exclude='.env*' --exclude='.venv/' --exclude='__pycache__/' \
    --exclude='tests/' --exclude='data/' --exclude='logs/' --exclude='*.sqlite*' \
    "$platform/backend" "$context/platform/"
rsync -a --chmod=D755,F644 "$platform/frontend/dist" "$platform/frontend/dist-share" "$context/platform/frontend/"
ln -s /var/lib/gilead-ai4bi/platform "$context/platform/backend/data"
ln -s /var/log/gilead-platform "$context/platform/backend/logs"

# Use the server's prepared Python runtimes. Update dependencies inside the
# candidate image if the checked-in declarations differ from those runtimes.
application_deps=0
platform_deps=0
if ! cmp -s "$context/application/backend_v2/requirements-runtime.lock" \
    "$base_context/application/backend_v2/requirements-runtime.lock"; then
    application_deps=1
fi
if ! cmp -s "$context/platform/backend/requirements.txt" "$base_context/platform/backend/requirements.txt" ||
   ! cmp -s "$context/platform/backend/docker-constraints.txt" "$base_context/platform/backend/docker-constraints.txt"; then
    platform_deps=1
fi

cp -- Dockerfile "$work/Dockerfile"
cat >> "$work/Dockerfile" <<'DOCKER'

FROM application AS git-application
ARG REVISION
ARG UPDATE_DEPS
LABEL org.opencontainers.image.revision=$REVISION
USER root
RUN if [ "$UPDATE_DEPS" = 1 ]; then \
    python -m ensurepip && python -m pip install --no-cache-dir -r requirements-runtime.lock; \
    fi
USER 998:998

FROM platform AS git-platform
ARG REVISION
ARG UPDATE_DEPS
LABEL org.opencontainers.image.revision=$REVISION
USER root
RUN if [ "$UPDATE_DEPS" = 1 ]; then \
    python -m ensurepip && python -m pip install --no-cache-dir -r requirements.txt -c docker-constraints.txt; \
    fi
USER 997:997

FROM nginx AS git-nginx
ARG REVISION
LABEL org.opencontainers.image.revision=$REVISION
DOCKER

cat > "$work/build.yaml" <<YAML
services:
  application:
    build:
      context: $context
      dockerfile: ../Dockerfile
      target: git-application
      args: {REVISION: "$application_rev", UPDATE_DEPS: "$application_deps"}
  platform:
    build:
      context: $context
      dockerfile: ../Dockerfile
      target: git-platform
      args: {REVISION: "$platform_rev", UPDATE_DEPS: "$platform_deps"}
  nginx:
    build:
      context: $context
      dockerfile: ../Dockerfile
      target: git-nginx
      args: {REVISION: "$platform_rev"}
YAML

test -s "$context/application/frontend/dist/index.html"
test -s "$context/platform/frontend/dist/index.html"
test -s "$context/platform/frontend/dist-share/labShare.html"

install -d -m 0700 /var/backups/gilead-docker/releases
backup=$(mktemp -d "/var/backups/gilead-docker/releases/$tag.XXXXXX")
cp -p -- .env "$backup/release.env"
printf 'application=%s\nplatform=%s\n' "$application_rev" "$platform_rev" > "$backup/commits"
candidate=$backup/candidate.env
awk '!/^(APPLICATION|PLATFORM|NGINX)_RELEASE_TAG=/' .env > "$candidate"
printf 'APPLICATION_RELEASE_TAG=%s\nPLATFORM_RELEASE_TAG=%s\nNGINX_RELEASE_TAG=%s\n' \
    "$tag" "$tag" "$tag" >> "$candidate"

docker compose --env-file "$candidate" -f compose.yaml -f "$work/build.yaml" build "${services[@]}"
for service in "${services[@]}"; do
    revision=$platform_rev
    if [[ $service == application ]]; then revision=$application_rev; fi
    test "$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' \
        "gilead/$service:$tag")" = "$revision"
done

activated=1
docker compose --env-file "$candidate" up -d --no-build --no-deps --wait --wait-timeout 150 application platform
docker compose --env-file "$candidate" up -d --no-build --no-deps --wait --wait-timeout 150 nginx
verify_services
curl --noproxy '*' -fsS --max-time 15 http://127.0.0.1/ |
    cmp -s "$context/application/frontend/dist/index.html" -
curl --noproxy '*' -fsS --max-time 15 http://127.0.0.1:8080/ |
    cmp -s "$context/platform/frontend/dist/index.html" -
curl --noproxy '*' -fsS --max-time 15 http://127.0.0.1:3840/labShare.html |
    cmp -s "$context/platform/frontend/dist-share/labShare.html" -

apply_env "$candidate"
activated=0
printf 'Released %s. Rollback settings: %s/release.env\n' "$tag" "$backup"
docker compose ps "${services[@]}"
