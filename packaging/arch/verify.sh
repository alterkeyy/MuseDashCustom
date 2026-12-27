#!/usr/bin/env bash
# 用临时 pacman 数据库实际安装、升级、降级和移除，不写系统根或执行安装脚本。
# 用法：verify.sh [--smoke] 新包.pkg.tar.zst [旧包.pkg.tar.zst]
# 使用 Arch 的 pacman、fakeroot、bsdtar、zstd、desktop-file-utils 和 shared-mime-info。
# --smoke 会以当前用户运行新包的 mdc，只可用于可信构建。默认不执行包内程序。
set -euo pipefail
export LC_ALL=C.UTF-8
smoke=no
if [[ ${1:-} == --smoke ]]; then
    smoke=yes
    shift
fi
if (( EUID == 0 || $# < 1 || $# > 2 )); then
    echo '请以普通用户运行 verify.sh [--smoke] 新包.pkg.tar.zst [旧包.pkg.tar.zst]' >&2
    exit 2
fi
name=musedashcustom-bin
work=$(mktemp -d /tmp/mdc-pacman.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
root=$work/root
export HOME=$work/home TMPDIR=$work/tmp XDG_CONFIG_HOME=$work/home/config
export XDG_DATA_HOME=$work/home/data XDG_CACHE_HOME=$work/home/cache
mkdir -p "$root" "$HOME" "$TMPDIR" "$work"/{db,keys,hooks,cache}
# 独立配置没有任何软件源。只读取显式传入、已经在发布步骤核验的本地包。
printf '[options]\nArchitecture = auto\nLocalFileSigLevel = Never\n' > "$work/pacman.conf"
pm=(pacman --config "$work/pacman.conf" --root "$root" --dbpath "$work/db"
    --logfile "$work/pacman.log" --gpgdir "$work/keys" --hookdir "$work/hooks"
    --cachedir "$work/cache" --noconfirm)

# 测试副本在私有目录内。禁止脚本、钩子、链接、设备及应用目录外的文件。
stage() {
    local input=$1 output=$2
    [[ -f "$input" && "$input" == *.pkg.tar.zst ]] || { echo '请输入本地 Arch 软件包' >&2; return 1; }
    cp -- "$input" "$output" || return 1
    python3 -I - "$output" <<'PY' || return 1
import subprocess, sys, tarfile
from pathlib import PurePosixPath

seen = set()
size = 0
with subprocess.Popen(["zstd", "-dc", "--", sys.argv[1]], stdout=subprocess.PIPE) as decoder, \
        tarfile.open(fileobj=decoder.stdout, mode="r|") as archive:
    for f in archive:
        path = PurePosixPath(f.name)
        size += f.size
        if (not (f.isfile() or f.isdir()) or f.name in seen
            or f.name != str(path) or path.is_absolute() or ".." in path.parts
            or len(seen) >= 512 or size > 512 * 1024**2
            or (f.name not in {".PKGINFO", ".BUILDINFO", ".MTREE"}
                and not path.is_relative_to("usr/bin")
                and not path.is_relative_to("usr/share")
                and not (f.name == "usr" and f.isdir()))):
            raise SystemExit("不接受该包的文件布局或成员类型")
        seen.add(f.name)
    if not {".PKGINFO", "usr/bin/mdc"}.issubset(seen):
        raise SystemExit("包内缺少元数据或命令行程序")
PY
    local id ver
    read -r id ver < <("${pm[@]}" -Qp "$output") || return 1
    [[ $id == "$name" && -n $ver ]] || { echo '包名或版本错误' >&2; return 1; }
    echo "$ver"
}

current="$work/current.pkg.tar.zst"
previous="$work/previous.pkg.tar.zst"
new=$(stage "$1" "$current")
if (( $# == 2 )); then
    old=$(stage "$2" "$previous")
else
    echo '未指定旧包，使用 0.0.0-1 占位包验证替换和回退，不代表旧版应用兼容性测试。'
    seed=$work/seed
    mkdir -p "$seed/usr/bin"
    printf 'pkgname = %s\npkgver = 0.0.0-1\narch = x86_64\n' "$name" > "$seed/.PKGINFO"
    printf 'previous version\n' > "$seed/usr/bin/mdc"
    bsdtar --zstd -cf "$work/seed.pkg.tar.zst" -C "$seed" .PKGINFO usr
    old=$(stage "$work/seed.pkg.tar.zst" "$previous")
fi
[[ $(vercmp "$new" "$old") == 1 ]] || { echo '首个参数必须为较新版本' >&2; exit 1; }
cd "$work"
transaction() {
    # 空根没有系统依赖，依赖解析和实际启动分开验证。fakeroot 只有模拟权限。
    if ! fakeroot -- "${pm[@]}" "$@" --noscriptlet --noprogressbar > "$work/transaction.log" 2>&1; then
        cat "$work/transaction.log" >&2
        return 1
    fi
}

install_copy() {
    local package=$1 version=$2
    transaction -Udd "$package"
    [[ $("${pm[@]}" -Q "$name") == "$name $version" ]]
    "${pm[@]}" -Qk "$name"
    bsdtar -xOf "$package" usr/bin/mdc | cmp - "$root/usr/bin/mdc"
}

new_files() {
    local data=$root/usr/share
    [[ -x "$root/usr/bin/mdc" && -x "$root/usr/bin/musedash-studio" ]]
    desktop-file-validate "$data/applications/musedash-studio.desktop"
    mkdir -p "$XDG_DATA_HOME/mime/packages"
    cp "$data/mime/packages/musedash-studio.xml" "$XDG_DATA_HOME/mime/packages/"
    update-mime-database "$XDG_DATA_HOME/mime"
    grep -Fq 'application/x-musedash-project:*.mdc' "$XDG_DATA_HOME/mime/globs2"
    grep -Fq 'application/x-musedash-album:*.mdm' "$XDG_DATA_HOME/mime/globs2"
    grep -Fq 'application/x-musedash-pack:*.mdp' "$XDG_DATA_HOME/mime/globs2"
    [[ -s "$data/icons/hicolor/512x512/apps/musedash-studio.png" ]]
    [[ -s "$data/licenses/$name/THIRD_PARTY_NOTICES.txt" ]]
    [[ -s "$data/licenses/$name/LICENSE" && -s "$data/doc/$name/README.md" ]]
    [[ -s "$data/$name/examples/Orbit.mdc" && -s "$data/$name/examples/Orbit.mdm" ]]
}

remove_copy() {
    transaction -Rdd "$name"
    # pacman 在数据库为空时以 1 退出。直接确认本次私有数据库中没有任何已安装项。
    [[ -d "$work/db/local" && -z $(find "$work/db/local" -mindepth 1 -type d -print -quit) ]]
    [[ -z $(find "$root" -mindepth 1 ! -type d -print -quit) ]]
}

install_copy "$current" "$new"
new_files
cp "$root/usr/share/$name/examples/Orbit.mdc" "$HOME/用户工程.mdc"
sha256sum "$HOME/用户工程.mdc" > "$work/checksum"
if [[ $smoke == yes ]]; then
    cli="$root/usr/bin/mdc"
    "$cli" --version
    "$cli" doctor --json
    "$cli" generate "$HOME/用户工程.mdc" -o "$HOME/新单曲.mdm" --json > "$work/report.json"
    "$cli" check "$HOME/新单曲.mdm" --deep --json > "$work/checked.json"
    sha256sum "$HOME/新单曲.mdm" >> "$work/checksum"
fi
remove_copy
install_copy "$previous" "$old"
prior=$root/usr/share/$name/examples/Orbit.mdc
if [[ -f "$prior" ]]; then
    cp "$prior" "$HOME/旧工程.mdc"
    sha256sum "$HOME/旧工程.mdc" >> "$work/checksum"
fi
install_copy "$current" "$new"
new_files
if [[ $smoke == yes && -f "$HOME/旧工程.mdc" ]]; then
    "$cli" check "$HOME/旧工程.mdc" --json > "$work/previous.json"
    echo '新版本可回读升级前保存的示例工程'
fi
install_copy "$previous" "$old"
remove_copy
sha256sum --check "$work/checksum"
printf '隔离 pacman 验证通过：全新安装、卸载、%s → %s → %s、移除后保留用户文件。\n' "$old" "$new" "$old"
