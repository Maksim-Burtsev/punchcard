## 🔴 Wrong shape. Talk before more code.

The change routes every automatic OPTIONS request to a single shared app-level endpoint. That changes what `request.endpoint`, `request.url_rule` and `request.blueprints` report for those requests. Decide whether that public request identity can change before reworking the mechanism.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Automatic OPTIONS requests lose their real endpoint, rule and blueprint identity | `src/flask/sansio/app.py:666` |
| 2 | 🟠 RESHAPE | One fact now lives in three modules under a magic endpoint string, split across the sansio and Flask layers | `src/flask/app.py:362` |

---

### 🔴 1 · Automatic OPTIONS requests lose their real endpoint, rule and blueprint identity

`src/flask/sansio/app.py:666` · *Principle:* **Count observable behavior as part of the published contract** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*).

Before this change, an OPTIONS request matched the view's own rule, and `dispatch_request` short-circuited after matching. Now the view's rule no longer carries `OPTIONS`, so Werkzeug matches a second rule whose endpoint is the shared `_automatic_options`. That rewrites the request identity that Flask publishes and uses internally.

`src/flask/sansio/app.py:660-669` adds the second rule, with every view's OPTIONS sharing one endpoint name:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← one endpoint for every view's OPTIONS
                        **options,
                    )
                )
            except Exception:
                pass
```

Blueprint scoping is derived from that endpoint string. `src/flask/wrappers.py:173-176`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:          # ← "_automatic_options" has no "."
            return endpoint.rpartition(".")[0]
```

Request hooks then select their scope from that value. `src/flask/app.py:1369-1375`:

```python
        req = ctx.request
        names = (None, *reversed(req.blueprints))           # ← blueprint scope comes from the endpoint

        for name in names:
            if name in self.url_value_preprocessors:
                for url_func in self.url_value_preprocessors[name]:
                    url_func(req.endpoint, req.view_args)   # ← now receives "_automatic_options"
```

The same `req.blueprints` value picks error handlers (`src/flask/app.py:861`, `:891`) and template context processors (`src/flask/app.py:606`). So an OPTIONS request to a blueprint route now runs only app-level hooks and handlers. Any code that branches on `request.endpoint` sees one meaningless name for every route.

`request.url_rule` is documented at `src/flask/wrappers.py:32-35` as the way to inspect a URL's allowed methods. For OPTIONS requests it now returns the synthetic `{"OPTIONS"}` rule. The view's real rule no longer lists `OPTIONS` at all.

The description presents this as an internal dispatch cleanup. It doesn't mention that the observable request identity changes, so the change is effectively an undocumented break in a published framework surface. The thing being saved is a single attribute check in `dispatch_request`.

> 🧭 **Alternative:** Keep one rule per view, with `OPTIONS` in its `methods` and `provide_automatic_options` set on it. Keep the short-circuit in `Flask.dispatch_request`, where the matched rule's endpoint and blueprint stay correct. The #5916 fix (honoring `provide_automatic_options=True` when the config disables it) belongs in `add_url_rule`'s flag resolution, which this diff already touches. It doesn't need a new routing shape. If a separate route is still wanted, it has to keep per-view identity. That means the synthetic rule must report the original endpoint, and blueprint hooks, error handlers and `url_rule.methods` must keep their current results for OPTIONS requests.

---

### 🟠 2 · One fact now lives in three modules under a magic endpoint string, split across the sansio and Flask layers

`src/flask/app.py:362` · *Principle:* **Give every fact one authoritative home and keep agreements across boundaries weak** — Robert C. Martin (*Clean Architecture*), Steve McConnell (*Code Complete*).

The sansio base `App` now adds rules that point at `_automatic_options`. Only the concrete WSGI `Flask.__init__` registers the view for that endpoint. That makes the base layer depend on something only one subclass provides: a subclass that doesn't register it gets OPTIONS rules with no view behind them. Meanwhile, "does this rule auto-answer OPTIONS?" is stored twice: as the `provide_automatic_options` attribute and as the separate rule. The CLI has to read both and reverse-engineer the original answer.

`src/flask/app.py:362`, in the concrete class:

```python
        self.view_functions["_automatic_options"] = _options_view   # ← view lives in Flask, rule lives in sansio
```

`src/flask/sansio/app.py:648`, in the base class, still stamps the old representation:

```python
        rule_obj.provide_automatic_options = provide_automatic_options  # type: ignore[attr-defined]
```

`src/flask/cli.py:1075-1081` relies on the same magic string and puts the duplicate fact back together:

```python
        if rule.endpoint == "_automatic_options":                  # ← third copy of the magic string
            continue

        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):      # ← second representation of the same fact
            methods.add("OPTIONS")
```

The endpoint name is an agreement on meaning between three modules: the sansio app, the Flask app and the CLI. Anything else that walks `url_map.iter_rules()` will now find the synthetic rules and has to learn the same string. The test change in `tests/test_cli.py` already had to learn it.

> 🧭 **Alternative:** If the separate-route shape survives card 1, give the endpoint name one home: a constant defined on the sansio `App`. Register the rule and its view in the same layer, so a sansio subclass can't end up with rules that have no view. Then make either the rule attribute or the synthetic rule the single source of truth, and drop the other. Tools like `flask routes` should ask that one place instead of matching strings. Adopting the alternative in card 1 removes all three copies.