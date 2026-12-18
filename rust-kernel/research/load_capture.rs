//! Bounded host pipe from check_active_pte_qmp.py. This checks only the
//! inherited root's RX/R/RW LOADs, never a complete transition inventory.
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

fn inspect(mut input: impl Read) -> io::Result<Result<(), Reject>> {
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
    match inspect(io::stdin().lock()) {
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
