//! CPU-only text operations. The caller owns both buffers and keeps the original strings.

use std::borrow::Cow;
use std::collections::HashMap;
use std::io::Write;
use std::{panic, slice, str};

// Python str.isspace() also recognizes the four ASCII information separators.
fn space(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}

// How many characters away a bracket still encloses the end of a sentence.
const NEAR: usize = 300;

fn cased(c: char) -> bool {
    c.is_lowercase() || c.is_uppercase()
}

fn bracket(mut near: impl Iterator<Item = char>) -> Option<char> {
    near.find(|c| matches!(c, '(' | ')'))
}

// Whether a sentence ends with the mark before text[end..]. It does not after an
// abbreviation, an initial or inside brackets. compact.py has the same rules.
fn ends(text: &str, mark: char, end: usize) -> bool {
    let next = text[end..].trim_start_matches(space);
    if next.is_empty() {
        return true;
    }
    if next.starts_with(char::is_lowercase) {
        return false;
    }
    let before = &text[..end - mark.len_utf8()];
    let mut last = before.chars().rev();
    if mark == '.' && last.next().is_some_and(cased) && !last.next().is_some_and(cased) {
        return false;
    }
    bracket(before.chars().rev().take(NEAR)) != Some('(')
        || bracket(next.chars().take(NEAR)) != Some(')')
}

// The first 600 characters contain either a sentence break or a candidate wrap.
// Return a byte offset on a character boundary, even for non-BMP characters.
fn cut(text: &str, start: usize) -> usize {
    let mut last_space = None;
    for (i, (pos, ch)) in text[start..].char_indices().enumerate() {
        let pos = start + pos;
        if i == 600 {
            return last_space.unwrap_or(pos);
        }
        if ch == ' ' && i >= 240 {
            last_space = Some(pos);
        }
        if matches!(ch, '.' | '!' | '?' | '。' | '！' | '？') {
            let end = pos + ch.len_utf8();
            if text[end..].starts_with(space) && ends(text, ch, end) {
                return end;
            }
        }
    }
    text.len()
}

fn segments(text: &str, mut output: &mut [u8]) -> Option<usize> {
    if text.contains('\0') {
        return None;
    }
    let capacity = output.len();
    let mut start = 0;
    while start < text.len() {
        let end = cut(text, start);
        output.write_all(&text.as_bytes()[start..end]).ok()?;
        start = text.len() - text[end..].trim_start_matches(space).len();
        if start < text.len() {
            output.write_all(&[0]).ok()?;
        }
    }
    Some(capacity - output.len())
}

// Keep the usual, already normalized paragraph borrowed from the input buffer.
fn key(text: &str) -> Cow<'_, str> {
    let text = text.trim_matches(space);
    let mut spaced = false;
    for ch in text.chars() {
        if space(ch) && (spaced || ch != ' ') {
            let mut normalized = String::with_capacity(text.len());
            for word in text.split(space).filter(|s| !s.is_empty()) {
                if !normalized.is_empty() {
                    normalized.push(' ');
                }
                normalized.push_str(word);
            }
            return Cow::Owned(normalized);
        }
        spaced = ch == ' ';
    }
    Cow::Borrowed(text)
}

// One byte per input row, current rows first. Only unmatched, non-empty rows survive.
fn changes(text: &str, output: &mut [u8], current: usize) -> Option<usize> {
    if current > output.len() {
        return None;
    }
    let (added, removed) = output.split_at_mut(current);
    let mut rows = text.split('\0');
    let mut positions = HashMap::<_, Vec<usize>>::new();
    // Match the first occurrence of each key first. Different whitespace in later
    // duplicates must be retained exactly as supplied by the original document.
    for i in (0..removed.len()).rev() {
        let k = key(rows.next_back()?);
        if !k.is_empty() {
            positions.entry(k).or_default().push(i);
            removed[i] = 1;
        }
    }
    for flag in added {
        let k = key(rows.next()?);
        if !k.is_empty() {
            if let Some(i) = positions.get_mut(&k).and_then(Vec::pop) {
                removed[i] = 0;
            } else {
                *flag = 1;
            }
        }
    }
    rows.next().is_none().then_some(output.len())
}

