//! Host-only research model for physical-frame ownership and lifetime gates.
//!
//! This module cannot grant kernel authority, prove caller-supplied evidence,
//! dereference a frame, construct a page table, reclaim memory, or write CR3.
//! All supplied evidence is HYPOTHETICAL; it is not a trusted runtime API.
#![allow(dead_code)]

const PAGE_BYTES: u64 = 4096;
const MIN_FRAME_ADDRESS: u64 = 0x0010_0000;
const LIMINE_USABLE: u64 = 0;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GateError {
    InvalidRange,
    NotUsable,
    OverlapsExcludedMemory,
    WrongPhase,
    EvidenceMissing,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FrameSpan {
    start: u64,
    pages: u64,
}

impl FrameSpan {
    pub fn new(start: u64, pages: u64) -> Result<Self, GateError> {
        if start < MIN_FRAME_ADDRESS || !start.is_multiple_of(PAGE_BYTES) || pages == 0 {
            return Err(GateError::InvalidRange);
        }
        let size = pages
            .checked_mul(PAGE_BYTES)
            .ok_or(GateError::InvalidRange)?;
        start.checked_add(size).ok_or(GateError::InvalidRange)?;
        Ok(Self { start, pages })
    }

    fn end(self) -> u64 {
        // Invariant established by the checked constructor.
        self.start + self.pages * PAGE_BYTES
    }

    pub fn overlaps(self, other: Self) -> bool {
        self.start < other.end() && other.start < self.end()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum IntendedUse {
    PageTable,
    TransitionStack,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    Candidate,
    Reserved,
    Prepared,
    Active,
    Retired,
    Quiesced,
    Quarantined,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FrameRecord {
    pub span: FrameSpan,
    pub intended_use: IntendedUse,
    pub phase: Phase,
}

/// Caller-asserted observations for DESIGN TESTS, not unforgeable proofs.
/// Every field requires a future, separately reviewed enforcement/evidence
/// source before it could be considered by a real memory manager.
#[derive(Clone, Copy, Debug, Default)]
pub struct ClaimedEvidence {
    pub sole_issuer_and_no_conflicting_claim: bool,
    pub observed_correct_writable_backing: bool,
    pub exclusive_write_access: bool,
    pub zero_initialization_completed: bool,
    pub live_code_data_and_stack_mappings_preserved: bool,
    pub fault_descriptors_and_ist_mappings_preserved: bool,
    pub old_root_and_boot_storage_pinned: bool,
    pub interrupts_disabled_on_single_bsp: bool,
    pub no_new_references_after_retirement: bool,
    pub cpu_translations_quiesced: bool,
    pub device_translations_quiesced: bool,
    pub outstanding_references_drained: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProposedStep {
    Reserve,
    Prepare,
    Activate,
    Retire,
    ConfirmQuiescence,
    Quarantine,
}

impl FrameRecord {
    /// Numeric candidate selection excludes known unavailable physical spans.
    /// Limine's classification is trusted external input, NOT a capability.
    pub fn candidate(
        span: FrameSpan,
        limine_kind: u64,
        excluded: &[FrameSpan],
        intended_use: IntendedUse,
    ) -> Result<Self, GateError> {
        if limine_kind != LIMINE_USABLE {
            return Err(GateError::NotUsable);
        }
        if excluded.iter().any(|forbidden| span.overlaps(*forbidden)) {
            return Err(GateError::OverlapsExcludedMemory);
        }
        Ok(Self {
            span,
            intended_use,
            phase: Phase::Candidate,
        })
    }

    /// A host model of required ordering, NOT an authorization to modify RAM.
    /// Failed steps return an error and leave the original record unchanged.
    pub fn advance(self, step: ProposedStep, evidence: ClaimedEvidence) -> Result<Self, GateError> {
        let (expected, next, sufficient) = match step {
            ProposedStep::Reserve => (
                Phase::Candidate,
                Phase::Reserved,
                evidence.sole_issuer_and_no_conflicting_claim,
            ),
            ProposedStep::Prepare => (
                Phase::Reserved,
                Phase::Prepared,
                evidence.observed_correct_writable_backing
                    && evidence.exclusive_write_access
                    && evidence.zero_initialization_completed,
            ),
            ProposedStep::Activate => (
                Phase::Prepared,
                Phase::Active,
                evidence.live_code_data_and_stack_mappings_preserved
                    && evidence.fault_descriptors_and_ist_mappings_preserved
                    && evidence.old_root_and_boot_storage_pinned
                    && evidence.interrupts_disabled_on_single_bsp,
            ),
            ProposedStep::Retire => (
                Phase::Active,
                Phase::Retired,
                evidence.no_new_references_after_retirement,
            ),
            ProposedStep::ConfirmQuiescence => (
                Phase::Retired,
                Phase::Quiesced,
                evidence.cpu_translations_quiesced
                    && evidence.device_translations_quiesced
                    && evidence.outstanding_references_drained,
            ),
            // Containment does not require proof that existing access stopped.
            // Quarantine permanently denies reuse in this proposed lifecycle.
            ProposedStep::Quarantine => (Phase::Retired, Phase::Quarantined, true),
        };
        if self.phase != expected {
            return Err(GateError::WrongPhase);
        }
        if !sufficient {
            return Err(GateError::EvidenceMissing);
        }
        Ok(Self {
            phase: next,
            ..self
        })
    }
}

// Deliberately NO release-to-free or reinterpret-as-capability operation.
// Neither Quiesced nor Quarantined has an outgoing step in this model.
// Public, copyable records do not enforce either terminal state.

fn main() {}

#[cfg(test)]
mod tests {
    use super::*;

    fn full_evidence() -> ClaimedEvidence {
        ClaimedEvidence {
            sole_issuer_and_no_conflicting_claim: true,
            observed_correct_writable_backing: true,
            exclusive_write_access: true,
            zero_initialization_completed: true,
            live_code_data_and_stack_mappings_preserved: true,
            fault_descriptors_and_ist_mappings_preserved: true,
            old_root_and_boot_storage_pinned: true,
            interrupts_disabled_on_single_bsp: true,
            no_new_references_after_retirement: true,
            cpu_translations_quiesced: true,
            device_translations_quiesced: true,
            outstanding_references_drained: true,
        }
    }

    fn candidate() -> FrameRecord {
        FrameRecord::candidate(
            FrameSpan::new(0x200000, 2).unwrap(),
            LIMINE_USABLE,
            &[FrameSpan::new(0x100000, 2).unwrap()],
            IntendedUse::PageTable,
        )
        .unwrap()
    }

    #[test]
    fn rejects_bad_span_or_excluded_reserved_memory() {
        for (start, pages) in [
            (0, 1),
            (0x200001, 1),
            (0x200000, 0),
            (0xffff_ffff_ffff_f000, 2),
            (0x200000, u64::MAX),
        ] {
            assert_eq!(FrameSpan::new(start, pages), Err(GateError::InvalidRange));
        }
        let span = FrameSpan::new(0x200000, 2).unwrap();
        assert_eq!(
            FrameRecord::candidate(span, 1, &[], IntendedUse::PageTable),
            Err(GateError::NotUsable)
        );
        assert_eq!(
            FrameRecord::candidate(
                span,
                LIMINE_USABLE,
                &[FrameSpan::new(0x201000, 1).unwrap()],
                IntendedUse::PageTable
            ),
            Err(GateError::OverlapsExcludedMemory)
        );
        assert!(!span.overlaps(FrameSpan::new(0x202000, 1).unwrap()));
    }

    #[test]
    fn rejects_missing_issuer_and_disallows_phase_skips() {
        let record = candidate();
        assert_eq!(
            record.advance(ProposedStep::Reserve, ClaimedEvidence::default()),
            Err(GateError::EvidenceMissing)
        );
        assert_eq!(
            record.advance(ProposedStep::Activate, full_evidence()),
            Err(GateError::WrongPhase)
        );
        assert_eq!(record.phase, Phase::Candidate);
    }

    #[test]
    fn initialization_requires_backing_exclusion_and_zeroing() {
        let reserved = candidate()
            .advance(ProposedStep::Reserve, full_evidence())
            .unwrap();
        for missing in 0..3 {
            let mut evidence = full_evidence();
            match missing {
                0 => evidence.observed_correct_writable_backing = false,
                1 => evidence.exclusive_write_access = false,
                _ => evidence.zero_initialization_completed = false,
            }
            assert_eq!(
                reserved.advance(ProposedStep::Prepare, evidence),
                Err(GateError::EvidenceMissing)
            );
            assert_eq!(reserved.phase, Phase::Reserved);
        }
    }

    #[test]
    fn activation_requires_surviving_code_stacks_descriptors_and_old_root() {
        let ready = candidate()
            .advance(ProposedStep::Reserve, full_evidence())
            .unwrap()
            .advance(ProposedStep::Prepare, full_evidence())
            .unwrap();

        for missing in 0..4 {
            let mut evidence = full_evidence();
            match missing {
                0 => evidence.live_code_data_and_stack_mappings_preserved = false,
                1 => evidence.fault_descriptors_and_ist_mappings_preserved = false,
                2 => evidence.old_root_and_boot_storage_pinned = false,
                _ => evidence.interrupts_disabled_on_single_bsp = false,
            }
            assert_eq!(
                ready.advance(ProposedStep::Activate, evidence),
                Err(GateError::EvidenceMissing)
            );
        }
        assert_eq!(ready.phase, Phase::Prepared);
    }

    #[test]
    fn retirement_and_confirmed_quiescence_require_separate_evidence() {
        let mut record = candidate();
        for step in [
            ProposedStep::Reserve,
            ProposedStep::Prepare,
            ProposedStep::Activate,
        ] {
            record = record.advance(step, full_evidence()).unwrap();
        }
        assert_eq!(record.phase, Phase::Active);
        assert_eq!(
            record.advance(ProposedStep::Retire, ClaimedEvidence::default()),
            Err(GateError::EvidenceMissing)
        );
        record = record
            .advance(ProposedStep::Retire, full_evidence())
            .unwrap();
        assert_eq!(record.phase, Phase::Retired);

        for missing in 0..3 {
            let mut evidence = full_evidence();
            match missing {
                0 => evidence.cpu_translations_quiesced = false,
                1 => evidence.device_translations_quiesced = false,
                _ => evidence.outstanding_references_drained = false,
            }
            assert_eq!(
                record.advance(ProposedStep::ConfirmQuiescence, evidence),
                Err(GateError::EvidenceMissing)
            );
        }
        record = record
            .advance(ProposedStep::ConfirmQuiescence, full_evidence())
            .unwrap();
        assert_eq!(record.phase, Phase::Quiesced);
        for step in [
            ProposedStep::Reserve,
            ProposedStep::Prepare,
            ProposedStep::Activate,
            ProposedStep::Retire,
            ProposedStep::ConfirmQuiescence,
            ProposedStep::Quarantine,
        ] {
            assert_eq!(
                record.advance(step, full_evidence()),
                Err(GateError::WrongPhase)
            );
        }
    }

    // One synthetic CPU and one retirement. A generation is a correlation
    // tag supplied by the fixture, never a capability or a hardware receipt.
    #[derive(Clone, Copy, Debug, PartialEq, Eq)]
    struct Invalidation {
        span: FrameSpan,
        generation: u64,
    }

    #[derive(Clone, Copy)]
    enum Event {
        Issue,
        Ack(Invalidation),
        DeviceDone,
        Drained,
    }

    fn retired() -> FrameRecord {
        let mut record = candidate();
        for step in [
            ProposedStep::Reserve,
            ProposedStep::Prepare,
            ProposedStep::Activate,
            ProposedStep::Retire,
        ] {
            record = record.advance(step, full_evidence()).unwrap();
        }
        record
    }

    fn replay(request: Invalidation, events: &[Event]) -> ClaimedEvidence {
        let mut issued = false;
        let mut evidence = ClaimedEvidence::default();
        for &event in events {
            match event {
                Event::Issue => issued = true,
                Event::Ack(tag) => {
                    evidence.cpu_translations_quiesced |= issued && tag == request;
                }
                Event::DeviceDone => evidence.device_translations_quiesced = true,
                Event::Drained => evidence.outstanding_references_drained = true,
            }
        }
        evidence
    }

    #[test]
    fn only_matching_post_issue_ack_and_both_drains_allow_quiescence() {
        use Event::*;
        let record = retired();
        let request = Invalidation {
            span: record.span,
            generation: 7,
        };
        let stale = Invalidation {
            generation: 6,
            ..request
        };
        let future = Invalidation {
            generation: 8,
            ..request
        };
        let other = Invalidation {
            span: FrameSpan::new(0x300000, 2).unwrap(),
            ..request
        };
        let events = [
            Issue,
            Ack(request),
            Ack(stale),
            Ack(future),
            Ack(other),
            DeviceDone,
            Drained,
        ];
        // At length four the only valid histories are permutations of
        // indices 0, 1, 5, 6 in which 0 precedes 1. Check intermediate
        // prefixes separately so a later event cannot mask early success.
        let mut accepted = 0;
        for mut pattern in 0..events.len().pow(4) {
            let mut ids = [0; 4];
            for id in &mut ids {
                *id = pattern % events.len();
                pattern /= events.len();
            }
            let trace = ids.map(|id| events[id]);
            let mut sorted = ids;
            sorted.sort_unstable();
            let ordered = ids.iter().position(|&i| i == 0) < ids.iter().position(|&i| i == 1);
            for end in 0..=trace.len() {
                let evidence = replay(request, &trace[..end]);
                let result = record.advance(ProposedStep::ConfirmQuiescence, evidence);
                if end == 4 && sorted == [0, 1, 5, 6] && ordered {
                    assert_eq!(result.unwrap().phase, Phase::Quiesced);
                    accepted += 1;
                } else {
                    assert_eq!(result, Err(GateError::EvidenceMissing), "{ids:?} at {end}");
                }
            }
        }
        assert_eq!(accepted, 12);
    }

    #[test]
    fn delayed_ack_cannot_revive_quarantined_frame() {
        use Event::*;
        let record = retired();
        let request = Invalidation {
            span: record.span,
            generation: 7,
        };
        let old = Invalidation {
            generation: 6,
            ..request
        };
        let trace = [
            Issue,
            DeviceDone,
            Drained,
            Ack(old),
            Ack(request),
            Ack(request),
            Ack(old),
        ];
        let pending = replay(request, &trace[..4]);
        let confirm = ProposedStep::ConfirmQuiescence;
        assert_eq!(
            record.advance(confirm, pending),
            Err(GateError::EvidenceMissing)
        );
        // Negative control: treating any ack as current admits the stale trace.
        let weak = ClaimedEvidence {
            cpu_translations_quiesced: true,
            ..pending
        };
        assert_eq!(
            record.advance(confirm, weak).unwrap().phase,
            Phase::Quiesced
        );

        let isolated = record.advance(ProposedStep::Quarantine, pending).unwrap();
        for end in 5..=trace.len() {
            let done = replay(request, &trace[..end]);
            assert_eq!(
                record.advance(confirm, done).unwrap().phase,
                Phase::Quiesced
            );
            assert_eq!(isolated.advance(confirm, done), Err(GateError::WrongPhase));
        }
    }

    #[test]
    fn hung_device_can_be_quarantined_without_quiescence() {
        let mut record = candidate();
        for step in [
            ProposedStep::Reserve,
            ProposedStep::Prepare,
            ProposedStep::Activate,
            ProposedStep::Retire,
        ] {
            record = record.advance(step, full_evidence()).unwrap();
        }
        let evidence = ClaimedEvidence {
            cpu_translations_quiesced: true,
            ..ClaimedEvidence::default()
        };
        assert_eq!(
            record.advance(ProposedStep::ConfirmQuiescence, evidence),
            Err(GateError::EvidenceMissing)
        );
        let quarantined = record.advance(ProposedStep::Quarantine, evidence).unwrap();
        assert_eq!(quarantined.phase, Phase::Quarantined);
        for step in [
            ProposedStep::Reserve,
            ProposedStep::Prepare,
            ProposedStep::Activate,
            ProposedStep::Retire,
            ProposedStep::ConfirmQuiescence,
            ProposedStep::Quarantine,
        ] {
            assert_eq!(
                quarantined.advance(step, full_evidence()),
                Err(GateError::WrongPhase)
            );
        }
    }

    #[test]
    fn quarantine_requires_retirement_but_not_quiescence() {
        let mut record = candidate();
        for step in [
            ProposedStep::Reserve,
            ProposedStep::Prepare,
            ProposedStep::Activate,
            ProposedStep::Retire,
        ] {
            assert_eq!(
                record.advance(ProposedStep::Quarantine, full_evidence()),
                Err(GateError::WrongPhase)
            );
            record = record.advance(step, full_evidence()).unwrap();
        }
        assert_eq!(
            record
                .advance(ProposedStep::Quarantine, ClaimedEvidence::default())
                .unwrap()
                .phase,
            Phase::Quarantined
        );
    }

    #[test]
    fn stack_role_uses_same_conservative_lifetime_contract() {
        let stack = FrameRecord::candidate(
            FrameSpan::new(0x300000, 4).unwrap(),
            LIMINE_USABLE,
            &[],
            IntendedUse::TransitionStack,
        )
        .unwrap();
        let reserved = stack
            .advance(ProposedStep::Reserve, full_evidence())
            .unwrap();
        assert_eq!(reserved.intended_use, IntendedUse::TransitionStack);
        assert_eq!(reserved.phase, Phase::Reserved);
    }
}
