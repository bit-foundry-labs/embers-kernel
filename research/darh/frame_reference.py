"""DARH v1: synthetic physical-frame dependency inventory, no live writes."""
from dataclasses import dataclass, replace
from itertools import product

P = 4096
HUGE = 512 * P
U64 = 1 << 64
VBASE = 0xffff800000000000
PHYS = 0x200000

@dataclass(frozen=True)
class Span:
    start: int
    end: int

@dataclass(frozen=True)
class Leaf:
    virtual: int
    physical: int
    size: int

@dataclass(frozen=True)
class Dependency:
    name: str
    span: Span
    leaves: tuple[Leaf, ...]

@dataclass(frozen=True)
class Capture:
    boot: str
    digest: str
    revision: int
    root: int
    candidate: tuple[Span, ...]
    dependencies: tuple[Dependency, ...]
    complete: bool
    sealed: bool

def require(value, message):
    if not value:
        raise ValueError(message)

def canonical(v):
    return 0 <= v < U64 and (v < 1 << 47 or v >= U64 - (1 << 47))

def valid_virtual(span):
    require(0 <= span.start < span.end <= U64, "invalid span")
    require(canonical(span.start) and canonical(span.end-1), "noncanonical span")
    require((span.start < (1 << 47)) == (span.end-1 < (1 << 47)), "canonical hole")

def physical_limit(bits):
    require(36 <= bits <= 52, "unsupported width in reference")
    return 1 << bits

def normalize(spans, bits):
    """Require aligned, distinct, non-overlapping frame runs; merge adjacency."""
    limit = physical_limit(bits)
    ordered = sorted(spans, key=lambda s: (s.start, s.end))
    require(ordered, "empty candidate")
    out = []
    for s in ordered:
        require(0 <= s.start < s.end <= limit and s.start % P == s.end % P == 0,
                "invalid candidate frames")
        if out:
            require(out[-1].end <= s.start, "overlapping candidate runs")
            if out[-1].end == s.start:
                out[-1] = Span(out[-1].start, s.end)
                continue
        out.append(s)
    return tuple(out)

