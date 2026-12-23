# The question sheet

38 questions taken from `../punchcard/constitution/`, in three parts. The number
in brackets is the principle a question comes from. Principles that would send
you to the same code share a question.

**Rules for whoever answers**

- Read the description and the whole diff first. Then answer every question of
  your part, in order.
- One line per answer, 25 words at most: `Q4 · path:line — what is there`, the
  line at `<head>`. Questions the change has nothing for share one last line:
  `N/A: 16 reads no environment, 17 adds no type`. "Looks fine" is not an
  answer.
- Each question says where to look. Look there: run the grep, open the caller,
  open the file next door. Read the function you need, not the whole file, cap
  what a grep prints, and send independent greps and reads together.
- An answer that fits its *Candidate* line is a candidate. Do not explain it
  away. "The description says so", "a known trade-off", "on purpose" and "it
  comes from upstream" are no excuse. Only the *Unless* is, and you quote the
  line that proves it.
- Collect every candidate; the judge cuts.
- Shape only. No bug you would have to run to see, no missing test, no style.

## Part 1. Place: does it live where it should?

Most answers are outside the diff: callers, siblings, history.

1. **Where is the wrong value produced, and did the fix land there?** (11.5)
   Follow the bad value from the symptom back to the line that makes it.
   *Candidate:* a guard or special case sits where the symptom showed, and the
   line that produces it is untouched, here or upstream. *Unless* the caller
   really does pass garbage, or it is an emergency stop that says so and names
   the real fault.
2. **Which way does each new import point?** (3.1) Read the imports the diff
   adds, then grep who imports the changed file. *Candidate:* policy names a
   mechanism (driver, ORM, HTTP or SDK type), a lower layer names an upper one,
   an edge closes a cycle, or something was made public only to allow it.
   *Unless* it is the composition root, an adapter whose job is that mechanism,
   or a stable standard type.
3. **Does shared code now know one of its callers?** (3.1, 3.5, 10.5) For each
   new parameter, flag, branch or method in shared code, name who asked for it.
   Open two other callers. *Candidate:* one caller wanted it and all the others
   now carry it. *Unless* a second caller already needs it.
4. **Does this rule already live somewhere else?** (1.4) Grep the repository
   for the diff's literals, patterns, field lists, units and error texts.
   *Candidate:* there is another copy, and one side can change and leave the
   other silently wrong. Cite both. *Unless* the two only look alike and
   change for different reasons, or the diff names one short-lived copy.
5. **How does the code next door already do this?** (1.7, 2.3, 2.4) Open two
   siblings of the changed file. Grep for the project's or framework's own
   helper for the job. *Candidate:* a second way, or a second name, for
   something the project already has. *Unless* the diff argues for it, or the
   old way is on its way out.
6. **Which fact does the diff store a second time?** (5.1) For each new field,
   flag, cache entry or column: what could it be computed from, and who already
   holds it? *Candidate:* two homes, and nothing says which one wins, what
   refreshes the copy, or how stale it may get. *Unless* both are written in
   one transaction, or the copy is recomputed on read and staleness is
   harmless.
7. **What must two distant places agree on that nothing checks?** (3.4, 2.6,
   10.8, 11.6) Look for magic values, sentinels, positions in a tuple, a
   required call order, a list that mirrors an enum, a silenced warning.
   *Candidate:* change one side alone and no type, test or build step goes red.
   *Unless* both sides sit in one module, or a check exists: name it.
8. **Who relied on the behavior this changes?** (3.6) List what a caller could
   observe before: order, default, error text, timing, a returned mutable. Grep
   every reader of it, not the first one. *Candidate:* somebody loses what they
   relied on, whether or not the description admits it. *Unless* it is a pure
   addition, or every consumer moves in this diff.
9. **Which one decision had to be edited in several modules?** (9.1, 10.7)
   Read the file list for the same field, variant or rule. *Candidate:* the
   edits exist only because of each other; name the module that should have
   absorbed them. *Unless* it is a mechanical rename, or each layer's edit
   means something different.
10. **Has this place been patched for the same reason before?** (11.4) Run
    `git log --oneline -15 -- <file>` on the two or three main files.
    *Candidate:* repeated fixes in one spot, or a file that always changes with
    these and is missing here. *Unless* you cannot name the defect: history
    alone is no finding.

