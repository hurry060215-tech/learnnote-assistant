use std::collections::{HashMap, HashSet};
use std::{slice, str};

#[repr(C)]
pub struct Entry {
    ptr: *const u8,
    len: usize,
    start: f64,
    end: f64,
    timed: u8,
}

#[repr(C)]
pub struct Interval {
    lo: f64,
    hi: f64,
}

#[repr(C)]
pub struct Query {
    ptr: *const u8,
    len: usize,
    ranges: *const Interval,
    n: usize,
}

fn terms(text: &str) -> HashSet<String> {
    let mut words = HashSet::new();
    let mut ascii = String::new();
    let mut prev = None;
    for c in text.chars().chain(std::iter::once('\0')) {
        if c.is_ascii_alphanumeric() || c == '_' {
            ascii.push(c.to_ascii_lowercase());
        } else if ascii.len() >= 2 {
            words.insert(std::mem::take(&mut ascii));
        } else {
            ascii.clear();
        }
        if ('\u{4e00}'..='\u{9fff}').contains(&c) {
            if let Some(a) = prev {
                words.insert([a, c].iter().collect());
            }
            prev = Some(c);
        } else {
            prev = None;
        }
    }
    words.retain(|s| !matches!(s.as_str(), "本节" | "内容" | "视频" | "课程" | "这个" |
        "我们" | "他们" | "一个" | "可以" | "然后" | "the" | "and" | "that" | "this" | "with"));
    words
}

/// Measures only the ranking kernel. The Python harness retains Unicode NFC and claim-span semantics.
///
/// # Safety
/// The caller owns the UTF-8 bytes, input arrays and eight writable output slots per query.
/// All pointers must stay valid throughout this call, with the lengths supplied by the harness.
#[no_mangle]
pub unsafe extern "C" fn rank(
    evidence: *const Entry, count: usize, queries: *const Query, n: usize, output: *mut u32,
) {
    let evidence = slice::from_raw_parts(evidence, count);
    let queries = slice::from_raw_parts(queries, n);
    let output = slice::from_raw_parts_mut(output, n * 8);
    output.fill(u32::MAX);
    let query_words: Vec<_> = queries.iter().map(|q| {
        terms(str::from_utf8(slice::from_raw_parts(q.ptr, q.len)).expect("UTF-8 claim"))
    }).collect();
    let mut index: HashMap<String, Vec<usize>> = query_words.iter().flatten()
        .map(|w| (w.clone(), Vec::new())).collect();
    let mut lengths = Vec::with_capacity(count);
    for (i, e) in evidence.iter().enumerate() {
        let text = str::from_utf8(slice::from_raw_parts(e.ptr, e.len)).expect("UTF-8 evidence");
        lengths.push(text.chars().count());
        for w in terms(text) {
            if let Some(positions) = index.get_mut(&w) {
                positions.push(i);
            }
        }
    }
    for ((q, words), hits) in queries.iter().zip(&query_words).zip(output.chunks_exact_mut(8)) {
        let denominator = words.len().max(1) as f64;
        let ranges = slice::from_raw_parts(q.ranges, q.n);
        let mut shared = vec![0; count];
        for w in words {
            for &i in &index[w] {
                shared[i] += 1;
            }
        }
        let mut scores = Vec::new();
        for (i, e) in evidence.iter().enumerate() {
            let overlap = shared[i] as f64 / denominator;
            let range = e.timed != 0 && ranges.iter().any(|r| r.lo.max(e.start) <= r.hi.min(e.end));
            if range || (shared[i] >= 2 && overlap >= 0.18 && lengths[i] >= 8) {
                scores.push((if range { 2.0 + overlap } else { overlap }, i));
            }
        }
        scores.sort_unstable_by(|a, b| b.0.total_cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        for (out, (_, i)) in hits.iter_mut().zip(scores) {
            *out = i as u32;
        }
    }
}
