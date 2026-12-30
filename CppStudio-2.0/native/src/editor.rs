//! QTextCursor offsets count UTF-16 code units, not Unicode scalars.
use pyo3::prelude::*;
use std::collections::HashMap;

#[pyclass]
pub(crate) struct Brackets {
    pairs: HashMap<isize, isize>,
}
#[pymethods]
impl Brackets {
    #[new]
    fn new(text: &str) -> Self {
        let mut pairs = HashMap::new();
        let mut stacks: [Vec<isize>; 6] = Default::default();
        let mut offset = 0;
        let mut iter = text.chars().peekable();
        let mut line = false;
        let mut block = false;
        let mut quote = None;
        let mut escape = false;
        while let Some(ch) = iter.next() {
            let pos = offset;
            offset += ch.len_utf16() as isize;
            if ch == '\n' {
                line = false;
                stacks[4].clear();
                stacks[5].clear();
            }
            if line {
                continue;
            }
            if block {
                if ch == '*' && iter.next_if_eq(&'/').is_some() {
                    block = false;
                    offset += 1;
                }
                continue;
            }
            if let Some(delim) = quote {
                if escape {
                    escape = false;
                } else if ch == '\\' {
                    escape = true;
                } else if ch == delim {
                    quote = None;
                }
                continue;
            }
            if ch == '/' && iter.next_if_eq(&'/').is_some() {
                line = true;
                offset += 1;
                continue;
            }
            if ch == '/' && iter.next_if_eq(&'*').is_some() {
                block = true;
                offset += 1;
                continue;
            }
            if ch == '"' || ch == '\'' {
                quote = Some(ch);
                continue;
            }
            let (kind, open) = match ch {
                '(' => (0, true),
                ')' => (0, false),
                '[' => (1, true),
                ']' => (1, false),
                '{' => (2, true),
                '}' => (2, false),
                '<' => (3, true),
                '>' => (3, false),
                '“' => (4, true),
                '”' => (4, false),
                '‘' => (5, true),
                '’' => (5, false),
                _ => continue,
            };
            if open {
                stacks[kind].push(pos);
            } else if let Some(start) = stacks[kind].pop() {
                pairs.insert(start, pos);
                pairs.insert(pos, start);
            }
        }
        Self { pairs }
    }
    fn __contains__(&self, index: isize) -> bool {
        self.pairs.contains_key(&index)
    }
    fn __getitem__(&self, index: isize) -> PyResult<isize> {
        self.pairs
            .get(&index)
            .copied()
            .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err(index))
    }
}

fn matches(
    text: &str,
    needle: &str,
    case: bool,
    whole: bool,
    mut visit: impl FnMut(usize, usize) -> bool,
) {
    if needle.is_empty() {
        return;
    }
    let lower;
    let term;
    let (body, query) = if case {
        (text, needle)
    } else {
        lower = text.to_ascii_lowercase();
        term = needle.to_ascii_lowercase();
        (lower.as_str(), term.as_str())
    };
    let mut from = 0;
    while let Some(relative) = body[from..].find(query) {
        let start = from + relative;
        let end = start + query.len();
        if whole
            && (body[..start]
                .chars()
                .next_back()
                .is_some_and(char::is_alphanumeric)
                || body[end..]
                    .chars()
                    .next()
                    .is_some_and(char::is_alphanumeric))
        {
            from = start + body[start..].chars().next().unwrap().len_utf8();
            continue;
        }
        if !visit(start, end) {
            break;
        }
        from = end;
    }
}

#[pyclass]
pub(crate) struct SearchIndex {
    positions: Vec<usize>,
    width: usize,
}

#[pymethods]
impl SearchIndex {
    #[new]
    fn new(text: &str, needle: &str, case: bool, whole: bool) -> Self {
        let mut offset = 0;
        let mut last = 0;
        let mut positions = Vec::new();
        matches(text, needle, case, whole, |start, _| {
            offset += text[last..start].encode_utf16().count();
            last = start;
            positions.push(offset);
            true
        });
        Self {
            positions,
            width: needle.encode_utf16().count(),
        }
    }

    fn next_hit(&self, after: usize) -> Option<(usize, usize)> {
        let i = self.positions.partition_point(|&pos| pos < after);
        let &start = self.positions.get(i).or_else(|| self.positions.first())?;
        Some((start, start + self.width))
    }
}

#[pyfunction]
pub(crate) fn replace_all(
    text: &str,
    needle: &str,
    replacement: &str,
    case: bool,
    whole: bool,
) -> (String, usize) {
    let mut output = String::new();
    let mut last = 0;
    let mut count = 0;
    matches(text, needle, case, whole, |start, end| {
        output.push_str(&text[last..start]);
        output.push_str(replacement);
        last = end;
        count += 1;
        true
    });
    if count > 0 {
        output.push_str(&text[last..]);
    }
    (output, count)
}
