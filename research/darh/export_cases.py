"""Export exact v1 inputs and decisions for an independent Rust runner."""
from itertools import product
from pathlib import Path
from hashlib import sha256
from frame_reference import P, PHYS, VBASE, Leaf, Span, Dependency, make, review

def main():
    path=Path(__file__).with_name("frame_cases.tsv")
    count=permitted=0
    with path.open("w",newline="\n") as f:
        f.write("backing\tstart\tend\tmask\teligible\n")
        for n in (1,2,3):
            for backing in product(range(4),repeat=n):
                leaves=tuple(Leaf(VBASE+i*P,PHYS+x*P,P) for i,x in enumerate(backing))
                boundaries=sorted({v for i in range(n) for v in (i*P,i*P+1,(i+1)*P-1,(i+1)*P)})
                for start,end in product(boundaries,repeat=2):
                    if start>=end: continue
                    dep=Dependency("live",Span(VBASE+start,VBASE+end),leaves)
                    oracle={backing[i] for i in range(start//P,(end-1)//P+1)}
                    for mask in range(1,16):
                        selected={i for i in range(4) if mask&(1<<i)}
                        capture=make(tuple(Span(PHYS+i*P,PHYS+(i+1)*P) for i in sorted(selected)),(dep,))
                        result=review(capture,capture)
                        assert result==not_intersect(selected,oracle)
                        f.write(f"{','.join(map(str,backing))}\t{start}\t{end}\t{mask}\t{int(result)}\n")
                        count+=1
                        permitted+=result
    assert (count,permitted)==(48600,16200)
    print(f"Exported {count} cases; {permitted} eligible; {count-permitted} blocked")
    digest = sha256(path.read_bytes()).hexdigest()
    assert digest == "6c36bf016d2c43183a908a5913de670f17ecbb6c1025ffba083352058b7dfb1d", digest
    print("SHA256 "+digest)
def not_intersect(a,b):
    return a.isdisjoint(b)
if __name__=="__main__":
    main()
