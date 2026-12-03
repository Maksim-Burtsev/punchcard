## 🟠 Ship after #1–#3.

Fix #1, #2 and #3 before merging: under this change an automatic OPTIONS request no longer belongs to the route it hit, which drops blueprint hooks and sends some OPTIONS redirects to the wrong route, and `flask routes` now edits the live routing table. #4 and #5 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Blueprint hooks and CORS headers no longer run on automatic OPTIONS responses | `src/flask/app.py:981` |
| 2 | 🔴 BLOCKER | One shared endpoint for every internal rule sends OPTIONS redirects to another route | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rule and reroutes OPTIONS to the user's view | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | Unannounced behavior changes ride along with the restructuring | `src/flask/sansio/app.py:632` |
| 5 | 🟡 DESIGN | The `_automatic_options` contract is spread over three modules and two layers | `src/flask/sansio/app.py:666` |

---

### 🔴 1 · Blueprint hooks and CORS headers no longer run on automatic OPTIONS responses

`src/flask/app.py:981` · Any app whose blueprint hooks act on preflight requests loses them, for example CORS headers set in a blueprint `after_request`.

`dispatch_request` now dispatches on whatever rule matched, and for OPTIONS that is the internal rule:

```python
        rule: Rule = req.url_rule  # type: ignore[assignment]
        view_args: dict[str, t.Any] = req.view_args  # type: ignore[assignment]
        return self.ensure_sync(self.view_functions[rule.endpoint])(**view_args)  # type: ignore[no-any-return]
```

`Request.endpoint` at `src/flask/wrappers.py:156` reads the endpoint off that rule, and `request.blueprint` is computed from the endpoint:

```python
        if self.url_rule is not None:
            return self.url_rule.endpoint  # type: ignore[no-any-return]
```

So for OPTIONS, `request.endpoint` is `"_automatic_options"` and `request.blueprint` is `None`. Blueprint `before_request`, `after_request` and `url_value_preprocessor` hooks are skipped, and app-level guards that check the endpoint see the internal name. I ran this probe against both trees: a blueprint `api` with `@bp.get("/items")` and an `after_request` hook that sets `Access-Control-Allow-Origin: *`, then `client.options("/items")`. The output is status, the CORS header, and `request.endpoint`:

```pycon
# main
card1: 200 * api.items
# this PR
card1: 200 None _automatic_options
```

The finders also showed blueprint `url_value_preprocessor` and `before_request` going silent, and an app-level guard on `request.blueprint == "bp"` turning a 200 into a 403. The description doesn't mention this change.

> 🔧 **Fix:** an automatic OPTIONS request still resolves to the user's endpoint, blueprint and rule, so app and blueprint hooks run exactly as on main, with a test for a blueprint `after_request` on a preflight.

---

### 🔴 2 · One shared endpoint for every internal rule sends OPTIONS redirects to another route

`src/flask/sansio/app.py:660` · An OPTIONS request that Werkzeug redirects can be sent to a different route's URL.

Every route's internal rule is added under the same endpoint name, and copies the route's `defaults`, `alias` and other options:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← every route's internal rule shares this
                        **options,                       # ← defaults/alias copied in
                    )
                )
            except Exception:
                pass
```

Werkzeug treats the endpoint as a route's identity. Defaults redirects (`get_default_redirect` → `provides_defaults_for`) and alias redirects (`make_alias_redirect_url`) look up rules by endpoint. They now search every route's internal rule and can pick another route's.

In my probe, `/a/` and `/b/` each have `defaults={"n": 1}`, and `/b/<int:n>` is registered with endpoint `b`. Both requests go to `/b/1`:

```pycon
# main
card2: GET http://localhost/b/ OPTIONS http://localhost/b/
# this PR
card2: GET http://localhost/b/ OPTIONS http://localhost/a/
```

A finder showed the same thing for an `alias=True` rule: OPTIONS on `/old` redirected to an unrelated `/zzz` instead of `/new`.

> 🔧 **Fix:** each automatic OPTIONS rule can be told apart by Werkzeug's endpoint lookups, so defaults and alias redirects for OPTIONS go to the same URL as GET.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rule and reroutes OPTIONS to the user's view

`src/flask/cli.py:1078` · After `routes` runs in-process, as it does in CLI tests, the user's view handles OPTIONS for that URL instead of the automatic response.

`methods` is the rule's own set, not a copy, so `add` changes the rule the matcher uses:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates the live Rule.methods
```