// The only pointer conversion in the library. Never give the caller a Rust allocation.
unsafe fn run(
    input: *const u8,
    len: usize,
    output: *mut u8,
    capacity: usize,
    operation: impl FnOnce(&str, &mut [u8]) -> Option<usize> + panic::UnwindSafe,
) -> isize {
    if input.is_null() || output.is_null() || len.max(capacity) > isize::MAX as usize {
        return -1;
    }
    panic::catch_unwind(|| {
        // SAFETY: The caller supplies disjoint, live buffers for the duration of this call.
        let bytes = unsafe { slice::from_raw_parts(input, len) };
        let out = unsafe { slice::from_raw_parts_mut(output, capacity) };
        operation(str::from_utf8(bytes).ok()?, out)
    })
    .ok()
    .flatten()
    .map_or(-1, |n| n as isize)
}

/// # Safety
/// The input must be readable for len bytes and the separate output writable for capacity
/// initialized bytes. Both buffers must remain valid and unmodified by other threads.
#[no_mangle]
pub unsafe extern "C" fn eye_segments_v1(
    input: *const u8,
    len: usize,
    output: *mut u8,
    capacity: usize,
) -> isize {
    unsafe { run(input, len, output, capacity, segments) }
}

/// # Safety
/// Same buffer contract as eye_segments_v1, with one zeroed output byte per row.
#[no_mangle]
pub unsafe extern "C" fn eye_changes_v1(
    input: *const u8,
    len: usize,
    output: *mut u8,
    count: usize,
    current: usize,
) -> isize {
    unsafe { run(input, len, output, count, |s, out| changes(s, out, current)) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn split_at_character_boundaries() {
        let text = format!("{}😀。 \t終！\u{1c}Next", "я".repeat(600));
        let mut buf = vec![0; text.len() + 2];
        let n = segments(&text, &mut buf).unwrap();
        let expected = format!("{}\0😀。\0終！\0Next", "я".repeat(600));
        assert_eq!(&buf[..n], expected.as_bytes());
    }

    #[test]
    fn keep_abbreviations_initials_and_brackets_whole() {
        let mut buf = vec![0; 200];
        for (text, expected) in [
            ("It ends. Next", "It ends.\0Next"),
            ("А. С. Пушкин. Поэт", "А. С. Пушкин.\0Поэт"),
            (
                "Свет (от др.-греч. φῶς) есть. Да",
                "Свет (от др.-греч. φῶς) есть.\0Да",
            ),
            ("X (нем. Wort. Zwei) is. Y", "X (нем. Wort. Zwei) is.\0Y"),
            ("a) One. b) Two. C) Three", "a) One. b) Two.\0C) Three"),
        ] {
            let n = segments(text, &mut buf).unwrap();
            assert_eq!(str::from_utf8(&buf[..n]).unwrap(), expected);
        }
    }

    #[test]
    fn match_earliest_duplicate_and_skip_empty_rows() {
        let mut mask = [0; 6];
        let rows = "A  b\0A b\0 \0A\u{a0}b\0old\0\t";
        assert_eq!(changes(rows, &mut mask, 3), Some(6));
        assert_eq!(mask, [0, 1, 0, 0, 1, 0]);
    }

    #[test]
    fn reject_mismatched_buffer_sizes_and_invalid_text() {
        let mut out = [0; 2];
        assert_eq!(segments("over", &mut out), None);
        assert_eq!(segments("a\0b", &mut out), None);
        assert_eq!(changes("a\0b\0c", &mut out, 1), None);
        assert_eq!(changes("a", &mut out, 1), None);
        assert_eq!(changes("", &mut out, 3), None);
        let invalid = [0xff];
        let result = unsafe {
            eye_segments_v1(invalid.as_ptr(), invalid.len(), out.as_mut_ptr(), out.len())
        };
        assert_eq!(result, -1);
    }
}
