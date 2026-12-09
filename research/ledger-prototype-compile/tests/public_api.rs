use ledger_prototype::{Authority, BootPoolPermit, Error};

#[test]
fn public_api_success_and_no_reissue_after_drop() {
    let permit = BootPoolPermit::issue().unwrap();
    let mut authority = Authority::<2>::new(permit, 4096, 65536).unwrap();
    let ledger = authority.reserve_ledger::<8>().unwrap();
    assert_eq!(ledger.address(0), Some(3 * 4096));
    assert_eq!(ledger.address(7), Some(10 * 4096));
    assert_eq!(ledger.address(8), None);
    assert!(matches!(BootPoolPermit::issue(), Err(Error::AlreadyIssued)));
    drop(ledger);
    drop(authority);
    assert!(matches!(BootPoolPermit::issue(), Err(Error::AlreadyIssued)));
}
