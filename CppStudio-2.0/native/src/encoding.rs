use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::path::PathBuf;

// Generated from the build interpreter's strict CP936 codec, not GB18030.
const DECODE: &[u8; 65536] = include_bytes!(concat!(env!("OUT_DIR"), "/decode.bin"));
const ENCODE: &[u8; 131072] = include_bytes!(concat!(env!("OUT_DIR"), "/encode.bin"));

fn lookup(table: &[u8], index: usize) -> u16 {
    u16::from_le_bytes([table[index * 2], table[index * 2 + 1]])
}

fn gbk(pair: &[u8]) -> Option<char> {
    if pair.len() < 2 || pair[0] < 128 {
        return None;
    }
    let index = u16::from_be_bytes([pair[0], pair[1]]) as usize - 32768;
    let value = lookup(DECODE, index);
    if value == 0 {
        None
    } else {
        char::from_u32(value.into())
    }
}

fn plausible(c: char) -> bool {
    matches!(c as u32, 0x2000..=0x27bf | 0x3000..=0x303f | 0x3400..=0x4dbf |
        0x4e00..=0x9fff | 0xff00..=0xffef | 0x1f300..=0x1faff)
}

fn trusted(text: &str) -> bool {
    let mut balance = 0i64;
    for c in text.chars().filter(|c| !c.is_ascii()) {
        balance += if plausible(c) { 1 } else { -1 };
    }
    balance >= 0
}

