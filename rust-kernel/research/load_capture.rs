//! Bounded host pipe from check_active_pte_qmp.py. The optional stack
//! record covers only its inherited paths, never a complete transition inventory.
use super::{check_rows, Capture, Extent, Observation, Reject};
use std::io::{self, Read};
use std::process::ExitCode;

const LOADS: [&str; 3] = ["RX", "R", "RW"];

fn bytes<const N: usize>(input: &mut impl Read) -> io::Result<[u8; N]> {
    let mut buf = [0; N];
    input.read_exact(&mut buf)?;
    Ok(buf)
}

fn word(input: &mut impl Read) -> io::Result<u64> {
    Ok(u64::from_le_bytes(bytes(input)?))
}

fn identity(input: &mut impl Read) -> io::Result<Capture> {
    Ok(Capture {
        elf_sha256: bytes(input)?,
        boot: u128::from_le_bytes(bytes(input)?),
        sample: word(input)?,
        inherited_root: word(input)?,
    })
}

fn extent(input: &mut impl Read) -> io::Result<Extent> {
    let [index, count] = bytes(input)?;
    let invalid = || io::Error::from(io::ErrorKind::InvalidData);
    let role = *LOADS.get(usize::from(index)).ok_or_else(invalid)?;
    if !(1..=64).contains(&count) {
        return Err(invalid());
    }
    Ok(Extent {
        role,
        start: word(input)?,
        bytes: word(input)?,
        frames: (0..count).map(|_| word(input)).collect::<io::Result<_>>()?,
    })
}

// The collector checks PTE flags and the CPU's physical width. Here we
// compare physical roles across the whole window, including partial pages.
// The suffix contains a capture identity, entry RSP, HHDM offset and one
// ordered (PDPT, PD, PT, leaf) frame tuple per page. CR3 supplies the PML4.
fn stack_window(
    input: &mut impl Read,
    expected: Capture,
    loads: &[Extent],
) -> io::Result<Result<(), Reject>> {
    if identity(input)? != expected {
        return Ok(Err(Reject::Identity));
    }
    let entry = word(input)?;
    let offset = word(input)?;
    let Some(top) = entry.checked_add(8) else {
        return Ok(Err(Reject::Extent));
    };
    let Some(base) = top.checked_sub(65536) else {
        return Ok(Err(Reject::Extent));
    };
    if !top.is_multiple_of(16)
        || offset < 0xffff_8000_0000_0000
        || !offset.is_multiple_of(super::PAGE)
        || base < offset
    {
        return Ok(Err(Reject::Extent));
    }
    let first = (base - offset) / super::PAGE;
    let last = (top - 1 - offset) / super::PAGE;
    let in_stack = |frame: u64| (first..=last).contains(&(frame / super::PAGE));
    if in_stack(expected.inherited_root)
        || loads.iter().any(|e| e.frames.iter().copied().any(in_stack))
    {
        return Ok(Err(Reject::Backing));
    }
    // The fixed window bounds this loop to 16 or 17 records. A table
    // visited on one path may collide with a leaf on a different path.
    for page in first..=last {
        for _ in 0..3 {
            let table = word(input)?;
            if !super::frame_base(table) || in_stack(table) {
                return Ok(Err(Reject::Backing));
            }
        }
        let leaf = word(input)?;
        if !super::frame_base(leaf) || leaf / super::PAGE != page {
            return Ok(Err(Reject::Backing));
        }
    }
    Ok(Ok(()))
}

fn inspect(mut input: impl Read, stack: bool) -> io::Result<Result<(), Reject>> {
    let expected = identity(&mut input)?;
    let mut required = Vec::new();
    let mut rows = Vec::new();
    for _ in LOADS {
        required.push(extent(&mut input)?);
    }
    for _ in LOADS {
        let capture = identity(&mut input)?;
        rows.push(Observation {
            capture,
            root: capture.inherited_root,
            extent: extent(&mut input)?,
        });
    }
    if stack {
        if let Err(reason) = stack_window(&mut input, expected, &required)? {
            return Ok(Err(reason));
        }
    }
    if input.read(&mut [0])? != 0 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    Ok(check_rows(
        expected,
        &[expected.inherited_root],
        &LOADS,
        &required,
        &rows,
    ))
}

pub(super) fn run() -> ExitCode {
    let mut args = std::env::args_os().skip(1);
    let stack = match args.next() {
        None => false,
        Some(flag) if flag == "--bootstrap" && args.next().is_none() => true,
        _ => return ExitCode::FAILURE,
    };
    match inspect(io::stdin().lock(), stack) {
        Ok(Ok(())) => ExitCode::SUCCESS,
        Ok(Err(Reject::Identity)) => ExitCode::from(2),
        Ok(Err(reason)) => {
            eprintln!("LOAD mismatch: {reason:?}");
            ExitCode::from(3)
        }
        Err(error) => {
            eprintln!("Invalid LOAD stream: {error}");
            ExitCode::FAILURE
        }
    }
}
