use crate::model::*;
use anyhow::{ensure, Context, Result};
use std::collections::BTreeMap;
use std::fmt::Write;

/// Match CustomAlbums' single-precision bar accumulator, including measure 000.
pub struct Clock {
    bars: Vec<f32>,
    length: Vec<f32>,
}
pub const MAX_BARS: usize = 999;
const SLOTS: usize = 192;
const LIMIT: usize = MAX_BARS * SLOTS;
fn step(seconds: f32) -> f32 {
    (seconds / 1e-6_f32).round_ties_even() * 1e-6_f32
}
impl Clock {
    pub fn new(grid: &Grid) -> Result<Self> {
        grid.validate()?;
        let mut bpm = grid.bpm as f32;
        let mut changes = grid.changes.iter().peekable();
        let mut bars = Vec::with_capacity(MAX_BARS + 2);
        let mut length = Vec::with_capacity(MAX_BARS + 2);
        let mut total = 0f32;
        for bar in 0..=(MAX_BARS + 1) as u16 {
            if changes.peek().is_some_and(|pair| pair.0 == bar) {
                bpm = changes.next().unwrap().1 as f32;
            }
            let len = 60f32 / bpm * 4f32;
            total += step(len);
            bars.push(total);
            length.push(len);
        }
        Ok(Self { bars, length })
    }
    fn time(&self, slot: usize) -> f64 {
        let bar = slot / SLOTS;
        let whole = (bar + 1) as f32;
        let fraction = (whole + (slot % SLOTS) as f32 / SLOTS as f32) - whole;
        (self.bars[bar] + step(fraction * self.length[bar + 1])) as f64 - self.bars[0] as f64
    }
    /// Exactly halfway between two slots the reader selects the earlier one.
    /// This includes the boundary between bars 999 and 1000.
    pub(crate) fn latest_time(&self) -> f64 {
        (self.time(LIMIT - 1) + self.time(LIMIT)) * 0.5
    }
    pub(crate) fn bar_at(&self, t: f64) -> Result<usize> {
        Ok(1 + self.nearest(t)? / SLOTS)
    }
    fn nearest(&self, t: f64) -> Result<usize> {
        ensure!(
            t >= 0. && t < self.time(LIMIT),
            "音符超出 999 小节，请裁剪或降低 BPM"
        );
        let mut lo = 0;
        let mut hi = LIMIT;
        while hi - lo > 1 {
            let m = (hi + lo) / 2;
            if self.time(m) <= t {
                lo = m
            } else {
                hi = m
            }
        }
        let slot = if self.time(hi) - t < t - self.time(lo) {
            hi
        } else {
            lo
        };
        ensure!(slot < LIMIT, "音符超出 999 小节");
        Ok(slot)
    }
}
pub fn clean(text: &str) -> String {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .chars()
        .take(150)
        .collect()
}
pub fn encode(cfg: &Settings, level: u8, grid: &Grid, notes: &[Note]) -> Result<String> {
    encode_chart(cfg, level, grid, &Clock::new(grid)?, notes.to_vec()).map(|(sheet, _)| sheet)
}

/// Quantize the cropped copy once. The preview must use the very same
/// single-precision clock as a reader of the serialized rows.
pub(crate) fn encode_chart(
    cfg: &Settings,
    level: u8,
    grid: &Grid,
    clock: &Clock,
    mut notes: Chart,
) -> Result<(String, Chart)> {
    ensure!(
        (1..=3).contains(&level) && !notes.is_empty(),
        "难度 {level} 没有可导出的音符"
    );
    let mut text=format!("#PLAYER 1\n#GENRE {}\n#TITLE {}\n#ARTIST {}\n#LEVELDESIGN {}\n#BPM {}\n#PLAYLEVEL {}\n#00115:10\n",cfg.scene,clean(&cfg.title),clean(&cfg.author),clean(&cfg.designer),grid.bpm,cfg.stars[level as usize-1]);
    for (bar, speed) in &grid.changes {
        writeln!(text, "#{bar:03}03:{speed:02X}")?;
    }
    let mut rows = BTreeMap::new();
    let mut slots = Vec::with_capacity(notes.len());
    for n in &mut notes {
        let slot = clock.nearest(n.0)?;
        slots.push(slot);
        n.0 = clock.time(slot);
    }
    groups(&notes)?;
    for (slot, Note(_, l, c)) in slots.into_iter().zip(&notes) {
        let index = slot % SLOTS * 2;
        let row = rows.entry((1 + slot / SLOTS, *l)).or_insert([b'0'; 384]);
        row[index..index + 2].copy_from_slice(c.as_bytes());
    }
    for ((bar, lane), row) in rows {
        writeln!(text, "#{bar:03}{lane}:{}", std::str::from_utf8(&row)?)?;
    }
    Ok((text, notes))
}

