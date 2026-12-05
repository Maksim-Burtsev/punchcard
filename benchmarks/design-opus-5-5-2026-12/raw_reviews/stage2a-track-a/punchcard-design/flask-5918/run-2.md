## 🟠 Reshape #1…#2 before merge.

Before this goes to `/punchcard`, two things need fixing. First, the `_automatic_options` contract should be defined once in the sans-IO layer instead of being spelled out separately in three modules. Second, `Rule.methods` should keep reporting `OPTIONS`; if that can't be done, the change to that documented behavior needs to be stated and handled in one place.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | The sans-IO layer registers an endpoint that only the WSGI subclass knows how to serve | `src/flask/sansio/app.py:666` |
| 2 | 🟠 RESHAPE | `Rule.methods` stops reporting `OPTIONS`, so every consumer must work out the real method set itself | `src/flask/cli.py:1080` |

---

### 🟠 1 · The sans-IO layer registers an endpoint that only the WSGI subclass knows how to serve

`src/flask/sansio/app.py:666` · *Principle:* **Weaken the kind of agreement two parts share as the distance between them grows**: Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

The magic string `"_automatic_options"` is now a shared rule about meaning that spans three modules. The cost falls on other frameworks built on the sans-IO layer: their routing table gets this rule, but nothing tells them they must register a view under exactly that name. `src/flask/sansio/README.md` says this folder "can be used by alternative Flask implementations, for example Quart", which makes it a reuse surface.

`src/flask/sansio/app.py:660-671` adds the rule under a hard-coded endpoint:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← copy 1: sans-IO decides the endpoint name
                        **options,
                    )
                )
            except Exception:
                pass
```

Only the WSGI `Flask.__init__` provides the matching view, at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view   # ← copy 2: subclass must match the string
```

`src/flask/cli.py:1075` (`if rule.endpoint == "_automatic_options":`) and `tests/test_cli.py:488` repeat the same literal again.

> 🧭 **Alternative:** Define the endpoint name once, as a class-level constant on the sans-IO `App` next to `add_url_rule`, and have `app.py:362` and `cli.py:1075` refer to it. Then give the sans-IO layer a documented hook, so a subclass either has to supply the options view or can turn the internal rule off. Until that exists, Flask's own registration is the only documentation of the contract. Existing `OPTIONS` behavior in Flask has to stay the same.

---

### 🟠 2 · `Rule.methods` stops reporting `OPTIONS`, so every consumer must work out the real method set itself

`src/flask/cli.py:1080` · *Principle:* **Count observable behavior as part of the contract**: Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

The diff removes `required_methods.add("OPTIONS")` from `add_url_rule`. The fact "this URL answers `OPTIONS`" now lives in three places: a side attribute, a hidden second rule, and the user's rule. Any code that reads `rule.methods` now gets an incomplete answer.

`flask routes` is the first in-repo consumer that had to be patched for this. At `src/flask/cli.py:1075-1081` it hides the internal rule and rebuilds the method set from the side attribute:

```python
        if rule.endpoint == "_automatic_options":                 # ← internal rule leaks into iter_rules()
            continue

        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):     # ← re-deriving what Rule.methods used to say
            methods.add("OPTIONS")
```

That same set is a documented public surface. `src/flask/wrappers.py:32-35` tells users to inspect it:

```python
    #: The internal URL rule that matched the request.  This can be
    #: useful to inspect which methods are allowed for the URL from
    #: a before/after handler (``request.url_rule.methods``) etc.   # ← now omits OPTIONS
```

The `add_url_rule` docs at `src/flask/sansio/scaffold.py:436-437` still say `provide_automatic_options` will "Add the ``OPTIONS`` method". The Unreleased section of `CHANGES.rst` does not mention the change. Extensions and before/after handlers outside this repo read `url_rule.methods` and iterate `url_map.iter_rules()`, so the change silently breaks them, with no migration path.

> 🧭 **Alternative:** The `provide_automatic_options=True` override that #5916 asked for already exists at the base commit (`e82db2ca`). The reshape only removes a single attribute check per request, and the PR gives no measurement showing that check costs anything. The preferred fix is to keep the base shape, with `OPTIONS` in `Rule.methods` and the dispatch check left as it was. If the separate route stays, there are three things to do:
> - Put the "effective methods for a rule" logic in one place on `App`, next to `add_url_rule`, and have the CLI call it.
> - Add a `CHANGES.rst` entry for the change to `url_rule.methods` and `iter_rules()`.
> - Update the `wrappers.py:32-35` and `scaffold.py:436` docs so they match.