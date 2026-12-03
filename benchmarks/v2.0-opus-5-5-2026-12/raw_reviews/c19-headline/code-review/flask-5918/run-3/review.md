7 findings (4 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `src/flask/cli.py:1078`: Running `flask routes` changes the live URL map, and after that OPTIONS requests go to the user's view function. `methods = rule.methods or set()` gets the rule's own set, and `methods.add("OPTIONS")` then adds OPTIONS to it in place. Fix: copy the set first, e.g. `methods = set(rule.methods or ())`.

   Failure scenario: I reproduced this. Before the command, `articles` has methods {'GET','HEAD'}. After `runner.invoke(routes_command)` it has {'GET','HEAD','OPTIONS'}, and `OPTIONS /articles/2` returns the view body b'a' instead of the automatic empty response. This hits any test suite or in-process tool that calls the routes command and then serves requests.

2. 🔴 Important `src/flask/sansio/app.py:665`: An automatic OPTIONS request can get a 308 redirect to an unrelated route. Every route's automatic OPTIONS rule uses the same endpoint, `_automatic_options`. Werkzeug's redirect_defaults logic (`provides_defaults_for`) treats rules with the same endpoint and the same arguments as alternatives to each other. So an OPTIONS rule whose defaults cover a request on another route triggers a redirect. Fix: give each rule its own endpoint, or skip `defaults` and redirect_defaults for the OPTIONS rules.

   Failure scenario: I reproduced this. With routes `/users/` (defaults={'page':1}) and `/articles/<int:page>`, `OPTIONS /articles/1` returns 308 with Location http://localhost/users/ instead of 200 with an Allow header.

3. 🔴 Important `src/flask/app.py:1625`: Blueprint request hooks no longer run for automatic OPTIONS requests. This covers before_request, after_request, url_value_preprocessor, teardown and error handlers. The request now matches the `_automatic_options` endpoint, so `request.endpoint` and `request.blueprints` no longer point to the real route's blueprint. A common case: CORS headers added in a blueprint's after_request disappear from preflight responses. Fix: keep the original endpoint on OPTIONS requests, e.g. by dispatching automatic OPTIONS based on the matched rule, as before.

   Failure scenario: I reproduced this. A blueprint after_request sets an `X-BP` header. `OPTIONS /b` (a blueprint route) returns 200 without `X-BP`, while before this change the hook ran.

4. 🔴 Important `src/flask/sansio/app.py:660`: The URL map now holds two rules for every route, and the real rule's `methods` no longer includes OPTIONS. Code that reads `url_map.iter_rules()` sees extra `_automatic_options` rules with no view of their own. This includes sitemap generators, API doc generators and CORS extensions. Calling `url_for(rule.endpoint, ...)` on those rules builds an arbitrary route's URL, e.g. `url_for('_automatic_options', page=1)` gives `/users/`. Fix: document this as a breaking change, or keep automatic OPTIONS inside the original rule.

   Failure scenario: An extension checks for `'OPTIONS' in rule.methods`: it now gets False for routes that do answer OPTIONS. Another extension loops over the rules and builds URLs: it gets duplicate entries or wrong URLs.

5. 🟡 Nit `src/flask/sansio/app.py:670`: Errors from adding the automatic OPTIONS rule are silently dropped. The route is registered, but OPTIONS then returns 405 or matches some other rule, and nothing reports why. The cause is the bare `except Exception: pass` around `self.url_map.add(...)`. Fix: remove the try/except, or catch only the specific expected error and comment on why.

   Failure scenario: Werkzeug rejects the second Rule, for example because of a custom `url_rule_class` or an unusual option in `**options`. The main rule is already added, so the app runs with OPTIONS support missing and no error.

6. 🟡 Nit `src/flask/sansio/app.py:632`: A view whose `required_methods` includes OPTIONS no longer gets automatic OPTIONS handling. `required_methods` is now merged into `methods` before the `"OPTIONS" not in methods` check, so that check returns False. Before, it only looked at the explicitly given methods. Fix: compute `provide_automatic_options` before merging `required_methods`.

   Failure scenario: A view sets `view.required_methods = {'OPTIONS'}` but does not handle OPTIONS itself. Before this change it got an automatic OPTIONS response; now the OPTIONS request reaches the view function.

7. 🟡 Nit `src/flask/app.py:362`: `_automatic_options` is a reserved endpoint name, but nothing protects it. `Flask.__init__` sets `view_functions['_automatic_options']` directly. A user endpoint with that name raises an "overwriting an existing endpoint" AssertionError or silently replaces the OPTIONS handler. Also, only `Flask` registers this view, while the rules are added in the sansio `App`. Fix: use a less collision-prone name, or reject it in add_url_rule, and register the view where the rules are added.

   Failure scenario: `app.add_url_rule('/x', endpoint='_automatic_options', view_func=f)` raises an AssertionError, because the endpoint already maps to `_options_view`.