## Part 2. Shape: is each new piece worth having?

Take every type, function, option and parameter the diff adds or reshapes,
with one real call site of each.

11. **What does each new boundary hide?** (1.1) Open one caller of each new
    type, module or service. *Candidate:* the caller has to know its storage
    shape, call order or representation, or the diff reaches past an entry
    point into what is behind it. *Unless* it is a plain data holder, or
    internal and cheap to change with every caller in this build.
12. **Who uses each new layer, option or parameter today?** (1.2, 3.2) Grep
    its implementations and call sites. *Candidate:* one implementation, one
    product, one value, one caller, a method that only forwards, a parameter
    carried through code that never reads it. A test that never swaps it is not
    a user. *Unless* a second user already exists in the tree, the boundary is
    published, remote or stored, or thin wrappers are the house style.
13. **What must every caller do that this code could do itself?** (1.5) Read
    the call sites side by side. *Candidate:* they repeat the same preparation
    or decoding, must call things in a set order, or pass in what the module
    could work out. *Unless* the caller knows better, or has to act on the
    signal.
14. **Can a stranger use it without reading the body?** (2.5, 3.6) Read each
    new shared signature and its doc alone. *Candidate:* units, order,
    ownership, absence or how failure arrives are not stated, or a comment
    says what a type could. *Unless* it is an internal helper with one caller.
15. **Does a name promise something the body does not do?** (2.1) Read each new
    or changed name against its body. *Candidate:* a query that writes, a
    getter that does IO, a unit nobody enforces, an old name on new behavior.
    *Unless* the name is only imperfect.
16. **What does this code reach for by itself?** (3.3) Grep the diff for
    environment, configuration, clock, random, globals, singletons, and
    collaborators built inside a method. Look for chains through two or more
    objects. *Candidate:* a dependency the signature does not show. *Unless*
    it is the composition root, a constant, or a chain of plain values.
17. **Does anything behave differently on each new type or variant?** (4.1)
    Grep who branches on it, and read what its constructor checks. *Candidate:*
    nobody branches, nothing is enforced, every use unwraps it again. *Unless*
    it holds an invariant, keeps two look-alike arguments apart, or marks a
    trust boundary.
18. **Which check on a raw value is now written once more?** (4.2) Grep for the
    condition, the normalization, the format. *Candidate:* no type owns the
    rule, and this is its second site (a note) or third (a block). *Unless* the
    rule differs by caller, or one site reads the value and the rest pass it on.
19. **Can it exist in a state its own rules forbid?** (4.3) Read the
    constructor and every setter. *Candidate:* two-step setup, a required field
    filled in later, a value whose unit arrives separately, bad input quietly
    repaired. *Unless* it is the path that reloads stored data.
20. **How many ways are there to change this state?** (4.4) Grep every writer
    of the field, and every getter that hands out the mutable thing itself.
    *Candidate:* a second route that skips the rule the first one keeps.
    *Unless* the value is immutable, or only passes through.
21. **Does outside code decide what the owner could answer?** (4.5) Look for
    several fields read off one object and turned into an outcome.
    *Candidate:* the owner already has behavior of this kind, or a second place
    makes the same decision. *Unless* the codebase is scripts over plain
    records by choice, or this code only sequences several objects.
22. **Is this one more branch for a concept with no name?** (4.6, 9.1) Count
    the flags, sentinels and special cases already around the new one.
    *Candidate:* several of them spell out the same case; name it. *Unless* it
    is one local condition.
23. **Where does a reader lose the thread?** (1.3, 2.2, 2.6) In the hardest
    function the diff touches, count nesting, branches, things in play, and the
    files you opened to believe it. *Candidate:* nesting past three, about ten
    branches, more than seven things at once, raw mechanism among named steps,
    a hop with no trail to follow. *Unless* it is a table, a parser or a state
    machine. Length alone never counts.

## Part 3. Price: what does it cost later?

The judge's own part. Hold the description's claims against the code. Then
follow what is stored, what grows and what leaves the process.