def translate_frames(dep, bits):
    """Resolve full VA interval to physical byte spans rounded to frames.
    Leaf inputs are hypothetical verified translations; never read PTEs.
    """
    valid_virtual(dep.span)
    limit = physical_limit(bits)
    leaves = sorted(dep.leaves, key=lambda l: l.virtual)
    previous_end = None
    for leaf in leaves:
        require(leaf.size in (P, HUGE), "unsupported leaf size")
        valid_virtual(Span(leaf.virtual, leaf.virtual+leaf.size))
        require(leaf.virtual % leaf.size == 0 and leaf.physical % leaf.size == 0
                and 0 <= leaf.physical < leaf.physical+leaf.size <= limit,
                "invalid leaf backing")
        require(previous_end is None or previous_end <= leaf.virtual,
                "duplicate or overlapping leaf")
        previous_end = leaf.virtual+leaf.size
    cursor = dep.span.start
    output = []
    for leaf in leaves:
        if cursor >= dep.span.end:
            break
        if leaf.virtual+leaf.size <= cursor:
            continue
        require(leaf.virtual <= cursor, "unmapped dependency gap")
        stop = min(dep.span.end, leaf.virtual+leaf.size)
        start_phys = leaf.physical+cursor-leaf.virtual
        end_phys = leaf.physical+stop-leaf.virtual
        # A one-byte dependency still keeps its entire physical frame live.
        output.append(Span(start_phys//P*P, (end_phys+P-1)//P*P))
        cursor = stop
    require(cursor == dep.span.end, "incomplete dependency backing")
    return tuple(output)

def intersects(a,b):
    return a.start < b.end and b.start < a.end

def review(c, expected, bits=40):
    """Eligibility for retirement review, not actual release."""
    try:
        # Scope tags are assumed truthful, not authenticated by this model.
        require(isinstance(c.boot,str) and bool(c.boot), "missing boot identity")
        require(isinstance(c.digest,str) and len(c.digest)==64 and
                all(v in '0123456789abcdef' for v in c.digest) and
                c.digest != '0'*64, "invalid image digest")
        require(type(c.revision) is int and 0 < c.revision < U64, "invalid revision")
        require(0 < c.root < physical_limit(bits) and c.root % P == 0,
                "invalid root")
        require((c.boot,c.digest,c.revision,c.root)==
                (expected.boot,expected.digest,expected.revision,expected.root),
                "stale or mismatched capture")
        candidate = normalize(c.candidate,bits)
        require(candidate == normalize(expected.candidate,bits), "wrong candidate")
        require(c.complete and c.sealed, "incomplete or open inventory")
        names = [d.name for d in c.dependencies]
        require(all(names) and len(names)==len(set(names)), "invalid dependency identity")
        # Root is a compulsory direct physical dependency even if omitted
        # from supplied virtual mappings. Other active tables still depend
        # on the completeness assumption; no live traversal here.
        used = [Span(c.root,c.root+P)]
        for dep in c.dependencies:
            used.extend(translate_frames(dep,bits))
        require(not any(intersects(a,b) for a in candidate for b in used),
                "active physical overlap")
        return True
    except (ValueError, TypeError, AttributeError):
        return False

def make(candidate,deps=(),root=PHYS+8*P,**updates):
    c=Capture("boot-a","a"*64,1,root,tuple(candidate),tuple(deps),True,True)
    return replace(c,**updates)

def synthetic_sweep():
    # 4 possible physical frames; virtual pages can alias noncontiguously.
    # Oracle builds a physical frame set directly from demanded VA page indices.
    checked=permitted=0
    for n in (1,2,3):
        for backing in product(range(4),repeat=n):
            leaves=tuple(Leaf(VBASE+i*P,PHYS+f*P,P) for i,f in enumerate(backing))
            boundaries=sorted({v for i in range(n) for v in (i*P,i*P+1,(i+1)*P-1,(i+1)*P)})
            for start in boundaries:
                for end in boundaries:
                    if start>=end: continue
                    dep=Dependency("live",Span(VBASE+start,VBASE+end),leaves)
                    expected_used={backing[i] for i in range(n)
                                   if any(start<=j<end for j in (i*P, (i+1)*P-1))
                                   or start//P==i or (end-1)//P==i}
                    # Independent oracle: walk every touched page number.
                    oracle={backing[j] for j in range(start//P,(end-1)//P+1)}
                    assert expected_used==oracle
                    for mask in range(1,16):
                        frames={i for i in range(4) if mask & (1<<i)}
                        candidate=tuple(Span(PHYS+i*P,PHYS+(i+1)*P) for i in sorted(frames))
                        c=make(candidate,(dep,))
                        truth=not (frames & oracle)
                        assert review(c,c)==truth,(n,backing,start,end,mask)
                        checked+=1
                        permitted+=truth
    return checked,permitted

def controls():
    stack=Span(PHYS,PHYS+16*P)
    descriptor=Span(PHYS,PHYS+107*P)
    root=PHYS+20*P
    good=make((stack,),root=root)
    assert review(good,good)
    assert not review(make((descriptor,),root=root),make((descriptor,),root=root))
    # Shared descriptor: root remains live in a separate frame.
    # Exact numeric stack candidate remains only review-eligible.
    cases={}
    def negative(name,c,expected=None):
        assert not review(c,c if expected is None else expected),name
        cases[name]='rejected'
    for name,change in [
        ("wrong boot",{"boot":"boot-b"}),("wrong image",{"digest":"b"*64}),
        ("stale revision",{"revision":2}),("wrong root",{"root":root+P}),
        ("wrong extent",{"candidate":(Span(PHYS,PHYS+15*P),)})]:
        negative(name,replace(good,**change),good)
    for name,change in [
        ("unsealed",{"sealed":False}),("incomplete",{"complete":False}),
        ("missing boot",{"boot":""}),("zero digest",{"digest":"0"*64}),
        ("zero revision",{"revision":0}),("zero root",{"root":0}),
        ("unaligned root",{"root":root+1}),("root beyond width",{"root":1<<40}),
        ("empty candidate",{"candidate":()}),
        ("duplicate frames",{"candidate":(stack,stack)}),
        ("partial candidate",{"candidate":(Span(PHYS,PHYS+1),)}),
        ("outside MAXPHYADDR",{"candidate":(Span(1<<40,(1<<40)+P),)})]:
        negative(name,replace(good,**change))
    def d(name,start,end,leaves):
        negative(name,replace(good,dependencies=(Dependency(name,Span(start,end),tuple(leaves)),)))
    d("one-byte first",VBASE,VBASE+1,[Leaf(VBASE,PHYS,P)])
    d("one-byte final",VBASE+P-1,VBASE+P,[Leaf(VBASE,PHYS,P)])
    d("cross-page one-byte tail",VBASE+P-1,VBASE+P+1,
      [Leaf(VBASE,root+P,P),Leaf(VBASE+P,PHYS,P)])
    d("noncontiguous interior",VBASE,VBASE+3*P,
      [Leaf(VBASE,root+P,P),Leaf(VBASE+P,PHYS,P),Leaf(VBASE+2*P,root+2*P,P)])
    d("different VA same frame",VBASE+10*P,VBASE+10*P+1,[Leaf(VBASE+10*P,PHYS,P)])
    d("2MiB leaf alias",VBASE+P,VBASE+P+1,[Leaf(VBASE,PHYS,HUGE)])
    d("missing leaf",VBASE,VBASE+P+1,[Leaf(VBASE,root+P,P)])
    d("duplicate leaf",VBASE,VBASE+1,[Leaf(VBASE,root+P,P)]*2)
    d("unaligned backing",VBASE,VBASE+1,[Leaf(VBASE,root+P+1,P)])
    d("unsupported 1GiB",VBASE,VBASE+1,[Leaf(VBASE,0,1<<30)])
    d("noncanonical VA",1<<47,(1<<47)+1,[])
    d("cross canonical hole",0x7fffffffffff,VBASE+1,[])
    d("zero extent",VBASE,VBASE,[])
    d("overflow VA",U64-1,U64+1,[])
    # Adjacent boundary and huge-page positive controls ensure no vacuous rejection.
    for dep in [
        Dependency("adjacent",Span(VBASE,VBASE+1),(Leaf(VBASE,PHYS+16*P,P),)),
        Dependency("adjacent huge",Span(VBASE+16*P,VBASE+16*P+1),(Leaf(VBASE,PHYS,HUGE),)),
    ]:
        c=replace(good,dependencies=(dep,))
        assert review(c,c)
    # Explicit weakened-policy witnesses; virtual disjointness does not imply
    # physical disjointness, ignoring interior/tail loses real dependencies,
    # and an all-or-nothing descriptor hold blocks an independent candidate.
    assert not review(make((descriptor,),root=root),make((descriptor,),root=root))
    return cases

def main():
    checked,permitted=synthetic_sweep()
    cases=controls()
    assert 0<permitted<checked
    print(f"Synthetic interval decisions: {checked}; independent oracle matches: {checked}")
    print(f"Review-eligible: {permitted}; overlap-blocked: {checked-permitted}")
    print(f"Targeted malformed/alias/identity controls rejected: {len(cases)}/{len(cases)}")
    print("Shared 107-page descriptor blocked; separate 16-page stack candidate review-eligible")
    print("Adjacent 4KiB and 2MiB positive controls: 2/2")
    print("No live mapping, allocation, stack switch, retirement, or reclaim operation.")
if __name__=="__main__":
    main()
