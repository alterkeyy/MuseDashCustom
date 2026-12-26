//! Non-authoritative sample-count hint for the one-Vorbis-stream files the
//! studio writes. No validation or timing decision relies on this estimate.
//! See RFC 3533 section 6 and the Vorbis I specification, section 4.2 and A.2.
use crate::dsp::RATE;
use std::{
    fs::File,
    io::{Read, Seek, SeekFrom},
    path::Path,
};

const HEADER: usize = 27;
const MAX_PAGE: usize = HEADER + 255 + 255 * 255;

pub(super) fn sample_hint(path: &Path) -> Option<usize> {
    let mut f = File::open(path).ok()?;
    let size = f.metadata().ok()?.len();
    read_hint(&mut f, size)
}

fn read_hint(f: &mut (impl Read + Seek), size: u64) -> Option<usize> {
    let mut first = [0u8; HEADER];
    f.read_exact(&mut first).ok()?;
    if &first[..5] != b"OggS\0" || first[5] & 2 == 0 || first[26] == 0 {
        return None;
    }
    f.seek(SeekFrom::Current(i64::from(first[26]))).ok()?;
    let mut id = [0u8; 16];
    f.read_exact(&mut id).ok()?;
    if &id[..11] != b"\x01vorbis\0\0\0\0" || id[11] == 0 {
        return None;
    }
    let rate = u64::from(u32::from_le_bytes(id[12..16].try_into().ok()?));
    if rate == 0 {
        return None;
    }

    let len = size.min(MAX_PAGE as u64) as usize;
    let mut tail = vec![0; len];
    f.seek(SeekFrom::End(-(len as i64))).ok()?;
    f.read_exact(&mut tail).ok()?;
    let start = tail.windows(5).rposition(|tag| tag == b"OggS\0")?;
    let last = &tail[start..];
    if last.len() < HEADER || last[5] & 4 == 0 || first[14..18] != last[14..18] {
        return None;
    }
    let body = HEADER + usize::from(last[26]);
    let bytes: usize = last
        .get(HEADER..body)?
        .iter()
        .map(|n| usize::from(*n))
        .sum();
    if body + bytes != last.len() {
        return None;
    }
    let granule = u64::from_le_bytes(last[6..14].try_into().ok()?);
    let count =
        usize::try_from(granule.checked_mul(RATE as u64)?.checked_add(rate / 2)? / rate).ok()?;
    (3 * RATE..=1200 * RATE).contains(&count).then_some(count)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;
    #[test]
    fn bad_hints_cannot_control_allocation_or_extend_a_project() {
        let mut first = vec![0u8; 28 + 16];
        first[..6].copy_from_slice(b"OggS\0\x02");
        first[26] = 1;
        first[27] = 16;
        first[28..35].copy_from_slice(b"\x01vorbis");
        first[39] = 2;
        first[40..44].copy_from_slice(&44100u32.to_le_bytes());
        let mut page = vec![0u8; 28 + 1];
        page[..6].copy_from_slice(b"OggS\0\x04");
        page[6..14].copy_from_slice(&(44100u64 * 6).to_le_bytes());
        page[26] = 1;
        page[27] = 1;
        let probe = |head: &[u8], tail: &[u8]| {
            let bytes = [head, tail].concat();
            let length = bytes.len() as u64;
            read_hint(&mut Cursor::new(bytes), length)
        };
        assert_eq!(probe(&first, &page), Some(6 * RATE));
        for last in 0..page.len() {
            assert_eq!(probe(&first, &page[..last]), None);
        }
        for index in [0, 5, 14, 26, 27] {
            let mut bad = page.clone();
            bad[index] ^= 0xff;
            assert_eq!(probe(&first, &bad), None);
        }
        page[6..14].copy_from_slice(&u64::MAX.to_le_bytes());
        assert_eq!(probe(&first, &page), None);
    }
}
