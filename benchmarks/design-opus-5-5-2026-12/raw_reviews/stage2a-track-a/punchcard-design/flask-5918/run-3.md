## 🔴 Wrong shape. Talk before more code.

Send this back to the author before merge. The PR does remove the per-request check. But every automatic `OPTIONS` request now carries the same global endpoint name, so the request no longer knows which route or blueprint it belongs to. The fact that a route gets automatic `OPTIONS` is also now stored in two places, and `flask routes` has to reconcile them.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | One shared `_automatic_options` endpoint erases each route's identity on OPTIONS requests | `src/flask/sansio/app.py:666` |
| 2 | 🟠 RESHAPE | Automatic OPTIONS is stored in two places and `flask routes` has to reconcile them | `src/flask/cli.py:1075` |

---

### 🔴 1 · One shared `_automatic_options` endpoint erases each route's identity on OPTIONS requests

`src/flask/sansio/app.py:666` · *Principle:* **Count observable behavior as part of the contract** — Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

Before this change, an `OPTIONS` request matched the route's own rule. So `request.url_rule`, `request.endpoint` and `request.blueprint` all pointed at the real route. Now every URL with automatic options shares one extra rule, and all of those rules use the same endpoint name. The route's identity is dropped at the moment the URL map is built.

Flask uses that identity for scoping. `request.blueprint` comes from `endpoint.rpartition(".")` (`src/flask/wrappers.py:175-176`). `preprocess_request` uses the blueprint names to choose which URL value preprocessors and `before_request` hooks to run (`src/flask/app.py:1370`). After-request hooks (`src/flask/app.py:1403`) and error handlers (`src/flask/app.py:861`) are chosen the same way. With the shared name, an `OPTIONS` request to a blueprint route no longer counts as part of that blueprint.

The request class also documents `request.url_rule.methods` as the place to look up a URL's allowed methods (`src/flask/wrappers.py:33-35`). That set no longer contains `OPTIONS` for the real rule. Flask is a published package, so these are breaks for users outside this repo, and the PR description doesn't mention them.

In `src/flask/sansio/app.py:660-666`, every route's extra rule gets the same endpoint name:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← the same name for every route and blueprint
                        **options,
                    )
                )
```

In `src/flask/wrappers.py:172-176`, the blueprint is worked out from that name:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:   # ← "_automatic_options" has no "." → no blueprint
            return endpoint.rpartition(".")[0]
```

> 🧭 **Alternative:** Keep the route's identity on whatever rule answers `OPTIONS`. One way: register the extra `OPTIONS` rule under the route's own `endpoint` and mark it with an attribute on the rule. Then `dispatch_request` sends marked rules to `make_default_options_response`. Another way: keep the old check in `dispatch_request`. It was one attribute read on the rule that already matched, and it left `url_rule`, `endpoint` and the blueprint unchanged. Either way, these must keep working for `OPTIONS` requests: blueprint-scoped preprocessors, `before_request`, `after_request` and error handlers, plus `request.url_rule.methods`. The `provide_automatic_options=True` override for #5916 doesn't need this restructuring. It was already added in `e82db2ca` (see its `CHANGES.rst` entry).

---

### 🟠 2 · Automatic OPTIONS is stored in two places and `flask routes` has to reconcile them

`src/flask/cli.py:1075` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

Whether a URL gets automatic `OPTIONS` is now recorded twice:

- as the `provide_automatic_options` attribute on the main rule (`src/flask/sansio/app.py:648`)
- as the separate `_automatic_options` rule

Request dispatch only looks at the separate rule. The URL map no longer gives a true answer by itself. Anything that calls `url_map.iter_rules()` sees an extra internal rule for each URL, and `OPTIONS` is missing from the real rule's methods.

The diff's own CLI change shows what this costs. `flask routes` has to skip the internal rule and then rebuild `OPTIONS` from the attribute. The test in `tests/test_cli.py` has to filter the internal rule too. Third-party tools that read the URL map get no such fix.

The magic endpoint name is also typed out by hand in three source files: `src/flask/app.py:362`, `src/flask/sansio/app.py:666` and `src/flask/cli.py:1075`. Renaming it in one file will silently break the others.

In `src/flask/cli.py:1075-1081`:

```python
        if rule.endpoint == "_automatic_options":   # ← hides the internal rule
            continue

        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):   # ← rebuilds OPTIONS from the second copy
            methods.add("OPTIONS")
```

> 🧭 **Alternative:** Pick one place to store the fact. Fixing card 1 by keeping `OPTIONS` in the real rule's `methods` would make `rule.methods` the single source again, and then `flask routes` needs neither the skip nor the rebuild. If a separate rule stays, mark it as internal on the rule itself, for example with an attribute set in `add_url_rule`. Define the endpoint name once on `App` rather than as three copies of the string, so other code that reads the URL map can filter it the same way the CLI does.