#[pyfunction]
pub(crate) fn read_bytes(py: Python<'_>, path: PathBuf) -> PyResult<Bound<'_, PyBytes>> {
    let data = py.allow_threads(move || std::fs::read(path))?;
    Ok(PyBytes::new(py, &data))
}

#[pyfunction]
pub(crate) fn inspect_bytes(data: &[u8]) -> (usize, &'static str, bool, &'static str) {
    let skip = match data {
        [0xef, 0xbb, 0xbf, ..] => 3,
        [0xff, 0xfe, ..] | [0xfe, 0xff, ..] => 2,
        _ => 0,
    };
    let bytes = &data[skip..];
    let mut endings = 0;
    for (i, b) in bytes.iter().enumerate() {
        if *b == b'\n' {
            endings |= if i > 0 && bytes[i - 1] == b'\r' { 1 } else { 2 };
        }
    }
    let kind = if skip == 2 {
        "utf16"
    } else if bytes.is_ascii() {
        "ascii"
    } else {
        match std::str::from_utf8(bytes) {
            Ok(s) if skip == 3 || trusted(s) => "utf8",
            Ok(_) => "ambiguous",
            Err(_) => "invalid",
        }
    };
    (
        skip,
        ["NONE", "CRLF", "LF", "MIXED"][endings],
        bytes.is_empty() || bytes.ends_with(b"\n"),
        kind,
    )
}

const UTF: usize = 0;
const GB: usize = 1;
const UNKNOWN: usize = 2;
const ASCII: usize = 3;
const LABELS: [&str; 4] = ["utf-8", "gbk", "unknown", "ascii"];
type Segments = Vec<(&'static str, String)>;

fn append(out: &mut Segments, kind: usize, text: &str) {
    if let Some((label, body)) = out.last_mut() {
        if *label == LABELS[kind] {
            body.push_str(text);
            return;
        }
    }
    out.push((LABELS[kind], text.to_owned()));
}

// Keep only five score rows: a transition consumes at most four bytes.
// Each back pointer packs the old state, token kind and length into one byte.
fn split_chunk(bytes: &[u8], out: &mut Segments) {
    let n = bytes.len();
    let mut back = vec![[0u8; 3]; n + 1];
    let mut scores = [[f64::NEG_INFINITY; 3]; 5];
    scores[0][UNKNOWN] = 0.0;
    for (i, &b) in bytes.iter().enumerate() {
        let row = std::mem::replace(&mut scores[i % 5], [f64::NEG_INFINITY; 3]);
        let mut update = |size: usize, kind: usize, points: f64| {
            let next = &mut scores[(i + size) % 5];
            for (prev, base) in row.iter().enumerate() {
                let state = if kind == ASCII { prev } else { kind };
                let bonus = if kind == prev && kind < UNKNOWN {
                    0.4
                } else {
                    0.0
                };
                let value = base + points + bonus;
                if value > next[state] {
                    next[state] = value;
                    back[i + size][state] = ((size << 4) | (kind << 2) | prev) as u8;
                }
            }
        };
        if b.is_ascii() {
            update(1, ASCII, 0.0);
            continue;
        }
        let size = match b {
            0xc2..=0xdf => 2,
            0xe0..=0xef => 3,
            0xf0..=0xf4 => 4,
            _ => 0,
        };
        if size != 0 && i + size <= n {
            if let Ok(s) = std::str::from_utf8(&bytes[i..i + size]) {
                let extra = (size - 2) as f64;
                update(
                    size,
                    UTF,
                    if trusted(s) {
                        2.0 + 0.2 * extra
                    } else {
                        0.6 + 0.1 * extra
                    },
                );
            }
        }
        if let Some(c) = gbk(&bytes[i..]) {
            update(2, GB, if plausible(c) { 0.8 } else { 0.3 });
        }
        update(1, UNKNOWN, -3.0);
    }
    let mut state = UTF;
    for k in [GB, UNKNOWN] {
        if scores[n % 5][k] > scores[n % 5][state] {
            state = k;
        }
    }
    let mut pos = n;
    // Store the winning token at the start of its byte range after backtracking.
    let mut path = vec![0u8; n];
    while pos > 0 {
        let token = back[pos][state];
        pos -= (token >> 4) as usize;
        path[pos] = token;
        state = (token & 3) as usize;
    }
    while pos < n {
        let token = path[pos];
        let kind = ((token >> 2) & 3) as usize;
        let end = pos + (token >> 4) as usize;
        let mut buf = [0u8; 4];
        let text = match kind {
            GB => gbk(&bytes[pos..end]).unwrap().encode_utf8(&mut buf),
            UNKNOWN => "\u{fffd}",
            _ => std::str::from_utf8(&bytes[pos..end]).unwrap(),
        };
        append(out, kind, text);
        pos = end;
    }
}

#[pyfunction]
pub(crate) fn analyze_segments(mut data: &[u8]) -> Segments {
    let mut out = Vec::new();
    while !data.is_empty() {
        let mut end = data.len().min(16384);
        while end < data.len() && data[end] >= 0x40 {
            end += 1;
        }
        end = (end + 1).min(data.len());
        let chunk = &data[..end];
        data = &data[end..];
        match std::str::from_utf8(chunk) {
            Ok(text) if chunk.is_ascii() => append(&mut out, ASCII, text),
            Ok(text) if trusted(text) => append(&mut out, UTF, text),
            _ => split_chunk(chunk, &mut out),
        }
    }
    out
}

fn gbk_code(c: char) -> Option<u16> {
    let index = c as usize;
    if index < 128 {
        return Some(index as u16);
    }
    if index >= 65536 {
        return None;
    }
    let code = lookup(ENCODE, index);
    (code != 0).then_some(code)
}

#[pyfunction]
pub(crate) fn gbk_outside_report(text: &str) -> usize {
    text.chars().filter(|&c| gbk_code(c).is_none()).count()
}

#[pyfunction]
pub(crate) fn encode_body<'py>(
    py: Python<'py>,
    text: &str,
    codec: &str,
) -> Option<Bound<'py, PyBytes>> {
    if codec == "utf-8" {
        return Some(PyBytes::new(py, text.as_bytes()));
    }
    if codec != "gbk" {
        return None;
    }
    let mut result = Vec::with_capacity(text.len());
    for c in text.chars() {
        let code = gbk_code(c)?;
        if code < 128 {
            result.push(code as u8);
        } else {
            result.extend(code.to_be_bytes());
        }
    }
    Some(PyBytes::new(py, &result))
}

#[pyfunction]
pub(crate) fn decode_body(data: &[u8], codec: &str) -> Option<String> {
    if codec == "utf-8" {
        return std::str::from_utf8(data).ok().map(str::to_owned);
    }
    if codec != "gbk" {
        return None;
    }
    let mut result = String::with_capacity(data.len());
    let mut pos = 0;
    while pos < data.len() {
        if data[pos].is_ascii() {
            result.push(data[pos] as char);
            pos += 1;
        } else {
            result.push(gbk(&data[pos..])?);
            pos += 2;
        }
    }
    Some(result)
}