The user rule was added before the internal rule, so once it accepts OPTIONS it matches first. I ran this probe: `@app.post("/r")` returns `"user-view:" + request.method`. It sends OPTIONS, invokes `routes_command` through `app.test_cli_runner()`, and sends OPTIONS again:

```pycon
# main
card3: b'' POST, OPTIONS | b'' POST, OPTIONS
# this PR
card3: b'' POST, OPTIONS | b'user-view:OPTIONS' None
```

`TestRoutes.test_all_methods` invokes `routes` twice on the same app, so its `--all-methods` assertion can't tell whether the add-back works or is left over from the first call.

> 🔧 **Fix:** listing routes never changes `url_map`; a rule's methods and OPTIONS routing are the same before and after `routes` runs, and `--all-methods` still shows OPTIONS.

---

### 🟡 4 · Unannounced behavior changes ride along with the restructuring

`src/flask/sansio/app.py:632` · Several existing configurations now route OPTIONS, or build URLs, differently. The description presents the change as a restructuring and names none of them.

The diff moves the merge of `required_methods` above the automatic-options default:

```python
        methods |= set(getattr(view_func, "required_methods", ()))
```

On main, `"OPTIONS" not in methods` was checked before `required_methods` were merged. A view with `required_methods = ["OPTIONS"]` used to get the automatic response and now gets its own view called. A finder's probe returned `b''` with `Allow` on main and `b'user-view:OPTIONS'` here. The finders ran these other changes against both trees:

- `provide_automatic_options=True` together with an explicit `OPTIONS` in `methods` now calls the user view.
- A hand-built rule added via `url_map.add` with `provide_automatic_options=True` no longer gets an automatic answer.
- A user endpoint named `_automatic_options` now raises `AssertionError`.
- One app's `static` view called under another app now serves the other app's folder.

I also ran `url_for("w", _method="OPTIONS")` for a POST-only route: main returns `/w`, this PR raises `BuildError`, because the user rule no longer lists OPTIONS.

> 🔧 **Fix:** each of these changes is either reverted to main's behavior or named in the description and the changelog with a test pinning the new behavior; the existing tests for automatic OPTIONS keep passing.

---

### 🟡 5 · The `_automatic_options` contract is spread over three modules and two layers

`src/flask/sansio/app.py:666` · Renaming or reshaping the internal endpoint means editing three files in step. Any `sansio.App` subclass other than `Flask` gets rules for an endpoint it never registered.

The sans-IO layer creates the rule (snippet in #2):

```python
                        endpoint="_automatic_options",
```

Only the WSGI `Flask.__init__` registers the view for it, at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The CLI has to know the same string to hide those rules, at `src/flask/cli.py:1075`:

```python
        if rule.endpoint == "_automatic_options":
```

So a contract owned by the sans-IO layer can only be fulfilled by its WSGI subclass. Another `sansio.App` subclass would match OPTIONS to an endpoint missing from `view_functions`. I traced that by reading only; I didn't run it, because no such subclass is installed.

> 🔧 **Fix:** the internal endpoint and its view are defined in one place, owned by the layer that adds the rule, and the CLI asks that owner instead of comparing strings; `flask routes` output stays as it is.

---

I left out the `except Exception` and the duplicate internal rules because the description already accepts them as interim. One thing to know: the declared Werkzeug floor is 3.1.0, and the installed 3.1.9 has no duplicate check, so every `add_url_rule` currently adds another internal rule.
