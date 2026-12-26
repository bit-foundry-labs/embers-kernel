# From a pattern to a testable mechanism

Targeted interdisciplinary review, December 2026. This is a starting bibliography, not a systematic search or a priority claim. Searches covered geometric spanners, degree-four circulants, interconnect cost, recursive networks, scheduling, discrete diffusion, emergent computation, physical information processing and culturally situated design. Prefer original papers and proceedings for mechanisms, kernel documentation for policy semantics, and creators or community institutions for cultural interpretation. Some entries were screened at abstract level. No published performance number is imported into the model.

## Findings and transfer limits

### Space, graphs and cost

**Established.** [Xia, SIAM Journal on Computing](https://epubs.siam.org/doi/10.1137/110832458) bounds Delaunay stretch below 1.998 for Euclidean path lengths. Stretch compares routed length with straight-line distance. A hop count on a logical graph answers another question. [Double-loop networks](https://dmtcs.episciences.org/en/articles/377/download) already study the exact ring-plus-stride family in D0. Even its apparently simple shortcut is prior art.

[Dally, IEEE Transactions on Computers](https://people.eecs.berkeley.edu/~kubitron/courses/cs258-S08/handouts/papers/dally-performance.pdf) fixes wire bisection when comparing k-ary n-cubes. [Jellyfish, NSDI 2012](https://www.usenix.org/conference/nsdi12/technical-sessions/presentation/singla) challenges regular designs with random connectivity. [Starfish, NSDI 2026](https://www.usenix.org/conference/nsdi26/presentation/zhou-starfish) designs topology and routing together to exploit alternative paths under failure. These studies use different cost models. A switch port, an on-chip route and a NUMA memory access cannot share an uncalibrated unit.

**Open.** Does an apparent shortcut still pay when the placement, routing tie rule and traffic matrix change? Use a random regular control, a geometry-free relabeling and equal-cost placement before attributing any advantage to symmetry.

### Recursion and placement

[Leiserson's fat-trees](https://people.csail.mit.edu/deacon/Le85.pdf) and [Guo et al., DCell](https://www.microsoft.com/en-us/research/publication/dcell-a-scalable-and-fault-tolerant-network-structure-for-data-centers/) give different controls. Upper-level capacity and recursively linked groups are independent variables. A repeated module with b children at depth h has b^h leaves for a full uniform tree. This counting identity says nothing about congestion. Treat “fractal” as finite recursive construction unless a scaling law, range and estimation error are supplied.

[Linux scheduling domains](https://docs.kernel.org/scheduler/sched-domains.html) already organize balancing hierarchically. [Deters et al., NUMA-WS](https://arxiv.org/abs/1806.11128) examine locality and work inflation in task-parallel programs. [Kamino, OSDI 2025](https://www.usenix.org/conference/osdi25/presentation/domingo) considers cache-aware VM allocation. Their units of work differ. Measure migration, remote memory and lost cache locality independently of queue length. An idle remote worker may finish later than a busy local worker.

[Liu and Layland](https://ntrs.nasa.gov/citations/19730036159) analyze fixed and dynamic priorities on one processor. Restrict classical comparisons to independent preemptible periodic tasks with implicit deadlines and negligible overhead. [Linux EEVDF](https://docs.kernel.org/scheduler/sched-eevdf.html) selects by virtual deadline among eligible tasks. [SCHED_DEADLINE](https://docs.kernel.org/6.2/scheduler/sched-deadline.html) combines EDF and CBS budget control. A virtual deadline is not an application deadline. A heap ordered by absolute deadline cannot stand in for both.

### Local interaction and emergence

[Cybenko](https://doi.org/10.1016/0743-7315(89)90021-X) gives diffusion a load-balancing precedent. [Sauerwald and Sun](https://arxiv.org/abs/1201.2715) study randomized exchange of indivisible tokens under specified communication models. [Mitchell and collaborators](https://www.sciencedirect.com/science/article/pii/0167278994902933) study evolved cellular rules on density classification. Success on a binary classification task does not establish fairness under arrivals. A regular lattice with a uniform finite local rule can model a cellular automaton. Calling a heterogeneous queue graph a classical cellular automaton hides assumptions about memory and clocks.

For a fixed undirected graph with adjacency A, degree matrix D and L = D − A, let x′ = (I − αL)x. Column sums of L vanish, conserving total fractional load. With 0 < α < 1/max degree, each update is a convex average with positive self-weight. On a finite connected graph repeated synchronous averaging tends to the mean, since the symmetric stochastic matrix is irreducible and aperiodic. At α = 1 on a single edge, (2,0) swaps forever. Rounding, arrivals, stale readings and migration delays need separate analysis. This counterexample motivates C0.

[Tero et al., Science](https://pubmed.ncbi.nlm.nih.gov/20093467/) model adaptive transport inspired by Physarum. A candidate translation is reinforcing busy routes subject to a fixed resource budget. Rare but crucial backup paths can disappear. Test a demand reversal and failure after adaptation.

### Encoding and physical substrates

[Moon et al., Maryland](https://drum.lib.umd.edu/items/c713788f-517c-4c2e-a6a2-7ea9d7e69c5b) analyze clustering under Hilbert order. [Algorithmic information theory](https://www.cs.umd.edu/~gasarch/TOPICS/mathnotes/easykolm.pdf) distinguishes a shortest generating program from an observed encoding. Exact Kolmogorov complexity is uncomputable in general. Compare total serialized bytes including the decoder specification, exceptions and index, plus decode work and random-access cost. A short recipe can be costly to execute.

| Physical mechanism and evidence | What software could test | Missing before extrapolation |
| --- | --- | --- |
| [Photonic crystals](https://doi.org/10.1088/0953-8984/5/16/004) and [phononic crystals roadmap](https://doi.org/10.1088/1361-6463/ad9ab2) describe structured propagation of electromagnetic and mechanical waves. | Compare transmission across a periodic medium and a uniform control over frequency. | Polarization, boundary conditions, dissipation, dispersion and fabrication tolerances. A band gap alone performs no specified algorithm. |
| [Ultrasonic metasurfaces](https://www.nature.com/articles/s41598-023-38718-1) study analog equation solving. [Multistable mechanical media](https://doi.org/10.1103/PhysRevApplied.13.054067) support transition waves. | Specify an input, transfer function and output error. Separate linear superposition from nonlinear switching. | Transducers, reset, readout noise, precision, calibration drift and total energy. |
| [Turing, 1952](https://www.mit.edu/~kardar/teaching/IITS/lectures/lec8/TuringPhilTransB1952.pdf) analyzes pattern instability. [Chemical wave processors](https://globals.ieice.org/en_transactions/electronics/10.1587/e87-c_11_1748/_p) apply reaction and diffusion to computation. | Compare front arrival with graph distance under uniform speed. Test obstacles and grid refinement. | Excitation thresholds, recovery times and discretization. A pattern-forming instability may be actively undesirable in a scheduler. |
| [Lent et al., Quantum cellular automata](https://academicweb.nd.edu/~lent/pdf/nd/Quantum_cellular_automata.pdf) investigate information represented by coupled quantum-dot configurations. | Explore a discrete polarization truth table with boundary inputs. | Coupling, clocking, temperature, error and readout. A rule table cannot validate a device or demonstrate a quantum speedup. |

**Speculative.** A future isolated service might expose configure, submit, sample, reset and quiescence operations with error tolerances. No substrate above establishes feasibility for Embers.

### Cultural context

[Eglash et al., American Anthropologist](https://doi.org/10.1525/aa.2006.108.2.347) connect situated practice to educational simulations. The [Smithsonian conversation with Delina White](https://americanindian.si.edu/collections-search/object/yt_0GB2fEQXPkg) gives a specific Leech Lake Band of Ojibwe artist's context. Neither licenses a generic interpretation of beadwork. [Local Contexts](https://localcontexts.org/labels/about-the-labels/) explains community-defined protocols. A modern researcher can describe a translation or rotation without asserting what a maker meant. Use the [provenance procedure](README.md#provenance-and-publication) even when a photograph is publicly visible.

## Taxonomy

Each application is a hypothesis. The last column states when the analogy has operational content.

| Structure | Mechanism and precedent above | Proposed use and discriminating control |
| --- | --- | --- |
| Radial symmetry | Distance shells around a root, cf. scheduling domains | Search nearby eligible workers first. Test against identical cost-sorted candidates. Drawing high priority near the center adds nothing. |
| Fractal recursion | Repeated subgraphs with bounded interfaces, DCell | Summarize queue pressure by group. Compare an ordinary tree with identical fan-out, upper capacity and reporting interval. |
| Hexagonal tessellation | Face centers have six neighbors on the triangular dual. Honeycomb vertices have three in the interior. Compare Dally's port and wire constraints. | Route on both with explicit boundary conditions and same-degree controls. Six ports can explain a shorter route. |
| Spiral geometry | Enumerate expanding shells with a rotating start, related to spatial ordering in Moon et al. | Probe until the first feasible placement. Compare probes and bias with BFS and shuffled equal-radius ties. A different drawing of the same sequence is inert. |
| Cellular automata | Repeated bounded-neighborhood updates, Mitchell et al. | Exchange one work token under a local threshold. Check conservation, attractors and service gaps against stealing. |
| Resonance | Frequency-dependent gain near eigenmodes, phononic roadmap | Filter a known signal against a direct numerical reference. Vary damping. Oscillating CPU load is not evidence of useful resonance. |
| Geometric encoding | Map coordinates to a Hilbert index, Moon et al. | Compare page touches for range queries with row-major and Morton order, charging key construction. |
| Graph symmetry | Automorphisms preserve adjacency, as in double loops | Reuse translated routes. Compare table bytes and rerouting under failure. Equal degree alone guarantees no backup path. |
| Reaction–diffusion | Local production or decay plus neighbor mixing, Turing and Cybenko | Diffuse a pressure signal, never create jobs through a reaction term. Remove reaction and measure overshoot. |
| Topological invariance | Connectivity survives relabeling and edge subdivision, relevant to DCell fault tests | Compare reachable pairs after cuts. Subdivision changes hop length even while preserving connectivity. Resilience requires specified failures. |
