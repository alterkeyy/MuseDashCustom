# MuseDashCustom Studio

给《Muse Dash》做自制谱的离线编辑器。拖入一首歌，自动生成简单、困难、大师三档谱面。你可以跟着音乐敲出节奏，也可以在时间轴上拖动音符、画长按、改双押。

![Orbit 大师谱的空中轨和地面轨](docs/images/studio-06/editor.png)

## 安装

**Arch Linux** 可从 [AUR](https://aur.archlinux.org/packages/musedashcustom-bin) 安装。

```sh
yay -S musedashcustom-bin
musedash-studio
```

**其他 Linux x86-64 发行版** 从 [Releases](https://github.com/alterkeyy/MuseDashCustom/releases/latest) 下载 `linux-x64.tar.gz`，解压后运行 `./start.sh`。需要 GTK 3、WebKitGTK 4.1、GStreamer 和 FFmpeg。[依赖说明](docs/NATIVE.md#运行)

## 在游戏里玩

1. 拖入音频或视频，按空格试听。点波形跳到想改的地方。
2. 在「歌曲」里填写曲名和作者，勾选要导出的难度。在「制谱」里调整密度和玩法。
3. 点「导出 MDM」，把生成的 `.mdm` 原样放进游戏安装目录下的 `Custom_Albums` 文件夹。游戏需要安装 [CustomAlbums](https://github.com/MDMods/CustomAlbums)。

想留着以后接着改，点「保存工程」另存为 `.mdc`。多首歌可以打包成一个 `.mdp`。

[使用手册](docs/NATIVE.md) · [命令行](docs/NATIVE.md#命令行) · [源码构建](docs/NATIVE.md#源码构建) · [MIT 许可证](LICENSE)
