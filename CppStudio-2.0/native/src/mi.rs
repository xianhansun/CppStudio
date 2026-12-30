//! Parse the subset of GDB/MI2 used by the single-file debugger.
//! Delimiters inside C strings are data, not tuple boundaries.
use pyo3::prelude::*;
use std::collections::HashMap;

type Fields = Vec<(String, String)>;

fn quoted(bytes: &[u8], i: &mut usize) -> Option<String> {
    *i += 1;
    let mut text = Vec::new();
    while *i < bytes.len() {
        let b = bytes[*i];
        *i += 1;
        if b == b'"' {
            return Some(String::from_utf8(text).unwrap_or_else(|err| {
                crate::encoding::decode_body(err.as_bytes(), "gbk")
                    .unwrap_or_else(|| String::from_utf8_lossy(err.as_bytes()).into_owned())
            }));
        }
        if b != b'\\' {
            text.push(b);
            continue;
        }
        let esc = *bytes.get(*i)?;
        *i += 1;
        if matches!(esc, b'0'..=b'7') {
            let mut value = u16::from(esc - b'0');
            for _ in 0..2 {
                match bytes.get(*i) {
                    Some(d @ b'0'..=b'7') => {
                        value = value * 8 + u16::from(*d - b'0');
                        *i += 1;
                    }
                    _ => break,
                }
            }
            text.push(u8::try_from(value).ok()?);
        } else {
            text.push(match esc {
                b'n' => b'\n',
                b't' => b'\t',
                b'r' => b'\r',
                b'b' => 8,
                b'f' => 12,
                _ => esc,
            });
        }
    }
    None
}

fn fields(data: &[u8]) -> Fields {
    let mut i = 0;
    let mut result = Vec::new();
    while i < data.len() {
        if data[i] == b'"' {
            if let Some(value) = quoted(data, &mut i) {
                result.push(("text".into(), value));
            }
            continue;
        }
        if !data[i].is_ascii_alphabetic() {
            i += 1;
            continue;
        }
        let start = i;
        while i < data.len() && (data[i].is_ascii_alphanumeric() || matches!(data[i], b'-' | b'_'))
        {
            i += 1;
        }
        if data.get(i) != Some(&b'=') {
            continue;
        }
        let key = String::from_utf8_lossy(&data[start..i]).into_owned();
        i += 1;
        if data.get(i) == Some(&b'"') {
            if let Some(value) = quoted(data, &mut i) {
                result.push((key, value));
            }
        } else if data.get(i) == Some(&b'[') {
            result.push((key, String::new()));
        }
    }
    result
}

#[pyclass]
#[derive(Default)]
pub(crate) struct MiSession {
    serial: u64,
    // requested line and whether a line-only retry is permitted
    pending: HashMap<u64, (u32, bool)>,
}

#[pymethods]
impl MiSession {
    #[new]
    fn new() -> Self {
        Self::default()
    }

    fn insert(&mut self, path: &str, line: u32) -> String {
        self.serial += 1;
        self.pending.insert(self.serial, (line, !path.is_empty()));
        if path.is_empty() {
            format!("{}-break-insert {}", self.serial, line)
        } else {
            format!("{}-break-insert \"{}:{}\"", self.serial, path, line)
        }
    }

    fn parse(&mut self, ln: &[u8]) -> (String, Fields, Option<(u32, bool)>) {
        let digits = ln.iter().take_while(|b| b.is_ascii_digit()).count();
        let body = &ln[digits..];
        let end = body
            .iter()
            .position(|&b| b == b',' || b == b'"')
            .unwrap_or(body.len());
        let tag = String::from_utf8_lossy(&body[..end]).into_owned();
        let request = if tag == "^done" || tag == "^error" {
            std::str::from_utf8(&ln[..digits])
                .ok()
                .and_then(|s| s.parse::<u64>().ok())
                .and_then(|id| self.pending.remove(&id))
        } else {
            None
        };
        (tag, fields(&body[end..]), request)
    }
}