pub fn decode(bytes: &[u8], cfg: &Settings, level: u8) -> Result<(Chart, Grid)> {
    ensure!((1..=3).contains(&level), "难度无效");
    let mut grid = Grid::fixed(cfg.bpm);
    let mut headers = BTreeMap::new();
    let mut raw = vec![];
    let mut music = false;
    for s in std::str::from_utf8(bytes)?
        .trim_start_matches('\u{FEFF}')
        .lines()
        .map(str::trim)
    {
        if s.is_empty() || s.starts_with([';', '*']) || s.starts_with("#WAV") {
            continue;
        }
        if s == "#00115:10" {
            ensure!(!music, "重复音乐事件");
            music = true;
            continue;
        }
        if let Some((key, value)) = s.split_once(' ') {
            ensure!(
                matches!(
                    key,
                    "#PLAYER"
                        | "#TITLE"
                        | "#ARTIST"
                        | "#LEVELDESIGN"
                        | "#GENRE"
                        | "#BPM"
                        | "#PLAYLEVEL"
                ) && headers.insert(key, value).is_none(),
                "未知或重复的谱面头"
            );
            continue;
        }
        ensure!(
            s.is_ascii() && s.starts_with('#') && s.len() > 6 && s.as_bytes()[6] == b':',
            "不支持的 BMS 行"
        );
        let bar = s[1..4].parse::<u16>()?;
        ensure!((1..=999).contains(&bar), "小节号错误");
        let payload = &s[7..];
        match &s[4..6] {
            "03" => {
                ensure!(payload.len() == 2 && raw.is_empty(), "不支持的变速格式");
                grid.changes.push((bar, u16::from_str_radix(payload, 16)?));
            }
            "11" | "12" => {
                ensure!(payload.len() == 384, "仅支持 Studio 的 192 格谱面");
                let lane = s[4..6].parse()?;
                for k in 0..192 {
                    let c = &payload[k * 2..k * 2 + 2];
                    if c != "00" {
                        ensure!(raw.len() < 32766, "音符过多");
                        raw.push(((bar as usize - 1) * SLOTS + k, lane, c.to_owned()));
                    }
                }
            }
            _ => anyhow::bail!("含不支持的 BMS 通道"),
        }
    }
    ensure!(
        music
            && !raw.is_empty()
            && headers.get("#GENRE") == Some(&cfg.scene.as_str())
            && headers.get("#PLAYER") == Some(&"1"),
        "缺少音乐事件或场景不一致"
    );
    ensure!(
        headers.get("#BPM").context("缺少 BPM")?.parse::<f64>()? == cfg.bpm,
        "BPM 不一致"
    );
    ensure!(
        headers
            .get("#PLAYLEVEL")
            .context("缺少星级")?
            .parse::<u8>()?
            == cfg.stars[level as usize - 1],
        "星级不一致"
    );
    let clock = Clock::new(&grid)?;
    raw.sort_unstable();
    let notes: Chart = raw
        .into_iter()
        .map(|(i, l, c)| Note(clock.time(i), l, c))
        .collect();
    groups(&notes)?;
    Ok((notes, grid))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn every_slot_roundtrips() {
        let clock = Clock::new(&Grid {
            bpm: 191.4,
            origin: 0.,
            changes: vec![(5, 150), (35, 83), (888, 211)],
        })
        .unwrap();
        for slot in 0..999 * SLOTS {
            assert_eq!(clock.nearest(clock.time(slot)).unwrap(), slot);
        }
        assert!(clock.nearest(clock.time(999 * SLOTS)).is_err());
    }
    #[test]
    fn capacity_is_the_nearest_slot_boundary_at_all_supported_tempos() {
        for grid in [
            Grid::fixed(120.),
            Grid::fixed(180.),
            Grid::fixed(240.),
            Grid::fixed(300.),
            Grid {
                bpm: 191.4,
                origin: 1.5,
                changes: vec![(3, 122), (940, 250), (999, 241)],
            },
        ] {
            let clock = Clock::new(&grid).unwrap();
            let final_slot = 999 * SLOTS - 1;
            let last = clock.time(final_slot);
            let next = clock.time(final_slot + 1);
            let midpoint = clock.latest_time();
            assert!(last < midpoint && midpoint < next);
            assert_eq!(clock.bar_at(last).unwrap(), 999);
            assert_eq!(clock.nearest(midpoint).unwrap(), final_slot);
            assert!(clock.nearest(midpoint + 1e-8).is_err());
            assert!(clock.nearest(next).is_err());
        }
    }

    #[test]
    fn malformed_sheets_do_not_panic() {
        for row in ["", "😄", "00000", "##00013:", "＃00111:XX", "#-0111:ab"] {
            assert!(decode(row.as_bytes(), &Settings::default(), 1).is_err());
        }
    }
}
