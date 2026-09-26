# docs/contracts/envelopes-account.md

Frozen dm-surface Account/Login contract, derived directly from the C# reference source
(`/Users/vmenshikov/PycharmProjects/dm/DM/Web/DM.Web.API/Controllers/v1/Account/{AccountController,LoginController}.cs`
and the service layer behind them), per the project's Фаза 0 pivot: contracts are derived from
source rather than captured from a live dm instance. See Фаза 2's plan document
(`docs/superpowers/plans/2026-09-26-phase-2-account.md`, "Reference facts") for the full extraction
with file:line citations.

Every case below has a corresponding JSON fixture under `tests/contract/fixtures/account/`, except
`register`'s success case (201, genuinely empty body -- there is no JSON to diff, so it is proven
by a plain status/header assertion in the test file instead of a fixture; see Step 3).

Validation failures share one envelope shape: `{"type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
"title": "One or more validation errors occurred.", "status": 400, "errors": {"<field>": ["<msg>"]}}`.
Every other error shares: `{"type": "about:blank", "title": "<detail>", "status": <code>, "detail":
"<detail>"}` (`title` == `detail`, verbatim, both fields).

## Register — POST /v1/account

- Success: 201, empty body, `Location` header present. Proven directly in the test file, no fixture.
- Login taken: 400, `errors: {"login": ["Taken"]}`. Fixture: `register_login_taken.json`.
- Email taken: 400, `errors: {"email": ["Taken"]}`. Fixture: `register_email_taken.json`.
- Login too short (<2 chars): 400, `errors: {"login": ["Short"]}`. Fixture: `register_login_short.json`.
- Password too short (<6 chars): 400, `errors: {"password": ["Short"]}`. Fixture: `register_password_short.json`.

## Activate — PUT /v1/account/{token}

- Success: 200, `{"resource": {"userId": ..., "login": ..., "email": ..., "activated": true}, "metadata": null}`. Fixture: `activate_success.json`.
- Invalid/expired/nonexistent token: 410, `detail: "Activation token is invalid! Address the technical support for further assistance"`. Fixture: `activate_invalid_token.json`. (Review Focus item 2: this is 410, NOT 400.)

## Login — POST /v1/account/login

- Success: 200, `{"resource": {...}}`, header `X-Dm-Auth-Token` present. Fixture: `login_success.json`.
- Wrong login: 400, `errors: {"login": ["There are no users found with this login. Maybe there was a typo?"]}`. Fixture: `login_wrong_login.json`.
- Wrong password: 400, `errors: {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}` — **note the key is `login`, not `password`** (Review Focus item 1). Fixture: `login_wrong_password.json`.
- Inactive user: 403, `detail: "User is inactive. Address the technical support for more details"`. Fixture: `login_inactive.json`.

## Change password — PUT /v1/account/password

- Token-flow, expired/invalid token: 400, `errors: {"token": ["Invalid"]}`. Fixture: `change_password_bad_token.json`. (Review Focus item 2: this is 400, NOT 410 — unlike activation.)
