# CustomAlbums 兼容性说明

核对基线为 [MDMods/CustomAlbums 6db6c3f](https://github.com/MDMods/CustomAlbums/tree/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5)。没有复制游戏资源或嵌入模组。该基线的运行时还会按游戏内配置查找音符，文件能被解析只完成了兼容性验证的一部分。

| 上游文件 | 本工具采用的约束 |
| --- | --- |
| Albums/ArchiveAlbum.cs | .mdm 为 ZIP，根目录直接放 info.json、cover.png 和曲谱，名称区分大小写 |
| Data/AlbumInfo.cs、Utilities/Json.cs | name、author、levelDesigner、scene、bpm、difficulty1 至 difficulty3。BPM 与星级保存为字符串 |
| Data/Album.cs | 每个非零难度映射到对应的 map1.bms、map2.bms 或 map3.bms |
| Managers/AudioManager.cs | music.ogg 和 demo.ogg，统一使用 Vorbis。试听片段最长 20 秒 |
| BmsLoader.cs | 以 GENRE 指定场景，BPM 决定每小节秒数，PLAYER 设置初速 |
| Data/Bms.cs | 11 空中、12 地面、15 事件。01 小型、04 中型、0F 成对长按、0H 齿轮、10 音乐 |

## 时间与难度

导出时保留一个小节的入场时间。第 001 小节开头写入音乐事件 #00115:10。音符相对音乐起点的时间 t 按 round(t × BPM × 192 / 240) 量化，再按每小节 192 格拆分。120 BPM 下的理论舍入误差不超过 5.21 毫秒，另有音频分析和播放设备延迟。使用固定 BPM，以检测到的绝对时间放置事件。可选分段变速会在每四小节的边界评估局部强度自相关。通过阈值后写入 03 通道的十六进制整数 BPM。所有变速指令先于音符行写入，以配合上游按行计算时间。每段按对应速度重新计算网格，从上一段终点累计真实秒数。

默认星级 3、6、9 是建议值。桌面新媒体默认开启组合玩法。长按在相同轨道上成对出现。特殊音符与五种场景的组合仍需实机验证。困难及以上可启用长按，大师可启用地面齿轮。手动画笔允许在三档中插入特殊事件。暂未生成 Boss 或场景切换。

## 组合事件规则

依据同一上游提交的 Data/Bms.cs 中 BmsIds、GetNoteData 和 BmsLoader.cs 中 ProcessGeminis，添加以下子集。实际可用组合仍取决于游戏运行时的场景和音符数据。

| 事件 | 编码 | 本工具约束 |
| --- | --- | --- |
| 双押 | 0E | 同一时刻两轨各一个，禁止孤立端点 |
| 长按 | 0F | 同轨成对，允许另一轨出现单点，不能重叠第二段长按 |
| 连打 | 0G | 同轨成对，内部不加入其他事件 |
| 大型、上飘、下落 | 0A、02、03 | 单点 |
| 幽灵、爱心、音符 | 21、22、23 | 单点 |

内部按时间分组。只有双押允许两个同时间事件。裁剪跨界持续段时删除整对端点，保留区间内独立击打。导出后会在 BMS 网格上再次检查对象配对。

## 游戏验收

1. 在已有 Steam 版 Muse Dash 和符合[上游要求](https://github.com/MDMods/CustomAlbums#dependencies--requirements)的 DLC、MelonLoader、CustomAlbums 环境里，先确认已知可用的第三方谱能加载。Linux 使用现有 Proton 配置，确认模组已实际启动。
2. 先备份同名文件。将 Orbit.mdm 放在游戏安装目录下的 Custom_Albums，保持压缩状态。Linux 目录名和大小写必须一致。无需将包放入 Proton 的模拟 C 盘。
3. 打开 Custom Albums 分类。检查曲名、作者、封面、试听和三档难度。分别开局，确认进入音乐、上下轨可击打、结算正常。比较开头、中段和末尾的击打同步。
4. 若偏差恒定，记录设备并以 10 毫秒步长调整偏移。若逐渐漂移，检查音频采样率和音乐事件时间，保留原文件与转换参数。若条目缺失，优先检查模组日志、目录层次、大小写和难度映射。
5. 两平台用相同 SHA-256 的谱包，记录游戏版本、模组版本、平台、Proton 版本、场景、难度、结果和日志摘要。再单独测试 --special。避免把含私人路径或歌曲的日志直接上传。


## 回读与编辑

.mdm 回读面向本工具写出的 192 格双轨子集。读取后按 03 事件重建时间轴，按音符绝对时间重新量化。重新导出时试听片段和候选变速可能重新计算，不保证逐字节还原。源 .mdm 禁止原地覆盖。第三方的扩展通道、其他格数或不同媒体布局可能被拒绝。优先用 .mdc 继续编辑。

.mdc 版本 1 以 ZIP 保存 music.ogg、cover.png、project.json。JSON 包含 settings、events、charts，事件时间单位为秒。项目只读取固定名称成员，限制成员大小并检查字段类型、时间顺序、轨道和长按配对。
