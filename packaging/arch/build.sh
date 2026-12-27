#!/usr/bin/env bash
# 从仓库根运行。输入必须是已用 verify_native.py 核验过的可信 Linux x64 tar.gz。
# 仅用于二进制重打包。BUILDINFO 只列打包工具和直接运行依赖，并非洁净 chroot 清单。
set -euo pipefail
unset GIT_DIR GIT_WORK_TREE
export PATH=/usr/bin LC_ALL=C
die() { printf '%s\n' "$*" >&2; exit 1; }
(( EUID != 0 && $# == 2 )) || die "请以普通用户运行 bash $0 /绝对路径/已验证版本.tar.gz /绝对路径/新输出目录"
[[ $1 == /* && -f $1 && $2 == /* && ! -e $2 && ! -L $2 ]] || die '输入须为绝对路径的文件，输出须为尚不存在的绝对路径'
archive=$(realpath -e -- "$1")
out=$2
[[ -d $(dirname -- "$out") ]] || die '输出父目录不存在'
[[ -x packaging/arch/prepare.sh && -f LICENSE ]] || die '请从项目根目录运行'
[[ ${archive##*/} =~ ^MuseDashCustom-([0-9]+\.[0-9]+\.[0-9]+)-linux-x64\.tar\.gz$ ]] || die '仅接受正式版 linux-x64 文件名'
version=${BASH_REMATCH[1]}
work=$(mktemp -d /tmp/mdc-pack.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work"/{home,tmp,src,build,pkg}
# 保持空白环境，不载入个人 packager、签名、路径、构建参数或下载配置。
clean=(env -i PATH=/usr/bin HOME="$work/home" TMPDIR="$work/tmp" LC_ALL=C
       PACKAGER='Unknown Packager' SRCDEST="$work/src" BUILDDIR="$work/build"
       PKGDEST="$work/pkg" PKGEXT=.pkg.tar.zst BUILDTOOL=makepkg-mdc-minimal-metadata)
cp -- "$archive" "$work/src/"
archive="$work/src/${archive##*/}"
"${clean[@]}" bash packaging/arch/prepare.sh "$archive" "$work/recipe"
cd "$work/recipe"
# 直接使用本地已校验归档。即使配方源地址拼错也不进行网络下载。
grep -Fxq $'\tsource = https://github.com/alterkeyy/MuseDashCustom/releases/download/v'"$version/${archive##*/}" .SRCINFO || die '源地址与本地文件不对应'
cat > "$work/makepkg.conf" <<'CONF'
source /etc/makepkg.conf
DLAGENTS=('https::/usr/bin/false')
CONF
# 只收窄 makepkg 写 BUILDINFO 的无参数 -Qi，-T 检查等仍使用实际 pacman。
{
    printf '%s\n' bash coreutils fakeroot file findutils gawk grep gzip libarchive pacman sed zstd
    awk '$1 == "depends" { print $3 }' .SRCINFO
} | sort -u > "$work/allowed"
cat > "$work/metadata-pacman" <<'PM'
#!/usr/bin/bash
set -eu
if [[ $# == 1 && $1 == -Qi ]]; then
    mapfile -t allowed < "${0%/*}/allowed"
    (( ${#allowed[@]} >= 12 ))
    exec /usr/bin/pacman -Qi -- "${allowed[@]}"
fi
exec /usr/bin/pacman "$@"
PM
chmod 700 "$work/metadata-pacman"
"${clean[@]}" PACMAN="$work/metadata-pacman" makepkg --config "$work/makepkg.conf" --nosign --noconfirm
package="$work/pkg/musedashcustom-bin-$version-1-x86_64.pkg.tar.zst"
[[ -s $package ]] || die '缺少目标包'
# 再次用真实 pacman 查询并逐行比较。makepkg 行为改变时拒绝交付，而非静默泄露。
mapfile -t allowed < "$work/allowed"
pacman -Qi -- "${allowed[@]}" | awk -F': ' '
    /^Name / {name=$2}
    /^Version / {version=$2}
    /^Architecture / {print name "-" version "-" $2}
' | sort > "$work/expected"
bsdtar -xOf "$package" .BUILDINFO > "$work/info"
bsdtar -xOf "$package" .PKGINFO > "$work/meta"
awk -F' = ' '$1=="installed" { print $2 }' "$work/info" | sort | cmp -s "$work/expected" - || die 'BUILDINFO 软件包元数据与允许清单不匹配'
for key in "builddir = $work/build" "startdir = $work/recipe" "buildtool = makepkg-mdc-minimal-metadata"; do
    grep -Fxq "$key" "$work/info" || die '检测到非预期构建元数据'
done
for file in "$work/info" "$work/meta"; do
    grep -Fxq 'packager = Unknown Packager' "$file" || die '打包者字段异常'
    if grep -Eq '/(home|Users|root)/|file://|[[:alpha:]]:\\' "$file"; then die '发现个人目录'; fi
done
mkdir -- "$out"
install -m644 -t "$out" PKGBUILD .SRCINFO LICENSE "$package"
printf '已核对 BUILDINFO，只列出 %d 项工具和直接依赖。\n' "${#allowed[@]}"
sha256sum -- "$out/${package##*/}"
