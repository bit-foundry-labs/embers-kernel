//! Standalone design prototype; not production Embers code.
//! ```compile_fail
//! use ledger_prototype::FrameLedger;
//! let _ = FrameLedger::<8> { start: 0 };
//! ```
//! ```compile_fail
//! use ledger_prototype::BootPoolPermit;
//! let _ = BootPoolPermit { _private: () };
//! ```
//! ```compile_fail
//! use ledger_prototype::{Authority, BootPoolPermit};
//! let p = BootPoolPermit::issue().unwrap();
//! let _ = Authority::<2>::new(p, 4096, 65536);
//! let _ = Authority::<2>::new(p, 4096, 65536);
//! ```
use std::sync::atomic::{AtomicBool, Ordering};
static ISSUED: AtomicBool = AtomicBool::new(false);
pub struct BootPoolPermit { _private: () }
impl BootPoolPermit {
    pub fn issue() -> Result<Self, Error> {
        ISSUED.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .map(|_| Self { _private: () }).map_err(|_| Error::AlreadyIssued)
    }
}
const PAGE: u64 = 4096;
const MAX: usize = 64;
#[derive(Debug, PartialEq, Eq)]
pub enum Error { Invalid, Exhausted, RegistryFull, AlreadyIssued }
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Range { start: u64, end: u64 }
#[derive(Debug, PartialEq, Eq)]
pub struct Authority<const N: usize> { next: u64, end: u64, registry: [Option<Range>; N], used: usize }
#[derive(Debug)]
pub struct FrameLedger<const L: usize> { start: u64 }
impl<const L: usize> FrameLedger<L> {
    pub fn address(&self, index: usize) -> Option<u64> {
        if index < L { Some(self.start + index as u64 * PAGE) } else { None }
    }
}
impl<const N: usize> Authority<N> {
    pub fn new(_permit: BootPoolPermit, start: u64, end: u64) -> Result<Self, Error> {
        Self::initialize(start, end)
    }
    fn initialize(start: u64, end: u64) -> Result<Self, Error> {
        if start % PAGE != 0 || end % PAGE != 0 || start > end { return Err(Error::Invalid); }
        let mut a = Self { next: start, end, registry: [None; N], used: 0 };
        let _boot = a.reserve_ledger::<2>()?;
        Ok(a)
    }
    pub fn reserve_ledger<const L: usize>(&mut self) -> Result<FrameLedger<L>, Error> {
        if L == 0 || L > MAX { return Err(Error::Invalid); }
        if self.used == N { return Err(Error::RegistryFull); }
        let end = self.next.checked_add((L as u64).checked_mul(PAGE).ok_or(Error::Invalid)?).ok_or(Error::Exhausted)?;
        if end > self.end { return Err(Error::Exhausted); }
        let ledger = FrameLedger { start: self.next };
        self.registry[self.used] = Some(Range { start: self.next, end });
        self.used += 1;
        self.next = end;
        Ok(ledger)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn singleton_concurrent_and_fail_closed() {
        let threads: Vec<_> = (0..8).map(|_| std::thread::spawn(BootPoolPermit::issue)).collect();
        let mut permits: Vec<_> = threads.into_iter().filter_map(|t| t.join().unwrap().ok()).collect();
        assert_eq!(permits.len(), 1);
        let p = permits.pop().unwrap();
        assert_eq!(Authority::<2>::new(p, 1, 65536).unwrap_err(), Error::Invalid);
        assert!(matches!(BootPoolPermit::issue(), Err(Error::AlreadyIssued)));
    }
    #[test] fn exact_coverage() {
        let mut a = Authority::<2>::initialize(PAGE, 20*PAGE).unwrap();
        let l = a.reserve_ledger::<8>().unwrap();
        assert_eq!(a.registry, [Some(Range{start:PAGE,end:3*PAGE}),Some(Range{start:3*PAGE,end:11*PAGE})]);
        for i in 0..8 { assert_eq!(l.address(i),Some((3+i as u64)*PAGE)); }
        assert_eq!(l.address(8),None); assert_eq!(a.next,11*PAGE);
    }
    #[test] fn failures_unchanged() {
        let mut a = Authority::<2>::initialize(PAGE, 5*PAGE).unwrap();
        let before = Authority::<2>::initialize(PAGE, 5*PAGE).unwrap();
        assert_eq!(a.reserve_ledger::<0>().unwrap_err(),Error::Invalid); assert_eq!(a,before);
        assert_eq!(a.reserve_ledger::<65>().unwrap_err(),Error::Invalid); assert_eq!(a,before);
        assert_eq!(a.reserve_ledger::<8>().unwrap_err(),Error::Exhausted); assert_eq!(a,before);
        a.reserve_ledger::<1>().unwrap();
        let mut before = before; before.reserve_ledger::<1>().unwrap();
        assert_eq!(a.reserve_ledger::<1>().unwrap_err(),Error::RegistryFull); assert_eq!(a,before);
    }
}