24. **Which promise does nothing in the code hold?** (11.2) Take each "only",
    "always", "never", "nobody uses" and "safe" in the description and the
    comments. Find the type, constraint or single door that enforces it, or
    grep for a counter-example. *Candidate:* there is no such line, it checks
    something that only stands in for the promise, or the grep finds a
    counter-example. *Unless* the claim is that one input now works: tests cover
    that.
25. **Which measurement pays for this cache, copy or fast path?** (1.6) Find
    the number and what it was measured on. *Candidate:* there is none, it
    comes from a load nobody has, or the faster version no longer means the
    same. *Unless* the gain is algorithmic and visible in the diff.
26. **What removes entries from everything that can grow?** (6.5) Check each
    new map, list, queue, table, log and temporary file, and each result with
    no limit. *Candidate:* nothing removes them, or the limit is applied after
    everything was fetched. *Unless* there can only ever be one.
27. **Whose data is this?** (5.2) For each table, file or store the diff reads
    or writes, grep who owns it. *Candidate:* a second writer, a read around
    the owner's interface, workflow state kept in a business record. *Unless*
    it all belongs to one context in one deployable.
28. **What makes the second simultaneous write fail?** (5.3) Find each
    read-then-write on shared data, and the line that would refuse a
    competitor: a constraint, an atomic operation, a version check.
    *Candidate:* there is no such line, or a clock decides. *Unless* the data
    belongs to one request, or the worst case is repeated work.
29. **When half of it fails, who finishes the job?** (5.4, 10.6) Find the
    operations that now touch two stores or two services. *Candidate:* nobody
    retries, reconciles or owns the half-done state; a log line does not count.
    *Unless* it commits in one local transaction, or waiting heals it.
30. **What here cannot be taken back once it ships?** (5.6, 10.1, 3.6) Look at
    stored formats, messages, public signatures, configuration keys, vendor
    types above their adapter. *Candidate:* changed in place while old data,
    old code or outside callers still exist. *Unless* every producer and
    consumer moves in this diff.
31. **Which fields cross a boundary that nobody there reads?** (3.5, 5.5)
    Compare the payload, event or returned object with its reader.
    *Candidate:* it mirrors the table, exposes internals, or carries what
    nobody uses. *Unless* it stays in one deployable and both sides share the
    shape for good reason.
32. **If a process boundary appears, can each side ship alone?** (3.7, 10.3,
    10.4) Look for new services, local calls turned remote, shared schemas,
    unpinned shared libraries. *Candidate:* no named reason for the split, or
    both sides still share a store or a release. *Unless* the boundary was a
    given: client and server, application and database.
33. **After this error branch, does the caller know it did not happen?** (6.1,
    6.2, 6.3) Read each new catch, ignored result and fallback value.
    *Candidate:* logged and carried on, an empty value that reads as success,
    a refusal typed like a crash, a second error style beside the file's own.
    *Unless* it is a top-level handler, or cleanup.
34. **What ends each wait outside the process, and what makes a repeat
    harmless?** (6.4, 6.6) Open every new call that leaves the process.
    *Candidate:* no timeout, nothing defined for when it runs out, retries with
    no bound or no idempotency. *Unless* repeating it is harmless by nature.
35. **When a dependency is down, what does the user see?** (6.7, 6.8) Follow
    the failure branch to the screen. *Candidate:* a stale or empty answer that
    looks fresh, a fallback nothing ever runs, a stuck worker that reports
    healthy. *Unless* it refuses plainly.
36. **Does one diff both move code and change what it does?** (9.2, 9.5, 11.7)
    Read each moved block against the original. *Candidate:* a changed
    comparison, default or branch inside a move, or a rewrite that cannot ship
    in steps. *Unless* the move forced the change and the diff says so.
37. **Are two ways to do this now alive, and who deletes the old one?** (9.6)
    Look for flags, shims, deprecated functions, an old path still reachable.
    *Candidate:* no owner and no end. *Unless* it is a permanent switch that
    says so. A shim with no outside users is itself the candidate.
38. **What does this give up, and who pays?** (9.7, 10.2, 11.8) Name the cost
    and the payer, whether the description states it or skips it. *Candidate:*
    nobody states it, or it is stated and lands on somebody else's case.
    *Unless* it is a routine change inside one module.

Left out on purpose: 9.3 and 9.4 (tests as evidence belong to `/punchcard`),
11.1 and 11.3 (how to write a review, not where to look).
